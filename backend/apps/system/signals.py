"""Connects Celery's lifecycle to ServiceRun and TaskRun."""

import logging

from celery import signals
from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone

from .models import ServiceName, TaskRun
from .services import INSTANCE_ID, register_heartbeat

logger = logging.getLogger(__name__)

# These run every few minutes. Only their failures are worth a row.
QUIET_TASKS = {
    "system.heartbeat",
    "notifications.dispatch_due",
    "notifications.retry_failed",
    "integrations.sync_due",
    "reports.recover_stuck",
}


@signals.worker_ready.connect
def worker_started(**_):
    register_heartbeat(ServiceName.WORKER, INSTANCE_ID, version=settings.APP_VERSION)


@signals.beat_init.connect
def beat_started(**_):
    register_heartbeat(ServiceName.BEAT, INSTANCE_ID, version=settings.APP_VERSION)


def _record(task_id, name, **values):
    try:
        TaskRun.objects.update_or_create(
            task_id=task_id,
            defaults=values,
            create_defaults={"name": name, "started_at": timezone.now(), **values},
        )
    except DatabaseError:
        logger.exception("Could not record the state of task %s", name)


@signals.task_prerun.connect
def task_started(task_id=None, task=None, **_):
    if task.name.startswith("celery.") or task.name in QUIET_TASKS or task.request.is_eager:
        return
    _record(task_id, task.name, status=TaskRun.Status.RUNNING, attempts=task.request.retries + 1)


@signals.task_retry.connect
def task_retrying(sender=None, request=None, reason=None, **_):
    _record(request.id, sender.name, status=TaskRun.Status.RETRYING, error=str(reason)[:4000])


@signals.task_failure.connect
def task_failed(sender=None, task_id=None, exception=None, **_):
    if sender.request.is_eager:
        return
    _record(
        task_id,
        sender.name,
        status=TaskRun.Status.FAILED,
        finished_at=timezone.now(),
        error=f"{type(exception).__name__}: {exception}"[:4000],
    )


@signals.task_success.connect
def task_succeeded(sender=None, **_):
    if sender.name in QUIET_TASKS or sender.request.is_eager:
        return
    _record(sender.request.id, sender.name, status=TaskRun.Status.SUCCEEDED, finished_at=timezone.now(), error="")
