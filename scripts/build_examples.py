"""Write demo/examples.json, the stored answers of the static demo (ADR 0016).

    python scripts/build_examples.py [--out demo/examples.json]

One example per category: the first question of the category in the test split, by id. The rule
looks at no result, so answers and refusals appear as the final run made them. Each response has
the shape of the service. The notices are those of the service and never come from the model.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from verbatim.answering.pipeline import ABSTENTIONS, CHECK_NOTE, DISCLAIMER
from verbatim.evaluation.testset import load_split

ROOT = Path(__file__).parents[1]
RUN = ROOT / "eval/runs/answers-test.json"
NOTE = (
    "Stored answers of a small local model, each quote checked against the legal text. The first "
    "question of every category of the test split is shown, whatever the result was."
)


def _response(row: dict[str, Any]) -> dict[str, Any]:
    abstention = row["abstention"]
    return {
        "question": row["question"],
        "as_of": row["as_of"],
        "statements": [
            {
                "text": statement["text"],
                "citations": [
                    {
                        "act": c["citation"]["act"],
                        "ref": c["citation"]["ref"],
                        "quote": c["citation"]["quote"],
                        "url": c["url"],
                        "version_date": c["version_date"],
                    }
                    for c in statement["citations"]
                ],
            }
            for statement in row["statements"]
        ],
        "abstention": abstention,
        "abstention_reason": ABSTENTIONS[abstention] if abstention else None,
        "rejected_citations": len(row["rejected"]),
        "sources": [{"act": s["act"], "ref": s["ref"], "url": s["url"]} for s in row["sources"]],
        "provider": row["provider"],
        "model": row["model"],
        "seconds": round(row["usage"]["seconds"], 1),
        "disclaimer": DISCLAIMER,
        "check_note": CHECK_NOTE,
    }


def build() -> str:
    rows = {r["id"]: r for r in json.loads(RUN.read_text(encoding="utf-8"))["questions"]}
    first: dict[str, str] = {}
    for q in sorted(load_split("test"), key=lambda q: q.id):
        first.setdefault(q.category, q.id)
    examples = [
        {
            "id": id,
            "category": rows[id]["category"],
            "question": rows[id]["question"],
            "response": _response(rows[id]),
        }
        for id in sorted(first.values())
    ]
    data = {"note": NOTE, "model": rows[examples[0]["id"]]["model"], "examples": examples}
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "demo/examples.json")
    out = parser.parse_args().out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build(), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
