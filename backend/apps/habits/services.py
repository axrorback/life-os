from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.activity.models import Activity
from apps.activity.services import record_event, remove_event
from apps.core.dates import DateRange, day_start, month_end, user_today, week_start
from apps.core.exceptions import DomainError
from apps.core.streaks import Streak, sequence_streak

from .models import Goal, Habit, HabitEntry


@transaction.atomic
def log_entry(habit: Habit, day: date, value: Decimal, note: str | None = None) -> HabitEntry | None:
    """Set the value for a day. Zero without a note clears the entry."""
    today = user_today(habit.user)
    if day > today:
        raise DomainError("A habit cannot be logged for a future day.", "future_date")
    if day < habit.start_date:
        raise DomainError("This day is before the habit's start date.", "before_start")
    event_id = f"habit:{habit.pk}:{day}"
    if value <= 0 and not note:
        habit.entries.filter(date=day).delete()
        remove_event(habit.user, Activity.Source.HABIT, event_id)
        return None
    defaults = {"value": value, "is_completed": value >= habit.target}
    if note is not None:
        defaults["note"] = note
    entry, _ = HabitEntry.objects.update_or_create(habit=habit, date=day, defaults=defaults)
    if entry.is_completed:
        record_event(
            habit.user,
            Activity.Source.HABIT,
            event_id,
            title=habit.name,
            type=Activity.Type.HABIT,
            occurred_at=entry.created_at if day == today else day_start(habit.user, day) + timedelta(hours=12),
            category=habit.category,
            duration=timedelta(minutes=float(value)) if habit.tracking == Habit.Tracking.DURATION else None,
            metadata={"value": str(value), "unit": habit.unit, "date": str(day)},
        )
    else:
        remove_event(habit.user, Activity.Source.HABIT, event_id)
    return entry


def is_due(habit: Habit, day: date) -> bool:
    """Whether the habit is expected on that day. Weekly-count habits have no fixed days."""
    if day < habit.start_date:
        return False
    if habit.frequency == Habit.Frequency.DAILY:
        return True
    return habit.frequency == Habit.Frequency.WEEKDAYS and day.weekday() in habit.weekdays


def weeks_hit(habit: Habit, done: set[date]) -> set[date]:
    counts: dict[date, int] = defaultdict(int)
    for day in done:
        counts[week_start(day)] += 1
    return {week for week, count in counts.items() if count >= (habit.times_per_week or 1)}


def streak(habit: Habit, done: set[date], today: date) -> Streak:
    """Independent streak of one habit, counted in days, or in weeks for weekly-count habits."""
    if habit.frequency == Habit.Frequency.WEEKLY:
        first, last = week_start(habit.start_date), week_start(today)
        weeks = [first + timedelta(weeks=i) for i in range((last - first).days // 7 + 1)]
        return sequence_streak(weeks, weeks_hit(habit, done), open_unit=last)
    if habit.start_date > today:
        return Streak()
    expected = [day for day in DateRange(habit.start_date, today).days() if is_due(habit, day)]
    return sequence_streak(expected, done, open_unit=today)


@dataclass
class Completion:
    done: int = 0
    expected: int = 0

    @property
    def rate(self) -> int | None:
        return round(100 * self.done / self.expected) if self.expected else None

    def as_dict(self) -> dict:
        return {"done": self.done, "expected": self.expected, "rate": self.rate}


def completion(habit: Habit, done: set[date], period: DateRange, today: date) -> Completion:
    """Kept vs. expected in a period. Today only counts as expected once it is done."""
    start, end = max(period.start, habit.start_date), min(period.end, today)
    if end < start:
        return Completion()
    window = DateRange(start, end)
    if habit.frequency == Habit.Frequency.WEEKLY:
        # Prorate the weekly goal so a partial week is not judged as a full one.
        expected = max(1, round((habit.times_per_week or 1) * window.length / 7))
        return Completion(min(sum(d in done for d in window.days()), expected), expected)
    due = [day for day in window.days() if is_due(habit, day)]
    kept = sum(day in done for day in due)
    pending_today = today in due and today not in done
    return Completion(kept, len(due) - pending_today)


@dataclass
class HabitHistory:
    """Completed days per habit, loaded with one query."""

    user: object
    habits: list[Habit]
    done: dict = field(default_factory=lambda: defaultdict(set))

    def __post_init__(self):
        rows = HabitEntry.objects.filter(habit__in=self.habits, is_completed=True)
        for habit_id, day in rows.values_list("habit_id", "date"):
            self.done[habit_id].add(day)


def statistics(habit: Habit, done: set[date], today: date) -> dict:
    week = DateRange(week_start(today), week_start(today) + timedelta(days=6))
    month = DateRange(today.replace(day=1), month_end(today))
    overall = DateRange(min(habit.start_date, today), today)
    return {
        "streak": streak(habit, done, today).as_dict(),
        "streak_unit": "weeks" if habit.frequency == Habit.Frequency.WEEKLY else "days",
        "week": completion(habit, done, week, today).as_dict(),
        "month": completion(habit, done, month, today).as_dict(),
        "overall": completion(habit, done, overall, today).as_dict(),
        "total_completions": len(done),
    }


def day_overview(user, day: date) -> list[dict]:
    """The checklist for a day: every active habit expected on it, with its logged value."""
    habits = [
        h
        for h in Habit.objects.filter(user=user, is_active=True, start_date__lte=day)
        if h.frequency == Habit.Frequency.WEEKLY or is_due(h, day)
    ]
    history = HabitHistory(user, habits)
    entries = {e.habit_id: e for e in HabitEntry.objects.filter(habit__in=habits, date=day)}
    today = user_today(user)
    result = []
    for habit in habits:
        entry = entries.get(habit.id)
        result.append(
            {
                "habit": habit,
                "value": entry.value if entry else Decimal(0),
                "is_completed": bool(entry and entry.is_completed),
                "note": entry.note if entry else "",
                "current_streak": streak(habit, history.done[habit.id], today).current,
            }
        )
    return result


def daily_totals(user, period: DateRange) -> dict[date, Completion]:
    """Per-day kept/expected over all habits, for charts. Weekly-count habits add only the days
    they were done, because no single day is expected of them."""
    habits = list(Habit.objects.filter(user=user, start_date__lte=period.end))
    history = HabitHistory(user, habits)
    today = user_today(user)
    totals = {}
    for day in period.days():
        total = Completion()
        if day <= today:
            for habit in habits:
                kept = day in history.done[habit.id]
                if kept:
                    total.done += 1
                    total.expected += 1
                elif habit.is_active and is_due(habit, day):
                    total.expected += 1
        totals[day] = total
    return totals


def save_goal(goal: Goal) -> Goal:
    """Reaching the target marks a goal achieved; dropping below it reopens the goal."""
    if goal.status != Goal.Status.DROPPED:
        goal.status = Goal.Status.ACHIEVED if goal.current >= goal.target else Goal.Status.ACTIVE
    if goal.status == Goal.Status.ACHIEVED:
        goal.achieved_at = goal.achieved_at or timezone.now()
    else:
        goal.achieved_at = None
    goal.save()
    return goal
