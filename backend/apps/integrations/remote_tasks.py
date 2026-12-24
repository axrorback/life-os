"""Tasks that live in another service. They are copied one way: MyLife OS never writes there.

The newer change wins. Completing a task here stays completed here, until somebody edits it in the
other service afterwards.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db import transaction
from django.utils import timezone

from apps.core.dates import user_today
from apps.planning.services import add_task, get_plan
from apps.tasks.models import Task, TaskLink
from apps.tasks.services import delete_task, set_status

COMPLETED_HISTORY = timedelta(days=30)
OVERLAP = timedelta(days=2)


@dataclass(frozen=True)
class RemoteTask:
    id: str
    title: str
    updated_at: datetime
    status: str = Task.Status.TODO
    description: str = ""
    url: str = ""
    due_date: date | None = None
    completed_at: datetime | None = None


def completed_since(connection) -> datetime:
    """How far back completed tasks matter. The first sync does not import years of them."""
    if connection.last_synced_at and TaskLink.objects.filter(connection=connection).exists():
        return connection.last_synced_at - OVERLAP
    return timezone.now() - COMPLETED_HISTORY


@transaction.atomic
def apply(connection, remote: Iterable[RemoteTask]) -> int:
    """Bring the copies up to date and return how many are new. ``remote`` must hold every open
    task: one that is missing was deleted there, so its open copy goes too."""
    links = {link.external_id: link for link in TaskLink.objects.filter(connection=connection).select_related("task")}
    created, seen = 0, set()
    for item in remote:
        seen.add(item.id)
        link = links.get(item.id)
        if link is None:
            if item.status in (Task.Status.TODO, Task.Status.IN_PROGRESS) or _recently_completed(item):
                link = TaskLink(user=connection.user, connection=connection, external_id=item.id)
                _copy(item, link, Task(user=connection.user))
                created += 1
        elif link.task and item.updated_at > link.remote_updated_at:
            _copy(item, link, link.task)
    for external_id, link in links.items():
        if external_id not in seen and link.task and link.task.status in (Task.Status.TODO, Task.Status.IN_PROGRESS):
            delete_task(link.task)
            link.delete()
    return created


def _recently_completed(item: RemoteTask) -> bool:
    return item.status == Task.Status.DONE and (item.completed_at or item.updated_at) > (
        timezone.now() - COMPLETED_HISTORY
    )


def _copy(item: RemoteTask, link: TaskLink, task: Task) -> None:
    task.title, task.description, task.due_date = item.title[:200], item.description[:5000], item.due_date
    completed_at = item.completed_at or item.updated_at
    link.task = set_status(task, item.status, completed_at=completed_at)
    link.url, link.remote_updated_at = item.url[:1000], item.updated_at
    link.save()
    _put_in_plan(task)


def _put_in_plan(task: Task) -> None:
    """A new plan collects its tasks by itself. One that already exists needs the late arrival."""
    is_open = task.status in (Task.Status.TODO, Task.Status.IN_PROGRESS)
    if is_open and task.due_date and task.due_date >= user_today(task.user):
        plan = get_plan(task.user, task.due_date)
        if plan:
            add_task(plan, task)


def delete_collected(connection) -> None:
    for task in Task.objects.filter(link__connection=connection).select_related("user"):
        delete_task(task)
