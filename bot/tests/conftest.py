"""Drives the real dispatcher with fake Telegram traffic and records what the bot sends."""

import itertools
from datetime import UTC, datetime

import httpx
import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendDocument, SendMessage, SendPhoto
from aiogram.types import CallbackQuery, Chat, InlineKeyboardMarkup, Message, Update, User

from app.config import Config
from app.main import create_dispatcher


class RecordingSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, (SendMessage, EditMessageText, SendDocument, SendPhoto)):
            markup = method.reply_markup if isinstance(method.reply_markup, InlineKeyboardMarkup) else None
            return Message(
                message_id=1,
                date=datetime.now(UTC),
                chat=Chat(id=777, type="private"),
                text=getattr(method, "text", None),
                reply_markup=markup,
            ).as_(bot)
        return True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def close(self):
        pass


class Conversation:
    """A person chatting with the bot."""

    def __init__(self, http: httpx.AsyncClient, telegram_id: int = 777, public_url: str = "https://life.example.com"):
        self.session = RecordingSession()
        self.bot = Bot("123456:test", session=self.session, default=DefaultBotProperties(parse_mode="HTML"))
        self.config = Config(
            token="123456:test",
            service_token="s",
            api_url="",
            redis_url="",
            public_url=public_url,
            mode="polling",
            webhook_secret="",
            port=0,
            version="test",
            instance_id="test",
            started_at=datetime.now(UTC),
        )
        self.dispatcher = create_dispatcher(self.config, http, MemoryStorage())
        self.user = User(id=telegram_id, is_bot=False, first_name="Owner")
        self.ids = itertools.count(1)

    async def _feed(self, **update) -> None:
        self.session.calls.clear()
        await self.dispatcher.feed_update(self.bot, Update(update_id=next(self.ids), **update))

    def _message(self, text: str | None, chat_type: str = "private", **fields) -> Message:
        return Message(
            message_id=next(self.ids),
            date=datetime.now(UTC),
            chat=Chat(id=777, type=chat_type),
            from_user=self.user,
            text=text,
            **fields,
        )

    async def say(self, text: str, chat_type: str = "private") -> str:
        await self._feed(message=self._message(text, chat_type))
        return self.text

    async def share(self, **fields) -> str:
        """Send something other than text, such as photo=[...]."""
        await self._feed(message=self._message(None, **fields))
        return self.text

    async def tap(self, data: str, **fields) -> str:
        """Press a button. ``fields`` describe the message it is on."""
        query = CallbackQuery(
            id="1", from_user=self.user, chat_instance="1", data=data, message=self._message("previous", **fields)
        )
        await self._feed(callback_query=query)
        return self.text

    async def press(self, label: str) -> str:
        """Tap the first visible button whose text contains ``label``."""
        for item in self.buttons:
            if label in item.text:
                return await self.tap(item.callback_data)
        raise AssertionError(f"No button {label!r} among {[b.text for b in self.buttons]}")

    @property
    def text(self) -> str:
        shown = [c for c in self.session.calls if isinstance(c, (SendMessage, EditMessageText))]
        if shown:
            self.last = shown[-1]
            return self.last.text
        return ""

    @property
    def buttons(self):
        markup = self.last.reply_markup
        return [b for row in markup.inline_keyboard for b in row] if markup else []

    @property
    def alert(self) -> str:
        return next((c.text or "" for c in self.session.calls if isinstance(c, AnswerCallbackQuery)), "")


@pytest.fixture
def talk():
    def create(handler, **kwargs) -> Conversation:
        http = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api")
        return Conversation(http, **kwargs)

    return create
