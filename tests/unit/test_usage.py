import json
from pathlib import Path
from typing import Any

from verbatim.llm.cache import DiskCache
from verbatim.llm.client import Completion, Messages, Provider, Transport, complete
from verbatim.llm.meter import Meter

PROVIDER = Provider("p", "https://p.example/v1", "m")
MESSAGES = [{"role": "user", "content": "hi"}]


def _transport(usage: dict[str, int] | None) -> Transport:
    body: dict[str, Any] = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
    if usage is not None:
        body["usage"] = usage

    def post(url: str, headers: dict[str, str], data: bytes, timeout: float) -> tuple[int, bytes]:
        return 200, json.dumps(body).encode()

    return post


def test_a_completion_records_time_and_tokens() -> None:
    reply = _transport({"prompt_tokens": 14, "completion_tokens": 5})
    result = complete(PROVIDER, MESSAGES, {}, transport=reply)
    assert (result.input_tokens, result.output_tokens) == (14, 5)
    assert result.seconds is not None and result.seconds >= 0


def test_a_reply_without_usage_has_no_token_counts() -> None:
    result = complete(PROVIDER, MESSAGES, {}, transport=_transport(None))
    assert (result.input_tokens, result.output_tokens) == (None, None)


def test_the_cache_replays_the_original_numbers_and_reads_old_entries(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.put(PROVIDER, MESSAGES, {}, Completion("ok", "p", "m", "stop", 1.5, 14, 5))
    replay = cache.get(PROVIDER, MESSAGES, {})
    assert replay is not None
    assert (replay.seconds, replay.input_tokens, replay.output_tokens) == (1.5, 14, 5)
    (entry,) = tmp_path.iterdir()
    old = {"content": "ok", "provider": "p", "model": "m", "finish_reason": "stop"}
    entry.write_text(json.dumps(old))
    replay = cache.get(PROVIDER, MESSAGES, {})
    assert replay is not None and replay.seconds is None


class _Model:
    def __init__(self, *completions: Completion) -> None:
        self._completions = list(completions)

    def complete(self, messages: Messages, schema: dict[str, Any]) -> Completion:
        return self._completions.pop(0)


def test_the_meter_adds_up_the_calls_of_one_question_and_starts_again() -> None:
    meter = Meter(
        _Model(
            Completion("a", "p", "m", "stop", 1.0, 10, 2),
            Completion("b", "p", "m", "stop", 2.5, 20, 3),
            Completion("c", "p", "m", "stop"),
        )
    )
    meter.complete(MESSAGES, {})
    meter.complete(MESSAGES, {})
    assert meter.take() == {"calls": 2, "seconds": 3.5, "input_tokens": 30, "output_tokens": 5}
    meter.complete(MESSAGES, {})
    assert meter.take() == {
        "calls": 1,
        "seconds": None,
        "input_tokens": None,
        "output_tokens": None,
    }
