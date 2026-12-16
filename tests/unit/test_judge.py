import json
from typing import Any

import pytest

from verbatim.judge.judge import (
    JudgeError,
    Verdict,
    answer_view,
    faithfulness,
    judge_answer,
    nugget_recall,
    parse_verdict,
)
from verbatim.judge.prompt import build_messages
from verbatim.llm.client import Completion, Messages

ROW: dict[str, Any] = {
    "id": "q004",
    "question": 'Who is a "deployer" under the AI Act?',
    "statements": [
        {
            "text": "A deployer uses an AI system under its authority.",
            "citations": [
                {"citation": {"ref": "Art. 3(4)", "quote": "using an AI system"}, "problem": None}
            ],
        },
        {"text": "A deployer is always a company.", "citations": []},
    ],
    "abstention": None,
}
POINTS = ("A deployer uses an AI system under its authority (Art. 3(4)).", "Second point.")


class FakeModel:
    def __init__(self, content: str, finish: str = "stop") -> None:
        self.content, self.finish, self.calls = content, finish, 0

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        self.calls += 1
        return Completion(self.content, "gemini", "gemini-x", self.finish)


def _answer(points: list[bool], statements: list[bool]) -> str:
    return json.dumps(
        {
            "points": [
                {"reason": "r", "statements": [1] if c else [], "covered": c} for c in points
            ],
            "statements": [{"reason": "r", "unsupported": "", "supported": s} for s in statements],
        }
    )


def _verdict(point: dict[str, Any], statement: dict[str, Any]) -> Verdict:
    content = json.dumps({"points": [point], "statements": [statement]})
    return parse_verdict(content, n_points=1, n_statements=1)


POINT = {"reason": "r", "statements": [1], "covered": True}
STATEMENT = {"reason": "r", "unsupported": "", "supported": True}


def test_the_view_keeps_the_statements_and_the_quotes_that_passed() -> None:
    view = answer_view(ROW)
    assert [s.text for s in view.statements][0].startswith("A deployer uses")
    assert view.statements[0].quotes == ("using an AI system",)
    assert view.statements[1].quotes == ()


def test_the_prompt_numbers_points_and_statements_and_shows_the_quotes() -> None:
    text = json.dumps(build_messages(answer_view(ROW), POINTS))
    assert "1." in text and "2." in text
    assert "using an AI system" in text
    assert POINTS[1] in text


def test_the_prompt_shows_the_answer_before_the_required_points() -> None:
    user = build_messages(answer_view(ROW), POINTS)[-1]["content"]
    assert user.index("A deployer is always a company.") < user.index(POINTS[0])


@pytest.mark.parametrize("named", [[], [0], [2], [1, 7]])
def test_a_point_counts_only_with_a_statement_that_exists(named: list[int]) -> None:
    assert _verdict({**POINT, "statements": named}, STATEMENT).points == (False,)


def test_a_point_the_judge_rejects_stays_rejected_even_with_a_statement() -> None:
    assert _verdict({**POINT, "covered": False}, STATEMENT).points == (False,)


def test_a_statement_with_a_named_gap_is_not_supported() -> None:
    gap = {**STATEMENT, "unsupported": "the quote does not say high-risk"}
    assert _verdict(POINT, gap).statements == (False,)


@pytest.mark.parametrize("nothing", ["", "  ", "None", "nothing.", "N/A"])
def test_a_word_for_no_gap_does_not_count_as_a_gap(nothing: str) -> None:
    assert _verdict(POINT, {**STATEMENT, "unsupported": nothing}).statements == (True,)


@pytest.mark.parametrize(
    ("point", "statement"),
    [
        ({"reason": "r", "covered": True}, STATEMENT),  # no statement numbers
        ({**POINT, "statements": "1"}, STATEMENT),
        ({**POINT, "statements": [True]}, STATEMENT),
        (POINT, {"reason": "r", "supported": True}),  # no gap field
        (POINT, {**STATEMENT, "unsupported": None}),
    ],
)
def test_parse_verdict_refuses_a_missing_or_wrong_evidence_field(
    point: dict[str, Any], statement: dict[str, Any]
) -> None:
    with pytest.raises(JudgeError):
        _verdict(point, statement)


def test_parse_verdict_reads_both_lists() -> None:
    verdict = parse_verdict(_answer([True, False], [True, False]), n_points=2, n_statements=2)
    assert verdict == Verdict(points=(True, False), statements=(True, False))


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        _answer([True], [True, False]),  # one point missing
        _answer([True, False], [True]),  # one statement missing
        json.dumps({"points": [{"covered": "yes"}] * 2, "statements": [{"supported": True}] * 2}),
        json.dumps([]),
    ],
)
def test_parse_verdict_refuses_a_malformed_verdict(content: str) -> None:
    with pytest.raises(JudgeError):
        parse_verdict(content, n_points=2, n_statements=2)


def test_judge_answer_makes_one_call_for_points_and_statements() -> None:
    model = FakeModel(_answer([True, False], [True, False]))
    verdict, completion = judge_answer(model, ROW, POINTS)
    assert model.calls == 1
    assert verdict.points == (True, False)
    assert completion is not None
    assert completion.model == "gemini-x"  # the model the provider reports


def test_a_cut_off_verdict_is_an_error_and_not_a_guess() -> None:
    with pytest.raises(JudgeError, match="cut off"):
        judge_answer(FakeModel(_answer([True, True], [True, True]), finish="length"), ROW, POINTS)


def test_an_abstention_needs_no_call() -> None:
    row: dict[str, Any] = {**ROW, "statements": [], "abstention": "no_sources"}
    model = FakeModel("")
    verdict, completion = judge_answer(model, row, POINTS)
    assert model.calls == 0 and completion is None
    assert verdict == Verdict(points=(False, False), statements=())


def test_metrics() -> None:
    verdict = Verdict(points=(True, False, True), statements=(True, False))
    assert nugget_recall(verdict) == pytest.approx(2 / 3)
    assert faithfulness(verdict) == 0.5
    assert nugget_recall(Verdict(points=(), statements=())) is None  # nothing is required
    assert faithfulness(Verdict(points=(True,), statements=())) is None  # nothing was claimed
