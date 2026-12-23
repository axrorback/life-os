"""Texts of the daily messages, built from live data. Button data is the contract with the bot,
documented in docs/telegram-flows.md."""

from datetime import date, timedelta

from apps.analytics.services import day_summary
from apps.habits.models import Habit
from apps.planning.services import ensure_plan, get_plan
from apps.tasks.models import Task

MARKS = {"planned": "▫️", "done": "✅", "missed": "❌", "moved": "➡️"}


def plan_lines(plan) -> list[str]:
    lines = []
    for item in plan.items.all():
        when = ""
        if item.start_time:
            when = f"{item.start_time:%H:%M}" + (f"–{item.end_time:%H:%M}" if item.end_time else "") + "  "
        lines.append(f"{MARKS[item.status]} {when}{item.title}")
    for section in plan.sections.all():
        if section.content or section.start_time:
            when = f" ({section.start_time:%H:%M})" if section.start_time else ""
            lines.append(f"• {section.title}{when}: {section.content}".rstrip(": "))
    return lines


def morning(user, today: date):
    plan = ensure_plan(user, today)
    lines = plan_lines(plan) or ["Nothing is planned for today yet."]
    overdue = Task.objects.filter(
        user=user, due_date__lt=today, status__in=[Task.Status.TODO, Task.Status.IN_PROGRESS]
    ).count()
    if overdue:
        lines += ["", f"⚠️ Overdue tasks: {overdue}"]
    buttons = [[{"text": "📋 Open today", "data": "today:show"}, {"text": "✏️ Edit plan", "data": f"plan:open:{today}"}]]
    return "Good morning! Here is your schedule for today.", "\n".join(lines), buttons


def evening(user, today: date):
    tomorrow = today + timedelta(days=1)
    body = "What are your plans for tomorrow? Please enter your schedule."
    existing = get_plan(user, tomorrow)
    if existing and (lines := plan_lines(existing)):
        body += "\n\nAlready planned:\n" + "\n".join(lines)
    return "Good evening! Let's plan tomorrow.", body, [[{"text": "📝 Plan tomorrow", "data": f"plan:open:{tomorrow}"}]]


def _percent(value) -> str:
    return "no data" if value is None else f"{value}%"


def review(user, today: date):
    day = day_summary(user, today)
    lines = [
        f"Plan: {day['plan_done']}/{day['plan_total']} ({_percent(day['plan_rate'])})",
        f"Tasks completed: {day['tasks_completed']}",
        f"Habits: {day['habits_done']}/{day['habits_expected']}",
        f"Prayers: {day['prayers_completed']}/5",
        f"GitHub contributions: {day['contributions']}",
        "",
        "What did you complete, what did you miss, and what should move to tomorrow?",
    ]
    buttons = [[{"text": "🌙 Review my day", "data": f"review:open:{today}"}]]
    return "How did today go?", "\n".join(lines), buttons


def habit_line(row: dict) -> str:
    habit = row["habit"]
    streak = f"Current streak: {row['current_streak']}." if row["current_streak"] else ""
    if habit.tracking == Habit.Tracking.BOOLEAN:
        return streak
    return f"{row['value'].normalize():f} of {habit.target.normalize():f} {habit.unit}. {streak}".strip()
