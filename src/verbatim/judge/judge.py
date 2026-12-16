"""Rate an answer: how many required points it states, and how many statements are supported.

The judge is a language model of another family than the generator (see config). It is only
used where no deterministic test exists. A verdict that cannot be read, or that is cut off, is
an error and never a guess. Its agreement with human labels is measured in `calibration.py`.
"""

import json
from dataclasses import dataclass
from typing import Any, Protocol, cast

from verbatim.judge.prompt import VERDICT_SCHEMA, AnswerView, StatementView, build_messages
from verbatim.llm.client import Completion, Messages


class JudgeError(ValueError):
    pass


class Model(Protocol):
    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion: ...


@dataclass(frozen=True, slots=True)
class Verdict:
    points: tuple[bool, ...]  # per required point: stated in the answer
    statements: tuple[bool, ...]  # per statement: supported by its quoted passages


def answer_view(row: dict[str, Any]) -> AnswerView:
    """The statements of a run row with the quotes that passed the validator."""
    statements = tuple(
        StatementView(
            text=s["text"],
            quotes=tuple(c["citation"]["quote"] for c in s["citations"] if not c["problem"]),
        )
        for s in row["statements"]
    )
    return AnswerView(row["question"], statements)


# What the judge may write when it finds no gap, although it is asked for an empty string.
_NO_GAP = {"", "none", "nothing", "n/a"}


def _entries(data: Any, key: str, expected: int) -> list[dict[str, Any]]:
    items: Any = cast("dict[str, Any]", data).get(key) if isinstance(data, dict) else None
    if not isinstance(items, list) or len(cast("list[Any]", items)) != expected:
        raise JudgeError(f"the verdict must have {expected} entries under {key!r}")
    if not all(isinstance(item, dict) for item in cast("list[Any]", items)):
        raise JudgeError(f"the entries under {key!r} must be objects")
    return cast("list[dict[str, Any]]", items)


def _flag(entry: dict[str, Any], field: str) -> bool:
    value = entry.get(field)
    if not isinstance(value, bool):
        raise JudgeError(f"{field!r} must be true or false")
    return value


def _covered(entry: dict[str, Any], n_statements: int) -> bool:
    """A point counts only if the judge names statements of the answer that state it."""
    named: Any = entry.get("statements")
    if not isinstance(named, list) or not all(type(n) is int for n in cast("list[Any]", named)):
        raise JudgeError("'statements' must be a list of statement numbers")
    numbers = cast("list[int]", named)
    exists = bool(numbers) and all(1 <= n <= n_statements for n in numbers)
    return _flag(entry, "covered") and exists


def _supported(entry: dict[str, Any]) -> bool:
    """A statement counts only if the judge names nothing its quotes do not say."""
    gap = entry.get("unsupported")
    if not isinstance(gap, str):
        raise JudgeError("'unsupported' must be a string")
    return _flag(entry, "supported") and gap.strip().rstrip(".").lower() in _NO_GAP


def parse_verdict(content: str, *, n_points: int, n_statements: int) -> Verdict:
    try:
        data = json.loads(content)
    except ValueError:
        raise JudgeError("the verdict is not valid JSON") from None
    return Verdict(
        points=tuple(_covered(e, n_statements) for e in _entries(data, "points", n_points)),
        statements=tuple(_supported(e) for e in _entries(data, "statements", n_statements)),
    )


def judge_answer(
    model: Model, row: dict[str, Any], points: tuple[str, ...]
) -> tuple[Verdict, Completion | None]:
    """One call per answer. An answer without statements needs no call: nothing is stated."""
    view = answer_view(row)
    if not view.statements:
        return Verdict(points=(False,) * len(points), statements=()), None
    completion = model.complete(build_messages(view, points), VERDICT_SCHEMA)
    if completion.finish_reason != "stop":
        raise JudgeError(f"the verdict was cut off (finish reason {completion.finish_reason!r})")
    verdict = parse_verdict(
        completion.content, n_points=len(points), n_statements=len(view.statements)
    )
    return verdict, completion


def nugget_recall(verdict: Verdict) -> float | None:
    """Share of the required points the answer states, or None if nothing is required."""
    if not verdict.points:
        return None
    return sum(verdict.points) / len(verdict.points)


def faithfulness(verdict: Verdict) -> float | None:
    """Share of the statements their quotes support, or None if nothing was claimed."""
    if not verdict.statements:
        return None
    return sum(verdict.statements) / len(verdict.statements)
