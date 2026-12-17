import datetime

import pytest

from verbatim.api.limits import DailyBudget, RateLimiter
from verbatim.config import ConfigError, Limits, load_limits


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_rate_limiter_allows_up_to_the_limit_and_names_the_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(2, 60, clock)
    assert limiter.wait("a") is None
    clock.now += 10
    assert limiter.wait("a") is None
    assert limiter.wait("a") == pytest.approx(50)


def test_rate_limiter_frees_a_slot_after_the_window() -> None:
    clock = Clock()
    limiter = RateLimiter(1, 60, clock)
    assert limiter.wait("a") is None
    clock.now += 61
    assert limiter.wait("a") is None


def test_rate_limiter_counts_each_key_on_its_own() -> None:
    limiter = RateLimiter(1, 60, Clock())
    assert limiter.wait("a") is None
    assert limiter.wait("b") is None
    assert limiter.wait("a") is not None


def test_rate_limiter_forgets_idle_keys() -> None:
    clock = Clock()
    limiter = RateLimiter(1, 60, clock)
    for i in range(50):
        limiter.wait(f"ip{i}")
    clock.now += 61
    limiter.wait("new")
    assert limiter.tracked() == 1


def test_a_refused_request_does_not_extend_the_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(1, 60, clock)
    limiter.wait("a")
    clock.now += 30
    assert limiter.wait("a") == pytest.approx(30)
    assert limiter.wait("a") == pytest.approx(30)


def test_daily_budget_runs_out_and_starts_again_the_next_day() -> None:
    day = [datetime.date(2026, 12, 17)]
    budget = DailyBudget(2, lambda: day[0])
    assert budget.take()
    assert budget.take()
    assert not budget.take()
    day[0] = datetime.date(2026, 12, 18)
    assert budget.take()


def test_limits_have_defaults() -> None:
    assert load_limits({}) == Limits(max_question_chars=500, per_minute=5, per_day=200)


def test_limits_come_from_the_environment() -> None:
    env = {
        "VERBATIM_MAX_QUESTION_CHARS": "100",
        "VERBATIM_RATE_PER_MINUTE": "2",
        "VERBATIM_DAILY_LIMIT": "10",
    }
    assert load_limits(env) == Limits(100, 2, 10)


@pytest.mark.parametrize("value", ["0", "-1", "many", ""])
def test_limits_reject_values_that_are_not_positive_numbers(value: str) -> None:
    with pytest.raises(ConfigError):
        load_limits({"VERBATIM_DAILY_LIMIT": value})
