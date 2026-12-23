from django.db import models


class ServiceName(models.TextChoices):
    API = "django-api", "Django API"
    BOT = "telegram-bot", "Telegram bot"
    WORKER = "celery-worker", "Celery worker"
    BEAT = "celery-beat", "Celery beat"


class ServiceRun(models.Model):
    """One continuous run of a service, from process start to its last heartbeat.

    The rows survive restarts, so they answer both "how long has it been up?" and "when was it
    first deployed?".
    """

    service = models.CharField(max_length=20, choices=ServiceName)
    instance_id = models.CharField(max_length=64)
    version = models.CharField(max_length=64, blank=True)
    started_at = models.DateTimeField()
    last_seen_at = models.DateTimeField()

    class Meta:
        ordering = ["-started_at"]
        constraints = [models.UniqueConstraint(fields=["service", "instance_id"], name="uniq_service_instance")]
        indexes = [models.Index(fields=["service", "-started_at"])]


class TaskRun(models.Model):
    """Execution log of Celery tasks."""

    class Status(models.TextChoices):
        RUNNING = "running"
        RETRYING = "retrying"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    task_id = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    status = models.CharField(max_length=10, choices=Status, default=Status.RUNNING)
    attempts = models.PositiveSmallIntegerField(default=1)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["name", "-started_at"]), models.Index(fields=["status", "-started_at"])]
