"""Add up what the model calls of one question cost."""

from typing import Any, Protocol

from verbatim.llm.client import Completion, Messages


class Model(Protocol):
    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion: ...


class Meter:
    """A model that remembers its calls. The numbers come with each completion, so a replay
    from the cache reports those of the original call."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self._calls: list[Completion] = []

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        completion = self._model.complete(messages, schema)
        self._calls.append(completion)
        return completion

    def take(self) -> dict[str, float | None]:
        """The totals since the last take. A total is None if any call lacks the number."""
        calls, self._calls = self._calls, []
        totals: dict[str, float | None] = {"calls": len(calls)}
        for name in ("seconds", "input_tokens", "output_tokens"):
            values = [getattr(c, name) for c in calls]
            known = [v for v in values if v is not None]
            totals[name] = round(sum(known), 2) if len(known) == len(values) else None
        return totals
