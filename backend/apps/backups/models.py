from django.db import models

from apps.core.models import BaseModel


class Backup(BaseModel):
    class Status(models.TextChoices):
        RUNNING = "running"
        COMPLETED = "completed"
        FAILED = "failed"

    class Offsite(models.TextChoices):
        DISABLED = "disabled", "Not configured"
        UPLOADED = "uploaded"
        FAILED = "failed"

    class Trigger(models.TextChoices):
        SCHEDULED = "scheduled"
        MANUAL = "manual"
        PRE_RESTORE = "pre_restore", "Before a restore"

    filename = models.CharField(max_length=120, unique=True)
    trigger = models.CharField(max_length=12, choices=Trigger, default=Trigger.SCHEDULED)
    status = models.CharField(max_length=10, choices=Status, default=Status.RUNNING)
    size = models.PositiveBigIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    offsite = models.CharField(max_length=10, choices=Offsite, default=Offsite.DISABLED)
    error = models.TextField(blank=True)
    file_deleted_at = models.DateTimeField(null=True, blank=True, help_text="Removed by the retention policy.")

    class Meta:
        ordering = ["-created_at"]
