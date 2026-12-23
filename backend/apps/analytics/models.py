from django.db import models

from apps.core.models import OwnedModel


class DailySnapshot(OwnedModel):
    """How a finished day closed, stored each night.

    Charts are always computed from the source tables. The snapshot keeps the summary the user saw
    at the time, which later edits to habits or tasks would otherwise change.
    """

    date = models.DateField()
    metrics = models.JSONField()
    productivity = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["user", "date"], name="uniq_daily_snapshot")]
