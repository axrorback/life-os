from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.tasks.models import Task

from .services import sync_from_task


@receiver(post_save, sender=Task)
def task_saved(instance, created, **_):
    if not created:
        sync_from_task(instance)
