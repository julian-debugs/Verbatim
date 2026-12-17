from collections.abc import Iterable
from typing import Any

import numpy as np
import pytest

from verbatim.retrieval.embedding import DEFAULT_EMBED_BATCH, FastEmbedder


class FakeTextEmbedding:
    batch_sizes: list[int] = []

    def __init__(self, name: str) -> None:
        pass

    def embed(self, documents: list[str], batch_size: int = 256) -> Iterable[Any]:
        FakeTextEmbedding.batch_sizes.append(batch_size)
        return (np.ones(4, dtype=np.float32) for _ in documents)


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    import fastembed

    monkeypatch.setattr(fastembed, "TextEmbedding", FakeTextEmbedding)
    FakeTextEmbedding.batch_sizes = []


def test_the_batch_is_the_one_the_results_were_measured_with(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VERBATIM_EMBED_BATCH", raising=False)
    FastEmbedder(cache_dir=None).embed_passages(["a", "b"])
    assert DEFAULT_EMBED_BATCH == 256
    assert FakeTextEmbedding.batch_sizes == [DEFAULT_EMBED_BATCH]


def test_a_container_can_ask_for_small_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    # One call with 256 for the whole corpus peaked at 7.5 GB, more than a container has (ADR 0014).
    monkeypatch.setenv("VERBATIM_EMBED_BATCH", "16")
    FastEmbedder(cache_dir=None).embed_passages(["a", "b"])
    assert FakeTextEmbedding.batch_sizes == [16]


@pytest.mark.parametrize("value", ["0", "-3", "many"])
def test_a_wrong_batch_is_refused(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("VERBATIM_EMBED_BATCH", value)
    with pytest.raises(ValueError, match="VERBATIM_EMBED_BATCH"):
        FastEmbedder(cache_dir=None)
