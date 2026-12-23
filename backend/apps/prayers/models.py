from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import BaseModel, OwnedModel


class Prayer(models.TextChoices):
    BOMDOD = "bomdod", "Bomdod"
    PESHIN = "peshin", "Peshin"
    ASR = "asr", "Asr"
    SHOM = "shom", "Shom"
    XUFTON = "xufton", "Xufton"


class PrayerSettings(BaseModel):
    """Where prayer times come from. New sources plug in through times.SOURCES."""

    class Source(models.TextChoices):
        CALCULATED = "calculated", "Calculated from coordinates"
        MANUAL = "manual", "Fixed times entered by hand"

    class AsrMethod(models.IntegerChoices):
        STANDARD = 1, "Shafi'i, Maliki, Hanbali"
        HANAFI = 2, "Hanafi"

    user = models.OneToOneField("accounts.User", on_delete=models.CASCADE, related_name="prayer_settings")
    source = models.CharField(max_length=12, choices=Source, default=Source.CALCULATED)
    location_name = models.CharField(max_length=80, blank=True, default="Tashkent")
    latitude = models.FloatField(default=41.2995, validators=[MinValueValidator(-65), MaxValueValidator(65)])
    longitude = models.FloatField(default=69.2401, validators=[MinValueValidator(-180), MaxValueValidator(180)])
    fajr_angle = models.FloatField(default=15, validators=[MinValueValidator(9), MaxValueValidator(21)])
    isha_angle = models.FloatField(default=15, validators=[MinValueValidator(9), MaxValueValidator(21)])
    asr_method = models.PositiveSmallIntegerField(choices=AsrMethod, default=AsrMethod.HANAFI)
    offsets = models.JSONField(default=dict, blank=True, help_text="Minutes added per prayer, e.g. {'shom': 3}.")
    manual_times = models.JSONField(default=dict, blank=True, help_text="HH:MM per prayer, plus 'sunrise'.")


class PrayerRecord(OwnedModel):
    """Exists only because the user explicitly confirmed something about this prayer."""

    class Status(models.TextChoices):
        COMPLETED = "completed"
        MISSED = "missed"

    class Timeliness(models.TextChoices):
        ON_TIME = "on_time", "On time"
        LATE = "late", "Late"

    prayer = models.CharField(max_length=8, choices=Prayer)
    date = models.DateField()
    status = models.CharField(max_length=10, choices=Status)
    scheduled_at = models.DateTimeField(null=True, blank=True, help_text="Prayer time that applied.")
    completed_at = models.DateTimeField(null=True, blank=True)
    timeliness = models.CharField(max_length=8, choices=Timeliness, blank=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date", "prayer"]
        constraints = [
            models.UniqueConstraint(fields=["user", "prayer", "date"], name="uniq_prayer_per_day"),
            models.CheckConstraint(
                condition=models.Q(status="completed", completed_at__isnull=False)
                | models.Q(status="missed", completed_at__isnull=True, timeliness=""),
                name="prayer_completed_at_matches_status",
            ),
        ]
        indexes = [models.Index(fields=["user", "date"])]


class QazoEntry(OwnedModel):
    """Ledger of owed prayers. The balance is always a sum and never a stored number."""

    class Kind(models.TextChoices):
        OWED = "owed", "Owed"
        COMPLETED = "completed", "Made up"

    prayer = models.CharField(max_length=8, choices=Prayer)
    kind = models.CharField(max_length=10, choices=Kind)
    count = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(100_000)])
    date = models.DateField()
    note = models.CharField(max_length=300, blank=True)
    record = models.OneToOneField(
        PrayerRecord,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="qazo",
        help_text="Set when the debt comes from a prayer marked as missed.",
    )

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name_plural = "qazo entries"
        indexes = [models.Index(fields=["user", "prayer", "kind"])]
