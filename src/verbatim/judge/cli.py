"""Run the judge over the dev answers, rate a sample by hand, and compare both.

    python -m verbatim.judge.cli run          rate the stored dev runs, write judge-dev.json
    python -m verbatim.judge.cli label        rate the calibration sample yourself
    python -m verbatim.judge.cli calibrate    compare your ratings with the judge, write the report

Only the dev split is read. The judge needs VERBATIM_PROVIDERS_JUDGE and the key of its provider.
Verdicts are cached in eval/judge/cache, so a repeated run needs no key and gives the same file.
"""

import argparse
import contextlib
import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from verbatim.config import ConfigError, load_judge_providers
from verbatim.evaluation.testset import load_testset
from verbatim.judge.calibration import (
    collect_items,
    compare_labels,
    label_items,
    load_labels,
    render_report,
    sample_items,
)
from verbatim.judge.judge import JudgeError
from verbatim.judge.prompt import PROMPT_REVISIONS
from verbatim.judge.run import RetryingModel, judge_runs, verdicts_of
from verbatim.llm.cache import DiskCache
from verbatim.llm.client import ProviderError
from verbatim.llm.fallback import FallbackChain

DEV = Path("eval/testset/dev.jsonl")
RUNS = {"pipeline": Path("eval/runs/answers-dev.json"), "agent": Path("eval/runs/agent-dev.json")}
RESULT = Path("eval/runs/judge-dev.json")
CACHE = Path("eval/judge/cache")  # committed, so the run can be replayed without a key
LABELS = Path("eval/judge/calibration.jsonl")
REPORT = Path("docs/judge-calibration.md")
SAMPLE_SIZE = 30
SAMPLE_SEED = 20261215


def _runs() -> dict[str, list[dict[str, Any]]]:
    return {
        name: json.loads(p.read_text(encoding="utf-8"))["questions"] for name, p in RUNS.items()
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "label", "calibrate"))
    args = parser.parse_args(argv)
    questions = load_testset(DEV)
    runs = _runs()

    if args.command == "label":
        with contextlib.suppress(ImportError):
            importlib.import_module("readline")
        points = {q.id: q.answer_points for q in questions}
        category = {q.id: q.category for q in questions}
        sample = sample_items(collect_items(runs, points, category), SAMPLE_SIZE, SAMPLE_SEED)
        label_items(sample, LABELS, input, print)
        return 0

    if args.command == "run":
        try:
            chain = FallbackChain(load_judge_providers(os.environ), cache=DiskCache(CACHE))
            rated = judge_runs(RetryingModel(chain), runs, questions)
        except (ConfigError, JudgeError, ProviderError) as error:
            print(error, file=sys.stderr)
            return 1
        out: dict[str, Any] = {"prompt_revisions": PROMPT_REVISIONS, **rated}
        RESULT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{RESULT}: {len(out['rows'])} answers rated by {', '.join(out['models'])}")
        return 0

    result = json.loads(RESULT.read_text(encoding="utf-8"))
    labels = load_labels(LABELS)
    if not labels:
        print(f"no ratings in {LABELS}, run `label` first", file=sys.stderr)
        return 1
    comparison = compare_labels(labels, verdicts_of(result))
    model = ", ".join(result["models"])
    REPORT.write_text(
        render_report(comparison, model=model, revisions=result["prompt_revisions"]),
        encoding="utf-8",
    )
    print(f"{REPORT}: {len(labels)} answers, points kappa {comparison.points.kappa}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
