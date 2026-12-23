"""Pure streak arithmetic. Each caller passes one habit, one prayer or one calendar at a time,
so streaks of different kinds can never be merged."""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Streak:
    current: int = 0
    longest: int = 0
    last_date: date | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def sequence_streak(expected: list[date], done: set[date], *, open_unit: date | None = None) -> Streak:
    """Streak over an ordered list of expected units (days or week starts).

    ``open_unit`` is the unit still in progress (today / this week). While it is not done it does
    not break the current streak, because there is still time to do it.
    """
    longest = run = 0
    last_date = None
    for unit in expected:
        if unit in done:
            run += 1
            longest = max(longest, run)
            last_date = unit
        elif unit != open_unit:
            run = 0
    return Streak(current=run, longest=longest, last_date=last_date)


def daily_streak(done: Iterable[date], today: date) -> Streak:
    done_set = {day for day in done if day <= today}
    if not done_set:
        return Streak()
    first = min(done_set)
    expected = [first + timedelta(days=i) for i in range((today - first).days + 1)]
    return sequence_streak(expected, done_set, open_unit=today)
