from datetime import time

from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models

from apps.core.models import BaseModel, OwnedModel


class NotificationPreference(BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preference"
    )
    morning_enabled = models.BooleanField(default=True)
    morning_time = models.TimeField(default=time(7, 0))
    evening_enabled = models.BooleanField(default=True)
    evening_time = models.TimeField(default=time(21, 0))
    review_enabled = models.BooleanField(default=True)
    review_time = models.TimeField(default=time(22, 0))
    habits_enabled = models.BooleanField(default=True)
    prayers_enabled = models.BooleanField(default=False)
    prayer_minutes_before = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(60)])
    backups_enabled = models.BooleanField(default=True)
    reports_enabled = models.BooleanField(default=True)
    integrations_enabled = models.BooleanField(default=True)


class Notification(OwnedModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        SENT = "sent"
        FAILED = "failed"
        SKIPPED = "skipped", "No Telegram account linked"

    kind = models.CharField(max_length=30)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    buttons = models.JSONField(default=list, blank=True, help_text="Rows of {text, data} for the bot.")
    dedupe_key = models.CharField(max_length=120)
    status = models.CharField(max_length=8, choices=Status, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "dedupe_key"], name="uniq_notification_dedupe")]
        indexes = [models.Index(fields=["user", "-created_at"]), models.Index(fields=["status", "created_at"])]
