"""The prompt of the judge. One call rates every required point and every statement."""

from dataclasses import dataclass
from typing import Any

from verbatim.llm.client import Messages


def _entries(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "array",
        "items": {"type": "object", "properties": properties, "required": list(properties)},
    }


# The evidence comes before the verdict, so the judge has to look for it first.
VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "points": _entries(
            {
                "reason": {"type": "string"},
                "statements": {"type": "array", "items": {"type": "integer"}},
                "covered": {"type": "boolean"},
            }
        ),
        "statements": _entries(
            {
                "reason": {"type": "string"},
                "unsupported": {"type": "string"},
                "supported": {"type": "boolean"},
            }
        ),
    },
    "required": ["points", "statements"],
}

# Revisions of the prompt after the first comparison with the human ratings. Raise it by hand
# whenever the prompt changes after that comparison, so the report can state it.
PROMPT_REVISIONS = 1

SYSTEM = """You rate an answer about EU law (AI Act, GDPR). The answer consists of numbered \
statements. You get the statements first and then a checklist of required points. The checklist \
is not part of the answer. You do two separate checks.

1. Required points. For each point, search the statements of the answer for it. Put the numbers \
of the statements that state it in "statements". If no statement states it, the list is empty \
and the point is not covered. Judge by meaning, not by wording. A number, a date, a deadline or \
a legal consequence in the point must be the same in the answer. A statement about a related \
topic does not state the point.
2. Statements. For each statement, decide whether its quoted passages support all of it. Use \
only the quoted passages and not your own knowledge of the law. Compare part by part. Put into \
"unsupported" every part of the statement that the quotes do not say: a condition or \
qualification that was dropped, a detail that was added, or another provision or subject. \
Leave it empty only if nothing is missing. A statement without quoted passages is not \
supported.

Give a short reason first, then the evidence, then the verdict. Return exactly one entry per \
point and per statement, in the order given."""


@dataclass(frozen=True, slots=True)
class StatementView:
    text: str
    quotes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnswerView:
    question: str
    statements: tuple[StatementView, ...]


def build_messages(view: AnswerView, points: tuple[str, ...]) -> Messages:
    lines = [f"Question: {view.question}", "", "Statements of the answer:"]
    for i, statement in enumerate(view.statements, start=1):
        lines.append(f"{i}. {statement.text}")
        lines += [f'   quoted passage: "{quote}"' for quote in statement.quotes] or [
            "   (no quoted passage)"
        ]
    lines += ["", "Required points (checklist, not part of the answer):"]
    lines += [f"{i}. {point}" for i, point in enumerate(points, start=1)] or ["(none)"]
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}]
