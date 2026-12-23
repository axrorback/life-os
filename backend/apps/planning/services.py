from datetime import date, timedelta

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.core.dates import week_start
from apps.core.exceptions import DomainError
from apps.tasks import services as task_services
from apps.tasks.models import Task

from .models import Plan, PlanItem, PlanSection, PlanTemplate

Status = PlanItem.Status

# Suggestions offered by the web app and the bot. None of them is mandatory.
DEFAULT_SECTIONS = [
    ("wake_up", "Wake-up time"),
    ("morning_routine", "Morning routine"),
    ("morning_priorities", "Morning priorities"),
    ("work", "Work schedule"),
    ("university", "University schedule"),
    ("learning", "Learning schedule"),
    ("lunch", "Lunch plans"),
    ("afternoon", "Afternoon activities"),
    ("evening", "Evening activities"),
    ("prayers", "Prayer reminders"),
    ("projects", "Project tasks"),
    ("goals", "Personal goals"),
    ("sleep", "Sleep time"),
    ("notes", "Additional notes"),
]


def get_plan(user, day: date, kind: str = Plan.Kind.DAILY) -> Plan | None:
    day = week_start(day) if kind == Plan.Kind.WEEKLY else day
    return Plan.objects.filter(user=user, kind=kind, date=day).first()


@transaction.atomic
def ensure_plan(user, day: date, kind: str = Plan.Kind.DAILY) -> Plan:
    """The plan for a day or week, created on first use. A new daily plan starts with the open
    tasks that are due on that day, including recurring ones."""
    day = week_start(day) if kind == Plan.Kind.WEEKLY else day
    plan, created = Plan.objects.get_or_create(user=user, kind=kind, date=day)
    if created and kind == Plan.Kind.DAILY:
        if day <= timezone.localdate() + timedelta(days=60):
            task_services.generate_recurring(user, day)
        due = Task.objects.filter(user=user, due_date=day, status__in=[Task.Status.TODO, Task.Status.IN_PROGRESS])
        for task in due:
            add_task(plan, task)
    return plan


def next_position(queryset) -> int:
    highest = queryset.aggregate(top=Max("position"))["top"]
    return 0 if highest is None else highest + 1


def add_task(plan: Plan, task: Task) -> PlanItem:
    item, _ = PlanItem.objects.get_or_create(
        plan=plan,
        task=task,
        defaults={
            "title": task.title,
            "priority": task.priority,
            "start_time": task.due_time,
            "position": next_position(plan.items),
        },
    )
    return item


@transaction.atomic
def set_item_status(item: PlanItem, status: str) -> PlanItem:
    """Completing an item completes its task, and reopening it reopens the task."""
    if status == Status.MOVED:
        raise DomainError("Use the move action to move an item.", "use_move")
    item.status = status
    item.completed_at = timezone.now() if status == Status.DONE else None
    item.save()
    if item.task_id:
        if status == Status.DONE:
            task_services.set_status(item.task, Task.Status.DONE)
        elif item.task.status == Task.Status.DONE:
            task_services.set_status(item.task, Task.Status.TODO)
    return item


def sync_from_task(task: Task) -> None:
    """Keep plan items in step when their task is changed elsewhere."""
    if task.status == Task.Status.DONE:
        task.plan_items.filter(status__in=[Status.PLANNED, Status.MISSED]).update(
            status=Status.DONE, completed_at=task.completed_at
        )
    else:
        task.plan_items.filter(status=Status.DONE).update(status=Status.PLANNED, completed_at=None)


@transaction.atomic
def move_item(item: PlanItem, to: date | None = None) -> PlanItem:
    """Carry an unfinished item to another day (by default the next one). The original stays as
    "moved", so the day's performance remains truthful."""
    if item.status in (Status.DONE, Status.MOVED):
        raise DomainError("Only unfinished items can be moved.", "not_movable")
    source = item.plan
    step = timedelta(days=7 if source.kind == Plan.Kind.WEEKLY else 1)
    target_day = to or source.date + step
    target = ensure_plan(source.user, target_day, source.kind)
    if target.pk == source.pk:
        raise DomainError("The item is already on this day.", "same_day")
    if item.task_id:
        if source.kind == Plan.Kind.DAILY and item.task.recurrence_id is None:
            item.task.due_date = target_day
            item.task.save(update_fields=["due_date", "updated_at"])
        moved = add_task(target, item.task)
    else:
        moved = PlanItem.objects.create(
            plan=target,
            title=item.title,
            start_time=item.start_time,
            end_time=item.end_time,
            priority=item.priority,
            position=next_position(target.items),
        )
    item.status = Status.MOVED
    item.save(update_fields=["status", "updated_at"])
    return moved


@transaction.atomic
def reorder(queryset, ids: list) -> None:
    rows = {row.pk: row for row in queryset}
    if set(rows) != set(ids) or len(ids) != len(rows):
        raise DomainError("Send every id exactly once.", "invalid_order")
    for position, pk in enumerate(ids):
        rows[pk].position = position
    queryset.model.objects.bulk_update(rows.values(), ["position"])


@transaction.atomic
def review(plan: Plan, *, note: str | None = None, rating: int | None = None, close_open_items: bool = True) -> Plan:
    if close_open_items:
        plan.items.filter(status=Status.PLANNED).update(status=Status.MISSED)
    if note is not None:
        plan.review_note = note
    if rating is not None:
        plan.rating = rating
    plan.reviewed_at = timezone.now()
    plan.save()
    return plan


def performance(plan: Plan) -> dict:
    """Planned versus done. Moved items count as planned but not done."""
    items = list(plan.items.all())
    counts = {status: sum(item.status == status for item in items) for status in Status.values}
    return {
        "planned": len(items),
        **{key: counts[key] for key in ("done", "missed", "moved")},
        "open": counts[Status.PLANNED],
        "rate": round(100 * counts[Status.DONE] / len(items)) if items else None,
    }


def _time(value) -> str | None:
    return value.strftime("%H:%M") if value else None


def save_as_template(plan: Plan, name: str) -> PlanTemplate:
    template, _ = PlanTemplate.objects.update_or_create(
        user=plan.user,
        name=name,
        defaults={
            "kind": plan.kind,
            "sections": [
                {
                    "key": s.key,
                    "title": s.title,
                    "content": s.content,
                    "start_time": _time(s.start_time),
                    "end_time": _time(s.end_time),
                }
                for s in plan.sections.all()
            ],
            "items": [
                {
                    "title": i.title,
                    "start_time": _time(i.start_time),
                    "end_time": _time(i.end_time),
                    "priority": i.priority,
                }
                for i in plan.items.exclude(task__recurrence__isnull=False)
            ],
        },
    )
    return template


@transaction.atomic
def apply_template(plan: Plan, template: PlanTemplate) -> Plan:
    """Add the template's sections and items to a plan, without touching what is already there."""
    titles = set(plan.sections.values_list("title", flat=True))
    position = next_position(plan.sections)
    PlanSection.objects.bulk_create(
        PlanSection(plan=plan, position=position + i, **section)
        for i, section in enumerate(s for s in template.sections if s["title"] not in titles)
    )
    titles = set(plan.items.values_list("title", flat=True))
    position = next_position(plan.items)
    PlanItem.objects.bulk_create(
        PlanItem(plan=plan, position=position + i, **item)
        for i, item in enumerate(i for i in template.items if i["title"] not in titles)
    )
    return plan
