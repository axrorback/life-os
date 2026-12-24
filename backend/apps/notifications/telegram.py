"""Calls to the Telegram Bot API from the server. Conversations are the bot's job; this delivers
notifications and fetches the files that were shared with the bot."""

import shutil
from html import escape
from pathlib import Path

import httpx
from django.conf import settings

LIMIT = 4000
CLOUD_URL = "https://api.telegram.org"
CLOUD_MAX_DOWNLOAD = 20 * 1024 * 1024  # https://core.telegram.org/bots/api#getfile


class DeliveryError(Exception):
    """Worth retrying."""


class Refused(DeliveryError):
    """Telegram understood the request and said no. The same request will fail again."""


class RecipientBlocked(Exception):
    """The user blocked the bot or deleted the chat."""


def _url(path: str) -> str:
    return f"{settings.TELEGRAM_API_URL or CLOUD_URL}/{path}"


def max_download_bytes() -> int:
    """Only a Bot API server of your own hands out files without a limit."""
    return settings.FILES_MAX_BYTES if settings.TELEGRAM_API_URL else CLOUD_MAX_DOWNLOAD


def call(method: str, payload: dict, timeout: float = 15):
    if not settings.TELEGRAM_BOT_TOKEN:
        raise DeliveryError("TELEGRAM_BOT_TOKEN is not set.")
    try:
        response = httpx.post(_url(f"bot{settings.TELEGRAM_BOT_TOKEN}/{method}"), json=payload, timeout=timeout)
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise DeliveryError(f"Telegram could not be reached: {type(exc).__name__}") from None
    if result.get("ok"):
        return result.get("result")
    description = result.get("description", "unknown error")
    if response.status_code == 403 or "chat not found" in description:
        raise RecipientBlocked(description)
    error = Refused if response.status_code == 400 else DeliveryError
    raise error(f"Telegram answered {response.status_code}: {description}")


def send(chat_id: int, title: str, body: str, buttons: list[list[dict]]) -> None:
    # Cut before escaping, so a tag or entity can never be split.
    text = f"<b>{escape(title)}</b>" + (f"\n\n{escape(body[: LIMIT - 400])}" if body else "")
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if buttons:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": b["text"], "callback_data": b["data"]} for b in row] for row in buttons]
        }
    call("sendMessage", payload)


def download(file_id: str, target: Path, limit: int) -> None:
    """Write a file that somebody sent to the bot to ``target``."""
    # Our own server answers only after it has the whole file, which takes a while for a long video.
    found = call("getFile", {"file_id": file_id}, timeout=1200 if settings.TELEGRAM_API_URL else 30)
    if (found.get("file_size") or 0) > limit:
        raise Refused(f"The file is larger than the limit of {limit // 1024 // 1024} MB.")
    source = found.get("file_path") or ""
    if settings.TELEGRAM_API_URL and source.startswith("/"):
        try:
            shutil.move(source, target)  # that server never deletes its copy, so take it
        except OSError as exc:
            raise DeliveryError(f"The Bot API server's file cannot be read: {exc.strerror}") from exc
        return
    written = 0
    try:
        with (
            httpx.stream("GET", _url(f"file/bot{settings.TELEGRAM_BOT_TOKEN}/{source}"), timeout=60) as response,
            target.open("wb") as stream,
        ):
            if response.status_code != 200:
                raise DeliveryError(f"Telegram answered {response.status_code} to the download.")
            for chunk in response.iter_bytes():
                written += len(chunk)
                if written > limit:
                    raise Refused(f"The file is larger than the limit of {limit // 1024 // 1024} MB.")
                stream.write(chunk)
    except httpx.HTTPError as exc:
        raise DeliveryError(f"The download from Telegram was interrupted: {type(exc).__name__}") from None
