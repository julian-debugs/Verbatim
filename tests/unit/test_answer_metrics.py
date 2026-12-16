from dataclasses import replace
from typing import Any

import pytest

from verbatim.evaluation.answer_metrics import (
    AnswerScores,
    cited_refs,
    date_hit,
    score_answer,
    summarise,
    trace_stats,
)
from verbatim.evaluation.testset import GoldRef, Question

GOLD = (GoldRef("ai-act", "Art. 5(1)"), GoldRef("ai-act", "Art. 113(a)"))


def test_recall_and_precision_follow_the_containment_rule() -> None:
    cited = [("ai-act", "Art. 5(1)(a)"), ("ai-act", "Art. 6(1)")]
    scores = score_answer(cited, GOLD, answerable=True, abstained=False)
    assert scores == AnswerScores(0.5, 0.5, True)


def test_a_whole_article_includes_what_is_below_it() -> None:
    # The validator reads "Art. 113" as the whole article, so it covers "Art. 113(a)".
    scores = score_answer([("ai-act", "Art. 113")], GOLD[1:], answerable=True, abstained=False)
    assert scores.citation_recall == 1.0 and scores.citation_precision == 1.0


def test_a_neighbouring_reference_does_not_count() -> None:
    cited = [("ai-act", "Art. 5(10)"), ("gdpr", "Art. 5(1)"), ("ai-act", "Art. 50")]
    scores = score_answer(cited, GOLD[:1], answerable=True, abstained=False)
    assert scores.citation_recall == 0.0 and scores.citation_precision == 0.0


def test_the_same_reference_cited_twice_counts_once() -> None:
    cited = [("ai-act", "Art. 5(1)"), ("ai-act", "Art. 5(1)")]
    scores = score_answer(cited, GOLD[:1], answerable=True, abstained=False)
    assert scores.citation_precision == 1.0


def test_an_abstention_on_an_answerable_question_scores_zero_recall() -> None:
    scores = score_answer([], GOLD, answerable=True, abstained=True)
    assert scores == AnswerScores(0.0, None, False)


def test_a_correct_abstention() -> None:
    assert score_answer([], (), answerable=False, abstained=True) == AnswerScores(None, None, True)


def test_cited_refs_reads_a_stored_answer() -> None:
    row = {
        "statements": [
            {"citations": [{"citation": {"act": "gdpr", "ref": "Art. 9(1)", "quote": "q"}}]},
            {"citations": [{"citation": {"act": "gdpr", "ref": "Art. 9(1)", "quote": "r"}}]},
        ]
    }
    assert cited_refs(row) == [("gdpr", "Art. 9(1)")]


# --- Date hit ---------------------------------------------------------------------------------


def _dated(points: tuple[str, ...]) -> Question:
    return Question(
        id="q1",
        question="When?",
        category="dates",
        answerable=True,
        as_of="2026-11-27",
        gold_refs=(GoldRef("ai-act", "Art. 113"),),
        answer_points=points,
        notes="",
    )


def _answer(*texts: str) -> dict[str, Any]:
    return {"statements": [{"text": t, "citations": []} for t in texts], "abstention": None}


@pytest.mark.parametrize(
    "text",
    [
        "It applies from 2 August 2025.",
        "It applies from August 2, 2025.",
        "It applies from 2025-08-02.",
        "It applies from 2 Aug 2025.",
        "It applies from 02 August 2025.",
    ],
)
def test_a_date_counts_in_every_common_spelling(text: str) -> None:
    question = _dated(("Chapter V applies from 2 August 2025 (Art. 113(b)).",))
    assert date_hit(_answer(text), question) is True


def test_every_required_date_has_to_appear() -> None:
    question = _dated(
        ("From 2 February 2025 (Art. 113(a)).", "From 2 December 2027 (Art. 113(c)).")
    )
    assert date_hit(_answer("From 2 February 2025."), question) is False
    assert date_hit(_answer("2 February 2025.", "Then 2 December 2027."), question) is True


def test_a_wrong_date_is_a_miss_and_an_abstention_is_a_miss() -> None:
    question = _dated(("From 2 August 2025 (Art. 113(b)).",))
    assert date_hit(_answer("It applies from 2 August 2026."), question) is False
    assert date_hit({"statements": [], "abstention": "no_sources"}, question) is False


def test_questions_without_a_date_in_their_points_have_no_date_hit() -> None:
    assert date_hit(_answer("anything"), _dated(("A deployer uses a system (Art. 3(4)).",))) is None


def test_article_numbers_and_amounts_are_not_dates() -> None:
    assert date_hit(_answer("x"), _dated(("Up to EUR 35 000 000 or 7 % (Art. 99(3)).",))) is None


def test_the_summary_has_the_date_hit_of_the_questions_that_name_dates() -> None:
    questions = [_dated(("From 2 August 2025.",)), _dated(("No date here.",))]
    questions = [replace(questions[0], id="q1"), replace(questions[1], id="q2")]
    rows: list[dict[str, Any]] = [
        {**_answer("2 August 2025"), "id": "q1", "rejected": []},
        {**_answer("x"), "id": "q2", "rejected": []},
    ]
    assert summarise(rows, questions)["date_hit"] == 1.0


def test_trace_stats_count_tool_calls_and_runs_that_hit_the_step_limit() -> None:
    rows: list[dict[str, Any]] = [
        {"steps": [{}, {}], "model_calls": 3, "abstention": None},
        {"steps": [{}, {}, {}, {}], "model_calls": 5, "abstention": "step_limit"},
    ]
    stats = trace_stats(rows)
    assert stats == {"questions": 2, "mean_tool_calls": 3.0, "mean_model_calls": 4.0,
                     "step_limit_rate": 0.5}  # fmt: skip
