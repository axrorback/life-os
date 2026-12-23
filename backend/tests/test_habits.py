from datetime import date, timedelta

import pytest

from apps.activity.models import Activity
from apps.habits.models import Habit

URL = "/api/v1/habits/"


@pytest.fixture(autouse=True)
def tuesday(freeze):
    return freeze("2026-03-10 20:00")


def make(user, **values):
    defaults = {"name": "Read", "start_date": date(2026, 3, 1)}
    return Habit.objects.create(user=user, **{**defaults, **values})


def log(api, habit, day=None, **data):
    payload = {"completed": True, **data} if "value" not in data and "increment" not in data else data
    return api.post(f"{URL}{habit.pk}/log/", {**payload, **({"date": day} if day else {})})


def stats(api, habit):
    return api.get(f"{URL}{habit.pk}/").data["stats"]


def test_streaks_of_two_habits_are_independent(api, user):
    read, run = make(user), make(user, name="Run")
    for day in ("2026-03-08", "2026-03-09", "2026-03-10"):
        log(api, read, day)
    log(api, run, "2026-03-10")
    assert stats(api, read)["streak"]["current"] == 3
    assert stats(api, run)["streak"]["current"] == 1


def test_numeric_habit_completes_at_its_target(api, user):
    water = make(user, name="Water", tracking="numeric", unit="glasses", target=8)
    assert log(api, water, value=5).data["is_completed"] is False
    response = log(api, water, increment=3)
    assert (response.data["value"], response.data["is_completed"]) == ("8.00", True)


def test_raising_the_target_keeps_past_completions(api, user):
    pages = make(user, tracking="numeric", unit="pages", target=10)
    log(api, pages, "2026-03-09", value=10)
    api.patch(f"{URL}{pages.pk}/", {"target": 20})
    assert stats(api, pages)["streak"]["current"] == 1


def test_weekday_habit_skips_other_days(api, user):
    gym = make(user, frequency="weekdays", weekdays=[0, 2, 4])  # Mon, Wed, Fri
    for day in ("2026-03-04", "2026-03-06", "2026-03-09"):
        log(api, gym, day)
    assert stats(api, gym)["streak"]["current"] == 3


def test_weekly_habit_counts_weeks(api, user):
    swim = make(user, frequency="weekly", times_per_week=2, start_date=date(2026, 2, 23))
    for day in ("2026-02-23", "2026-02-25", "2026-03-02", "2026-03-04"):
        log(api, swim, day)
    result = stats(api, swim)
    assert (result["streak"]["current"], result["streak_unit"]) == (2, "weeks")


def test_completion_does_not_blame_today(api, user):
    habit = make(user, start_date=date(2026, 3, 8))
    log(api, habit, "2026-03-08")
    assert stats(api, habit)["overall"] == {"done": 1, "expected": 2, "rate": 50}


def test_future_and_too_early_days_are_refused(api, user):
    habit = make(user)
    assert log(api, habit, "2026-03-11").status_code == 400
    assert log(api, habit, "2026-02-01").status_code == 400


def test_timeline_follows_the_habit(api, user):
    habit = make(user, tracking="duration", unit="min", target=30)
    log(api, habit, value=45)
    activity = Activity.objects.get(source="habit")
    assert activity.duration == timedelta(minutes=45)
    log(api, habit, value=0)
    assert not Activity.objects.exists()


@pytest.mark.parametrize(
    "bad",
    [{"frequency": "weekdays"}, {"frequency": "weekly"}, {"tracking": "numeric"}, {"weekdays": [9]}, {"target": 0}],
)
def test_validation(api, bad):
    response = api.post(
        URL,
        {"name": "X", "start_date": "2026-03-01", "tracking": "custom", "unit": "km"}
        | bad
        | ({"unit": ""} if bad.get("tracking") else {}),
    )
    assert response.status_code == 400
    assert response.data["error"]["code"] == "validation_error"


def test_goal_is_achieved_at_its_target(api):
    goal = api.post(f"{URL}goals/", {"title": "Read 12 books", "target": 12, "unit": "books"}).data
    done = api.patch(f"{URL}goals/{goal['id']}/", {"current": 12}).data
    assert (done["status"], done["progress"]) == ("achieved", 100) and done["achieved_at"]
    assert api.patch(f"{URL}goals/{goal['id']}/", {"current": 3}).data["status"] == "active"


def test_only_a_name_and_a_start_date_are_needed(api):
    created = api.post(URL, {"name": "Read", "start_date": "2026-03-01"})
    assert created.status_code == 201 and created.data["tracking"] == "boolean"
