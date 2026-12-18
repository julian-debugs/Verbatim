import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from verbatim.evaluation import smoke

ROOT = Path(__file__).parents[2]
RUNS = ROOT / "eval" / "runs"


def _copy_runs(tmp_path: Path) -> Path:
    runs = tmp_path / "runs"
    runs.mkdir()
    for name in ("answers-dev.json", "agent-dev.json"):
        shutil.copy(RUNS / name, runs / name)
    return runs


def _edit(path: Path, change: Any) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


# --- fingerprint ----------------------------------------------------------------------------


def _tree(tmp_path: Path) -> Path:
    for name in smoke.FINGERPRINTED:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {name}\n", encoding="utf-8")
    return tmp_path


def test_every_fingerprinted_file_exists_in_the_repo() -> None:
    for name in smoke.FINGERPRINTED:
        assert (ROOT / name).is_file(), name


def test_fingerprint_is_stable_and_follows_the_prompts(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    before = smoke.fingerprint(root)
    assert smoke.fingerprint(root) == before
    prompt = root / smoke.FINGERPRINTED[0]
    prompt.write_text(prompt.read_text(encoding="utf-8") + "Answer briefly.\n", encoding="utf-8")
    assert smoke.fingerprint(root) != before


def test_the_fingerprint_covers_every_prompt() -> None:
    names = " ".join(smoke.FINGERPRINTED)
    for part in ("answering/prompt", "agent/prompt", "agent/risk", "judge/prompt", "schema"):
        assert part in names


# --- comparison -----------------------------------------------------------------------------


def _baseline(**metrics: float) -> dict[str, Any]:
    return {"fingerprint": "abc", "metrics": metrics}


def test_equal_results_pass() -> None:
    base = _baseline(**{"answers.recall": 0.5})
    assert smoke.compare(base, base) == []


def test_a_lower_metric_fails_and_names_the_metric() -> None:
    problems = smoke.compare(
        _baseline(**{"answers.recall": 0.5}), _baseline(**{"answers.recall": 0.4})
    )
    assert len(problems) == 1
    assert "answers.recall" in problems[0]


def test_tiny_drops_and_gains_are_tolerated() -> None:
    base = _baseline(**{"a": 0.5})
    assert smoke.compare(base, _baseline(a=0.5 - smoke.TOLERANCE / 2)) == []
    assert smoke.compare(base, _baseline(a=0.9)) == []


def test_a_missing_metric_fails() -> None:
    assert smoke.compare(_baseline(a=0.5), _baseline())


def test_a_changed_fingerprint_asks_for_a_new_measurement() -> None:
    base = _baseline(a=0.5)
    problems = smoke.compare(base, base | {"fingerprint": "def"})
    assert len(problems) == 1
    assert "make baseline" in problems[0]


# --- measurement ----------------------------------------------------------------------------


def test_the_committed_baseline_matches_the_committed_runs() -> None:
    baseline = json.loads((ROOT / smoke.BASELINE).read_text(encoding="utf-8"))
    current = {
        "fingerprint": smoke.fingerprint(ROOT),
        "metrics": smoke.measure(runs=RUNS, root=ROOT),
    }
    assert smoke.compare(baseline, current) == []


def test_a_manipulated_quote_lowers_the_replayed_validity(tmp_path: Path) -> None:
    runs = _copy_runs(tmp_path)
    before = smoke.measure(runs=runs, root=ROOT)

    def forge(data: dict[str, Any]) -> None:
        for row in data["questions"]:
            for statement in row["draft"]:
                for citation in statement["citations"]:
                    citation["citation"]["quote"] = "words that the law never contains"
                    return

    _edit(runs / "answers-dev.json", forge)
    after = smoke.measure(runs=runs, root=ROOT)
    assert after["answers.citations_valid_now"] < before["answers.citations_valid_now"]


def test_fewer_correct_answers_turn_the_comparison_red(tmp_path: Path) -> None:
    runs = _copy_runs(tmp_path)
    baseline = {
        "fingerprint": smoke.fingerprint(ROOT),
        "metrics": smoke.measure(runs=runs, root=ROOT),
    }

    def refuse_everything(data: dict[str, Any]) -> None:
        for row in data["questions"]:
            row["statements"] = []
            row["abstention"] = "no_basis"

    _edit(runs / "answers-dev.json", refuse_everything)
    current = {
        "fingerprint": baseline["fingerprint"],
        "metrics": smoke.measure(runs=runs, root=ROOT),
    }
    problems = smoke.compare(baseline, current)
    assert any("answers.citation_recall" in p for p in problems)


def test_main_fails_without_a_baseline(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = smoke.main(["--baseline", str(tmp_path / "missing.json")])
    assert code == 1
    assert "make baseline" in capsys.readouterr().err


def test_main_writes_a_baseline_and_then_passes(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    assert smoke.main(["--update", "--baseline", str(path)]) == 0
    assert smoke.main(["--baseline", str(path)]) == 0


# --- drift of the nightly search run ---------------------------------------------------------


def _run_file(path: Path, recall: float) -> None:
    rows = [{"id": "q1", "metrics": {"recall@10": recall, "mrr@10": recall}}]
    path.write_text(json.dumps({"variant": "dense", "questions": rows}), encoding="utf-8")


def test_drift_is_the_change_of_every_mean_per_variant(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    _run_file(old / "retrieval-dense-dev.json", 0.6)
    _run_file(new / "retrieval-dense-dev.json", 0.5)
    changes = smoke.drift(old, new)
    assert changes["dense.recall@10"] == pytest.approx(-0.1)


def test_a_large_drop_is_a_problem_and_a_small_one_is_not(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    _run_file(old / "retrieval-dense-dev.json", 0.6)
    _run_file(new / "retrieval-dense-dev.json", 0.58)
    assert smoke.drift_problems(smoke.drift(old, new)) == []
    _run_file(new / "retrieval-dense-dev.json", 0.4)
    assert smoke.drift_problems(smoke.drift(old, new))


def test_a_missing_new_run_is_a_problem(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    _run_file(old / "retrieval-dense-dev.json", 0.6)
    assert smoke.drift_problems(smoke.drift(old, new))
