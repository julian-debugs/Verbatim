import json
from pathlib import Path
from typing import Any

import pytest

from verbatim.judge.calibration import (
    Item,
    Label,
    collect_items,
    compare_labels,
    label_items,
    load_labels,
    render_report,
    sample_items,
)
from verbatim.judge.judge import Verdict


def _row(question_id: str, n_statements: int, abstention: str | None = None) -> dict[str, Any]:
    statements = [
        {"text": f"s{i}", "citations": [{"citation": {"quote": "q"}, "problem": None}]}
        for i in range(n_statements)
    ]
    return {"id": question_id, "question": f"{question_id}?", "statements": statements,
            "abstention": abstention}  # fmt: skip


POINTS = {"q1": ("p1", "p2"), "q2": ("p1",), "q3": ("p1",), "q4": ()}
CATEGORY = {"q1": "dates", "q2": "dates", "q3": "multi_step", "q4": "not_answerable"}


def test_only_answers_with_statements_to_an_answerable_question_are_rated() -> None:
    runs = {
        "pipeline": [_row("q1", 2), _row("q2", 0, "no_sources"), _row("q4", 1)],
        "agent": [_row("q1", 1), _row("q3", 3)],
    }
    items = collect_items(runs, POINTS, CATEGORY)
    assert [(i.run, i.question_id) for i in items] == [
        ("agent", "q1"),
        ("agent", "q3"),
        ("pipeline", "q1"),
    ]


def test_the_sample_is_stable_and_spread_over_the_categories() -> None:
    runs = {"pipeline": [_row("q1", 1), _row("q2", 1), _row("q3", 1)], "agent": [_row("q3", 1)]}
    items = collect_items(runs, POINTS, CATEGORY)
    first = sample_items(items, 3, seed=1)
    assert first == sample_items(items, 3, seed=1)
    assert {i.category for i in first} == {"dates", "multi_step"}
    assert sample_items(items, 99, seed=1) == sorted(items, key=lambda i: (i.run, i.question_id))


def _item() -> Item:
    return Item("pipeline", "q1", "dates", _row("q1", 2), ("p1", "p2"))


def _script(*answers: str):  # noqa: ANN202
    remaining = iter(answers)

    def ask(prompt: str) -> str:
        try:
            return next(remaining)
        except StopIteration:
            raise EOFError from None

    return ask


def test_labelling_saves_after_every_answer_and_never_shows_a_verdict(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    output: list[str] = []
    # two points, two statements, then quit before the next item
    label_items([_item()], path, _script("y", "n", "y", "y"), output.append)
    labels = load_labels(path)
    assert labels == [Label("pipeline", "q1", points=(True, False), statements=(True, True))]
    shown = "\n".join(output)
    assert "p1" in shown and "s0" in shown and "q" in shown
    assert "judge" not in shown.lower()


def test_labelling_resumes_and_keeps_an_unfinished_item_out(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    label_items([_item()], path, _script("y", "n"), lambda _: None)  # stops in the middle
    assert load_labels(path) == []
    label_items([_item()], path, _script("y", "n", "y", "y"), lambda _: None)
    label_items([_item()], path, _script(), lambda _: None)  # nothing left to ask
    assert len(load_labels(path)) == 1


def test_labelling_asks_again_for_anything_but_y_or_n(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    label_items([_item()], path, _script("", "maybe", "y", "y", "y", "y"), lambda _: None)
    assert load_labels(path)[0].points == (True, True)


def test_compare_counts_agreement_and_kappa_for_points_and_statements() -> None:
    labels = [
        Label("pipeline", "q1", points=(True, False), statements=(True, True)),
        Label("agent", "q1", points=(True, True), statements=(False, True)),
    ]
    verdicts = {
        ("pipeline", "q1"): Verdict(points=(True, False), statements=(True, False)),
        ("agent", "q1"): Verdict(points=(False, True), statements=(False, True)),
    }
    result = compare_labels(labels, verdicts)
    assert result.points.n == 4 and result.points.agreement == 0.75
    assert result.statements.n == 4 and result.statements.agreement == 0.75
    assert result.points.human_positive == 3 and result.points.judge_positive == 2
    assert result.points.kappa is not None


def test_kappa_is_undefined_when_everything_is_one_class() -> None:
    labels = [Label("pipeline", "q1", points=(True,), statements=(True,))]
    verdicts = {("pipeline", "q1"): Verdict(points=(True,), statements=(True,))}
    result = compare_labels(labels, verdicts)
    assert result.points.kappa is None and result.points.agreement == 1.0


def test_the_report_names_model_class_counts_and_the_number_of_prompt_revisions() -> None:
    labels = [Label("pipeline", "q1", points=(True, False), statements=(True,))]
    verdicts = {("pipeline", "q1"): Verdict(points=(True, True), statements=(True,))}
    text = render_report(compare_labels(labels, verdicts), model="gemini-x", revisions=2)
    assert "gemini-x" in text and "Do not edit by hand" in text
    assert "revisions after the first comparison: 2" in text
    assert "Human positive" in text


def test_load_labels_of_a_missing_file_is_empty(tmp_path: Path) -> None:
    assert load_labels(tmp_path / "none.jsonl") == []
    (tmp_path / "x.jsonl").write_text(json.dumps({"run": "a", "id": "q1", "points": [True],
                                                  "statements": []}) + "\n")  # fmt: skip
    assert load_labels(tmp_path / "x.jsonl")[0].points == (True,)


def test_unexpected_input_is_rejected() -> None:
    with pytest.raises(ValueError):
        compare_labels([Label("a", "q1", (True,), (True,))], {("a", "q1"): Verdict((), ())})
