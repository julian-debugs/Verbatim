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


def _flags(data: Any, key: str, field: str, expected: int) -> tuple[bool, ...]:
    items: Any = cast("dict[str, Any]", data).get(key) if isinstance(data, dict) else None
    if not isinstance(items, list) or len(cast("list[Any]", items)) != expected:
        raise JudgeError(f"the verdict must have {expected} entries under {key!r}")
    flags: list[bool] = []
    for item in cast("list[Any]", items):
        value: Any = cast("dict[str, Any]", item).get(field) if isinstance(item, dict) else None
        if not isinstance(value, bool):
            raise JudgeError(f"{key}: {field!r} must be true or false")
        flags.append(value)
    return tuple(flags)


def parse_verdict(content: str, *, n_points: int, n_statements: int) -> Verdict:
    try:
        data = json.loads(content)
    except ValueError:
        raise JudgeError("the verdict is not valid JSON") from None
    return Verdict(
        points=_flags(data, "points", "covered", n_points),
        statements=_flags(data, "statements", "supported", n_statements),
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
