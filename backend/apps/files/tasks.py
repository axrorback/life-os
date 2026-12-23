import logging

from celery import shared_task
from django.db.models import Q
from django.utils import timezone

from apps.notifications.telegram import DeliveryError, RecipientBlocked, Refused

from . import services
from .models import File

logger = logging.getLogger(__name__)
Status = File.Status
RETRIES = 3


@shared_task(name="files.fetch", bind=True, max_retries=RETRIES)
def fetch(self, file_id: str):
    # Claiming with an UPDATE means a redelivered message cannot fetch the same file twice.
    if not File.objects.filter(pk=file_id, status=Status.PENDING).update(
        status=Status.SAVING, started_at=timezone.now()
    ):
        return
    file = File.objects.select_related("user").filter(pk=file_id).first()
    if file is None:
        return  # deleted in this very moment
    try:
        services.fetch_from_telegram(file)
    except Exception as exc:
        if isinstance(exc, DeliveryError):
            error = str(exc)
        else:
            logger.exception("Fetching file %s failed", file_id)
            error = "The server could not store the file."
        again = isinstance(exc, DeliveryError) and not isinstance(exc, Refused) and self.request.retries < RETRIES
        File.objects.filter(pk=file_id).update(
            status=Status.PENDING if again else Status.FAILED, error=error, updated_at=timezone.now()
        )
        if again:
            raise self.retry(exc=exc, countdown=15 * 2**self.request.retries) from exc
    announce.delay(file_id)


@shared_task(name="files.announce", bind=True, max_retries=RETRIES)
def announce(self, file_id: str):
    file = File.objects.select_related("user").filter(pk=file_id, status__in=[Status.READY, Status.FAILED]).first()
    if file is None:
        return
    try:
        services.announce(file)
    except (Refused, RecipientBlocked) as exc:
        logger.info("The status message of %s cannot be changed: %s", file_id, exc)  # it was deleted, for example
    except DeliveryError as exc:
        if self.request.retries < RETRIES:
            raise self.retry(exc=exc, countdown=15 * 2**self.request.retries) from exc
        logger.warning("The status of %s was not delivered: %s", file_id, exc)


@shared_task(name="files.recover_stuck")
def recover_stuck():
    """Requeue files whose worker died or whose message was lost."""
    limit = timezone.now() - services.STUCK_AFTER
    stuck = File.objects.filter(
        Q(status=Status.SAVING, started_at__lt=limit) | Q(status=Status.PENDING, updated_at__lt=limit)
    )
    for pk in list(stuck.values_list("pk", flat=True)):
        File.objects.filter(pk=pk).update(status=Status.PENDING, updated_at=timezone.now())
        fetch.delay(str(pk))
