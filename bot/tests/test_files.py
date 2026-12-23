import json
from unittest.mock import AsyncMock

import httpx
import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageText, SendMessage
from aiogram.types import Animation, Document, Message, PhotoSize, Sticker, Video, Voice

from app.handlers import files as handler
from app.handlers.files import media_of

from .test_bot import ME, error


def photo(name="p", size=2048):
    small = PhotoSize(file_id="small", file_unique_id="s", width=90, height=60, file_size=100)
    return [small, PhotoSize(file_id=f"id-{name}", file_unique_id=f"u-{name}", width=1280, height=853, file_size=size)]


def stored(**changes):
    file = {
        "id": "0d6b7d3e-0000-4000-8000-000000000001",
        "name": "a<b>.jpg",
        "note": "",
        "kind": "photo",
        "size": 2048,
        "status": "ready",
        "error": "",
        "folder_name": None,
        "telegram_type": "photo",
        "telegram_file_id": "id-p",
        "created_at": "2026-03-10T10:00:00Z",
    }
    return {**file, **changes}


@pytest.fixture
def server(talk, monkeypatch):
    """An API that records what is saved, and a chat with the bot."""
    monkeypatch.setattr(handler, "ALBUM_PAUSE", 0)

    class Server:
        saved: list = []
        answer = None

    state = Server()
    state.saved = []

    def handle(request):
        path = request.url.path
        if path.endswith("/files/telegram/"):
            state.saved.append(json.loads(request.content))
            return state.answer or httpx.Response(202, json=stored(status="pending"))
        if path.endswith("/me/"):
            return httpx.Response(200, json=ME)
        if path.endswith("/download/"):
            return httpx.Response(200, content=b"bytes")
        if path.endswith("/files/"):
            return httpx.Response(200, json={"count": 1, "results": [stored()]})
        return httpx.Response(200, json=stored())

    state.chat = talk(handle)
    return state


async def test_save_collects_until_done(server):
    chat = server.chat
    assert "Send photos" in await chat.say("/save")
    assert "Saving" in await chat.share(photo=photo("1"), caption="Whiteboard")
    assert "Saving" in await chat.share(photo=photo("2"))
    assert "Please send a file" in await chat.say("hello")
    assert [(s["file_id"], s["note"], s["status_message_id"]) for s in server.saved] == [
        ("id-1", "Whiteboard", 1),
        ("id-2", "", 1),
    ]
    assert "Files" in await chat.tap("files:all")
    assert "Save this file?" in await chat.share(photo=photo("3"))
    assert len(server.saved) == 2


async def test_save_as_caption_and_as_reply(server):
    await server.chat.share(photo=photo("1"), caption="/save From the meeting")
    original = server.chat._message(None, photo=photo("2"), caption="Old caption")
    await server.chat._feed(message=server.chat._message("/save", reply_to_message=original))
    assert [(s["file_id"], s["note"]) for s in server.saved] == [("id-1", "From the meeting"), ("id-2", "Old caption")]


async def test_album_with_the_command_on_one_message(server):
    chat = server.chat
    await chat.share(photo=photo("1"), caption="/save Trip", media_group_id="g1")
    await chat.share(photo=photo("2"), media_group_id="g1")
    assert [(s["file_id"], s["note"]) for s in server.saved] == [("id-1", "Trip"), ("id-2", "Trip")]
    assert "To save an album" in await chat.share(photo=photo("3"), media_group_id="g2")
    assert await chat.share(photo=photo("4"), media_group_id="g2") == ""  # says it once
    assert len(server.saved) == 2


async def test_offer_is_accepted(server):
    original = server.chat._message(None, photo=photo("1"), caption="Note")
    assert "Saving" in await server.chat.tap("files:this", reply_to_message=original)
    assert server.saved[0]["file_id"] == "id-1" and server.saved[0]["note"] == "Note"
    await server.chat.tap("files:this")
    assert "send it again" in server.chat.alert and len(server.saved) == 1


async def test_the_result_is_always_said(server):
    chat = server.chat
    server.answer = error(400, "file_too_large", "This file is 84.0 MB <big>.")
    await chat.share(photo=photo(), caption="/save")
    assert [type(c) for c in chat.session.calls] == [SendMessage, EditMessageText]
    assert "Not saved" in chat.text and "&lt;big&gt;" in chat.text
    server.answer = error(401, "telegram_not_linked")
    assert "not linked" in await chat.share(photo=photo(), caption="/save")
    server.answer = httpx.Response(202, json=stored())
    assert "Already saved" in await chat.share(photo=photo(), caption="/save")


async def test_sending_back(server, monkeypatch):
    chat = server.chat
    await chat.tap("file:send:1")
    assert chat.session.calls[0].photo == "id-p"
    monkeypatch.setattr(
        Message, "answer_photo", AsyncMock(side_effect=TelegramBadRequest(method=None, message="wrong file_id"))
    )
    await chat.tap("file:send:1")
    assert chat.session.calls[-1].document.data == b"bytes"


async def test_names_are_escaped(server):
    assert "a&lt;b&gt;.jpg" in await server.chat.tap("file:open:1")


def test_every_kind_of_media_is_recognised(server):
    ids = {"file_id": "f", "file_unique_id": "u"}
    clip = {**ids, "width": 1, "height": 1, "duration": 1}
    sticker = {**ids, "type": "regular", "width": 1, "height": 1}
    thumb = PhotoSize(file_id="t", file_unique_id="t", width=1, height=1)
    cases = [
        ({"video": Video(**clip, file_name="a.mp4", mime_type="video/mp4", thumbnail=thumb)}, "video", "video/mp4"),
        ({"animation": Animation(**clip), "document": Document(**ids)}, "animation", ""),
        ({"voice": Voice(**ids, duration=1, mime_type="audio/ogg")}, "voice", "audio/ogg"),
        ({"sticker": Sticker(**sticker, is_animated=False, is_video=True)}, "sticker", "video/webm"),
        ({"document": Document(**ids, file_name="a.pdf")}, "document", ""),
    ]
    for fields, type_, content_type in cases:
        media = media_of(server.chat._message(None, **fields))
        assert (media["telegram_type"], media["content_type"]) == (type_, content_type)
    assert media_of(server.chat._message("text")) is None


def test_own_bot_api_server_is_used():
    from types import SimpleNamespace

    from app.main import create_bot

    bot = create_bot(SimpleNamespace(token="1:a", telegram_api_url="http://telegram-api:8081"))
    assert bot.session.api.api_url("1:a", "getMe") == "http://telegram-api:8081/bot1:a/getMe"
    default = create_bot(SimpleNamespace(token="1:a", telegram_api_url=""))
    assert "api.telegram.org" in default.session.api.api_url("1:a", "getMe")
