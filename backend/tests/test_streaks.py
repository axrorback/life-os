from datetime import date, timedelta

from apps.core.streaks import daily_streak, sequence_streak

TODAY = date(2026, 3, 10)


def days(*ago):
    return [TODAY - timedelta(days=n) for n in ago]


def test_empty():
    assert daily_streak([], TODAY).current == 0


def test_today_pending_does_not_break_the_streak():
    assert daily_streak(days(1, 2, 3), TODAY).current == 3


def test_missing_yesterday_breaks_it():
    result = daily_streak(days(2, 3, 4), TODAY)
    assert (result.current, result.longest) == (0, 3)


def test_longest_is_kept_after_a_gap():
    result = daily_streak(days(0, 1, 5, 6, 7, 8), TODAY)
    assert (result.current, result.longest, result.last_date) == (2, 4, TODAY)


def test_future_dates_are_ignored():
    assert daily_streak([TODAY + timedelta(days=1)], TODAY).current == 0


def test_only_expected_units_count():
    expected = days(6, 4, 2, 0)
    assert sequence_streak(expected, set(days(6, 4, 2)), open_unit=TODAY).current == 3
