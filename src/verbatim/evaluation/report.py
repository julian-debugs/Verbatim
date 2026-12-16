"""Write docs/results.md and docs/error-cases.md from the stored runs.

    python -m verbatim.evaluation.report

Reads eval/runs and the hand ratings of the judge. It calls no model, so the same files give the
same report. Both outputs are generated here and never edited by hand.
"""

import json
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from verbatim.evaluation.answer_metrics import (
    cited_refs,
    date_hit,
    quote_validity,
    score_row,
    trace_stats,
    unchecked,
)
from verbatim.evaluation.errors import TAGS, tags
from verbatim.evaluation.retrieval_eval import VARIANTS, metric_names
from verbatim.evaluation.stats import bootstrap_ci, paired_difference
from verbatim.evaluation.testset import Question, load_split
from verbatim.judge.calibration import compare_labels, load_labels
from verbatim.judge.run import verdicts_of

RUNS = Path("eval/runs")
LABELS = Path("eval/judge/calibration.jsonl")
RESULTS = Path("docs/results.md")
CASES = Path("docs/error-cases.md")

Values = dict[str, dict[str, float]]  # metric -> question id -> value

# (column, metric). Faithfulness is not comparable between variants (ADR 0011).
ANSWER_COLUMNS = [
    ("Quotes in the text", "quotes"),
    ("Citation recall", "citation_recall"),
    ("Citation precision", "citation_precision"),
    ("Abstention right", "abstention"),
    ("Date hit", "date_hit"),
    ("Nugget recall", "nugget_recall"),
    ("Statements supported (upper bound)", "faithfulness"),
]
COMPARED = ["citation_recall", "citation_precision", "abstention", "date_hit", "nugget_recall"]
V0 = "V0 model without search, unchecked"
V6_RAW = "V6 without the citation check"
V6 = "V6 RAG with citation check"
V7 = "V7 agent"
PAIRS = [(V6, V0), (V6, V6_RAW), (V7, V6)]
RETRIEVAL_PAIRS = [
    ("dense", "bm25"),
    ("hybrid", "bm25"),
    ("hybrid", "dense"),
    ("rerank", "hybrid"),
    ("rerank", "fixed"),
]
RETRIEVAL_COMPARED = ["recall@10", "mrr@10", "ndcg@10"]


def _load(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


# --- Values per question ---------------------------------------------------------------------


def answer_values(
    rows: list[dict[str, Any]],
    questions: dict[str, Question],
    judged: dict[str, dict[str, Any]],
    *,
    columns: Sequence[str],
) -> Values:
    values: Values = {name: {} for name in columns}
    for row in rows:
        question = questions[row["id"]]
        scores = score_row(row, question)
        verdict = judged.get(row["id"], {})
        hit = date_hit(row, question)
        found = {
            "quotes": quote_validity(row),
            "citation_recall": scores.citation_recall,
            "citation_precision": scores.citation_precision,
            "abstention": float(scores.abstention_correct),
            "date_hit": None if hit is None else float(hit),
            "nugget_recall": verdict.get("nugget_recall"),
            "faithfulness": verdict.get("faithfulness"),
        }
        for name in columns:
            if (value := found[name]) is not None:
                values[name][row["id"]] = value
    return values


def average(repetitions: list[Values]) -> Values:
    """Per question the mean over the repetitions that have a value."""
    result: Values = {}
    for name in repetitions[0]:
        ids = sorted({qid for r in repetitions for qid in r[name]})
        for qid in ids:
            found = [r[name][qid] for r in repetitions if qid in r[name]]
            result.setdefault(name, {})[qid] = sum(found) / len(found)
        result.setdefault(name, {})
    return result


# --- Sections ----------------------------------------------------------------------------------


def _cell(values: dict[str, float]) -> str:
    if not values:
        return "-"
    numbers = [values[k] for k in sorted(values)]
    low, high = bootstrap_ci(numbers)
    return f"{sum(numbers) / len(numbers):.2f} [{low:.2f}, {high:.2f}] n={len(numbers)}"


def _difference(first: dict[str, float], second: dict[str, float]) -> str:
    if not first.keys() & second.keys():
        return "-"
    d = paired_difference(first, second)
    clear = " *" if d.low > 0 or d.high < 0 else ""
    return f"{d.mean:+.2f} [{d.low:+.2f}, {d.high:+.2f}] n={d.n}{clear}"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    return lines + ["| " + " | ".join(row) + " |" for row in rows] + [""]


def _retrieval(split: str) -> list[str]:
    runs = {v: data for v in VARIANTS if (data := _load(RUNS / f"retrieval-{v}-{split}.json"))}
    if not runs:
        return []
    names = metric_names()
    values = {
        v: {m: {q["id"]: q["metrics"][m] for q in data["questions"]} for m in names}
        for v, data in runs.items()
    }
    table: list[list[str]] = []
    for v, data in runs.items():
        times = sorted(q["ms"] for q in data["questions"])
        cells = [_cell(values[v][m]) for m in names]
        table.append([data["label"], *cells, f"{times[len(times) // 2]:.0f}"])
    lines = ["### Search", "", *_table(["Variant", *names, "ms/query"], table)]
    pairs = [
        [
            f"{runs[a]['label']} minus {runs[b]['label']}",
            *[_difference(values[a][m], values[b][m]) for m in RETRIEVAL_COMPARED],
        ]
        for a, b in RETRIEVAL_PAIRS
        if a in runs and b in runs
    ]
    return lines + _table(["Paired difference", *RETRIEVAL_COMPARED], pairs)


def _answer_runs(split: str) -> dict[str, list[list[dict[str, Any]]]]:
    """Variant -> the rows of each repetition."""
    runs: dict[str, list[list[dict[str, Any]]]] = {}
    if v0 := _load(RUNS / f"v0-{split}.json"):
        runs[V0] = [[unchecked(r) for r in v0["questions"]]]
    if pipeline := _load(RUNS / f"answers-{split}.json"):
        runs[V6_RAW] = [[unchecked(r) for r in pipeline["questions"]]]
        runs[V6] = [pipeline["questions"]]
    agent = [RUNS / f"agent-{split}.json", *sorted(RUNS.glob(f"agent-{split}-r*.json"))]
    if repetitions := [data["questions"] for path in agent if (data := _load(path))]:
        runs[V7] = repetitions
    return runs


def _judged(split: str) -> dict[str, list[dict[str, dict[str, Any]]]]:
    """Variant -> per repetition the judge rows by question id."""
    data = _load(RUNS / f"judge-{split}.json")
    rows: list[dict[str, Any]] = data["rows"] if data else []
    by_run: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_run.setdefault(row["run"], {})[row["id"]] = row
    names = {V0: ["v0"], V6_RAW: ["pipeline-unchecked"], V6: ["pipeline"]}
    names[V7] = ["agent", *sorted(n for n in by_run if n.startswith("agent-r"))]
    return {v: [by_run.get(n, {}) for n in runs] for v, runs in names.items()}


def _columns(variant: str) -> list[str]:
    """Which metrics mean something for a variant. A kept quote is in the text by construction,
    and quotes that failed the check cannot show that a statement is supported."""
    names = [metric for _, metric in ANSWER_COLUMNS]
    if variant == V6:
        names.remove("quotes")
    if variant in (V0, V6_RAW):
        names.remove("faithfulness")
    return names


def _variant_values(split: str, questions: dict[str, Question]) -> dict[str, list[Values]]:
    judged = _judged(split)
    result: dict[str, list[Values]] = {}
    for variant, repetitions in _answer_runs(split).items():
        result[variant] = [
            answer_values(
                rows,
                questions,
                judged[variant][i] if i < len(judged[variant]) else {},
                columns=_columns(variant),
            )
            for i, rows in enumerate(repetitions)
        ]
    return result


def _answers(split: str, questions: dict[str, Question]) -> list[str]:
    per_repetition = _variant_values(split, questions)
    if not per_repetition:
        return []
    means = {v: average(r) for v, r in per_repetition.items()}
    table = [
        [v, *[_cell(m.get(metric, {})) for _, metric in ANSWER_COLUMNS]] for v, m in means.items()
    ]
    lines = ["### Answers", "", *_table(["Variant", *[c for c, _ in ANSWER_COLUMNS]], table)]
    labels = dict((metric, column) for column, metric in ANSWER_COLUMNS)
    pairs = [
        [f"{a} minus {b}", *[_difference(means[a][m], means[b][m]) for m in COMPARED]]
        for a, b in PAIRS
        if a in means and b in means
    ]
    lines += _table(["Paired difference", *[labels[m] for m in COMPARED]], pairs)
    return lines + _repetitions(per_repetition.get(V7, [])) + _costs(split)


def _repetitions(values: list[Values]) -> list[str]:
    if len(values) < 2:
        return []
    table = [
        [
            str(number),
            *[f"{sum(r[m].values()) / len(r[m]):.2f}" if r[m] else "-" for m in COMPARED],
        ]
        for number, r in enumerate(values, 1)
    ]
    labels = dict((metric, column) for column, metric in ANSWER_COLUMNS)
    header = ["Agent repetition", *[labels[m] for m in COMPARED]]
    return ["#### Agent repetitions", "", *_table(header, table)]


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(share * len(ordered)), len(ordered) - 1)]


def _costs(split: str) -> list[str]:
    runs = _answer_runs(split)
    table: list[list[str]] = []
    for variant in (V0, V6, V7):
        rows = [row for repetition in runs.get(variant, []) for row in repetition]
        usage = [row["usage"] for row in rows if row.get("usage")]
        timed = [u for u in usage if u["seconds"] is not None and u["input_tokens"] is not None]
        if not timed:
            continue
        seconds = [u["seconds"] for u in timed]
        table.append(
            [
                variant,
                f"{sum(u['calls'] for u in timed) / len(timed):.1f}",
                f"{_percentile(seconds, 0.5):.1f}",
                f"{_percentile(seconds, 0.95):.1f}",
                f"{sum(u['input_tokens'] for u in timed) / len(timed):.0f}",
                f"{sum(u['output_tokens'] for u in timed) / len(timed):.0f}",
                f"{len(timed)} of {len(rows)}",
            ]
        )
    lines: list[str] = []
    if table:
        header = ["Variant", "Model calls", "p50 s", "p95 s", "Input tokens", "Output tokens"]
        lines = ["#### Cost per question", ""]
        lines += ["Time of the model calls on the machine that ran them, without the search.", ""]
        lines += _table([*header, "Questions measured"], table)
    agent = runs.get(V7, [])
    if agent:
        stats = [trace_stats(rows) for rows in agent]
        mean = {k: sum(s[k] for s in stats) / len(stats) for k in stats[0]}
        lines += [
            f"Agent: {mean['mean_tool_calls']:.1f} tool calls per question, "
            f"{mean['step_limit_rate']:.0%} of the questions end at the step limit.",
            "",
        ]
    return lines


def _judge_agreement() -> str:
    data = _load(RUNS / "judge-dev.json")
    labels = load_labels(LABELS)
    if not data or not labels:
        return "The judge has not been compared with hand ratings."
    points = compare_labels(labels, verdicts_of(data)).points
    kappa = "undefined" if points.kappa is None else f"{points.kappa:.2f}"
    return (
        f"Nugget recall comes from a model judge. On the dev answers it agrees with hand ratings "
        f"on {points.agreement:.0%} of the required points (kappa {kappa}) and says yes more "
        f"often. That value was measured after a revision on the same answers, so it is "
        f"optimistic (ADR 0011, docs/judge-calibration.md)."
    )


def _unrated(split: str) -> list[str]:
    data = _load(RUNS / f"judge-{split}.json")
    failed = [f"{r['run']} {r['id']}" for r in data["rows"] if "error" in r] if data else []
    if not failed:
        return []
    return [f"The judge gave no readable verdict for: {', '.join(failed)}.", ""]


def render(splits: Sequence[str]) -> str:
    lines = [
        "# Results",
        "",
        "Generated by `make report` from `eval/runs`. Do not edit by hand.",
        "",
        "Each cell is the mean with a 95 percent bootstrap interval and the number of questions",
        "it rests on. A difference is marked with * if its interval does not contain 0. With this",
        "many comparisons some marks arise by chance.",
        "",
        "The test split is the result. The dev split was used to build the system and the judge,",
        "and is shown for comparison. The protocol is in ADR 0012.",
        "",
        _judge_agreement(),
        "Statements supported is an upper bound: the judge misses most unsupported statements,",
        "so this column is not used to compare variants.",
        "",
        "V0 is scored on everything the model claimed, because with the check applied an answer",
        "without a verified quote would count as refused. Quotes in the text is what the",
        "validator says about the proposed quotes.",
        "",
    ]
    for split in splits:
        questions = {q.id: q for q in load_split(split)}
        answerable = sum(q.answerable for q in questions.values())
        section = _retrieval(split) + _answers(split, questions)
        if not section:
            continue
        lines += [
            f"## {split.capitalize()} split",
            "",
            f"{len(questions)} questions, {answerable} of them answerable.",
            "",
            *section,
            *_unrated(split),
        ]
    return "\n".join(lines).rstrip() + "\n"


def render_cases(split: str) -> str:
    """One entry per question of the split, with what went wrong for each variant."""
    questions = {q.id: q for q in load_split(split)}
    judged = _judged(split)
    runs = _answer_runs(split)
    shown = [v for v in (V0, V6, V7) if v in runs]
    by_id = {v: {r["id"]: r for r in runs[v][0]} for v in shown}
    found = {
        v: {
            qid: tags(
                by_id[v][qid],
                q,
                judged[v][0].get(qid) if judged[v] else None,
                searched=v != V0,
            )
            for qid, q in questions.items()
        }
        for v in shown
    }
    lines = [
        f"# Error cases on the {split} split",
        "",
        "Generated by `make report`. Do not edit by hand. The tags are set by rules, without a",
        "model. For the agent the first repetition is shown.",
        "",
    ]
    lines += [f"- **{tag}**: {meaning}" for tag, meaning in TAGS.items()]
    counts = {v: Counter(t for case in found[v].values() for t in case) for v in shown}
    lines += ["", "## Counts", ""]
    lines += _table(["Tag", *shown], [[t, *[str(counts[v][t]) for v in shown]] for t in TAGS])
    lines += ["## Questions", ""]
    for qid, question in sorted(questions.items()):
        gold = ", ".join(str(g) for g in question.gold_refs) or "none (cannot be answered)"
        lines += [
            f"### {qid} ({question.category})",
            "",
            question.question,
            "",
            f"Gold: {gold}",
            "",
        ]
        for v in shown:
            row = by_id[v][qid]
            cited = ", ".join(f"{a} {r}" for a, r in cited_refs(row)) or "nothing"
            outcome = f"refused ({row['abstention']})" if row["abstention"] else f"cites {cited}"
            marks = ", ".join(found[v][qid]) or "no tag"
            lines.append(f"**{v}**: {marks}; {outcome}")
            lines += [f"> {s['text']}" for s in row["statements"]]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    splits = [s for s in ("test", "dev") if (RUNS / f"answers-{s}.json").exists()]
    RESULTS.write_text(render(splits), encoding="utf-8")
    CASES.write_text(render_cases(splits[0]), encoding="utf-8")
    print(f"wrote {RESULTS} and {CASES} from the splits {', '.join(splits)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
