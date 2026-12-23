from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import BaseModel, OwnedModel
from apps.tasks.models import Priority


class Plan(OwnedModel):
    class Kind(models.TextChoices):
        DAILY = "daily"
        WEEKLY = "weekly"

    kind = models.CharField(max_length=6, choices=Kind, default=Kind.DAILY)
    date = models.DateField(help_text="The day, or the Monday of the week.")
    # Evening review
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)
    rating = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["user", "kind", "date"], name="uniq_plan_per_period")]


class PlanSection(BaseModel):
    """A free-form block of a plan. All of them are optional, renamable and reorderable."""

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="sections")
    key = models.CharField(max_length=40, blank=True, help_text="Set for built-in sections.")
    title = models.CharField(max_length=80)
    content = models.TextField(blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "created_at"]


class PlanItem(BaseModel):
    """Something to do, optionally in a time block, optionally backed by a Task."""

    class Status(models.TextChoices):
        PLANNED = "planned"
        DONE = "done"
        MISSED = "missed"
        MOVED = "moved"

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="items")
    section = models.ForeignKey(PlanSection, null=True, blank=True, on_delete=models.SET_NULL, related_name="items")
    task = models.ForeignKey("tasks.Task", null=True, blank=True, on_delete=models.SET_NULL, related_name="plan_items")
    title = models.CharField(max_length=200)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    priority = models.PositiveSmallIntegerField(choices=Priority, default=Priority.MEDIUM)
    status = models.CharField(max_length=8, choices=Status, default=Status.PLANNED)
    completed_at = models.DateTimeField(null=True, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = [models.F("start_time").asc(nulls_last=True), "position", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["plan", "task"], condition=models.Q(task__isnull=False), name="uniq_task_per_plan"
            )
        ]


class PlanTemplate(OwnedModel):
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=6, choices=Plan.Kind, default=Plan.Kind.DAILY)
    sections = models.JSONField(default=list, help_text="Section titles, contents and times.")
    items = models.JSONField(default=list, help_text="Item titles, times and priorities.")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="uniq_template_name")]
