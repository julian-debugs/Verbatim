from pathlib import Path
from typing import Any

import pytest

from verbatim.evaluation import report
from verbatim.evaluation.answer_metrics import unchecked
from verbatim.evaluation.errors import tags
from verbatim.evaluation.testset import GoldRef, Question

ROOT = Path(__file__).parents[2]
QUESTION = Question(
    "q1",
    "When?",
    "dates",
    True,
    "2026-11-27",
    (GoldRef("ai-act", "Art. 113"),),
    ("It applies from 2 August 2025.",),
    "",
)
UNANSWERABLE = Question("q2", "Who?", "unanswerable", False, "2026-11-27", (), (), "")


def _row(
    refs: tuple[str, ...] = (),
    sources: tuple[str, ...] = (),
    *,
    text: str = "From 2 August 2025.",
    abstention: str | None = None,
    rejected: int = 0,
) -> dict[str, Any]:
    citations = [
        {"citation": {"act": "ai-act", "ref": r, "quote": "q"}, "problem": None} for r in refs
    ]
    statements = [] if abstention else [{"text": text, "citations": citations}]
    failed = [{"citation": {"act": "ai-act", "ref": "Art. 1", "quote": "x"}, "problem": "no"}]
    draft = [*statements, *([{"text": "other", "citations": failed}] if rejected else [])]
    return {
        "id": "q1",
        "statements": statements,
        "draft": draft,
        "rejected": [{}] * rejected,
        "sources": [{"act": "ai-act", "ref": r} for r in sources],
        "abstention": abstention,
    }


def test_a_good_answer_has_no_tag() -> None:
    assert tags(_row(("Art. 113",), ("Art. 113",)), QUESTION, None) == []


def test_a_gold_reference_the_search_never_showed_is_a_retrieval_miss() -> None:
    assert tags(_row(("Art. 6",), ("Art. 6",)), QUESTION, None) == ["retrieval miss"]


def test_a_citation_elsewhere_is_a_wrong_source() -> None:
    assert tags(_row(("Art. 6",), ("Art. 6", "Art. 113")), QUESTION, None) == ["wrong source"]


def test_the_other_tags() -> None:
    wrong_date = _row(("Art. 113",), ("Art. 113",), text="From 2 August 2026.", rejected=1)
    judged = {"points": [False], "statements": [False], "nugget_recall": 0.0}
    assert tags(wrong_date, QUESTION, judged) == [
        "invented quote",
        "date error",
        "missing points",
        "unsupported statement",
    ]
    abstained = _row(sources=("Art. 113",), abstention="model_abstained")
    assert tags(abstained, QUESTION, None) == ["unnecessary abstention"]
    assert tags(_row(("Art. 5",)), UNANSWERABLE, None) == ["missed abstention"]


def test_failed_quotes_are_tagged_also_where_nothing_was_removed() -> None:
    row = unchecked(_row(("Art. 113",), rejected=1))
    assert row["rejected"] == []
    assert tags(row, QUESTION, None, searched=False) == ["invented quote"]


def test_the_search_is_not_blamed_without_a_search() -> None:
    assert "retrieval miss" not in tags(_row(("Art. 6",)), QUESTION, None, searched=False)


def test_repetitions_are_averaged_question_by_question() -> None:
    first = {"citation_recall": {"q1": 1.0, "q2": 0.0}}
    second = {"citation_recall": {"q1": 0.0}}
    assert report.average([first, second]) == {"citation_recall": {"q1": 0.5, "q2": 0.0}}


def test_the_report_shows_every_variant_of_the_dev_split(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(ROOT)
    text = report.render(["dev"])
    for label in ("V0", "V1 BM25", "V5", "V6 without", "V6 RAG", "V7"):
        assert label in text
    assert "upper bound" in text
    assert "Do not edit by hand" in text
