"""The stored examples of the static demo (ADR 0016)."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from verbatim.answering.pipeline import CHECK_NOTE, DISCLAIMER
from verbatim.api.schemas import AskResponse
from verbatim.evaluation.testset import Corpus, load_split
from verbatim.validation.citations import check_citation
from verbatim.validation.schema import Citation

ROOT = Path(__file__).parents[2]
EXAMPLES = ROOT / "demo" / "examples.json"
DATA: dict[str, Any] = json.loads(EXAMPLES.read_text(encoding="utf-8"))
ITEMS: list[dict[str, Any]] = DATA["examples"]
CORPUS = Corpus.load(ROOT / "data" / "processed")


def test_there_is_one_example_per_category_chosen_by_a_fixed_rule() -> None:
    questions = load_split("test")
    first: dict[str, str] = {}
    for q in sorted(questions, key=lambda q: q.id):
        first.setdefault(q.category, q.id)
    assert {i["id"] for i in ITEMS} == set(first.values())
    assert len(ITEMS) == 8


def test_questions_and_categories_are_those_of_the_test_split() -> None:
    by_id = {q.id: q for q in load_split("test")}
    for item in ITEMS:
        assert item["question"] == by_id[item["id"]].question
        assert item["category"] == by_id[item["id"]].category


def test_every_response_has_the_shape_of_the_service() -> None:
    for item in ITEMS:
        AskResponse.model_validate(item["response"])


def test_the_notices_are_those_of_the_service() -> None:
    for item in ITEMS:
        assert item["response"]["disclaimer"] == DISCLAIMER
        assert item["response"]["check_note"] == CHECK_NOTE


def test_every_stored_quote_is_in_the_law() -> None:
    checked = 0
    for item in ITEMS:
        response = item["response"]
        for statement in response["statements"]:
            for c in statement["citations"]:
                result = check_citation(
                    Citation(c["act"], c["ref"], c["quote"]), CORPUS, response["as_of"]
                )
                assert result.problem is None, (item["id"], c["ref"], result.problem)
                checked += 1
    assert checked > 0


def test_answers_and_refusals_are_both_shown_as_they_are() -> None:
    answered = [i for i in ITEMS if i["response"]["statements"]]
    refused = [i for i in ITEMS if i["response"]["abstention"]]
    assert answered and refused
    for item in refused:
        assert item["response"]["abstention_reason"]


def test_every_link_leads_to_eur_lex() -> None:
    for item in ITEMS:
        for statement in item["response"]["statements"]:
            for c in statement["citations"]:
                assert c["url"].startswith("https://eur-lex.europa.eu/")


def test_the_source_of_the_answers_is_named() -> None:
    assert DATA["model"] == "qwen3.5:4b"
    assert "stored" in DATA["note"].lower()
    for item in ITEMS:
        assert item["response"]["model"] == "qwen3.5:4b"


def test_the_file_is_what_the_script_makes(tmp_path: Path) -> None:
    out = tmp_path / "examples.json"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_examples.py"), "--out", str(out)],
        check=True,
    )
    assert out.read_bytes() == EXAMPLES.read_bytes()
