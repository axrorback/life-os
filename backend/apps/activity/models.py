from datetime import timedelta

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models

from apps.core.models import OwnedModel


class Activity(OwnedModel):
    """One entry on the unified timeline."""

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        GITHUB = "github", "GitHub"
        CALENDAR = "google_calendar", "Google Calendar"
        GMAIL = "gmail", "Gmail"
        EMAIL = "email", "Email (IMAP)"
        SEARCH = "google_search", "Google Search import"
        BROWSER = "browser", "Browser history import"
        EXTENSION = "browser_extension", "Browser extension"
        WAKATIME = "wakatime", "WakaTime"
        NOTION = "notion", "Notion"
        WEBHOOK = "webhook", "Webhook"
        TASK = "task", "Tasks"
        HABIT = "habit", "Habits"
        PROJECT = "project", "Projects"
        TELEGRAM = "telegram", "Telegram bot"

    class Type(models.TextChoices):
        GENERAL = "general"
        WORK = "work"
        STUDY = "study"
        MEETING = "meeting"
        COMMIT = "commit"
        PULL_REQUEST = "pull_request"
        ISSUE = "issue"
        EMAIL = "email"
        SEARCH = "search"
        PAGE_VISIT = "page_visit"
        CODING = "coding"
        DOCUMENT = "document"
        TASK = "task"
        HABIT = "habit"
        NOTE = "note"

    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    type = models.CharField(max_length=20, choices=Type, default=Type.GENERAL)
    source = models.CharField(max_length=20, choices=Source, default=Source.MANUAL)
    is_automatic = models.BooleanField(default=False, help_text="Collected by a sync or import, not typed in.")
    occurred_at = models.DateTimeField()
    duration = models.DurationField(null=True, blank=True, help_text="Only when it was really measured.")
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, on_delete=models.SET_NULL, related_name="activities"
    )
    category = models.CharField(max_length=60, blank=True)
    tags = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    external_id = models.CharField(max_length=255, blank=True)
    connections = models.ManyToManyField(
        "integrations.Connection",
        blank=True,
        related_name="+",
        help_text="Every account that reported it. A meeting or commit seen by two accounts is one activity.",
    )

    class Meta:
        ordering = ["-occurred_at", "-created_at"]
        verbose_name_plural = "activities"
        indexes = [
            models.Index(fields=["user", "-occurred_at"]),
            models.Index(fields=["user", "source", "-occurred_at"]),
            models.Index(fields=["project", "-occurred_at"]),
            GinIndex(fields=["tags"], name="activity_tags_gin"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "source", "external_id"],
                condition=~models.Q(external_id=""),
                name="uniq_activity_external",
            ),
            models.CheckConstraint(
                condition=models.Q(duration__isnull=True) | models.Q(duration__gte=timedelta(0)),
                name="activity_duration_positive",
            ),
        ]

    def __str__(self):
        return self.title
