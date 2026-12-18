"""Asking again after a pause when the provider is limited or busy."""

from typing import Any

import pytest

from verbatim.llm.client import Completion, Messages, ProviderError
from verbatim.llm.retry import RetryingModel


class Flaky:
    def __init__(self, failures: int, error: Exception) -> None:
        self.failures, self.error, self.calls = failures, error, 0

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error
        return Completion("{}", "gemini", "gemini-x", "stop")


def test_a_limited_provider_is_asked_again_after_a_pause() -> None:
    pauses: list[float] = []
    flaky = Flaky(2, ProviderError("no provider answered. gemini: HTTP 429"))
    model = RetryingModel(flaky, attempts=4, wait=5.0, sleep=pauses.append)
    assert model.complete([], {}).content == "{}"
    assert flaky.calls == 3 and pauses == [5.0, 5.0]


def test_the_retries_end_and_the_error_is_raised() -> None:
    flaky = Flaky(9, ProviderError("no provider answered. gemini: HTTP 503"))
    with pytest.raises(ProviderError, match="503"):
        RetryingModel(flaky, attempts=3, wait=0.0, sleep=lambda _: None).complete([], {})
    assert flaky.calls == 3


def test_other_errors_are_not_retried() -> None:
    flaky = Flaky(9, ProviderError("gemini: HTTP 400"))
    with pytest.raises(ProviderError, match="400"):
        RetryingModel(flaky, attempts=3, wait=0.0, sleep=lambda _: None).complete([], {})
    assert flaky.calls == 1
