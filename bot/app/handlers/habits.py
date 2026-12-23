from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, cut, esc, keyboard, number, show


class HabitValue(StatesGroup):
    value = State()


async def habits_view(event, api: Api):
    rows = await api.get("habits/day/")
    if not rows:
        await show(event, "No habits are due today. Create habits in the web app.", keyboard(MENU))
        return
    lines, buttons = ["🔁 <b>Habits today</b>", ""], []
    for row in rows:
        habit, mark = row["habit"], "✅" if row["is_completed"] else "▫️"
        amount = ""
        if habit["tracking"] != "boolean":
            amount = f": {number(row['value'])}/{number(habit['target'])} {esc(habit['unit'])}"
        unit = "wk" if habit["frequency"] == "weekly" else "d"
        streak = f"  🔥 {row['current_streak']} {unit}" if row["current_streak"] else ""
        lines.append(f"{mark} {esc(habit['name'])}{amount}{streak}")
        action = "toggle" if habit["tracking"] == "boolean" else "ask"
        buttons.append([button(f"{mark} {cut(habit['name'])}", f"habit:{action}:{habit['id']}")])
    await show(event, "\n".join(lines), keyboard(*buttons, MENU))


async def show_habits(event: Message | CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await habits_view(event, api)


async def toggle(callback: CallbackQuery, api: Api):
    pk = callback.data.split(":")[2]
    current = next((r for r in await api.get("habits/day/") if r["habit"]["id"] == pk), None)
    await api.post(f"habits/{pk}/log/", completed=not (current and current["is_completed"]))
    await habits_view(callback, api)


async def mark_done(callback: CallbackQuery, api: Api):
    """From a reminder. Pressing it twice must not undo it."""
    await api.post(f"habits/{callback.data.split(':')[2]}/log/", completed=True)
    await habits_view(callback, api)


async def ask_value(callback: CallbackQuery, api: Api, state: FSMContext):
    habit = await api.get(f"habits/{callback.data.split(':')[2]}/")
    await state.set_state(HabitValue.value)
    await state.set_data({"habit": habit["id"]})
    unit, pk = esc(habit["unit"]), habit["id"]
    text = (
        f"<b>{esc(habit['name'])}</b>\nTarget: {number(habit['target'])} {unit}\n\n"
        f"Send today's total in {unit}, or <code>+5</code> to add to it."
    )
    await show(
        callback,
        text,
        keyboard(
            [button("+1", f"habit:add:{pk}:1"), button("+5", f"habit:add:{pk}:5"), button("+10", f"habit:add:{pk}:10")],
            [button("✅ Full target", f"habit:done:{pk}")],
            [button("◀️ Back", "habits:show")],
        ),
    )


async def add_value(callback: CallbackQuery, api: Api, state: FSMContext):
    _, _, pk, amount = callback.data.split(":")
    await api.post(f"habits/{pk}/log/", increment=amount)
    await state.clear()
    await habits_view(callback, api)


async def receive_value(message: Message, api: Api, state: FSMContext):
    text = message.text.strip().replace(",", ".")
    try:
        float(text)
    except ValueError:
        await message.answer("Please send a number, such as 20 or +5.")
        return
    pk = (await state.get_data())["habit"]
    await api.post(f"habits/{pk}/log/", **{"increment" if text[0] in "+-" else "value": text.lstrip("+")})
    await state.clear()
    await habits_view(message, api)


def create_router() -> Router:
    router = Router()
    router.message.register(show_habits, Command("habits"))
    router.callback_query.register(show_habits, F.data == "habits:show")
    router.callback_query.register(toggle, F.data.startswith("habit:toggle:"))
    router.callback_query.register(mark_done, F.data.startswith("habit:done:"))
    router.callback_query.register(ask_value, F.data.startswith("habit:ask:"))
    router.callback_query.register(add_value, F.data.startswith("habit:add:"))
    router.message.register(receive_value, HabitValue.value, F.text & ~F.text.startswith("/"))
    return router
