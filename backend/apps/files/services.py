import logging
import mimetypes
from datetime import timedelta
from html import escape
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.accounts.models import TelegramAccount
from apps.core.dates import user_now
from apps.core.exceptions import DomainError
from apps.notifications import telegram

from . import storage
from .models import File, Folder

logger = logging.getLogger(__name__)

Status, TelegramType = File.Status, File.TelegramType
STUCK_AFTER = timedelta(minutes=45)  # longer than the time limit of a task
# Telegram names only some files and leaves out the type of others.
DEFAULT_TYPES = {
    TelegramType.PHOTO: "image/jpeg",
    TelegramType.VIDEO: "video/mp4",
    TelegramType.ANIMATION: "video/mp4",
    TelegramType.VIDEO_NOTE: "video/mp4",
    TelegramType.AUDIO: "audio/mpeg",
    TelegramType.VOICE: "audio/ogg",
    TelegramType.STICKER: "image/webp",
    TelegramType.DOCUMENT: "",
}
EXTENSIONS = {"image/jpeg": ".jpg", "audio/ogg": ".ogg", "audio/mpeg": ".mp3", "video/quicktime": ".mov"}


def telegram_limit() -> int:
    """The largest file the bot can fetch. Telegram's own server stops at 20 MB, ours does not."""
    return min(settings.FILES_MAX_BYTES, telegram.max_download_bytes())


def readable_size(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{max(1, round(size / 1024))} KB"


def save_upload(user, upload, folder: Folder | None = None, note: str = "") -> File:
    name = storage.clean_name(upload.name) or "file"
    storage.check_size(upload.size)
    content_type = storage.content_type_for(name, upload.content_type or "")
    file = File(
        user=user,
        folder=folder,
        name=name,
        note=note,
        content_type=content_type,
        kind=storage.kind_for(content_type),
        source=File.Source.WEB,
        status=Status.READY,
    )

    def write(path: Path) -> None:
        with path.open("wb") as target:
            for chunk in upload.chunks():
                target.write(chunk)

    try:
        storage.store(file, write)
        if file.kind == File.Kind.PHOTO:
            storage.make_thumbnail(file, storage.absolute(file.path))
        file.save(force_insert=True)
    except Exception:
        storage.remove(file.path, file.thumbnail_path)
        raise
    return file


def request_telegram(user, data: dict) -> File:
    """Register something that was shared with the bot. A worker fetches it.

    The same file sent twice stays one file: a finished one is returned as it is, a failed one is
    tried again."""
    size = data.get("size")
    limit = telegram_limit()
    if size and size > limit:
        message = (
            f"This file is {readable_size(size)}, but a bot can receive at most {readable_size(limit)}. "
            "Upload it on the Files page of the web app."
        )
        raise DomainError(message, "file_too_large")
    storage.check_size(size or 0)
    type_, unique_id = data["telegram_type"], data["unique_id"]
    name = storage.clean_name(data.get("name", ""))
    content_type = storage.content_type_for(name, data.get("content_type", "") or DEFAULT_TYPES[type_])
    if not name:
        extension = EXTENSIONS.get(content_type) or mimetypes.guess_extension(content_type) or ""
        name = f"{type_.replace('_', '-')}-{user_now(user):%Y%m%d-%H%M%S}{extension}"
    with transaction.atomic():
        file, created = File.objects.select_for_update().get_or_create(
            user=user,
            telegram_unique_id=unique_id,
            defaults={
                "name": name,
                "note": data.get("note", ""),
                "content_type": content_type,
                "kind": storage.kind_for(content_type),
                "size": size,
                "source": File.Source.TELEGRAM,
                "telegram_type": type_,
                "telegram_file_id": data["file_id"],
                "telegram_thumbnail_id": data.get("thumbnail_id", ""),
                "status_message_id": data.get("status_message_id"),
            },
        )
        if created:
            _queue(file)
        else:
            file.note = data.get("note") or file.note
            file.telegram_file_id = data["file_id"]
            if file.status != Status.READY:
                file.status_message_id = data.get("status_message_id")
            file.save()
            if file.status == Status.FAILED:
                retry(file)
    return file


def _queue(file: File) -> None:
    from .tasks import fetch

    transaction.on_commit(lambda: fetch.delay(str(file.pk)))


def retry(file: File, status_message_id: int | None = None) -> File:
    if not File.objects.filter(pk=file.pk, status=Status.FAILED).update(
        status=Status.PENDING, error="", updated_at=timezone.now()
    ):
        raise DomainError("Only failed files can be tried again.", "not_failed")
    if status_message_id:
        File.objects.filter(pk=file.pk).update(status_message_id=status_message_id)
    _queue(file)
    file.refresh_from_db()
    return file


def fetch_from_telegram(file: File) -> None:
    """Copy the bytes from Telegram to our disk. Raises DeliveryError when that is not possible."""
    storage.store(file, lambda path: telegram.download(file.telegram_file_id, path, telegram_limit()))
    if file.kind == File.Kind.PHOTO:
        storage.make_thumbnail(file, storage.absolute(file.path))
    elif file.telegram_thumbnail_id:
        preview = storage.absolute(f"files/{file.user_id}/{file.pk}.preview")
        try:
            telegram.download(file.telegram_thumbnail_id, preview, telegram_limit())
            storage.make_thumbnail(file, preview)
        except (telegram.DeliveryError, OSError) as exc:
            logger.info("No preview for %s: %s", file.pk, exc)
        finally:
            preview.unlink(missing_ok=True)
    kept = File.objects.filter(pk=file.pk).update(
        path=file.path,
        thumbnail_path=file.thumbnail_path,
        size=file.size,
        status=Status.READY,
        error="",
        updated_at=timezone.now(),
    )
    if not kept:  # deleted while it was on its way
        storage.remove(file.path, file.thumbnail_path)


def announce(file: File) -> None:
    """Turn the bot's "saving" message into the result."""
    account = TelegramAccount.objects.filter(user=file.user, is_blocked=False).first()
    if not account or not file.status_message_id:
        return
    name = escape(file.name)
    if file.status == Status.READY:
        text = f"✅ <b>Saved</b>\n{name}\n{file.get_kind_display()}, {readable_size(file.size or 0)}"
        rows = [[("📂 Open", f"file:open:{file.pk}"), ("🗂 All files", "files:all")]]
    else:
        text = f"⚠️ <b>Not saved</b>\n{name}\n{escape(file.error)}"
        rows = [[("🔄 Try again", f"file:retry:{file.pk}")]]
    telegram.call(
        "editMessageText",
        {
            "chat_id": account.telegram_id,
            "message_id": file.status_message_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]},
        },
    )


def rename(file: File, name: str) -> str:
    """The cleaned name. An extension that was left out is added back."""
    name = storage.clean_name(name)
    suffix = PurePosixPath(file.name).suffix
    known = name.lower().endswith(suffix.lower()) or mimetypes.guess_type(name)[0]
    if name and not known:
        name = name[: 255 - len(suffix)] + suffix
    return name


def delete_files(files) -> int:
    files = list(files)
    paths = [path for file in files for path in (file.path, file.thumbnail_path)]
    File.objects.filter(pk__in=[file.pk for file in files]).delete()
    transaction.on_commit(lambda: storage.remove(*paths))
    return len(files)


def summary(user) -> dict:
    files = File.objects.filter(user=user)
    ready = Q(status=Status.READY)
    totals = files.aggregate(count=Count("id"), size=Sum("size", filter=ready))
    kinds = {
        row["kind"]: row
        for row in files.order_by().values("kind").annotate(count=Count("id"), size=Sum("size", filter=ready))
    }
    return {
        "count": totals["count"],
        "size": totals["size"] or 0,
        "kinds": [
            {
                "kind": kind,
                "count": kinds.get(kind, {}).get("count", 0),
                "size": kinds.get(kind, {}).get("size") or 0,
            }
            for kind in File.Kind.values
        ],
        "free": storage.free_bytes(),
        "max_size": settings.FILES_MAX_BYTES,
        "telegram_max_size": telegram_limit(),
    }
