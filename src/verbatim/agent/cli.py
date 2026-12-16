"""Ask the agent one question, or run it over the dev questions and compare with the baseline.

    python -m verbatim.agent.cli ask "QUESTION" [--as-of 2026-11-27]
    python -m verbatim.agent.cli run [--split dev|test] [--repetition N]

`run` writes eval/runs/agent-<split>.json, a repetition eval/runs/agent-<split>-r<N>.json. The
test split is only read for final results (ADR 0012). The baseline is the stored run of the
plain pipeline (eval/runs/answers-<split>.json).
"""

import argparse
import datetime
import json
import os
import sys
import time
from dataclasses import asdict
from functools import cache
from pathlib import Path
from typing import Any

from verbatim.agent.loop import MAX_CALLS, AgentRun, render_run, run_agent
from verbatim.agent.tools import Toolbox
from verbatim.answering.search import build_retriever
from verbatim.config import ConfigError, load_providers
from verbatim.evaluation.answer_metrics import (
    render_comparison,
    score_row,
    summarise,
    trace_stats,
)
from verbatim.evaluation.retrieval_eval import corpus_versions
from verbatim.evaluation.testset import SPLITS, Corpus, Question, load_split
from verbatim.ingestion.models import load_document
from verbatim.llm.cache import DiskCache
from verbatim.llm.client import ProviderError
from verbatim.llm.fallback import FallbackChain
from verbatim.llm.meter import Meter
from verbatim.retrieval.base import Retriever
from verbatim.retrieval.embedding import EMBEDDING_MODEL, RERANKER_MODEL

PROCESSED = Path("data/processed")
RUNS = Path("eval/runs")
RUN_CACHE = RUNS / "cache"  # committed, so a run can be replayed without a model
ASK_CACHE = Path(".cache/answers")  # ignored by git: own questions stay on this machine


def run_path(split: str, repetition: int) -> Path:
    suffix = "" if repetition == 1 else f"-r{repetition}"
    return RUNS / f"agent-{split}{suffix}.json"


def cache_path(repetition: int) -> Path:
    """A repetition has its own cache, or it would only replay the first run."""
    return RUN_CACHE if repetition == 1 else RUNS / f"cache-r{repetition}"


def _setup(cache_dir: Path) -> tuple[Corpus, Toolbox, Meter]:
    documents = [load_document(p) for p in sorted(PROCESSED.glob("*.json"))]
    corpus = Corpus(documents)
    model = Meter(FallbackChain(load_providers(os.environ), cache=DiskCache(cache_dir)))

    @cache
    def retriever(as_of: str) -> Retriever:
        return build_retriever(documents, as_of)

    return corpus, Toolbox(corpus, retriever, model), model


def _row(question: Question, run: AgentRun) -> dict[str, Any]:
    row: dict[str, Any] = {"id": question.id, "category": question.category}
    row |= {"steps": [asdict(s) for s in run.steps], "model_calls": run.model_calls}
    return row | asdict(run.answer)


def _run(split: str, repetition: int) -> None:
    corpus, toolbox, model = _setup(cache_path(repetition))
    questions = load_split(split)
    rows: list[dict[str, Any]] = []
    for q in questions:
        start = time.perf_counter()
        run = run_agent(q.question, q.as_of, toolbox, model, corpus)
        seconds = round(time.perf_counter() - start, 1)
        rows.append(_row(q, run) | {"usage": model.take()})
        outcome = run.answer.abstention or f"{len(run.answer.statements)} statements"
        print(f"{q.id}: {len(run.steps)} tool calls, {outcome}, {seconds} s", flush=True)
    baseline_path = RUNS / f"answers-{split}.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))["questions"]
    compared = {"baseline": baseline, "agent": rows}
    # Times are printed and not stored, so a replay from the cache gives the same file.
    by_id = {q.id: q for q in questions}
    for row in rows:
        row["metrics"] = {
            name: asdict(score_row(next(r for r in data if r["id"] == row["id"]), by_id[row["id"]]))
            for name, data in compared.items()
        }
    documents = [load_document(p) for p in sorted(PROCESSED.glob("*.json"))]
    data = {
        "split": split,
        "repetition": repetition,
        "max_tool_calls": MAX_CALLS,
        "models": {"embedding": EMBEDDING_MODEL, "reranker": RERANKER_MODEL},
        "corpus": corpus_versions(documents, questions),
        "summary": {name: summarise(r, questions) for name, r in compared.items()},
        "agent_trace": trace_stats(rows),
        "questions": rows,
    }
    path = run_path(split, repetition)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(render_comparison(compared, questions))
    print(f"wrote {path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--as-of", default=datetime.date.today().isoformat())
    run = commands.add_parser("run")
    run.add_argument("--split", choices=tuple(SPLITS), default="dev")
    run.add_argument("--repetition", type=int, default=1)
    args = parser.parse_args(argv)
    if args.command == "ask" and not args.question.strip():
        parser.error("the question is empty")

    try:
        if args.command == "run":
            _run(args.split, args.repetition)
        else:
            corpus, toolbox, model = _setup(ASK_CACHE)
            print(render_run(run_agent(args.question, args.as_of, toolbox, model, corpus)))
    except (ConfigError, ProviderError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
