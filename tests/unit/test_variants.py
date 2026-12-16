import json
from pathlib import Path
from typing import Any

import pytest

from verbatim.agent import cli as agent_cli
from verbatim.answering import cli as answering_cli
from verbatim.answering.pipeline import answer_question, answer_without_sources
from verbatim.evaluation.answer_metrics import quote_validity, unchecked
from verbatim.evaluation.testset import Corpus, Question
from verbatim.judge import cli as judge_cli
from verbatim.judge.run import judge_runs, verdicts_of
from verbatim.llm.client import Completion, Messages
from verbatim.retrieval.base import Result
from verbatim.retrieval.chunking import Chunk

AS_OF = "2026-11-27"
QUOTE = "a machine-based system that is designed to operate with varying levels of autonomy"


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return Corpus.load(Path(__file__).parents[2] / "data" / "processed")


class Model:
    def __init__(self, content: str) -> None:
        self.content = content
        self.messages: Messages = []

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        self.messages = messages
        return Completion(self.content, "fake", "fake-model", "stop")


class Retriever:
    def search(self, query: str, k: int, act: str | None = None) -> list[Result]:
        return [Result(Chunk("ai-act", "Art. 3(1)", "AI Act", QUOTE), 1.0)]


def _draft(*quotes: str) -> str:
    statements = [
        {"text": f"s{i}", "citations": [{"act": "ai-act", "ref": "Art. 3(1)", "quote": q}]}
        for i, q in enumerate(quotes)
    ]
    return json.dumps({"answerable": True, "statements": statements})


def test_the_draft_keeps_what_the_validator_rejects(corpus: Corpus) -> None:
    model = Model(_draft(QUOTE, "invented words that are not there"))
    answer = answer_question("What?", AS_OF, Retriever(), model, corpus)
    assert [s.text for s in answer.statements] == ["s0"]
    assert [s.text for s in answer.draft] == ["s0", "s1"]
    assert [c.problem is None for s in answer.draft for c in s.citations] == [True, False]


def test_without_sources_the_model_is_asked_for_quotes_from_memory(corpus: Corpus) -> None:
    model = Model(_draft("invented words that are not there"))
    answer = answer_without_sources("What is an AI system?", AS_OF, model, corpus)
    assert "<source" not in model.messages[-1]["content"]
    assert answer.sources == ()
    assert answer.abstention == "no_valid_citation"
    assert [s.text for s in answer.draft] == ["s0"]


def _row(abstention: str | None) -> dict[str, Any]:
    quote = {"citation": {"act": "ai-act", "ref": "Art. 5", "quote": "q"}, "problem": "not found"}
    return {
        "id": "q1",
        "question": "q1?",
        "statements": [],
        "rejected": [{"statement": "s0", "citation": quote}],
        "draft": [{"text": "s0", "citations": [quote]}],
        "abstention": abstention,
    }


def test_the_unchecked_view_shows_what_the_model_claimed() -> None:
    row = unchecked(_row("no_valid_citation"))
    assert [s["text"] for s in row["statements"]] == ["s0"]
    assert (row["rejected"], row["abstention"]) == ([], None)
    assert unchecked(_row("model_abstained"))["abstention"] == "model_abstained"


def test_quote_validity_counts_the_proposed_quotes() -> None:
    assert quote_validity(_row(None)) == 0.0
    assert quote_validity({**_row(None), "draft": []}) is None


def test_each_split_and_repetition_has_its_own_files() -> None:
    assert answering_cli.run_path("test", no_sources=False).name == "answers-test.json"
    assert answering_cli.run_path("test", no_sources=True).name == "v0-test.json"
    assert agent_cli.run_path("test", 1).name == "agent-test.json"
    assert agent_cli.run_path("test", 3).name == "agent-test-r3.json"
    # A repetition has its own cache, or it would only replay the first run.
    assert agent_cli.cache_path(1) != agent_cli.cache_path(2)


def test_the_judge_rates_every_variant_of_the_test_split() -> None:
    assert list(judge_cli.run_files("dev")) == ["pipeline", "agent"]
    assert list(judge_cli.run_files("test")) == [
        "v0",
        "pipeline",
        "pipeline-unchecked",
        "agent",
        "agent-r2",
        "agent-r3",
    ]


def test_an_unreadable_verdict_is_counted_and_not_guessed() -> None:
    question = Question("q1", "q1?", "dates", True, AS_OF, (), ("p",), "")
    row: dict[str, Any] = {**_row(None), "statements": [{"text": "s", "citations": []}]}
    result = judge_runs(Model("no json"), {"pipeline": [row]}, [question])
    (rated,) = result["rows"]
    assert "JSON" in rated["error"] and rated["nugget_recall"] is None
    assert result["summary"]["pipeline"]["nugget_recall"] is None
    assert verdicts_of(result) == {}
