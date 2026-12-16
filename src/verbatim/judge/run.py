"""Rate every answer of the stored runs and summarise recall and faithfulness per run."""

import time
from collections.abc import Callable
from typing import Any

from verbatim.evaluation.stats import bootstrap_ci
from verbatim.evaluation.testset import Question
from verbatim.judge.judge import (
    JudgeError,
    Model,
    Verdict,
    faithfulness,
    judge_answer,
    nugget_recall,
)
from verbatim.llm.client import Completion, Messages, ProviderError


def _summary(values: list[float]) -> dict[str, Any] | None:
    if not values:
        return None
    return {
        "n": len(values),
        "mean": sum(values) / len(values),
        "interval": list(bootstrap_ci(values)),
    }


def judge_runs(
    model: Model, runs: dict[str, list[dict[str, Any]]], questions: list[Question]
) -> dict[str, Any]:
    """Questions without required points (not answerable) have nothing to rate and are skipped.

    Recall counts every answerable question, an abstention as 0. Faithfulness counts only the
    answers that claimed something. An answer whose verdict cannot be read gets no rating: the
    row says why, and it enters no mean.
    """
    by_id = {q.id: q for q in questions}
    rows: list[dict[str, Any]] = []
    models: set[str] = set()
    for run in sorted(runs):
        for row in sorted(runs[run], key=lambda r: r["id"]):
            question = by_id[row["id"]]
            if not question.answer_points:
                continue
            base = {"run": run, "id": row["id"], "category": question.category}
            try:
                verdict, completion = judge_answer(model, row, question.answer_points)
            except JudgeError as error:
                unrated: dict[str, Any] = {"points": [], "statements": [], "error": str(error)}
                rows.append(base | unrated | {"nugget_recall": None, "faithfulness": None})
                continue
            if completion is not None:
                models.add(completion.model)
            rows.append(
                base
                | {
                    "points": list(verdict.points),
                    "statements": list(verdict.statements),
                    "nugget_recall": nugget_recall(verdict),
                    "faithfulness": faithfulness(verdict),
                }
            )
    summary: dict[str, Any] = {}
    for run in sorted(runs):
        own = [r for r in rows if r["run"] == run]
        summary[run] = {
            "nugget_recall": _summary(
                [r["nugget_recall"] for r in own if r["nugget_recall"] is not None]
            ),
            "faithfulness": _summary(
                [r["faithfulness"] for r in own if r["faithfulness"] is not None]
            ),
        }
    return {"models": sorted(models), "rows": rows, "summary": summary}


def verdicts_of(result: dict[str, Any]) -> dict[tuple[str, str], Verdict]:
    return {
        (r["run"], r["id"]): Verdict(tuple(r["points"]), tuple(r["statements"]))
        for r in result["rows"]
        if "error" not in r
    }


class RetryingModel:
    """Ask again after a pause when the only provider is limited or busy.

    The judge has no second provider to fall back to. Verdicts that were already received are in
    the cache, so a run that ends with an error loses nothing.
    """

    def __init__(
        self,
        model: Model,
        *,
        attempts: int = 6,
        wait: float = 20.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._model, self._attempts, self._wait, self._sleep = model, attempts, wait, sleep

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        for attempt in range(1, self._attempts + 1):
            try:
                return self._model.complete(messages, schema)
            except ProviderError as error:
                if "no provider answered" not in str(error) or attempt == self._attempts:
                    raise
                self._sleep(self._wait)
        raise AssertionError("unreachable")
