from django.db import models
from django.db.models.functions import Lower

from apps.core.models import OwnedModel


class Folder(OwnedModel):
    """Folders are one level deep, so that choosing one in Telegram stays a single tap."""

    name = models.CharField(max_length=80)

    class Meta:
        ordering = [Lower("name")]
        constraints = [models.UniqueConstraint("user", Lower("name"), name="uniq_folder_name")]

    def __str__(self):
        return self.name


class File(OwnedModel):
    """A stored file. The bytes are on disk under MEDIA_ROOT, everything else is here."""

    class Kind(models.TextChoices):
        PHOTO = "photo"
        VIDEO = "video"
        AUDIO = "audio"
        DOCUMENT = "document"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting to be fetched from Telegram"
        SAVING = "saving", "Being fetched from Telegram"
        READY = "ready"
        FAILED = "failed"

    class Source(models.TextChoices):
        WEB = "web"
        TELEGRAM = "telegram"

    class TelegramType(models.TextChoices):
        """How Telegram sent it. A file id can only be sent back with the matching method."""

        PHOTO = "photo"
        VIDEO = "video"
        ANIMATION = "animation"
        VIDEO_NOTE = "video_note"
        AUDIO = "audio"
        VOICE = "voice"
        STICKER = "sticker"
        DOCUMENT = "document"

    folder = models.ForeignKey(Folder, null=True, blank=True, on_delete=models.SET_NULL, related_name="files")
    name = models.CharField(max_length=255)
    note = models.TextField(blank=True, max_length=4096)
    kind = models.CharField(max_length=8, choices=Kind)
    content_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField(null=True, blank=True)
    status = models.CharField(max_length=7, choices=Status, default=Status.PENDING)
    error = models.TextField(blank=True)
    source = models.CharField(max_length=8, choices=Source)
    # Both are relative to MEDIA_ROOT and never contain a name that a person typed.
    path = models.CharField(max_length=200, blank=True)
    thumbnail_path = models.CharField(max_length=200, blank=True)

    telegram_type = models.CharField(max_length=10, choices=TelegramType, blank=True)
    telegram_file_id = models.CharField(max_length=255, blank=True)
    telegram_unique_id = models.CharField(max_length=64, blank=True)
    telegram_thumbnail_id = models.CharField(max_length=255, blank=True)
    status_message_id = models.BigIntegerField(null=True, blank=True, help_text="The bot message that shows progress.")
    started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "telegram_unique_id"],
                condition=~models.Q(telegram_unique_id=""),
                name="uniq_telegram_file",
            )
        ]

    def __str__(self):
        return self.name
