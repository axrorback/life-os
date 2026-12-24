from datetime import date, datetime, timedelta

from django.db import transaction
from django.utils import timezone

from apps.activity.models import Activity
from apps.activity.services import record_event, remove_event
from apps.core.dates import DateRange, month_end, user_today

from .models import RecurringTask, Task

GENERATE_AHEAD = timedelta(days=1)


@transaction.atomic
def set_status(task: Task, status: str, *, completed_at: datetime | None = None) -> Task:
    """The only way a task changes status: keeps completed_at and the timeline consistent.
    ``completed_at`` is for a task that was completed earlier, in another service."""
    was_done = task.status == Task.Status.DONE
    is_done = status == Task.Status.DONE
    task.status = status
    if is_done and not was_done:
        task.completed_at = completed_at or timezone.now()
    elif not is_done:
        task.completed_at = None
    task.save()
    if is_done:
        record_event(
            task.user,
            Activity.Source.TASK,
            f"task:{task.pk}",
            title=task.title,
            type=Activity.Type.TASK,
            occurred_at=task.completed_at,
            project=task.project,
        )
    elif was_done:
        remove_event(task.user, Activity.Source.TASK, f"task:{task.pk}")
    return task


def delete_task(task: Task) -> None:
    """Delete a task together with its entry on the timeline."""
    remove_event(task.user, Activity.Source.TASK, f"task:{task.pk}")
    task.delete()


def occurs_on(rule: RecurringTask, day: date) -> bool:
    if not rule.is_active or day < rule.start_date or (rule.end_date and day > rule.end_date):
        return False
    match rule.frequency:
        case RecurringTask.Frequency.DAILY:
            return True
        case RecurringTask.Frequency.WEEKLY:
            return day.weekday() in rule.weekdays
        case _:
            # The 31st falls on the last day of shorter months.
            return day.day == min(rule.day_of_month, month_end(day).day)


def generate_recurring(user, until: date | None = None) -> int:
    """Create due tasks for today through ``until``. Safe to run any number of times."""
    today = user_today(user)
    window = DateRange(today, max(until or today + GENERATE_AHEAD, today))
    rules = RecurringTask.objects.filter(user=user, is_active=True)
    rows = [
        Task(
            user=user,
            title=rule.title,
            description=rule.description,
            project_id=rule.project_id,
            priority=rule.priority,
            due_date=day,
            due_time=rule.due_time,
            recurrence=rule,
        )
        for rule in rules
        for day in window.days()
        if occurs_on(rule, day)
    ]
    existing = set(
        Task.objects.filter(recurrence__in=rules, due_date__range=(window.start, window.end)).values_list(
            "recurrence_id", "due_date"
        )
    )
    fresh = [row for row in rows if (row.recurrence_id, row.due_date) not in existing]
    Task.objects.bulk_create(fresh, ignore_conflicts=True)
    return len(fresh)
