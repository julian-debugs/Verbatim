import pytest

from verbatim.evaluation.stats import paired_difference


def test_the_difference_is_taken_question_by_question() -> None:
    result = paired_difference({"q1": 1.0, "q2": 0.5, "q3": 0.0}, {"q1": 0.5, "q2": 0.0, "q4": 1.0})
    assert (result.n, result.mean) == (2, 0.5)  # q3 and q4 have no partner
    assert (result.low, result.high) == (0.5, 0.5)  # both questions differ by the same amount


def test_nothing_in_common_cannot_be_compared() -> None:
    with pytest.raises(ValueError):
        paired_difference({"q1": 1.0}, {"q2": 1.0})
