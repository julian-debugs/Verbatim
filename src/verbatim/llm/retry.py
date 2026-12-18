"""Ask again after a pause when the provider is limited or busy."""

import time
from collections.abc import Callable
from typing import Any

from verbatim.answering.pipeline import Model
from verbatim.llm.client import Completion, Messages, ProviderError


class RetryingModel:
    """Ask again after a pause when the only provider is limited or busy.

    A run over many questions has no second provider to fall back to. Answers that were already
    received are in the cache, so a run that ends with an error loses nothing. Waiting does not
    change an answer, only when it arrives.
    """

    def __init__(
        self,
        model: Model,
        *,
        attempts: int = 6,
        wait: float = 20.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._model, self._attempts, self._wait, self._sleep = model, attempts, wait, sleep

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        for attempt in range(1, self._attempts + 1):
            try:
                return self._model.complete(messages, schema)
            except ProviderError as error:
                if "no provider answered" not in str(error) or attempt == self._attempts:
                    raise
                self._sleep(self._wait)
        raise AssertionError("unreachable")
