import re
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, duration, esc, keyboard, moment, show

PERIODS = {"today": "Today", "yesterday": "Yesterday", "week": "This week"}
_MINUTES = re.compile(r"\s*\((\d{1,4})\s*(?:m|min|minutes?)\)\s*$", re.IGNORECASE)


class NewActivity(StatesGroup):
    title = State()


async def timeline(event, api: Api, period: str = "today", note: str = ""):
    data, zone = await api.get("activity/", period=period, page_size=25), await api.zone()
    lines = [note, ""] if note else []
    lines += [f"🕒 <b>{PERIODS[period]}</b>: {data['count']} activities", ""]
    pattern = "%d %b %H:%M" if period == "week" else "%H:%M"
    for row in data["results"]:
        spent = f" ({duration(row['duration_seconds'])})" if row["duration_seconds"] else ""
        origin = "🤖" if row["is_automatic"] else "✍️"
        lines.append(f"{moment(row['occurred_at'], zone, pattern)} {origin} {esc(row['title'])}{spent}")
    if data["count"] > len(data["results"]):
        lines.append("… more in the web app")
    lines += ["", "<i>🤖 collected automatically, ✍️ entered by you</i>"] if data["results"] else []
    await show(
        event,
        "\n".join(lines),
        keyboard(
            [button(label, f"activity:period:{key}") for key, label in PERIODS.items() if key != period],
            [button("➕ Activity", "activity:new"), button("📝 Note", "activity:note")],
            MENU,
        ),
    )


async def show_activity(event: Message | CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await timeline(event, api)


async def show_period(callback: CallbackQuery, api: Api):
    await timeline(callback, api, callback.data.split(":")[2])


async def ask(callback: CallbackQuery, state: FSMContext):
    kind = "note" if callback.data == "activity:note" else "general"
    await state.set_state(NewActivity.title)
    await state.set_data({"type": kind})
    text = (
        "Send your note."
        if kind == "note"
        else ("What did you do? Add the time it took only if you measured it:\n<code>Studied Go (45 min)</code>")
    )
    await show(callback, text, keyboard([button("◀️ Back", "activity:show")]))


async def save(message: Message, api: Api, state: FSMContext):
    kind, text = (await state.get_data())["type"], message.text.strip()
    values = {"type": kind, "occurred_at": datetime.now(UTC).isoformat()}
    match = _MINUTES.search(text) if kind != "note" else None
    if match and int(match[1]):
        values["duration_seconds"], text = int(match[1]) * 60, text[: match.start()]
    first, _, rest = text.partition("\n")
    values |= {"title": first[:300], "description": text if len(first) > 300 else rest}
    await api.post("activity/", **values)
    await state.clear()
    await timeline(message, api, note="Saved.")


def create_router() -> Router:
    router = Router()
    router.message.register(show_activity, Command("activity"))
    router.callback_query.register(show_activity, F.data == "activity:show")
    router.callback_query.register(show_period, F.data.startswith("activity:period:"))
    router.callback_query.register(ask, F.data.in_({"activity:new", "activity:note"}))
    router.message.register(save, NewActivity.title, F.text & ~F.text.startswith("/"))
    return router
