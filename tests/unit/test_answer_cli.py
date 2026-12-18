from pathlib import Path

from verbatim.answering import cli
from verbatim.answering.pipeline import Answer, SourceRef
from verbatim.llm.cache import DiskCache
from verbatim.llm.client import Provider
from verbatim.llm.fallback import FallbackChain
from verbatim.llm.retry import RetryingModel


def test_own_questions_are_not_cached_in_the_repository() -> None:
    assert cli.ASK_CACHE.parts[0] == ".cache"


def test_summary_counts_citations_and_abstentions() -> None:
    source = SourceRef("gdpr", "Art. 1", "https://example.org")
    answers = [Answer("q", "2026-11-27", (), (), (source,), "no_sources", None, None)]
    summary = cli.summarise(answers)
    assert summary == {
        "questions": 1,
        "abstentions": 1,
        "citations_proposed": 0,
        "citations_valid": 0,
    }


PROVIDERS = [Provider("gemini", "https://example.org", "model", "key")]


def test_a_batch_run_waits_when_the_provider_is_busy(tmp_path: Path) -> None:
    model = cli.model_for("run", PROVIDERS, DiskCache(tmp_path))
    assert isinstance(model, RetryingModel)


def test_a_single_question_does_not_wait(tmp_path: Path) -> None:
    model = cli.model_for("ask", PROVIDERS, DiskCache(tmp_path))
    assert isinstance(model, FallbackChain)
