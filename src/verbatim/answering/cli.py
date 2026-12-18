"""Ask one question, or run the dev questions.

    python -m verbatim.answering.cli ask "QUESTION" [--as-of 2026-11-27]
    python -m verbatim.answering.cli run [--split dev|test] [--no-sources]

`run` writes eval/runs/answers-<split>.json, with --no-sources (V0) eval/runs/v0-<split>.json.
The test split is only read for final results (ADR 0012).
"""

import argparse
import datetime
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from verbatim.answering.pipeline import (
    SOURCES,
    Answer,
    Model,
    answer_question,
    answer_without_sources,
    render,
)
from verbatim.answering.search import build_retriever
from verbatim.config import ConfigError, load_providers
from verbatim.evaluation.retrieval_eval import corpus_versions
from verbatim.evaluation.testset import SPLITS, Corpus, load_split
from verbatim.ingestion.models import Document, load_document
from verbatim.llm.cache import DiskCache
from verbatim.llm.client import Provider, ProviderError
from verbatim.llm.fallback import FallbackChain
from verbatim.llm.meter import Meter
from verbatim.llm.retry import RetryingModel
from verbatim.retrieval.base import Retriever
from verbatim.retrieval.embedding import (
    EMBEDDING_MODEL,
    RERANKER_MODEL,
)

PROCESSED = Path("data/processed")
RUNS = Path("eval/runs")
RUN_CACHE = Path("eval/runs/cache")  # committed, so a run can be replayed without a model
ASK_CACHE = Path(".cache/answers")  # ignored by git: own questions stay on this machine


def summarise(answers: list[Answer]) -> dict[str, int]:
    valid = sum(len(s.citations) for a in answers for s in a.statements)
    rejected = sum(len(a.rejected) for a in answers)
    return {
        "questions": len(answers),
        "abstentions": sum(a.abstention is not None for a in answers),
        "citations_proposed": valid + rejected,
        "citations_valid": valid,
    }


def run_path(split: str, *, no_sources: bool) -> Path:
    return RUNS / f"{'v0' if no_sources else 'answers'}-{split}.json"


def _run(
    documents: list[Document], corpus: Corpus, model: Model, split: str, no_sources: bool
) -> None:
    retrievers: dict[str, Retriever] = {}
    answers: list[Answer] = []
    rows: list[dict[str, object]] = []
    meter = Meter(model)
    questions = load_split(split)
    for q in questions:
        if not no_sources and q.as_of not in retrievers:
            retrievers[q.as_of] = build_retriever(documents, q.as_of)
        start = time.perf_counter()
        if no_sources:
            answer = answer_without_sources(q.question, q.as_of, meter, corpus)
        else:
            answer = answer_question(q.question, q.as_of, retrievers[q.as_of], meter, corpus)
        seconds = round(time.perf_counter() - start, 1)
        answers.append(answer)
        # The printed time includes the search. The stored one is that of the model calls, which
        # the cache keeps, so a replay gives the same file.
        usage = meter.take()
        rows.append({"id": q.id, "category": q.category, **asdict(answer), "usage": usage})
        outcome = answer.abstention or f"{len(answer.statements)} statements"
        print(f"{q.id}: {outcome}, {len(answer.rejected)} rejected, {seconds} s", flush=True)
    summary = summarise(answers)
    data = {
        "split": split,
        "sources": 0 if no_sources else SOURCES,
        "models": {} if no_sources else {"embedding": EMBEDDING_MODEL, "reranker": RERANKER_MODEL},
        "corpus": corpus_versions(documents, questions),
        "summary": summary,
        "questions": rows,
    }
    path = run_path(split, no_sources=no_sources)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path}: {summary}")


def model_for(command: str, providers: list[Provider], cache: DiskCache) -> Model:
    """A batch run waits and asks again when the provider is busy, a single question does not."""
    chain = FallbackChain(providers, cache=cache)
    return RetryingModel(chain) if command == "run" else chain


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--as-of", default=datetime.date.today().isoformat())
    run = commands.add_parser("run")
    run.add_argument("--split", choices=tuple(SPLITS), default="dev")
    run.add_argument("--no-sources", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "ask" and not args.question.strip():
        parser.error("the question is empty")

    try:
        cache = DiskCache(RUN_CACHE if args.command == "run" else ASK_CACHE)
        model = model_for(args.command, load_providers(os.environ), cache)
        documents = [load_document(p) for p in sorted(PROCESSED.glob("*.json"))]
        corpus = Corpus(documents)
        if args.command == "run":
            _run(documents, corpus, model, args.split, args.no_sources)
        else:
            retriever = build_retriever(documents, args.as_of)
            print(render(answer_question(args.question, args.as_of, retriever, model, corpus)))
    except (ConfigError, ProviderError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
