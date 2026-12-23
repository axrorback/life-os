from django.conf import settings
from django.db import models

from apps.core.models import BaseModel, OwnedModel


class Report(OwnedModel):
    class Type(models.TextChoices):
        DAILY = "daily"
        WEEKLY = "weekly"
        MONTHLY = "monthly"
        YEARLY = "yearly"
        CUSTOM = "custom"

    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        COMPLETED = "completed"
        FAILED = "failed"

    type = models.CharField(max_length=8, choices=Type)
    start = models.DateField()
    end = models.DateField()
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    is_automatic = models.BooleanField(default=False)
    filename = models.CharField(max_length=120, blank=True)
    size = models.PositiveIntegerField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    generated_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "type", "start"], condition=models.Q(is_automatic=True), name="uniq_automatic_report"
            ),
            models.CheckConstraint(condition=models.Q(end__gte=models.F("start")), name="report_range_valid"),
        ]


class ReportSchedule(BaseModel):
    """Which reports are made automatically once their period is over."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="report_schedule")
    daily = models.BooleanField(default=False)
    weekly = models.BooleanField(default=True)
    monthly = models.BooleanField(default=True)
    yearly = models.BooleanField(default=True)
