"""Sort what went wrong, question by question, by rules and without a model.

The tags say where to look. They do not say why it went wrong: that is the error analysis
(docs/error-analysis.md).
"""

from typing import Any

from verbatim.evaluation.answer_metrics import cited_refs, covers, date_hit
from verbatim.evaluation.testset import Question

TAGS = {
    "retrieval miss": "no gold reference was among the passages shown to the model",
    "wrong source": "no citation of the answer covers a gold reference",
    "invented quote": "the validator found a quote that is not in the cited text",
    "date error": "a date of the required points is not in the answer",
    "missing points": "the judge found required points missing",
    "unsupported statement": "the judge found a statement its quotes do not support",
    "unnecessary abstention": "refused although the question can be answered",
    "missed abstention": "answered although the question cannot be answered",
}


def tags(
    row: dict[str, Any], question: Question, judged: dict[str, Any] | None, *, searched: bool = True
) -> list[str]:
    """`judged` is the row of the judge for this answer, `searched` False for V0."""
    abstained = row["abstention"] is not None
    if not question.answerable:
        return [] if abstained else ["missed abstention"]
    found: set[str] = set()
    shown = [(s["act"], s["ref"]) for s in row["sources"]]
    if searched and not any(covers(s, g) for s in shown for g in question.gold_refs):
        found.add("retrieval miss")
    # The draft keeps failed quotes also in the unchecked view, where nothing counts as removed.
    proposed = row.get("draft") or row["statements"]
    if any(c["problem"] for s in proposed for c in s["citations"]):
        found.add("invented quote")
    if abstained:
        found.add("unnecessary abstention")
    else:
        refs = cited_refs(row)
        right = any(covers(c, g) for c in refs for g in question.gold_refs)
        if not right and "retrieval miss" not in found:
            found.add("wrong source")
        if date_hit(row, question) is False:
            found.add("date error")
        if judged and judged["nugget_recall"] is not None and judged["nugget_recall"] < 1:
            found.add("missing points")
        if judged and not all(judged["statements"]):
            found.add("unsupported statement")
    return [tag for tag in TAGS if tag in found]
