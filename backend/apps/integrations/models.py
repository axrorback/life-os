from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.fields import EncryptedTextField
from apps.core.models import OwnedModel


class Connection(OwnedModel):
    """An external account. Provider-specific behaviour lives in providers/, not here."""

    class Status(models.TextChoices):
        CONNECTED = "connected"
        ERROR = "error", "Last sync failed"
        NEEDS_REAUTH = "needs_reauth", "Access was revoked or expired"

    provider = models.CharField(max_length=20)
    status = models.CharField(max_length=12, choices=Status, default=Status.CONNECTED)
    account_id = models.CharField(max_length=255)
    account_name = models.CharField(max_length=255, blank=True)
    account_url = models.URLField(blank=True)
    access_token = EncryptedTextField(blank=True)
    refresh_token = EncryptedTextField(blank=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    scopes = ArrayField(models.CharField(max_length=200), default=list, blank=True)
    config = models.JSONField(default=dict, blank=True, help_text="Non-secret provider settings.")
    auto_sync = models.BooleanField(default=True)
    sync_interval_minutes = models.PositiveIntegerField(
        default=60, validators=[MinValueValidator(15), MaxValueValidator(1440)]
    )
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ["provider"]
        constraints = [models.UniqueConstraint(fields=["user", "provider"], name="uniq_connection_per_provider")]

    def __str__(self):
        return f"{self.provider}: {self.account_name}"


class OAuthState(OwnedModel):
    """One pending OAuth authorization. Single use and short lived."""

    provider = models.CharField(max_length=20)
    state_hash = models.CharField(max_length=64, unique=True)
    code_verifier = EncryptedTextField()
    permissions = ArrayField(models.CharField(max_length=40), default=list)
    expires_at = models.DateTimeField()


class SyncRun(OwnedModel):
    """History of synchronisations. Failures stay visible here instead of being dropped."""

    class Status(models.TextChoices):
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        PARTIAL = "partial", "Some parts failed"
        FAILED = "failed"

    class Trigger(models.TextChoices):
        MANUAL = "manual"
        AUTOMATIC = "automatic"
        CONNECT = "connect", "First sync"

    connection = models.ForeignKey(Connection, on_delete=models.CASCADE, related_name="runs")
    trigger = models.CharField(max_length=10, choices=Trigger)
    status = models.CharField(max_length=10, choices=Status, default=Status.RUNNING)
    finished_at = models.DateTimeField(null=True, blank=True)
    result = models.JSONField(default=dict, blank=True, help_text="New records per data type.")
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["connection", "-created_at"])]


class ImportBatch(OwnedModel):
    """An activity file the user exported and uploaded, such as a Google Takeout archive."""

    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        COMPLETED = "completed"
        FAILED = "failed"

    file = models.FileField(upload_to="imports/")
    original_name = models.CharField(max_length=255)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    found = models.PositiveIntegerField(default=0)
    created = models.PositiveIntegerField(default=0)
    skipped = models.PositiveIntegerField(default=0, help_text="Records without a usable title or time.")
    error = models.TextField(blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "import batches"
