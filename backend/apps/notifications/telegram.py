"""Outgoing messages. Conversations are the bot's job; this only delivers notifications."""

from html import escape

import httpx
from django.conf import settings

LIMIT = 4000


class DeliveryError(Exception):
    """Worth retrying."""


class RecipientBlocked(Exception):
    """The user blocked the bot or deleted the chat."""


def send(chat_id: int, title: str, body: str, buttons: list[list[dict]]) -> None:
    if not settings.TELEGRAM_BOT_TOKEN:
        raise DeliveryError("TELEGRAM_BOT_TOKEN is not set.")
    # Cut before escaping, so a tag or entity can never be split.
    text = f"<b>{escape(title)}</b>" + (f"\n\n{escape(body[: LIMIT - 400])}" if body else "")
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if buttons:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": b["text"], "callback_data": b["data"]} for b in row] for row in buttons]
        }
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage", json=payload, timeout=15
        )
        result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise DeliveryError(f"Telegram could not be reached: {type(exc).__name__}") from None
    if result.get("ok"):
        return
    description = result.get("description", "unknown error")
    if response.status_code == 403 or "chat not found" in description:
        raise RecipientBlocked(description)
    raise DeliveryError(f"Telegram answered {response.status_code}: {description}")
