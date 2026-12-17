"""Limits that keep a stranger from using up the quota. They live in memory, in one process."""

import datetime
import math
import threading
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    """At most `max_requests` per `window` seconds for each key (a client address)."""

    def __init__(
        self, max_requests: int, window: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._max = max_requests
        self._window = window
        self._clock = clock
        self._seen: dict[str, deque[float]] = {}
        self._swept = clock()
        self._lock = threading.Lock()

    def wait(self, key: str) -> float | None:
        """None if the request may go on, else the seconds until a slot is free.

        A refused request is not counted, so asking again does not push the wait out.
        """
        with self._lock:
            now = self._clock()
            if now - self._swept >= self._window:
                self._forget_idle(now)
            times = self._seen.setdefault(key, deque())
            while times and now - times[0] >= self._window:
                times.popleft()
            if len(times) >= self._max:
                return times[0] + self._window - now
            times.append(now)
            return None

    def _forget_idle(self, now: float) -> None:
        self._seen = {
            key: times
            for key, times in self._seen.items()
            if times and now - times[-1] < self._window
        }
        self._swept = now

    def tracked(self) -> int:
        return len(self._seen)


class DailyBudget:
    """A number of questions per day for everyone together."""

    def __init__(
        self, per_day: int, today: Callable[[], datetime.date] = datetime.date.today
    ) -> None:
        self._per_day = per_day
        self._today = today
        self._day = today()
        self._used = 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if (today := self._today()) != self._day:
                self._day, self._used = today, 0
            if self._used >= self._per_day:
                return False
            self._used += 1
            return True


def seconds_to_header(seconds: float) -> str:
    """The value of a Retry-After header: whole seconds, at least one."""
    return str(max(1, math.ceil(seconds)))
