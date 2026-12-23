from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..dates import today_for
from ..ui import MENU, button, day_title, grid, keyboard, moment, show

LABELS = {"bomdod": "Bomdod", "peshin": "Peshin", "asr": "Asr", "shom": "Shom", "xufton": "Xufton"}


async def day_view(event, api: Api, day: str):
    data, streaks, zone = await api.get("prayers/day/", date=day), await api.get("prayers/streaks/"), await api.zone()
    lines, rows = [f"🕌 <b>{day_title(day)}</b>", ""], []
    for slot in data["prayers"]:
        record, name = slot["record"], slot["prayer"]
        if record is None:
            mark, state = ("▫️", "") if slot["has_started"] else ("🕒", "")
        elif record["status"] == "completed":
            mark, state = "✅", " late" if record["timeliness"] == "late" else " on time"
        else:
            mark, state = "❌", " missed"
        streak = streaks[name]["current"]
        fire = f"  🔥 {streak}" if streak else ""
        lines.append(f"{mark} <b>{slot['label']}</b> {moment(slot['time'], zone, '%H:%M')}{state}{fire}")
        if slot["has_started"]:
            rows.append([button(f"{mark} {slot['label']}", f"prayer:ask:{name}:{day}")])
    lines += ["", f"{data['completed']} of 5 completed"]
    today = await today_for(api)
    navigation = [button("◀️ Previous day", f"prayers:day:{_shift(day, -1)}")]
    if day < str(today):
        navigation.append(button("Next day ▶️", f"prayers:day:{_shift(day, 1)}"))
    rows += [navigation, [button("📿 Qazo", "qazo:show"), button("📊 This month", "prayers:stats")], MENU]
    await show(event, "\n".join(lines), keyboard(*rows))


def _shift(day: str, by: int) -> str:
    return str(date.fromisoformat(day) + timedelta(days=by))


async def show_today(event: Message | CallbackQuery, api: Api):
    await day_view(event, api, str(await today_for(api)))


async def show_day(callback: CallbackQuery, api: Api):
    await day_view(callback, api, callback.data.split(":")[2])


async def ask(callback: CallbackQuery):
    _, _, name, day = callback.data.split(":")
    await show(
        callback,
        f"<b>{LABELS[name]}</b>, {day_title(day)}",
        keyboard(
            [button("✅ On time", f"prayer:ontime:{name}:{day}"), button("🕒 Late", f"prayer:late:{name}:{day}")],
            [button("❌ Missed (adds qazo)", f"prayer:miss:{name}:{day}")],
            [button("↩️ Clear", f"prayer:clear:{name}:{day}"), button("◀️ Back", f"prayers:day:{day}")],
        ),
    )


async def record(callback: CallbackQuery, api: Api):
    _, action, name, day = callback.data.split(":")
    if action == "clear":
        await api.delete("prayers/records/", prayer=name, date=day)
    else:
        extra = {"ontime": {"timeliness": "on_time"}, "late": {"timeliness": "late"}}.get(action, {})
        status = "missed" if action == "miss" else "completed"
        await api.post("prayers/records/", prayer=name, date=day, status=status, **extra)
    await day_view(callback, api, day)


async def qazo_view(event, api: Api):
    balance = await api.get("prayers/qazo/balance/")
    lines = ["📿 <b>Qazo</b>", ""]
    lines += [f"{LABELS[k]}: <b>{v['balance']}</b> left, {v['completed']} made up" for k, v in balance.items()]
    lines += ["", "Tap a prayer after you make one up."]
    made = [button(f"✅ {LABELS[k]}", f"qazo:completed:{k}") for k, v in balance.items() if v["balance"]]
    owed = [button(f"➕ {LABELS[k]}", f"qazo:owed:{k}") for k in balance]
    await show(event, "\n".join(lines), keyboard(*grid(made, 3), *grid(owed, 3), [button("◀️ Back", "prayers:show")]))


async def show_qazo(callback: CallbackQuery, api: Api):
    await qazo_view(callback, api)


async def change_qazo(callback: CallbackQuery, api: Api):
    _, kind, name = callback.data.split(":")
    await api.post("prayers/qazo/", prayer=name, kind=kind)
    await qazo_view(callback, api)


async def show_stats(callback: CallbackQuery, api: Api):
    data = await api.get("prayers/statistics/", period="month")
    lines = ["📊 <b>This month</b>", ""]
    for row in data["prayers"]:
        lines.append(
            f"<b>{row['label']}</b>: {row['completed']}/{row['expected']}, {row['on_time']} on time, "
            f"{row['late']} late, {row['missed']} missed"
        )
    total = "no data" if data["rate"] is None else f"{data['rate']}%"
    await show(callback, "\n".join([*lines, "", f"Overall: {total}"]), keyboard([button("◀️ Back", "prayers:show")]))


def create_router() -> Router:
    router = Router()
    router.message.register(show_today, Command("prayers"))
    callback = router.callback_query
    callback.register(show_today, F.data == "prayers:show")
    callback.register(show_stats, F.data == "prayers:stats")
    callback.register(show_day, F.data.startswith("prayers:day:"))
    callback.register(ask, F.data.startswith("prayer:ask:"))
    callback.register(record, F.data.startswith("prayer:"))
    callback.register(show_qazo, F.data == "qazo:show")
    callback.register(change_qazo, F.data.startswith("qazo:"))
    return router
