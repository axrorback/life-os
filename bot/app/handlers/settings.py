"""Settings, including how long the bot and the rest of the platform have been running."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, clock, duration, esc, grid, keyboard, moment, parse_time, show

SWITCHES = {
    "morning": "Morning schedule",
    "evening": "Evening planning",
    "review": "Day review",
    "habits": "Habit reminders",
    "prayers": "Prayer reminders",
    "backups": "Backup results",
    "reports": "Finished reports",
    "integrations": "Integration problems",
}
TIMES = {"morning": "Morning schedule", "evening": "Evening planning", "review": "Day review"}


class ChangeTime(StatesGroup):
    time = State()


def uptime_text(status: dict, zone) -> str:
    bot = next(s for s in status["services"] if s["service"] == "telegram-bot")
    lines = ["⏱ <b>Uptime</b>", "", "<b>Telegram bot</b>"]
    if bot["online"]:
        lines.append(f"Running for: <b>{duration(bot['uptime_seconds'])}</b>")
        lines.append(f"Started: {moment(bot['started_at'], zone)}")
    if bot["first_deployed_at"]:
        starts = f"{bot['start_count']} start{'s' if bot['start_count'] != 1 else ''}"
        lines.append(f"First deployed: {moment(bot['first_deployed_at'], zone)}")
        lines.append(f"On the server for: <b>{duration(bot['age_seconds'])}</b> ({starts})")
    lines += ["", "<b>All services</b>"]
    for service in status["services"]:
        state = f"🟢 {duration(service['uptime_seconds'])}" if service["online"] else "🔴 offline"
        lines.append(f"{esc(service['label'])}: {state}")
    lines += ["", f"Version: <code>{esc(status['version'])}</code>"]
    return "\n".join(lines)


async def show_settings(event: Message | CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    me, status = await api.me(), await api.get("system/status/")
    bot = next(s for s in status["services"] if s["service"] == "telegram-bot")
    text = "\n".join(
        [
            "⚙️ <b>Settings</b>",
            "",
            f"Account: {esc(me['email'])}",
            f"Timezone: {esc(me['timezone'])}",
            f"Bot uptime: <b>{duration(bot['uptime_seconds'])}</b>",
            f"On the server for: <b>{duration(bot['age_seconds'])}</b>",
        ]
    )
    await show(
        event,
        text,
        keyboard(
            [button("⏱ Uptime details", "settings:uptime")],
            [button("🔔 Notifications", "settings:notify"), button("🕰 Times", "settings:times")],
            [button("🔌 Connected accounts", "accounts:show")],
            [button("✉️ Test notification", "settings:test")],
            MENU,
        ),
    )


async def show_uptime(callback: CallbackQuery, api: Api):
    text = uptime_text(await api.get("system/status/"), await api.zone())
    await show(callback, text, keyboard([button("🔄 Refresh", "settings:uptime")], [button("◀️ Back", "settings:show")]))


async def notifications_view(event, api: Api):
    prefs = await api.get("notifications/preferences/")
    rows = [
        [button(f"{'🔔' if prefs[f'{key}_enabled'] else '🔕'} {label}", f"notify:{key}")]
        for key, label in SWITCHES.items()
    ]
    await show(event, "Tap to turn a notification on or off.", keyboard(*rows, [button("◀️ Back", "settings:show")]))


async def show_notifications(callback: CallbackQuery, api: Api):
    await notifications_view(callback, api)


async def toggle(callback: CallbackQuery, api: Api):
    field = f"{callback.data.split(':')[1]}_enabled"
    prefs = await api.get("notifications/preferences/")
    await api.patch("notifications/preferences/", **{field: not prefs[field]})
    await notifications_view(callback, api)


async def times_view(event, api: Api):
    prefs = await api.get("notifications/preferences/")
    buttons = [button(f"{label}: {clock(prefs[f'{key}_time'])}", f"time:{key}") for key, label in TIMES.items()]
    await show(event, "Tap a time to change it.", keyboard(*grid(buttons, 1), [button("◀️ Back", "settings:show")]))


async def show_times(callback: CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await times_view(callback, api)


async def ask_time(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":")[1]
    await state.set_state(ChangeTime.time)
    await state.set_data({"key": key})
    await show(
        callback,
        f"<b>{TIMES[key]}</b>\nSend the new time, such as <code>21:30</code>.",
        keyboard([button("◀️ Back", "settings:times")]),
    )


async def receive_time(message: Message, api: Api, state: FSMContext):
    value = parse_time(message.text)
    if value is None:
        await message.answer("Please send a time as HH:MM, such as 21:30.")
        return
    await api.patch("notifications/preferences/", **{f"{(await state.get_data())['key']}_time": value})
    await state.clear()
    await times_view(message, api)


async def send_test(callback: CallbackQuery, api: Api):
    await api.post("notifications/test/")
    await callback.answer("A test notification is on its way.")


def create_router() -> Router:
    router = Router()
    router.message.register(show_settings, Command("settings"))
    callback = router.callback_query
    callback.register(show_settings, F.data == "settings:show")
    callback.register(show_uptime, F.data == "settings:uptime")
    callback.register(show_notifications, F.data == "settings:notify")
    callback.register(show_times, F.data == "settings:times")
    callback.register(send_test, F.data == "settings:test")
    callback.register(toggle, F.data.startswith("notify:"))
    callback.register(ask_time, F.data.startswith("time:"))
    router.message.register(receive_time, ChangeTime.time, F.text & ~F.text.startswith("/"))
    return router
