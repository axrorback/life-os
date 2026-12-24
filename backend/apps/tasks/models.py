from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import OwnedModel


class Priority(models.IntegerChoices):
    LOW = 1, "Low"
    MEDIUM = 2, "Medium"
    HIGH = 3, "High"
    URGENT = 4, "Urgent"


class RecurringTask(OwnedModel):
    """A rule that creates one Task per matching day."""

    class Frequency(models.TextChoices):
        DAILY = "daily"
        WEEKLY = "weekly", "Chosen weekdays"
        MONTHLY = "monthly"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    priority = models.PositiveSmallIntegerField(choices=Priority, default=Priority.MEDIUM)
    frequency = models.CharField(max_length=10, choices=Frequency, default=Frequency.DAILY)
    weekdays = ArrayField(models.PositiveSmallIntegerField(), default=list, blank=True, help_text="0 is Monday.")
    day_of_month = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(31)]
    )
    due_time = models.TimeField(null=True, blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["title"]

    def __str__(self):
        return self.title


class Task(OwnedModel):
    class Status(models.TextChoices):
        TODO = "todo"
        IN_PROGRESS = "in_progress"
        DONE = "done"
        CANCELLED = "cancelled"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    project = models.ForeignKey(
        "projects.Project", null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks"
    )
    status = models.CharField(max_length=12, choices=Status, default=Status.TODO)
    priority = models.PositiveSmallIntegerField(choices=Priority, default=Priority.MEDIUM)
    due_date = models.DateField(null=True, blank=True)
    due_time = models.TimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    recurrence = models.ForeignKey(
        RecurringTask, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks"
    )

    class Meta:
        ordering = [models.F("due_date").asc(nulls_last=True), "-priority", "created_at"]
        indexes = [
            models.Index(fields=["user", "status", "due_date"]),
            models.Index(fields=["user", "completed_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["recurrence", "due_date"],
                condition=models.Q(recurrence__isnull=False),
                name="uniq_recurring_task_per_day",
            ),
            models.CheckConstraint(
                condition=models.Q(status="done", completed_at__isnull=False)
                | (~models.Q(status="done") & models.Q(completed_at__isnull=True)),
                name="task_completed_at_matches_status",
            ),
        ]

    def __str__(self):
        return self.title


class TaskLink(OwnedModel):
    """Where an imported task comes from. ``task`` is null once you deleted it here, which is how the
    next sync knows not to bring it back."""

    connection = models.ForeignKey("integrations.Connection", on_delete=models.CASCADE, related_name="+")
    external_id = models.CharField(max_length=255)
    url = models.URLField(max_length=1000, blank=True)
    remote_updated_at = models.DateTimeField()
    task = models.OneToOneField(Task, null=True, on_delete=models.SET_NULL, related_name="link")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["connection", "external_id"], name="uniq_task_link")]
