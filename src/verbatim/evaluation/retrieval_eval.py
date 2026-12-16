"""Run the retrieval variants over one split and write one run file per variant.

    python -m verbatim.evaluation.retrieval_eval [--split dev|test]

Writes eval/runs/retrieval-<variant>-<split>.json. `make report` turns the run files into
docs/results.md. The test split is only read for final results (ADR 0012).
"""

import argparse
import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from verbatim.evaluation.retrieval_metrics import score_question
from verbatim.evaluation.testset import SPLITS, Question, load_split
from verbatim.ingestion.models import Document, load_document
from verbatim.retrieval.base import Retriever
from verbatim.retrieval.bm25 import BM25
from verbatim.retrieval.chunking import (
    Chunk,
    build_chunks,
    fixed_chunks,
    mean_words,
    select_documents,
)
from verbatim.retrieval.dense import Dense
from verbatim.retrieval.embedding import (
    EMBEDDING_MODEL,
    RERANKER_MODEL,
    FastEmbedder,
    FastEmbedScorer,
)
from verbatim.retrieval.hybrid import Hybrid, Reranked

PROCESSED = Path("data/processed")
RUNS = Path("eval/runs")
TOP = 10  # depth of the stored rankings and of MRR and nDCG
RECALL_AT = (1, 5, 10)

Factory = Callable[[list[Chunk]], Retriever]
Chunker = Callable[[list[Document], str], list[Chunk]]
OVERLAP = 0.2  # share of a fixed window that the next one repeats


@cache
def _embedder() -> FastEmbedder:
    return FastEmbedder()


@cache
def _scorer() -> FastEmbedScorer:
    return FastEmbedScorer()


def _dense(chunks: list[Chunk]) -> Retriever:
    return Dense(chunks, _embedder())


def _hybrid(chunks: list[Chunk]) -> Retriever:
    return Hybrid([BM25(chunks), _dense(chunks)])


def _reranked(chunks: list[Chunk]) -> Retriever:
    return Reranked(_hybrid(chunks), _scorer())


def _fixed(documents: list[Document], as_of: str) -> list[Chunk]:
    """Windows as long as the mean structured chunk, so that k hits hold as much text."""
    words = mean_words(documents, as_of)
    return fixed_chunks(documents, as_of, words=words, overlap=round(words * OVERLAP))


_EMBEDDING = {"embedding": EMBEDDING_MODEL}
_BOTH = {**_EMBEDDING, "reranker": RERANKER_MODEL}
VARIANTS: dict[str, tuple[str, Factory, dict[str, str], Chunker]] = {
    "bm25": ("V1 BM25", BM25, {}, build_chunks),
    "dense": ("V2 Dense", _dense, _EMBEDDING, build_chunks),
    "hybrid": ("V3 Hybrid", _hybrid, _EMBEDDING, build_chunks),
    "rerank": ("V4 Hybrid + reranker", _reranked, _BOTH, build_chunks),
    "fixed": ("V5 V4 with fixed chunk length", _reranked, _BOTH, _fixed),
}


@dataclass(frozen=True, slots=True)
class QuestionRun:
    id: str
    category: str
    ranking: list[str]
    metrics: dict[str, float]
    milliseconds: float


def metric_names() -> list[str]:
    return [f"recall@{k}" for k in RECALL_AT] + [f"mrr@{TOP}", f"ndcg@{TOP}"]


def run_variant(
    factory: Factory,
    questions: list[Question],
    docs: list[Document],
    chunker: Chunker = build_chunks,
) -> list[QuestionRun]:
    """Rank the chunks for every answerable question and score the ranking."""
    retrievers: dict[str, Retriever] = {}
    runs: list[QuestionRun] = []
    for q in questions:
        if not q.answerable:
            continue  # no gold references, nothing to measure
        if q.as_of not in retrievers:
            retrievers[q.as_of] = factory(chunker(docs, q.as_of))
        start = time.perf_counter()
        ranked = [r.chunk for r in retrievers[q.as_of].search(q.question, TOP)]
        milliseconds = (time.perf_counter() - start) * 1000
        metrics = {f"recall@{k}": score_question(ranked, q.gold_refs, k).recall for k in RECALL_AT}
        full = score_question(ranked, q.gold_refs, TOP)
        metrics[f"mrr@{TOP}"] = full.reciprocal_rank
        metrics[f"ndcg@{TOP}"] = full.ndcg
        runs.append(QuestionRun(q.id, q.category, [c.id for c in ranked], metrics, milliseconds))
    return runs


def corpus_versions(documents: list[Document], questions: list[Question]) -> list[dict[str, str]]:
    """The texts the index was built from, for every as-of date among the answerable questions."""
    as_of_dates = sorted({q.as_of for q in questions if q.answerable})
    return [
        {"as_of": as_of, "celex": d.celex, "version_date": d.version_date, "status": d.status}
        for as_of in as_of_dates
        for d in select_documents(documents, as_of)
    ]


def write_run(
    path: Path,
    variant: str,
    label: str,
    runs: list[QuestionRun],
    *,
    models: dict[str, str],
    corpus: list[dict[str, str]],
    split: str = "dev",
) -> None:
    data = {
        "variant": variant,
        "label": label,
        "split": split,
        "models": models,
        "corpus": corpus,
        "questions": [
            {
                "id": r.id,
                "category": r.category,
                "metrics": r.metrics,
                "ms": round(r.milliseconds, 1),
                "ranking": r.ranking,
            }
            for r in runs
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=tuple(SPLITS), default="dev")
    split = parser.parse_args(argv).split
    documents = [load_document(p) for p in sorted(PROCESSED.glob("*.json"))]
    questions = load_split(split)
    corpus = corpus_versions(documents, questions)
    for variant, (label, factory, models, chunker) in VARIANTS.items():
        runs = run_variant(factory, questions, documents, chunker)
        path = RUNS / f"retrieval-{variant}-{split}.json"
        write_run(path, variant, label, runs, models=models, corpus=corpus, split=split)
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
