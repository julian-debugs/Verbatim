"""Run the judge over the dev answers, rate a sample by hand, and compare both.

    python -m verbatim.judge.cli run [--split dev|test]
                                              rate the stored runs, write judge-<split>.json
    python -m verbatim.judge.cli label        rate the calibration sample yourself
    python -m verbatim.judge.cli calibrate    compare your ratings with the judge, write the report

Calibration uses the dev split. The judge needs VERBATIM_PROVIDERS_JUDGE and a provider key.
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
from verbatim.evaluation.answer_metrics import unchecked
from verbatim.evaluation.testset import SPLITS, load_split
from verbatim.judge.calibration import (
    collect_items,
    compare_labels,
    label_items,
    load_labels,
    render_report,
    sample_items,
)
from verbatim.judge.prompt import PROMPT_REVISIONS
from verbatim.judge.run import judge_runs, verdicts_of
from verbatim.llm.cache import DiskCache
from verbatim.llm.client import ProviderError
from verbatim.llm.fallback import FallbackChain
from verbatim.llm.retry import RetryingModel

RUNS = Path("eval/runs")
REPETITIONS = 3  # of the agent on the test split
CACHE = Path("eval/judge/cache")  # committed, so the run can be replayed without a key
LABELS = Path("eval/judge/calibration.jsonl")
REPORT = Path("docs/judge-calibration.md")
SAMPLE_SIZE = 30
SAMPLE_SEED = 20261215


def result_path(split: str) -> Path:
    return RUNS / f"judge-{split}.json"


def run_files(split: str) -> dict[str, Path]:
    """The stored runs the judge rates. The calibration rests on those of the dev split."""
    pipeline, agent = RUNS / f"answers-{split}.json", RUNS / f"agent-{split}.json"
    if split == "dev":
        return {"pipeline": pipeline, "agent": agent}
    files = {"v0": RUNS / f"v0-{split}.json", "pipeline": pipeline}
    files |= {"pipeline-unchecked": pipeline, "agent": agent}
    return files | {
        f"agent-r{n}": RUNS / f"agent-{split}-r{n}.json" for n in range(2, REPETITIONS + 1)
    }


def _runs(split: str) -> dict[str, list[dict[str, Any]]]:
    runs: dict[str, list[dict[str, Any]]] = {}
    for name, path in run_files(split).items():
        rows = json.loads(path.read_text(encoding="utf-8"))["questions"]
        if name in ("v0", "pipeline-unchecked"):
            rows = [unchecked(row) for row in rows]
        runs[name] = rows
    return runs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "label", "calibrate"))
    parser.add_argument("--split", choices=tuple(SPLITS), default="dev")
    args = parser.parse_args(argv)
    split = args.split if args.command == "run" else "dev"
    questions = load_split(split)

    if args.command == "label":
        runs = _runs(split)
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
            rated = judge_runs(RetryingModel(chain), _runs(split), questions)
        except (ConfigError, ProviderError) as error:
            print(error, file=sys.stderr)
            return 1
        out: dict[str, Any] = {"prompt_revisions": PROMPT_REVISIONS, **rated}
        path = result_path(split)
        path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        failed = sum("error" in row for row in out["rows"])
        models = ", ".join(out["models"])
        print(f"{path}: {len(out['rows'])} answers rated by {models}, {failed} unreadable")
        return 0

    result = json.loads(result_path("dev").read_text(encoding="utf-8"))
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
