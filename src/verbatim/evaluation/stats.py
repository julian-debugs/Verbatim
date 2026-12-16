"""Bootstrap confidence intervals."""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass


def bootstrap_ci(
    values: Sequence[float], *, confidence: float = 0.95, resamples: int = 10_000, seed: int = 0
) -> tuple[float, float]:
    """Percentile bootstrap interval of the mean. The seed makes a run reproducible."""
    if not values:
        raise ValueError("no values")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(rng.choices(values, k=n)) / n for _ in range(resamples))
    tail = (1 - confidence) / 2
    return means[int(tail * resamples)], means[min(int((1 - tail) * resamples), resamples - 1)]


@dataclass(frozen=True, slots=True)
class Difference:
    n: int  # questions both sides have a value for
    mean: float  # first minus second
    low: float
    high: float


def paired_difference(first: Mapping[str, float], second: Mapping[str, float]) -> Difference:
    """The difference of two variants question by question, with its bootstrap interval.

    Both variants answer the same questions, so resampling the differences keeps each pair
    together and the interval does not carry the spread between easy and hard questions.
    """
    shared = [first[key] - second[key] for key in sorted(first.keys() & second.keys())]
    low, high = bootstrap_ci(shared)
    return Difference(len(shared), sum(shared) / len(shared), low, high)
