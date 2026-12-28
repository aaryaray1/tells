from collections.abc import Iterable
from dataclasses import dataclass
from math import sqrt

PRIOR_ROUNDS = 12.0


def _validate_counts(hits: int, rounds: int) -> None:
    if not 0 <= hits <= rounds:
        raise ValueError("hits must be between zero and rounds")


def _validate_league_rate(league_rate: float) -> None:
    if not 0 <= league_rate <= 1:
        raise ValueError("league_rate must be between zero and one")


def wilson(hits: int, rounds: int) -> tuple[float, float]:
    _validate_counts(hits, rounds)
    if rounds == 0:
        return 0.0, 1.0
    z = 1.959963984540054
    rate = hits / rounds
    z2 = z * z
    denominator = 1 + z2 / rounds
    center = (rate + z2 / (2 * rounds)) / denominator
    margin = z * sqrt(rate * (1 - rate) / rounds + z2 / (4 * rounds * rounds)) / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def expected_rate(hits: int, rounds: int, league_rate: float, weight: float = PRIOR_ROUNDS) -> float:
    _validate_counts(hits, rounds)
    _validate_league_rate(league_rate)
    if not weight >= 0:
        raise ValueError("weight must be nonnegative")
    if rounds + weight == 0:
        raise ValueError("rounds and weight cannot both be zero")
    return (hits + weight * league_rate) / (rounds + weight)


@dataclass(frozen=True)
class Habit:
    hits: int
    rounds: int
    matches: int
    league_rate: float
    weight: float = PRIOR_ROUNDS

    def __post_init__(self) -> None:
        _validate_counts(self.hits, self.rounds)
        _validate_league_rate(self.league_rate)

    @property
    def rate(self) -> float:
        return self.hits / self.rounds if self.rounds else 0.0

    @property
    def interval(self) -> tuple[float, float]:
        return wilson(self.hits, self.rounds)

    @property
    def expected(self) -> float:
        return expected_rate(self.hits, self.rounds, self.league_rate, self.weight)

    @property
    def edge(self) -> float:
        return self.expected - self.league_rate


def rank(habits: Iterable[Habit], min_rounds: int = 10) -> list[Habit]:
    return sorted(
        (habit for habit in habits if habit.rounds >= min_rounds),
        key=lambda habit: (habit.edge, habit.rounds),
        reverse=True,
    )