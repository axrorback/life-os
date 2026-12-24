"""Files: /save stores whatever is shared with the bot, /files browses what is stored.

The bot never touches the bytes on the way in. It tells the API which file was shared, a worker
fetches it, and that worker turns the "saving" message into the result."""

import asyncio
from typing import Any

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardMarkup, Message

from ..api import Api, ApiError, NotLinked
from ..middleware import NOT_LINKED
from ..ui import MENU, button, cut, esc, file_size, grid, keyboard, moment, show

PAGE = 8
MAX_SEND = 50 * 1024 * 1024  # https://core.telegram.org/bots/api#senddocument
ALBUM_PAUSE = 1.0
MARKS = {"photo": "🖼", "video": "🎬", "audio": "🎵", "document": "📄"}
TYPES = ("animation", "video", "video_note", "audio", "voice", "sticker", "document")
DONE = [button("✅ Done", "files:all")]


class SaveFiles(StatesGroup):
    waiting = State()


class RenameFile(StatesGroup):
    name = State()


class NewFolder(StatesGroup):
    name = State()


def media_of(message: Message) -> dict[str, Any] | None:
    """What the API needs to know about the file in a message."""
    if message.photo:
        type_, item = "photo", message.photo[-1]  # the last one is the largest
    else:
        # An animation also fills "document", so the order of TYPES matters.
        type_ = next((name for name in TYPES if getattr(message, name)), None)
        if type_ is None:
            return None
        item = getattr(message, type_)
    content_type = getattr(item, "mime_type", None) or ""
    if type_ == "sticker" and (item.is_animated or item.is_video):
        content_type = "application/x-tgsticker" if item.is_animated else "video/webm"
    thumbnail = getattr(item, "thumbnail", None)
    return {
        "telegram_type": type_,
        "file_id": item.file_id,
        "unique_id": item.file_unique_id,
        "thumbnail_id": thumbnail.file_id if thumbnail else "",
        "name": getattr(item, "file_name", None) or "",
        "content_type": content_type,
        "size": item.file_size,
    }


def has_media(message: Message) -> bool:
    return media_of(message) is not None


async def reply(message: Message, text: str, markup: InlineKeyboardMarkup | None = None) -> Message:
    """Telegram slows a bot down when a long album arrives. Waiting is better than losing a file."""
    while True:
        try:
            return await message.reply(text, reply_markup=markup, allow_sending_without_reply=True)
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)


async def store(status: Message, media: dict, note: str, api: Api) -> None:
    """Ask the API to save a file. ``status`` is our own message, and it always ends with a result."""
    try:
        file = await api.post("files/telegram/", **media, note=note[:4096], status_message_id=status.message_id)
    except NotLinked:
        await status.edit_text(NOT_LINKED)
    except ApiError as exc:
        await status.edit_text(f"⚠️ <b>Not saved</b>\n{esc(exc.message)}")
    else:
        if file["status"] == "ready":
            await status.edit_text(
                f"✅ <b>Already saved</b>\n{esc(file['name'])}",
                reply_markup=keyboard([button("📂 Open", f"file:open:{file['id']}")]),
            )


async def save(message: Message, media: dict, note: str, api: Api) -> None:
    await store(await reply(message, "⏳ Saving…"), media, note, api)


class Albums:
    """Telegram sends an album as separate messages and puts the caption on one of them only."""

    def __init__(self):
        self._notes: dict[str, str | None] = {}

    def remember(self, group: str, note: str | None) -> None:
        self._notes[group] = note
        while len(self._notes) > 100:
            del self._notes[next(iter(self._notes))]

    async def save_command(self, message: Message, command: CommandObject, api: Api, state: FSMContext):
        """/save as a caption, as a reply to a file, or alone to start collecting."""
        note = command.args or ""
        if media := media_of(message):
            if message.media_group_id:
                self.remember(message.media_group_id, note)
            await save(message, media, note, api)
            return
        original = message.reply_to_message
        if original and (media := media_of(original)):
            await save(message, media, note or original.caption or "", api)
            return
        await ask_files(message, state)

    async def unasked(self, message: Message, api: Api):
        """A file that came without /save: part of an album that has it, or worth a question."""
        group = message.media_group_id
        if group is None:
            await reply(message, "Save this file?", keyboard([button("💾 Save", "files:this")]))
            return
        await asyncio.sleep(ALBUM_PAUSE)  # the message with the caption may be handled after this one
        note = self._notes.get(group)
        if note is not None:
            await save(message, media_of(message), note, api)
        elif group not in self._notes:
            self.remember(group, None)
            await reply(
                message,
                "To save an album, send /save first and then the album, or write /save as its caption.",
                keyboard([button("💾 Start saving", "files:save")]),
            )


async def ask_files(event: Message | CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(SaveFiles.waiting)
    await show(
        event,
        "💾 <b>Save files</b>\n\nSend photos, videos, voice messages or any other files, one or many. "
        "A caption is kept as a note.\n\nPress <b>Done</b> when you are finished.",
        keyboard(DONE),
    )


async def collect(message: Message, api: Api):
    await save(message, media_of(message), message.caption or "", api)


async def not_a_file(message: Message):
    await message.answer("Please send a file, or press Done.", reply_markup=keyboard(DONE))


async def save_offered(callback: CallbackQuery, api: Api):
    offer = callback.message
    original = offer.reply_to_message if isinstance(offer, Message) else None
    media = media_of(original) if original else None
    if media is None:
        await callback.answer("The file is no longer available. Please send it again.", show_alert=True)
        return
    await callback.answer()
    await offer.edit_text("⏳ Saving…")
    await store(offer, media, original.caption or "", api)


# --- Browsing ---------------------------------------------------------------------------------


def icon(file: dict) -> str:
    return {"failed": "⚠️", "ready": MARKS[file["kind"]]}.get(file["status"], "⏳")


async def list_view(event: Message | CallbackQuery, api: Api, state: FSMContext, **changes):
    """The list remembers its folder, search and page, so that Back returns to the same place."""
    await state.set_state(None)
    view = {"folder": None, "search": "", "page": 1, **(await state.get_data()).get("files", {}), **changes}
    params = {"page_size": PAGE, "page": view["page"]}
    title = "🗂 <b>Files</b>"
    if view["search"]:
        params["search"] = view["search"]
        title = f"🔎 <b>{esc(cut(view['search']))}</b>"
    if view["folder"]:
        params["folder"] = view["folder"]
        title = f"📁 <b>{esc((await api.get(f'files/folders/{view["folder"]}/'))['name'])}</b>"
    try:
        data = await api.get("files/", **params)
    except ApiError as exc:
        if exc.status != 404 or view["page"] == 1:
            raise
        await list_view(event, api, state, page=1)  # the last file of the last page was deleted
        return
    await state.update_data(files=view)
    pages = max(1, -(-data["count"] // PAGE))
    lines = [title, ""]
    if data["count"]:
        lines.append(f"{data['count']} file{'s' if data['count'] != 1 else ''}" + f", page {view['page']}/{pages}")
    elif view["search"] or view["folder"]:
        lines.append("Nothing here.")
    else:
        lines.append("Nothing is saved yet. Send /save and then any photo, video or file.")
    lines += ["", "Search with <code>/files word</code>"]
    turn = []
    if view["page"] > 1:
        turn.append(button("◀️", f"files:page:{view['page'] - 1}"))
    if view["page"] < pages:
        turn.append(button("▶️", f"files:page:{view['page'] + 1}"))
    everything = [button("🗂 All files", "files:all")] if view["search"] or view["folder"] else []
    await show(
        event,
        "\n".join(lines),
        keyboard(
            *([button(f"{icon(f)} {cut(f['name'])}", f"file:open:{f['id']}")] for f in data["results"]),
            turn,
            [button("💾 Save files", "files:save"), button("📁 Folders", "files:folders")],
            [*everything, *MENU],
        ),
    )


async def show_files(message: Message, command: CommandObject, api: Api, state: FSMContext):
    await list_view(message, api, state, search=(command.args or "").strip())


async def show_all(callback: CallbackQuery, api: Api, state: FSMContext):
    await list_view(callback, api, state, folder=None, search="", page=1)


async def show_same(callback: CallbackQuery, api: Api, state: FSMContext):
    await list_view(callback, api, state)


async def turn_page(callback: CallbackQuery, api: Api, state: FSMContext):
    await list_view(callback, api, state, page=int(callback.data.split(":")[2]))


async def open_folder(callback: CallbackQuery, api: Api, state: FSMContext):
    await list_view(callback, api, state, folder=callback.data.split(":")[2], search="", page=1)


async def folders_of(api: Api) -> list[dict]:
    return (await api.get("files/folders/", page_size=80))["results"]


async def show_folders(callback: CallbackQuery, api: Api):
    folders = await folders_of(api)
    text = "📁 <b>Folders</b>" + ("" if folders else "\n\nThere are none yet. Open a file and press Move to make one.")
    buttons = [button(f"📁 {cut(f['name'], 24)} ({f['file_count']})", f"files:folder:{f['id']}") for f in folders]
    await show(callback, text, keyboard(*grid(buttons), [button("🗂 All files", "files:all"), *MENU]))


async def file_view(event: Message | CallbackQuery, api: Api, state: FSMContext, pk: str, note: str = ""):
    await state.set_state(None)
    file, zone = await api.get(f"files/{pk}/"), await api.zone()
    size = f", {file_size(file['size'])}" if file["size"] is not None else ""
    lines = [note, ""] if note else []
    lines += [f"{icon(file)} <b>{esc(file['name'])}</b>", f"{file['kind'].capitalize()}{size}"]
    if file["folder_name"]:
        lines.append(f"📁 {esc(file['folder_name'])}")
    lines.append(f"Saved: {moment(file['created_at'], zone)}")
    if file["note"]:
        lines += ["", esc(cut(file["note"], 1000))]
    rows = []
    if file["status"] == "ready":
        rows.append([button("⬇️ Send it to me", f"file:send:{pk}")])
    elif file["status"] == "failed":
        lines += ["", f"⚠️ Not saved: {esc(file['error'])}"]
        rows.append([button("🔄 Try again", f"file:retry:{pk}")])
    else:
        lines += ["", "⏳ Still saving."]
        rows.append([button("🔄 Refresh", f"file:open:{pk}")])
    await show(
        event,
        "\n".join(lines),
        keyboard(
            *rows,
            [button("✏️ Rename", f"file:rename:{pk}"), button("📁 Move", f"file:move:{pk}")],
            [button("🗑 Delete", f"file:delete:{pk}")],
            [button("◀️ Files", "files:back"), *MENU],
        ),
    )


async def open_file(callback: CallbackQuery, api: Api, state: FSMContext):
    await file_view(callback, api, state, callback.data.split(":")[2])


async def send_file(callback: CallbackQuery, api: Api):
    file = await api.get(f"files/{callback.data.split(':')[2]}/")
    message = callback.message
    if file["telegram_file_id"]:
        # Telegram still has it, so any size can be sent back at once.
        send = getattr(message, f"answer_{file['telegram_type']}")
        try:
            await send(file["telegram_file_id"])
        except TelegramBadRequest:
            pass  # the id belongs to an earlier bot; send our own copy
        else:
            await callback.answer()
            return
    if file["size"] > MAX_SEND:
        raise ApiError(f"Bots can send files up to {file_size(MAX_SEND)}. Download this one in the web app.")
    await callback.answer("Sending…")
    content = await api.download(f"files/{file['id']}/download/")
    await message.answer_document(BufferedInputFile(content, filename=file["name"]), request_timeout=300)


async def retry(callback: CallbackQuery, api: Api):
    """The button is on the status message, so the worker will replace this text as well."""
    pk = callback.data.split(":")[2]
    await show(callback, "⏳ Saving…", keyboard([button("🔄 Refresh", f"file:open:{pk}")]))
    try:
        await api.post(f"files/{pk}/retry/", status_message_id=callback.message.message_id)
    except ApiError as exc:
        await callback.message.edit_text(f"⚠️ {esc(exc.message)}", reply_markup=keyboard(DONE))


async def confirm_delete(callback: CallbackQuery, api: Api):
    file = await api.get(f"files/{callback.data.split(':')[2]}/")
    await show(
        callback,
        f"Delete <b>{esc(file['name'])}</b> for good? This cannot be undone.",
        keyboard([button("🗑 Yes, delete", f"file:remove:{file['id']}"), button("Keep it", f"file:open:{file['id']}")]),
    )


async def delete(callback: CallbackQuery, api: Api, state: FSMContext):
    await api.delete(f"files/{callback.data.split(':')[2]}/")
    await list_view(callback, api, state)


async def ask_name(callback: CallbackQuery, state: FSMContext):
    pk = callback.data.split(":")[2]
    await state.set_state(RenameFile.name)
    await state.update_data(file=pk)
    await show(callback, "Send the new name.", keyboard([button("◀️ Back", f"file:open:{pk}")]))


async def rename(message: Message, api: Api, state: FSMContext):
    pk = (await state.get_data())["file"]
    await api.patch(f"files/{pk}/", name=message.text.strip())
    await file_view(message, api, state, pk, "✏️ Renamed.")


async def choose_folder(callback: CallbackQuery, api: Api, state: FSMContext):
    # Two ids do not fit into one button, so the file waits in the conversation.
    pk = callback.data.split(":")[2]
    await state.set_state(None)
    await state.update_data(file=pk)
    buttons = [button(f"📁 {cut(f['name'], 24)}", f"file:to:{f['id']}") for f in await folders_of(api)]
    await show(
        callback,
        "Where should it go?",
        keyboard(
            *grid(buttons),
            [button("➕ New folder", "file:newfolder"), button("No folder", "file:to:none")],
            [button("◀️ Back", f"file:open:{pk}")],
        ),
    )


async def move(callback: CallbackQuery, api: Api, state: FSMContext):
    folder, pk = callback.data.split(":")[2], (await state.get_data()).get("file")
    if pk is None:
        raise ApiError("Please open the file again.")
    await api.patch(f"files/{pk}/", folder=None if folder == "none" else folder)
    await file_view(callback, api, state, pk, "📁 Moved.")


async def ask_folder(callback: CallbackQuery, state: FSMContext):
    await state.set_state(NewFolder.name)
    await show(callback, "Send the name of the new folder.", keyboard([button("◀️ Back", "files:back")]))


async def create_folder(message: Message, api: Api, state: FSMContext):
    pk = (await state.get_data()).get("file")
    folder = await api.post("files/folders/", name=message.text.strip())
    if pk is None:
        await list_view(message, api, state, folder=folder["id"], search="", page=1)
        return
    await api.patch(f"files/{pk}/", folder=folder["id"])
    await file_view(message, api, state, pk, "📁 Moved.")


def create_router() -> Router:
    router, albums = Router(), Albums()
    text = F.text & ~F.text.startswith("/")
    message, callback = router.message, router.callback_query
    message.register(albums.save_command, Command("save"))
    message.register(show_files, Command("files"))
    message.register(collect, SaveFiles.waiting, has_media)
    message.register(not_a_file, SaveFiles.waiting, text)
    message.register(rename, RenameFile.name, text)
    message.register(create_folder, NewFolder.name, text)
    message.register(albums.unasked, has_media)
    callback.register(ask_files, F.data == "files:save")
    callback.register(save_offered, F.data == "files:this")
    callback.register(show_all, F.data == "files:all")
    callback.register(show_same, F.data == "files:back")
    callback.register(show_folders, F.data == "files:folders")
    callback.register(turn_page, F.data.startswith("files:page:"))
    callback.register(open_folder, F.data.startswith("files:folder:"))
    callback.register(open_file, F.data.startswith("file:open:"))
    callback.register(send_file, F.data.startswith("file:send:"))
    callback.register(retry, F.data.startswith("file:retry:"))
    callback.register(confirm_delete, F.data.startswith("file:delete:"))
    callback.register(delete, F.data.startswith("file:remove:"))
    callback.register(ask_name, F.data.startswith("file:rename:"))
    callback.register(choose_folder, F.data.startswith("file:move:"))
    callback.register(move, F.data.startswith("file:to:"))
    callback.register(ask_folder, F.data == "file:newfolder")
    return router
