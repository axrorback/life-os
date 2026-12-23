from decimal import Decimal

from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import BaseModel, OwnedModel


class Habit(OwnedModel):
    class Tracking(models.TextChoices):
        BOOLEAN = "boolean", "Done / not done"
        NUMERIC = "numeric", "Quantity"
        DURATION = "duration", "Minutes"
        CUSTOM = "custom", "Custom unit"

    class Frequency(models.TextChoices):
        DAILY = "daily", "Every day"
        WEEKDAYS = "weekdays", "Chosen weekdays"
        WEEKLY = "weekly", "Some times per week"

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=60, blank=True)
    tracking = models.CharField(max_length=10, choices=Tracking, default=Tracking.BOOLEAN)
    unit = models.CharField(max_length=20, blank=True)
    target = models.DecimalField(
        max_digits=9, decimal_places=2, default=1, validators=[MinValueValidator(Decimal("0.01"))]
    )
    frequency = models.CharField(max_length=10, choices=Frequency, default=Frequency.DAILY)
    weekdays = ArrayField(models.PositiveSmallIntegerField(), default=list, blank=True, help_text="0 is Monday.")
    times_per_week = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(7)]
    )
    reminder_time = models.TimeField(null=True, blank=True)
    start_date = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_active", "name"]

    def __str__(self):
        return self.name


class HabitEntry(BaseModel):
    habit = models.ForeignKey(Habit, on_delete=models.CASCADE, related_name="entries")
    date = models.DateField()
    value = models.DecimalField(max_digits=9, decimal_places=2, validators=[MinValueValidator(0)])
    is_completed = models.BooleanField(
        default=False, help_text="Whether the value met the target that applied when it was logged."
    )
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "habit entries"
        constraints = [models.UniqueConstraint(fields=["habit", "date"], name="uniq_habit_entry_per_day")]
        indexes = [models.Index(fields=["date", "is_completed"])]


class Goal(OwnedModel):
    class Status(models.TextChoices):
        ACTIVE = "active"
        ACHIEVED = "achieved"
        DROPPED = "dropped"

    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=60, blank=True)
    unit = models.CharField(max_length=20, blank=True)
    target = models.DecimalField(
        max_digits=11, decimal_places=2, default=1, validators=[MinValueValidator(Decimal("0.01"))]
    )
    current = models.DecimalField(max_digits=11, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    target_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)
    achieved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", models.F("target_date").asc(nulls_last=True), "title"]

    def __str__(self):
        return self.title
