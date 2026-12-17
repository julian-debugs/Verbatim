"""Spans around the search and the model, made by wrappers so the answering code stays as it is.

A span holds numbers, names of providers and outcomes. It never holds a question, a quote, a
prompt or the text of an error of a provider.
"""

from collections.abc import Mapping
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Status, StatusCode, Tracer

from verbatim.answering.pipeline import Model
from verbatim.llm.client import Completion, Messages, Provider, ProviderUnavailableError
from verbatim.retrieval.base import Result, Retriever

TRACER_NAME = "verbatim"


def get_tracer() -> Tracer:
    return trace.get_tracer(TRACER_NAME)


def setup_tracing(env: Mapping[str, str]) -> bool:
    """Send spans to the collector named by OTEL_EXPORTER_OTLP_ENDPOINT, if there is one.

    Without it the spans are dropped and nothing leaves the process.
    """
    if not env.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return False
    provider = TracerProvider(
        resource=Resource.create({"service.name": env.get("OTEL_SERVICE_NAME", TRACER_NAME)})
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    return True


def record_skipped(provider: Provider, error: ProviderUnavailableError) -> None:
    """A provider that was limited or down, as an event on the span of the model call.

    The message of the client holds the name of the provider and the status code only.
    """
    trace.get_current_span().add_event(
        "provider_unavailable", {"provider": provider.name, "error": str(error)}
    )


class TracedRetriever:
    def __init__(self, retriever: Retriever, tracer: Tracer) -> None:
        self._retriever = retriever
        self._tracer = tracer

    def search(self, query: str, k: int, act: str | None = None) -> list[Result]:
        with self._tracer.start_as_current_span("search") as span:
            results = self._retriever.search(query, k, act)
            span.set_attribute("k", k)
            span.set_attribute("results", len(results))
            return results


class TracedModel:
    def __init__(self, model: Model, tracer: Tracer) -> None:
        self._model = model
        self._tracer = tracer

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        with self._tracer.start_as_current_span(
            "model", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                completion = self._model.complete(messages, schema)
            except Exception as error:
                span.set_status(Status(StatusCode.ERROR, type(error).__name__))
                raise
            span.set_attribute("provider", completion.provider)
            span.set_attribute("model", completion.model)
            span.set_attribute("finish_reason", completion.finish_reason)
            for name, value in (
                ("seconds", completion.seconds),
                ("input_tokens", completion.input_tokens),
                ("output_tokens", completion.output_tokens),
            ):
                if value is not None:
                    span.set_attribute(name, value)
            return completion
