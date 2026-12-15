"""The prompt of the judge. One call rates every required point and every statement."""

from dataclasses import dataclass

from verbatim.llm.client import Messages

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "points": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"reason": {"type": "string"}, "covered": {"type": "boolean"}},
                "required": ["reason", "covered"],
            },
        },
        "statements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"reason": {"type": "string"}, "supported": {"type": "boolean"}},
                "required": ["reason", "supported"],
            },
        },
    },
    "required": ["points", "statements"],
}

# Revisions of the prompt after the first comparison with the human ratings. Raise it by hand
# whenever the prompt changes after that comparison, so the report can state it.
PROMPT_REVISIONS = 0

SYSTEM = """You rate an answer about EU law (AI Act, GDPR). You do two separate checks.

1. Required points. For each numbered required point, decide whether the answer states it. \
Judge by meaning, not by wording. A number, a date, a deadline or a legal consequence in the \
point must be the same in the answer. A point that is only hinted at, or contradicted, is not \
covered.
2. Statements. For each numbered statement of the answer, decide whether its quoted passages \
support it. Use only the quoted passages and not your own knowledge of the law. A statement \
without quoted passages is not supported. A quote that is only related to the topic, or says \
less than the statement, does not support it.

Give a short reason first, then the verdict. Return exactly one entry per point and per \
statement, in the order given."""


@dataclass(frozen=True, slots=True)
class StatementView:
    text: str
    quotes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AnswerView:
    question: str
    statements: tuple[StatementView, ...]


def build_messages(view: AnswerView, points: tuple[str, ...]) -> Messages:
    lines = [f"Question: {view.question}", "", "Required points:"]
    lines += [f"{i}. {point}" for i, point in enumerate(points, start=1)] or ["(none)"]
    lines += ["", "Statements of the answer:"]
    for i, statement in enumerate(view.statements, start=1):
        lines.append(f"{i}. {statement.text}")
        lines += [f'   quoted passage: "{quote}"' for quote in statement.quotes] or [
            "   (no quoted passage)"
        ]
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(lines)}]
