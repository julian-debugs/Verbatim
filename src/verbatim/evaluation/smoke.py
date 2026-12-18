"""The smoke evaluation of every pull request (ADR 0015).

    python -m verbatim.evaluation.smoke [--update] [--baseline eval/baseline.json]

It needs no model and no network. It replays what is stored for the dev split.

- Every quote that a stored model draft proposed is checked again against the corpus, and the
  metrics of the stored answers (plain pipeline and agent) are computed again.
- The BM25 search is run again over the dev questions.
- A fingerprint of the prompts, the answer schema and the chunking is compared with the one
  from the last measurement. The stored answers belong to those files. If one of them changes,
  the answers are no longer the answers of this code, and the check asks for a new measurement
  instead of guessing whether the change is better or worse.

`--update` writes the baseline from the current state. It is a deliberate step after a new
measurement, never part of a normal run. Only the dev split is read (ADR 0012).
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from verbatim.evaluation.answer_metrics import summarise
from verbatim.evaluation.retrieval_eval import RECALL_AT, TOP, run_variant
from verbatim.evaluation.testset import Corpus, Question, load_split
from verbatim.ingestion.models import load_document
from verbatim.retrieval.bm25 import BM25
from verbatim.validation.citations import check_citation
from verbatim.validation.schema import Citation

ROOT = Path(__file__).parents[3]
BASELINE = Path("eval/baseline.json")
TOLERANCE = 0.005  # the replay is deterministic, this only absorbs rounding

# Files whose text decides what a stored answer is an answer to.
FINGERPRINTED = (
    "src/verbatim/answering/prompt.py",
    "src/verbatim/agent/prompt.py",
    "src/verbatim/agent/risk.py",
    "src/verbatim/judge/prompt.py",
    "src/verbatim/validation/schema.py",
    "src/verbatim/retrieval/chunking.py",
)
ANSWER_RUNS = {"answers": "answers-dev.json", "agent": "agent-dev.json"}


def fingerprint(root: Path = ROOT) -> str:
    digest = hashlib.sha256()
    for name in FINGERPRINTED:
        digest.update(name.encode())
        digest.update((root / name).read_bytes())
    return digest.hexdigest()


def _replayed_valid(rows: list[dict[str, Any]], root: Path) -> int:
    """How many of the proposed quotes the citation check accepts today."""
    corpus = Corpus([load_document(p) for p in sorted((root / "data/processed").glob("*.json"))])
    valid = 0
    for row in rows:
        for statement in row["draft"]:
            for item in statement["citations"]:
                c = item["citation"]
                checked = check_citation(
                    Citation(c["act"], c["ref"], c["quote"]), corpus, row["as_of"]
                )
                valid += checked.problem is None
    return valid


def _bm25_metrics(questions: list[Question], root: Path) -> dict[str, float]:
    docs = [load_document(p) for p in sorted((root / "data/processed").glob("*.json"))]
    runs = run_variant(BM25, questions, docs)
    names = [f"recall@{k}" for k in RECALL_AT] + [f"mrr@{TOP}", f"ndcg@{TOP}"]
    return {f"bm25.{n}": sum(r.metrics[n] for r in runs) / len(runs) for n in names}


def measure(*, runs: Path = ROOT / "eval/runs", root: Path = ROOT) -> dict[str, float]:
    questions = load_split("dev")
    metrics: dict[str, float] = {}
    for prefix, name in ANSWER_RUNS.items():
        rows = json.loads((runs / name).read_text(encoding="utf-8"))["questions"]
        summary = summarise(rows, questions)
        for key, value in summary.items():
            if (
                key not in ("questions", "citations_proposed", "citations_valid")
                and value is not None
            ):
                metrics[f"{prefix}.{key}"] = float(value)
        metrics[f"{prefix}.citations_valid_now"] = float(_replayed_valid(rows, root))
    return metrics | _bm25_metrics(questions, root)


def compare(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """What is wrong with `current` compared to `baseline`, empty if nothing."""
    problems: list[str] = []
    if baseline["fingerprint"] != current["fingerprint"]:
        problems.append(
            "A prompt, the answer schema or the chunking changed since the last measurement. "
            "The stored answers no longer belong to this code. Run the evaluation again, then "
            "`make baseline`."
        )
    for name, expected in baseline["metrics"].items():
        if name not in current["metrics"]:
            problems.append(f"{name} was not measured")
        elif current["metrics"][name] < expected - TOLERANCE:
            problems.append(f"{name} fell from {expected:.3f} to {current['metrics'][name]:.3f}")
    return problems


DRIFT_LIMIT = 0.05  # models can differ a little between platforms (ADR 0014)


def _means(directory: Path) -> dict[str, float]:
    means: dict[str, float] = {}
    for path in sorted(directory.glob("retrieval-*-dev.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data["questions"]
        for name in rows[0]["metrics"]:
            means[f"{data['variant']}.{name}"] = sum(r["metrics"][name] for r in rows) / len(rows)
    return means


def drift(old: Path, new: Path) -> dict[str, float]:
    """Change of the mean of every search metric per variant. A value missing in `new` counts
    as a drop of 1, so that it cannot pass."""
    before, after = _means(old), _means(new)
    return {name: after.get(name, before[name] - 1.0) - value for name, value in before.items()}


def drift_problems(changes: dict[str, float]) -> list[str]:
    return [
        f"{name} changed by {change:+.3f} (limit {-DRIFT_LIMIT})"
        for name, change in changes.items()
        if change < -DRIFT_LIMIT
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="write the baseline")
    parser.add_argument("--baseline", type=Path, default=ROOT / BASELINE)
    parser.add_argument(
        "--drift",
        nargs=2,
        type=Path,
        metavar=("OLD", "NEW"),
        help="compare two directories of search run files",
    )
    args = parser.parse_args(argv)
    if args.drift:
        changes = drift(*args.drift)
        for name, change in changes.items():
            print(f"{name:28} {change:+.3f}")
        problems = drift_problems(changes)
        for problem in problems:
            print(f"FAIL {problem}", file=sys.stderr)
        return 1 if problems else 0
    current = {"fingerprint": fingerprint(), "metrics": measure()}
    if args.update:
        args.baseline.parent.mkdir(parents=True, exist_ok=True)
        args.baseline.write_text(json.dumps(current, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {args.baseline}")
        return 0
    if not args.baseline.exists():
        print(f"{args.baseline} is missing. Create it with `make baseline`.", file=sys.stderr)
        return 1
    problems = compare(json.loads(args.baseline.read_text(encoding="utf-8")), current)
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    if not problems:
        print(f"smoke evaluation passed, {len(current['metrics'])} metrics checked")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
