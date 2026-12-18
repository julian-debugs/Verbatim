import json
import re
from typing import Any

import pytest

from verbatim.evaluation.testset import GoldRef, Question
from verbatim.judge.run import judge_runs, verdicts_of
from verbatim.llm.client import Completion, Messages


def _question(id: str, points: tuple[str, ...], category: str = "dates") -> Question:
    return Question(
        id=id,
        question=f"{id}?",
        category=category,
        answerable=bool(points),
        as_of="2026-11-27",
        gold_refs=(GoldRef("ai-act", "Art. 5"),) if points else (),
        answer_points=points,
        notes="",
    )


def _row(id: str, n: int, abstention: str | None = None) -> dict[str, Any]:
    statements = [
        {"text": f"s{i}", "citations": [{"citation": {"quote": "q"}, "problem": None}]}
        for i in range(n)
    ]
    return {"id": id, "question": f"{id}?", "statements": statements, "abstention": abstention}


class Model:
    def __init__(self) -> None:
        self.calls = 0

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        self.calls += 1
        text = messages[-1]["content"]
        checklist = text.split("Required points (checklist")[1]
        n_points = len(re.findall(r"^\d+\. ", checklist, flags=re.MULTILINE))
        n_statements = text.count("quoted passage")
        content = {
            "points": [{"reason": "r", "statements": [1], "covered": True}] * n_points,
            "statements": [{"reason": "r", "unsupported": "", "supported": True}] * n_statements,
        }
        return Completion(json.dumps(content), "gemini", "gemini-x", "stop")


QUESTIONS = [_question("q1", ("p1", "p2")), _question("q2", ("p1",)), _question("q3", ())]
RUNS = {
    "pipeline": [_row("q1", 2), _row("q2", 0, "model_abstained"), _row("q3", 1)],
    "agent": [_row("q1", 1)],
}


def test_every_answerable_row_gets_a_verdict_and_unanswerable_ones_are_left_out() -> None:
    model = Model()
    result = judge_runs(model, RUNS, QUESTIONS)
    assert [(r["run"], r["id"]) for r in result["rows"]] == [
        ("agent", "q1"),
        ("pipeline", "q1"),
        ("pipeline", "q2"),
    ]
    assert model.calls == 2  # the abstention needs no call
    assert result["models"] == ["gemini-x"]


def test_an_abstention_counts_as_no_point_stated_and_nothing_claimed() -> None:
    result = judge_runs(Model(), RUNS, QUESTIONS)
    row = next(r for r in result["rows"] if r["id"] == "q2")
    assert row["points"] == [False] and row["statements"] == []
    assert row["nugget_recall"] == 0.0 and row["faithfulness"] is None


def test_the_summary_has_a_mean_and_an_interval_per_run() -> None:
    summary = judge_runs(Model(), RUNS, QUESTIONS)["summary"]
    assert summary["pipeline"]["nugget_recall"]["mean"] == pytest.approx(0.5)
    low, high = summary["pipeline"]["nugget_recall"]["interval"]
    assert low <= 0.5 <= high
    assert summary["agent"]["faithfulness"]["n"] == 1


def test_verdicts_can_be_read_back_from_the_result() -> None:
    result = judge_runs(Model(), RUNS, QUESTIONS)
    verdicts = verdicts_of(result)
    assert verdicts[("pipeline", "q1")].points == (True, True)
