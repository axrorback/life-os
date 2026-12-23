from datetime import timedelta

from celery import shared_task
from django.core.management import call_command
from django.utils import timezone

from .models import ServiceName, TaskRun
from .services import prune_history, touch_latest


@shared_task(name="system.heartbeat", expires=55)
def heartbeat():
    """Beat scheduled this and a worker ran it, so both are alive."""
    touch_latest(ServiceName.WORKER)
    touch_latest(ServiceName.BEAT)


@shared_task(name="system.housekeeping")
def housekeeping():
    TaskRun.objects.filter(started_at__lt=timezone.now() - timedelta(days=30)).delete()
    prune_history()
    call_command("flushexpiredtokens")
