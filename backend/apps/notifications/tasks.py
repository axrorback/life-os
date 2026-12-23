import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.accounts.models import User

from .models import Notification
from .services import MAX_ATTEMPTS, deliver_now, dispatch_for

logger = logging.getLogger(__name__)


@shared_task(name="notifications.deliver")
def deliver(notification_id: str):
    notification = Notification.objects.select_related("user").filter(pk=notification_id).first()
    if notification and notification.status in (Notification.Status.PENDING, Notification.Status.FAILED):
        deliver_now(notification)


@shared_task(name="notifications.dispatch_due", expires=55)
def dispatch_due():
    for user in User.objects.filter(is_active=True):
        try:
            dispatch_for(user)
        except Exception:  # one user's bad data must not silence everyone else
            logger.exception("Dispatching reminders for user %s failed", user.pk)


@shared_task(name="notifications.retry_failed", expires=240)
def retry_failed():
    """Also picks up notifications whose first delivery task was lost."""
    now = timezone.now()
    waiting = Notification.objects.filter(
        status__in=[Notification.Status.FAILED, Notification.Status.PENDING],
        attempts__lt=MAX_ATTEMPTS,
        created_at__gt=now - timedelta(hours=6),
        updated_at__lt=now - timedelta(minutes=2),
    )
    for pk in waiting.values_list("pk", flat=True):
        deliver.delay(str(pk))
