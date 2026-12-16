from pathlib import Path

import pytest

from verbatim.evaluation.testset import load_split


def test_the_test_split_is_both_test_files(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(Path(__file__).parents[2])
    dev, test = load_split("dev"), load_split("test")
    assert (len(dev), len(test)) == (16, 48)
    assert not {q.id for q in dev} & {q.id for q in test}


def test_an_unknown_split_is_refused() -> None:
    with pytest.raises(KeyError):
        load_split("train")
