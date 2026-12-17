import datetime
from pathlib import Path
from typing import Any

import pytest

from verbatim.api.engine import PipelineEngine
from verbatim.evaluation.testset import Corpus
from verbatim.llm.client import Completion, Messages
from verbatim.retrieval.base import Result
from verbatim.retrieval.chunking import Chunk

AS_OF = "2026-11-27"


class FakeRetriever:
    def search(self, query: str, k: int, act: str | None = None) -> list[Result]:
        return [Result(Chunk("gdpr", "Art. 99(2)", "GDPR, Article 99", "It shall apply."), 1.0)]


class FakeModel:
    def __init__(self) -> None:
        self.messages: Messages = []

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        self.messages = messages
        return Completion('{"answerable": false, "statements": []}', "fake", "fake-model", "stop")


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return Corpus.load(Path(__file__).parents[2] / "data" / "processed")


def test_the_date_is_the_one_the_search_was_built_for(corpus: Corpus) -> None:
    model = FakeModel()
    engine = PipelineEngine(FakeRetriever(), model, corpus, AS_OF)
    answer = engine.answer("Since when does the GDPR apply?")
    assert datetime.date.today().isoformat() != AS_OF
    assert answer.as_of == AS_OF
    assert f"Legal status as of: {AS_OF}" in model.messages[-1]["content"]
