"""The part of the service that answers. The API only wraps it, so ADR 0012 stays valid."""

import datetime
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol

from verbatim.answering.pipeline import Answer, Model, answer_question
from verbatim.answering.search import build_retriever
from verbatim.config import load_providers
from verbatim.evaluation.testset import Corpus
from verbatim.ingestion.models import load_document
from verbatim.llm.fallback import FallbackChain
from verbatim.observability.tracing import (
    TracedModel,
    TracedRetriever,
    get_tracer,
    record_skipped,
)
from verbatim.retrieval.base import Retriever

PROCESSED = Path("data/processed")


class Engine(Protocol):
    def answer(self, question: str) -> Answer: ...


class PipelineEngine:
    """The plain pipeline (V6) over the texts in force on the day the service started.

    No cache is kept: the questions of visitors are not written to disk.
    """

    def __init__(self, retriever: Retriever, model: Model, corpus: Corpus, as_of: str) -> None:
        # The date is fixed with the search. A service that runs for days must not check the
        # quotes against a newer date than the one its chunks were built for.
        self._retriever = retriever
        self._model = model
        self._corpus = corpus
        self._as_of = as_of

    def answer(self, question: str) -> Answer:
        return answer_question(question, self._as_of, self._retriever, self._model, self._corpus)

    @classmethod
    def load(cls, env: Mapping[str, str] = os.environ) -> "PipelineEngine":
        documents = [load_document(p) for p in sorted(PROCESSED.glob("*.json"))]
        as_of = datetime.date.today().isoformat()
        tracer = get_tracer()
        chain = FallbackChain(load_providers(env), on_unavailable=record_skipped)
        return cls(
            TracedRetriever(build_retriever(documents, as_of), tracer),
            TracedModel(chain, tracer),
            Corpus(documents),
            as_of,
        )
