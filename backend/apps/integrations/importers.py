"""Parsers for activity files the user exports themselves (Google Takeout)."""

import hashlib
import json
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from urllib.parse import urlsplit

from django.utils.dateparse import parse_datetime

from apps.activity.models import Activity
from apps.activity.services import ingest

from .models import ImportBatch

MAX_JSON_BYTES = 600 * 1024 * 1024


class ImportFormatError(Exception):
    pass


def _load(stream, size: int):
    if size > MAX_JSON_BYTES:
        raise ImportFormatError("The history file is too large. Export a shorter period.")
    try:
        return json.load(stream)
    except (ValueError, RecursionError) as exc:
        raise ImportFormatError("The file is not valid JSON.") from exc


def _documents(path: str) -> Iterator:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            members = [m for m in archive.infolist() if m.filename.lower().endswith(".json")]
            if not members and any("activity" in m.filename.lower() for m in archive.infolist()):
                raise ImportFormatError(
                    "This Takeout archive holds HTML files. In Takeout, open the My Activity options and "
                    "choose JSON as the format."
                )
            for member in members:
                with archive.open(member) as stream:
                    yield _load(stream, member.file_size)
    else:
        with open(path, "rb") as stream:
            yield _load(stream, 0)


def _without_query(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"[:1000]


def _key(*parts) -> str:
    return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()


def _is_search(record: dict) -> bool:
    if "Search" in (record.get("products") or []):
        return True
    # Product names are translated in non-English exports; the link is not.
    parts = urlsplit(record.get("titleUrl") or "")
    return parts.netloc.startswith("www.google.") and parts.path == "/search"


def _search(record) -> dict | None:
    moment, title = parse_datetime(str(record.get("time", ""))), record.get("title")
    if moment is None or not title:
        return None
    return {
        "external_id": _key(record["time"], title),
        "title": title,
        "type": Activity.Type.SEARCH,
        "occurred_at": moment,
        "metadata": {"url": (record.get("titleUrl") or "")[:1000]},
    }


def _visit(record) -> dict | None:
    if not record.get("time_usec") or not record.get("url", "").startswith(("http://", "https://")):
        return None
    url = _without_query(record["url"])  # query strings can carry tokens and personal data
    return {
        "external_id": _key(record["time_usec"], url),
        "title": record.get("title") or url,
        "type": Activity.Type.PAGE_VISIT,
        "occurred_at": datetime.fromtimestamp(record["time_usec"] / 1_000_000, tz=UTC),
        "metadata": {"url": url, "host": urlsplit(url).netloc},
    }


def run_import(batch: ImportBatch) -> None:
    """Parse the upload into activities. Importing the same file twice adds nothing."""
    recognised = False
    for document in _documents(batch.file.path):
        if isinstance(document, dict) and isinstance(document.get("Browser History"), list):
            records, source, convert = document["Browser History"], Activity.Source.BROWSER, _visit
        elif isinstance(document, list) and document and isinstance(document[0], dict) and "time" in document[0]:
            records = [r for r in document if _is_search(r)]
            source, convert = Activity.Source.SEARCH, _search
        else:
            continue
        recognised = recognised or bool(records)
        converted = [convert(record) for record in records]
        items = [item for item in converted if item]
        batch.found += len(records)
        batch.skipped += len(records) - len(items)
        batch.created += ingest(batch.user, source, items)
    if not recognised:
        raise ImportFormatError(
            "No Google Search or Chrome history was found. Upload MyActivity.json, the Chrome history JSON "
            "or the whole Takeout .zip."
        )
