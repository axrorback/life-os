import logging

from celery import shared_task
from django.utils import timezone

from apps.notifications.services import notify

from .importers import ImportFormatError, run_import
from .models import Connection, ImportBatch, SyncRun
from .providers import get_provider
from .services import begin_run, check_health, due_connections, run_sync

logger = logging.getLogger(__name__)


def _tell_user_to_reconnect(connection: Connection) -> None:
    name = get_provider(connection.provider).name
    notify(
        connection.user,
        "integration_problem",
        f"{name} needs to be reconnected",
        "The stored access no longer works, so new activity is not being collected. "
        "Open Integrations in the web app to reconnect.",
        dedupe_key=f"reauth:{connection.pk}:{timezone.localdate()}",
    )


@shared_task(name="integrations.run_sync")
def run_sync_task(run_id: str):
    run = SyncRun.objects.select_related("connection__user").filter(pk=run_id).first()
    if run is None or run.status != SyncRun.Status.RUNNING:
        return  # disconnected meanwhile, or a redelivered message
    run_sync(run)
    run.connection.refresh_from_db()
    if run.connection.status == Connection.Status.NEEDS_REAUTH:
        _tell_user_to_reconnect(run.connection)


@shared_task(name="integrations.sync_due")
def sync_due():
    for connection in due_connections():
        run = begin_run(connection, SyncRun.Trigger.AUTOMATIC)
        if run:
            run_sync_task.delay(str(run.pk))


@shared_task(name="integrations.health_check")
def health_check():
    for connection in Connection.objects.exclude(status=Connection.Status.NEEDS_REAUTH).select_related("user"):
        if not check_health(connection):
            connection.refresh_from_db()
            if connection.status == Connection.Status.NEEDS_REAUTH:
                _tell_user_to_reconnect(connection)


@shared_task(name="integrations.process_import")
def process_import(batch_id: str):
    claimed = ImportBatch.objects.filter(
        pk=batch_id, status__in=[ImportBatch.Status.PENDING, ImportBatch.Status.PROCESSING]
    ).update(status=ImportBatch.Status.PROCESSING)
    if not claimed:
        return
    batch = ImportBatch.objects.select_related("user").get(pk=batch_id)
    batch.found = batch.created = batch.skipped = 0
    try:
        run_import(batch)
        batch.status = ImportBatch.Status.COMPLETED
    except ImportFormatError as exc:
        batch.status, batch.error = ImportBatch.Status.FAILED, str(exc)
    except Exception as exc:
        logger.exception("Import %s failed", batch_id)
        batch.status, batch.error = ImportBatch.Status.FAILED, f"Unexpected {type(exc).__name__}."
    batch.finished_at = timezone.now()
    batch.file.delete(save=False)  # the raw export is not kept once it has been read
    batch.save()
