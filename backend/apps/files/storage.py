"""Bytes on disk: where they are, how they are written, thumbnails and signed links."""

import logging
import mimetypes
import re
import shutil
import time
import unicodedata
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core import signing
from django.http import HttpResponse, StreamingHttpResponse
from django.urls import reverse
from django.utils.http import content_disposition_header
from PIL import Image, ImageOps

from apps.core.exceptions import DomainError

from .models import File

logger = logging.getLogger(__name__)

THUMBNAIL_SIZE = (480, 480)
MAX_THUMBNAIL_PIXELS = 50_000_000
LINK_PERIOD = 60 * 60
CHUNK = 256 * 1024
# Only these are shown inside the browser. Anything else, above all HTML and SVG, could run scripts
# with the rights of the dashboard and is always sent as a download.
INLINE_TYPES = {
    "image/jpeg", "image/png", "image/gif", "image/webp", "image/avif",
    "video/mp4", "video/webm", "video/quicktime", "video/ogg",
    "audio/mpeg", "audio/mp4", "audio/x-m4a", "audio/aac", "audio/ogg", "audio/wav", "audio/x-wav", "audio/webm",
    "audio/flac", "audio/x-flac",
    "application/pdf",
}  # fmt: skip
_CONTENT_TYPE = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]*/[a-z0-9][a-z0-9!#$&^_.+-]*")
_EXTENSION = re.compile(r"\.[a-z0-9]{1,10}")
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
_signer = signing.Signer(salt="files.link")


def clean_name(name: str) -> str:
    """The last part of the name without control characters, at most 255 characters long."""
    name = PurePosixPath(name.replace("\\", "/")).name
    name = "".join(c for c in name if not unicodedata.category(c).startswith("C")).strip()
    suffix = PurePosixPath(name).suffix[:20]
    return name if len(name) <= 255 else name[: 255 - len(suffix)] + suffix


def content_type_for(name: str, claimed: str = "") -> str:
    claimed = claimed.split(";")[0].strip().lower()
    if claimed != "application/octet-stream" and len(claimed) <= 100 and _CONTENT_TYPE.fullmatch(claimed):
        return claimed
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def kind_for(content_type: str) -> str:
    main = content_type.split("/")[0]
    return {"image": File.Kind.PHOTO, "video": File.Kind.VIDEO, "audio": File.Kind.AUDIO}.get(main, File.Kind.DOCUMENT)


def absolute(relative: str) -> Path:
    return Path(settings.MEDIA_ROOT) / relative


def free_bytes() -> int:
    """What may still be used. The database shares this disk, so a reserve is always kept."""
    root = absolute("files")
    root.mkdir(parents=True, exist_ok=True)
    return max(0, shutil.disk_usage(root).free - settings.FILES_KEEP_FREE_BYTES)


def check_size(size: int) -> None:
    if size > settings.FILES_MAX_BYTES:
        limit = settings.FILES_MAX_BYTES // 1024 // 1024
        raise DomainError(f"The file is larger than the limit of {limit} MB.", "file_too_large")
    if size > free_bytes():
        raise DomainError("There is not enough free space on the server.", "disk_full")


def store(file: File, write) -> None:
    """Let ``write(path)`` produce the bytes, then put them in place and fill in the record.

    The name on disk depends only on the id, so doing it twice leaves one file, and a reader never
    sees a half-written one."""
    suffix = PurePosixPath(file.name).suffix.lower()
    file.path = f"files/{file.user_id}/{file.pk}{suffix if _EXTENSION.fullmatch(suffix) else ''}"
    path = absolute(file.path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{file.pk}.partial")
    try:
        write(partial)
        partial.chmod(0o600)
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    file.size = path.stat().st_size


def make_thumbnail(file: File, source: Path) -> None:
    """A small preview for lists. A picture that cannot be read simply has none."""
    relative = f"files/{file.user_id}/{file.pk}.thumb.webp"
    try:
        with Image.open(source) as image:
            image.draft("RGB", (THUMBNAIL_SIZE[0] * 2, THUMBNAIL_SIZE[1] * 2))  # decodes large JPEGs cheaply
            if image.width * image.height > MAX_THUMBNAIL_PIXELS:
                return
            small = ImageOps.exif_transpose(image)
            small.thumbnail(THUMBNAIL_SIZE)
            small.convert("RGBA" if small.has_transparency_data else "RGB").save(absolute(relative), "WEBP", quality=80)
    except Exception as exc:  # Pillow raises many types for damaged files; the file itself is fine
        logger.info("No thumbnail for %s: %s", file.pk, exc)
        return
    file.thumbnail_path = relative


def remove(*relatives: str) -> None:
    for relative in filter(None, relatives):
        absolute(relative).unlink(missing_ok=True)


def signed_url(file: File, part: str = "file") -> str:
    """A link that works without a header, for <img>, <video> and downloads by the browser itself.

    It stops working after one to two hours. It is the same for a whole hour, so the browser can
    cache what it points to."""
    expires = (int(time.time()) // LINK_PERIOD + 2) * LINK_PERIOD
    token = _signer.sign_object({"id": str(file.pk), "part": part, "exp": expires})
    return reverse("files:content", args=[token])


def read_token(token: str) -> tuple[str, str] | None:
    try:
        data = _signer.unsign_object(token)
    except (signing.BadSignature, ValueError):
        return None
    return (data["id"], data["part"]) if data["exp"] > time.time() else None


def _read(path: Path, start: int, length: int):
    with path.open("rb") as stream:
        stream.seek(start)
        while length > 0 and (chunk := stream.read(min(CHUNK, length))):
            length -= len(chunk)
            yield chunk


def serve(request, path: Path, name: str, content_type: str, *, download: bool = False) -> HttpResponse:
    """Send a file. Understands Range requests: Safari plays no video without them, and seeking
    needs them everywhere."""
    size = path.stat().st_size
    start, end, status = 0, size - 1, 200
    match = _RANGE.fullmatch(request.headers.get("Range", ""))
    if match and (match[1] or match[2]):
        if match[1]:
            start, end = int(match[1]), min(int(match[2] or end), end)
        else:
            start = max(0, size - int(match[2]))
        if start > end:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
        status = 206
    inline = content_type in INLINE_TYPES and not download
    response = StreamingHttpResponse(
        _read(path, start, end - start + 1),
        status=status,
        content_type=content_type if content_type in INLINE_TYPES else "application/octet-stream",
    )
    response["Content-Length"] = end - start + 1
    response["Accept-Ranges"] = "bytes"
    response["Content-Disposition"] = content_disposition_header(not inline, name) or "inline"
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    if status == 206:
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
    return response
