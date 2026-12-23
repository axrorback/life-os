from celery import shared_task

from apps.accounts.models import User

from .services import snapshot_missing


@shared_task(name="analytics.snapshot_days")
def snapshot_days():
    for user in User.objects.filter(is_active=True):
        snapshot_missing(user)
