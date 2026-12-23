import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, ErrorEvent, Message, TelegramObject, User

from .api import Api, ApiError, NotLinked
from .ui import esc

logger = logging.getLogger(__name__)

NOT_LINKED = (
    "This Telegram account is not linked yet.\n\n"
    "Open MyLife OS in your browser, go to <b>Integrations → Telegram</b> and press <b>Connect</b>."
)


class ApiMiddleware(BaseMiddleware):
    """Gives every handler an ``api`` that acts for the person who sent the update."""

    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    async def __call__(
        self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]], event: TelegramObject, data: dict
    ) -> Any:
        user: User | None = data.get("event_from_user")
        chat = data.get("event_chat")
        if user is None or (chat is not None and chat.type != "private"):
            return None  # personal data never goes to a group
        if isinstance(event, Message) and event.text and event.text.startswith("/"):
            await data["state"].clear()  # a new command ends whatever conversation was open
        data["api"] = Api(self.http, user.id)
        return await handler(event, data)


async def on_error(event: ErrorEvent) -> bool:
    error = event.exception
    if isinstance(error, NotLinked):
        text = NOT_LINKED
    elif isinstance(error, ApiError):
        text = f"⚠️ {esc(error.message)}"
    else:
        logger.error("Unhandled error", exc_info=error)
        text = "⚠️ Something went wrong. Please try again."
    update = event.update
    target: Message | CallbackQuery | None = update.message or update.callback_query
    if isinstance(target, CallbackQuery):
        if isinstance(error, ApiError) and not isinstance(error, NotLinked):
            await target.answer(f"⚠️ {error.message}"[:200], show_alert=True)
        else:
            await target.answer()
            if target.message:
                await target.message.answer(text)
    elif target:
        await target.answer(text)
    return True
