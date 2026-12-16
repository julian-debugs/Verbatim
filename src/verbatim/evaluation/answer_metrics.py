"""Deterministic metrics of an answer against the gold references.

Judged by the cited references alone, without a language model. A cited reference covers a gold
reference if both name the same provision or one lies inside the other. Unlike a chunk, a
cited article counts as a whole, as it does for the validator, so "Art. 5" covers "Art. 5(1)".
Citing a whole article therefore earns recall for everything below it and costs nothing in
precision. The metric does not reward pointing at the exact passage.

- citation recall: the share of gold references that a citation covers.
- citation precision: the share of cited references that cover a gold reference.
- abstention: an unanswerable question should be refused and an answerable one answered.

Whether the statements are right is not measured here. That needs the judge of phase 6.
"""

import datetime
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from verbatim.evaluation.testset import GoldRef, Question


@dataclass(frozen=True, slots=True)
class AnswerScores:
    citation_recall: float | None  # None: nothing to recall (not answerable)
    citation_precision: float | None  # None: nothing was cited
    abstention_correct: bool


def _inside(inner: str, outer: str) -> bool:
    return inner == outer or (inner.startswith(outer) and inner[len(outer)] in "(,")


def covers(cited: tuple[str, str], gold: GoldRef) -> bool:
    act, ref = cited
    return act == gold.act and (_inside(ref, gold.ref) or _inside(gold.ref, ref))


def score_answer(
    cited: Sequence[tuple[str, str]],
    gold: Sequence[GoldRef],
    *,
    answerable: bool,
    abstained: bool,
) -> AnswerScores:
    if not answerable:
        return AnswerScores(None, None, abstained)
    if abstained:
        return AnswerScores(0.0, None, False)
    refs = list(dict.fromkeys(cited))
    recall = sum(any(covers(c, g) for c in refs) for g in gold) / len(gold)
    precision = sum(any(covers(c, g) for g in gold) for c in refs) / len(refs) if refs else None
    return AnswerScores(recall, precision, True)


def cited_refs(row: dict[str, Any]) -> list[tuple[str, str]]:
    """The distinct (act, reference) pairs cited in a stored answer, in order."""
    refs = [
        (c["citation"]["act"], c["citation"]["ref"])
        for statement in row["statements"]
        for c in statement["citations"]
    ]
    return list(dict.fromkeys(refs))


def unchecked(row: dict[str, Any]) -> dict[str, Any]:
    """A run row as it would be without the validator: every claim with every citation."""
    abstention = row["abstention"]
    return row | {
        "statements": row["draft"],
        "rejected": [],
        "abstention": None if abstention == "no_valid_citation" else abstention,
    }


def quote_validity(row: dict[str, Any]) -> float | None:
    """Share of the proposed quotes that are in the cited provision, None without quotes."""
    checks = [not c["problem"] for s in row["draft"] for c in s["citations"]]
    return sum(checks) / len(checks) if checks else None


def score_row(row: dict[str, Any], question: Question) -> AnswerScores:
    return score_answer(
        cited_refs(row),
        question.gold_refs,
        answerable=question.answerable,
        abstained=row["abstention"] is not None,
    )


_MONTHS = {
    name: number
    for number, names in enumerate(
        [
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ],
        start=1,
    )
    for name in names
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH})\.?,?\s+(\d{{4}})\b", re.I)
_MONTH_FIRST = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def dates_in(text: str) -> set[datetime.date]:
    """Every calendar date in `text`, whether written as 2 August 2025, August 2, 2025 or ISO."""
    found: set[tuple[int, int, int]] = set()
    for day, month, year in _DAY_FIRST.findall(text):
        found.add((int(year), _MONTHS[month.lower()], int(day)))
    for month, day, year in _MONTH_FIRST.findall(text):
        found.add((int(year), _MONTHS[month.lower()], int(day)))
    for year, month, day in _ISO.findall(text):
        found.add((int(year), int(month), int(day)))
    dates: set[datetime.date] = set()
    for year, month, day in found:
        try:
            dates.add(datetime.date(year, month, day))
        except ValueError:
            continue
    return dates


def date_hit(row: dict[str, Any], question: Question) -> bool | None:
    """Does the answer name every date that the required points name?

    None if the required points contain no date. An abstention names none. Only the text of the
    statements counts, since the validator already vouches for the quotes.
    """
    required = {d for point in question.answer_points for d in dates_in(point)}
    if not required:
        return None
    named = {d for s in row["statements"] for d in dates_in(s["text"])}
    return required <= named


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarise(rows: list[dict[str, Any]], questions: list[Question]) -> dict[str, float | None]:
    by_id = {q.id: q for q in questions}
    scores = [score_row(row, by_id[row["id"]]) for row in rows]
    valid = sum(len(s["citations"]) for row in rows for s in row["statements"])
    rejected = sum(len(row["rejected"]) for row in rows)
    return {
        "questions": len(rows),
        "citation_recall": _mean(
            [s.citation_recall for s in scores if s.citation_recall is not None]
        ),
        "citation_precision": _mean(
            [s.citation_precision for s in scores if s.citation_precision is not None]
        ),
        "abstention_accuracy": _mean([float(s.abstention_correct) for s in scores]),
        "date_hit": _mean(
            [float(hit) for row in rows if (hit := date_hit(row, by_id[row["id"]])) is not None]
        ),
        "citations_valid": valid,
        "citations_proposed": valid + rejected,
    }


def trace_stats(rows: list[dict[str, Any]]) -> dict[str, float]:
    """What the agent did: tool calls and model calls per question, and how often it ran out."""
    n = len(rows)
    return {
        "questions": n,
        "mean_tool_calls": sum(len(r["steps"]) for r in rows) / n,
        "mean_model_calls": sum(r["model_calls"] for r in rows) / n,
        "step_limit_rate": sum(r["abstention"] == "step_limit" for r in rows) / n,
    }


def _cell(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def render_comparison(
    rows_by_name: dict[str, list[dict[str, Any]]], questions: list[Question]
) -> str:
    """A table with one line per question and run, then the means."""
    by_id = {q.id: q for q in questions}
    lines = ["question  run        recall  precision  abstention  steps"]
    for q in questions:
        for name, rows in rows_by_name.items():
            row = next((r for r in rows if r["id"] == q.id), None)
            if row is None:
                continue
            s = score_row(row, by_id[q.id])
            steps = len(row["steps"]) if "steps" in row else "-"
            right = "right" if s.abstention_correct else "wrong"
            lines.append(
                f"{q.id:9} {name:10} {_cell(s.citation_recall):>6}  "
                f"{_cell(s.citation_precision):>9}  {right:>10}  {steps}"
            )
    for name, rows in rows_by_name.items():
        m = summarise(rows, questions)
        lines.append(
            f"mean      {name:10} {_cell(m['citation_recall']):>6}  "
            f"{_cell(m['citation_precision']):>9}  {_cell(m['abstention_accuracy']):>10}"
        )
    return "\n".join(lines)
