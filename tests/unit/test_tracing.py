import json
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode, Tracer

from verbatim.api.app import create_app
from verbatim.api.engine import PipelineEngine
from verbatim.config import Limits
from verbatim.evaluation.testset import Corpus
from verbatim.llm.client import Completion, Messages, ProviderError
from verbatim.observability.tracing import TracedModel, TracedRetriever, record_skipped
from verbatim.retrieval.base import Result
from verbatim.retrieval.chunking import Chunk

AS_OF = "2026-11-27"
QUESTION = "Since when does the GDPR apply to a company called Zebra Holdings?"
QUOTE = "It shall apply from 25 May 2018."
ANSWER = json.dumps(
    {
        "answerable": True,
        "statements": [
            {
                "text": "It applies from 25 May 2018.",
                "citations": [{"act": "gdpr", "ref": "Art. 99(2)", "quote": QUOTE}],
            }
        ],
    }
)
LIMITS = Limits(max_question_chars=200, per_minute=3, per_day=50)


class FakeRetriever:
    def search(self, query: str, k: int, act: str | None = None) -> list[Result]:
        return [Result(Chunk("gdpr", "Art. 99(2)", "GDPR, Article 99", QUOTE), 1.0)]


class FakeModel:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        if self.error:
            raise self.error
        return Completion(ANSWER, "fake", "fake-model", "stop", 1.5, 120, 40)


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return Corpus.load(Path(__file__).parents[2] / "data" / "processed")


class Setup:
    def __init__(self, corpus: Corpus, model: FakeModel | None = None) -> None:
        self.exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.tracer: Tracer = provider.get_tracer("test")
        engine = PipelineEngine(
            TracedRetriever(FakeRetriever(), self.tracer),
            TracedModel(model or FakeModel(), self.tracer),
            corpus,
            AS_OF,
        )
        self.client = TestClient(create_app(engine, LIMITS, self.tracer))

    def spans(self) -> dict[str, ReadableSpan]:
        return {s.name: s for s in self.exporter.get_finished_spans()}


def test_a_request_is_one_trace_with_search_and_model_below_it(corpus: Corpus) -> None:
    setup = Setup(corpus)
    assert setup.client.post("/ask", json={"question": QUESTION}).status_code == 200
    spans = setup.spans()
    assert set(spans) == {"ask", "search", "model"}
    root = spans["ask"]
    assert {s.context.trace_id for s in spans.values() if s.context} == {
        root.context.trace_id if root.context else 0
    }
    for child in ("search", "model"):
        parent = spans[child].parent
        assert parent is not None and root.context is not None
        assert parent.span_id == root.context.span_id


def test_the_spans_say_what_happened(corpus: Corpus) -> None:
    setup = Setup(corpus)
    setup.client.post("/ask", json={"question": QUESTION})
    spans = setup.spans()
    ask = spans["ask"].attributes or {}
    assert ask["outcome"] == "answered"
    assert ask["http.response.status_code"] == 200
    assert ask["statements"] == 1
    assert ask["rejected"] == 0
    model = spans["model"].attributes or {}
    assert model["provider"] == "fake"
    assert model["model"] == "fake-model"
    assert model["input_tokens"] == 120
    assert model["output_tokens"] == 40
    assert model["finish_reason"] == "stop"
    assert (spans["search"].attributes or {})["results"] == 1


def test_no_span_holds_the_question_or_a_quote(corpus: Corpus) -> None:
    setup = Setup(corpus)
    setup.client.post("/ask", json={"question": QUESTION})
    text = json.dumps(
        [
            {"attributes": dict(s.attributes or {}), "events": [e.name for e in s.events]}
            for s in setup.exporter.get_finished_spans()
        ]
    )
    assert "Zebra" not in text
    assert "25 May 2018" not in text


def test_a_refusal_is_a_trace_too(corpus: Corpus) -> None:
    setup = Setup(corpus)
    for _ in range(3):
        setup.client.post("/ask", json={"question": QUESTION})
    setup.exporter.clear()
    assert setup.client.post("/ask", json={"question": QUESTION}).status_code == 429
    ask = setup.spans()["ask"]
    assert (ask.attributes or {})["outcome"] == "rate_limited"
    assert (ask.attributes or {})["http.response.status_code"] == 429
    assert ask.status.status_code != StatusCode.ERROR


def test_a_failing_provider_marks_the_trace_as_an_error(corpus: Corpus) -> None:
    setup = Setup(corpus, FakeModel(ProviderError("gemini: key=SECRET123")))
    assert setup.client.post("/ask", json={"question": QUESTION}).status_code == 503
    spans = setup.spans()
    assert spans["ask"].status.status_code == StatusCode.ERROR
    assert (spans["ask"].attributes or {})["outcome"] == "provider_error"
    assert "SECRET123" not in json.dumps(
        [dict(s.attributes or {}) | {"d": s.status.description} for s in spans.values()]
    )


def test_a_skipped_provider_is_an_event_on_the_current_span(corpus: Corpus) -> None:
    setup = Setup(corpus)
    from verbatim.llm.client import Provider, ProviderUnavailableError

    with setup.tracer.start_as_current_span("model"):
        record_skipped(
            Provider("gemini", "https://x", "m"), ProviderUnavailableError("gemini: HTTP 429")
        )
    (event,) = setup.spans()["model"].events
    assert event.name == "provider_unavailable"
    assert dict(event.attributes or {}) == {"provider": "gemini", "error": "gemini: HTTP 429"}


def test_the_log_line_carries_the_trace_id(
    corpus: Corpus, caplog: pytest.LogCaptureFixture
) -> None:
    setup = Setup(corpus)
    with caplog.at_level(logging.INFO, logger="verbatim.api"):
        setup.client.post("/ask", json={"question": QUESTION})
    ask = setup.spans()["ask"]
    line = next(
        json.loads(r.getMessage()) for r in caplog.records if '"status": 200' in r.getMessage()
    )
    assert ask.context is not None
    assert line["trace_id"] == format(ask.context.trace_id, "032x")
