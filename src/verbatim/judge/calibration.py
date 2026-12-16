"""Human labels for a sample of answers, and the agreement of the judge with them.

The maintainer rates the same things as the judge: whether each required point is stated, and
whether the quoted passages support each statement. The labelling tool never shows a verdict of
the judge. Agreement is reported with the raw share, the class counts and Cohen's kappa, because
with mostly positive labels kappa alone is hard to read.
"""

import json
import os
import random
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from verbatim.evaluation.agreement import cohen_kappa
from verbatim.judge.judge import Verdict, answer_view

Ask = Callable[[str], str]
Say = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class Item:
    run: str
    question_id: str
    category: str
    row: dict[str, Any]
    points: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Label:
    run: str
    question_id: str
    points: tuple[bool, ...]
    statements: tuple[bool, ...]


def collect_items(
    runs: Mapping[str, list[dict[str, Any]]],
    points: Mapping[str, tuple[str, ...]],
    category: Mapping[str, str],
) -> list[Item]:
    """Answers with statements to a question that has required points, in a fixed order."""
    items = [
        Item(run, row["id"], category[row["id"]], row, points[row["id"]])
        for run, rows in runs.items()
        for row in rows
        if row["statements"] and points.get(row["id"])
    ]
    return sorted(items, key=lambda i: (i.run, i.question_id))


def sample_items(items: list[Item], n: int, seed: int) -> list[Item]:
    """`n` items spread over the categories, the same ones for the same seed."""
    ordered = sorted(items, key=lambda i: (i.run, i.question_id))
    if n >= len(ordered):
        return ordered
    rng = random.Random(seed)
    groups: dict[str, list[Item]] = defaultdict(list)
    for item in ordered:
        groups[item.category].append(item)
    for category in groups:
        rng.shuffle(groups[category])
    chosen: list[Item] = []
    while len(chosen) < n:
        for category in sorted(groups):
            if groups[category] and len(chosen) < n:
                chosen.append(groups[category].pop())
    return sorted(chosen, key=lambda i: (i.run, i.question_id))


# --- Labels on disk -------------------------------------------------------------------------


def load_labels(path: Path) -> list[Label]:
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [Label(r["run"], r["id"], tuple(r["points"]), tuple(r["statements"])) for r in rows]


def _append(path: Path, label: Label) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "run": label.run,
        "id": label.question_id,
        "points": list(label.points),
        "statements": list(label.statements),
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _yes_no(ask: Ask, prompt: str) -> bool:
    while True:
        answer = ask(f"{prompt} [y/n] ").strip().lower()
        if answer in ("y", "n"):
            return answer == "y"


def label_items(items: list[Item], path: Path, ask: Ask, say: Say) -> None:
    """Rate each open item. An item is saved when it is complete, so stopping loses only it."""
    done = {(label.run, label.question_id) for label in load_labels(path)}
    open_items = [i for i in items if (i.run, i.question_id) not in done]
    try:
        for number, item in enumerate(open_items, start=1):
            view = answer_view(item.row)
            say(f"\nAnswer {number} of {len(open_items)} ({item.run} {item.question_id})")
            say(f"Question: {view.question}\n")
            say("Statements of the answer:")
            for i, statement in enumerate(view.statements, start=1):
                say(f"  {i}. {statement.text}")
                for quote in statement.quotes:
                    say(f'     quoted passage: "{quote}"')
            say("\nRequired points:")
            for i, point in enumerate(item.points, start=1):
                say(f"  {i}. {point}")
            say("")
            points = tuple(
                _yes_no(ask, f"Point {i}: does the answer state it?")
                for i in range(1, len(item.points) + 1)
            )
            statements = tuple(
                _yes_no(ask, f"Statement {i}: do its quoted passages support it?")
                for i in range(1, len(view.statements) + 1)
            )
            _append(path, Label(item.run, item.question_id, points, statements))
    except (EOFError, KeyboardInterrupt):
        say("\nStopped. Saved answers are kept, the unfinished one is not.")
        return
    say("\nNo more answers to rate.")


# --- Agreement ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Agreement:
    n: int
    agreement: float
    human_positive: int
    judge_positive: int
    kappa: float | None


@dataclass(frozen=True, slots=True)
class Calibration:
    points: Agreement
    statements: Agreement


def _agreement(human: list[bool], judge: list[bool]) -> Agreement:
    if not human:
        raise ValueError("nothing to compare")
    kappa = cohen_kappa(
        ["yes" if x else "no" for x in human], ["yes" if x else "no" for x in judge]
    )
    return Agreement(
        n=len(human),
        agreement=sum(a == b for a, b in zip(human, judge, strict=True)) / len(human),
        human_positive=sum(human),
        judge_positive=sum(judge),
        kappa=kappa,
    )


def compare_labels(labels: list[Label], verdicts: Mapping[tuple[str, str], Verdict]) -> Calibration:
    human_points: list[bool] = []
    judge_points: list[bool] = []
    human_statements: list[bool] = []
    judge_statements: list[bool] = []
    for label in labels:
        verdict = verdicts.get((label.run, label.question_id))
        if (
            verdict is None
            or len(verdict.points) != len(label.points)
            or len(verdict.statements) != len(label.statements)
        ):
            raise ValueError(f"no matching verdict for {label.run} {label.question_id}")
        human_points += label.points
        judge_points += verdict.points
        human_statements += label.statements
        judge_statements += verdict.statements
    return Calibration(
        points=_agreement(human_points, judge_points),
        statements=_agreement(human_statements, judge_statements),
    )


def _kappa(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.2f}"


def render_report(result: Calibration, *, model: str, revisions: int) -> str:
    lines = [
        "# Judge calibration",
        "",
        "Generated by `make judge-calibration` from `eval/judge/calibration.jsonl` and",
        "`eval/runs/judge-dev.json`. Do not edit by hand.",
        "",
        f"Judge model: `{model}`. Prompt revisions after the first comparison: {revisions}.",
        "",
        "| Rating | Items | Agreement | Human positive | Judge positive | Cohen's kappa |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, a in (
        ("Required point stated", result.points),
        ("Statement supported", result.statements),
    ):
        lines.append(
            f"| {name} | {a.n} | {a.agreement:.0%} | {a.human_positive} of {a.n} "
            f"| {a.judge_positive} of {a.n} | {_kappa(a.kappa)} |"
        )
    lines += [
        "",
        "Human positive and judge positive count the items rated as yes. With mostly positive",
        "ratings kappa is low even when the raw agreement is high, so read both together.",
        "",
    ]
    return "\n".join(lines)
