"""Evening review: what was done, what was missed, what moves to tomorrow."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, cut, day_title, esc, keyboard, rate, show
from .plan import item_line, open_plan


class Reviewing(StatesGroup):
    note = State()


async def show_review(event, plan: dict):
    lines = [f"🌙 <b>Review: {day_title(plan['date'])}</b>", ""]
    lines += [item_line(item) for item in plan["items"]] or ["Nothing was planned for this day."]
    open_items = [item for item in plan["items"] if item["status"] in ("planned", "missed")]
    rows = []
    for item in open_items[:20]:
        pk = item["id"]
        rows += [
            [button(cut(item["title"]), f"review:noop:{pk}")],
            [
                button("✅ Done", f"review:done:{pk}"),
                button("➡️ Tomorrow", f"review:move:{pk}"),
                button("❌ Missed", f"review:miss:{pk}"),
            ],
        ]
    if open_items:
        lines += ["", "What did you complete, and what should move to tomorrow?"]
    rows += [[button("✔️ Finish review", f"review:finish:{plan['id']}")], MENU]
    await show(event, "\n".join(lines), keyboard(*rows))


async def open_review(callback: CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await show_review(callback, await open_plan(api, callback.data.split(":")[2]))


async def decide(callback: CallbackQuery, api: Api):
    _, action, pk = callback.data.split(":")
    item = await api.get(f"planning/items/{pk}/")
    if action == "move":
        await api.post(f"planning/items/{pk}/move/")
    elif action != "noop":
        await api.post(f"planning/items/{pk}/status/", status={"done": "done", "miss": "missed"}[action])
    await show_review(callback, await api.get(f"planning/plans/{item['plan']}/"))


async def ask_rating(callback: CallbackQuery):
    pk = callback.data.split(":")[2]
    await show(
        callback,
        "How was your day?",
        keyboard(
            [button(face, f"rate:{value}:{pk}") for value, face in enumerate("😞😕😐🙂😄", start=1)],
            [button("Skip", f"rate:0:{pk}")],
        ),
    )


async def ask_note(callback: CallbackQuery, state: FSMContext):
    _, rating, pk = callback.data.split(":")
    await state.set_state(Reviewing.note)
    await state.set_data({"plan": pk, "rating": int(rating) or None})
    await show(callback, "Anything to remember about today? Send a note.", keyboard([button("Skip", "review:close")]))


async def finish(event: Message | CallbackQuery, api: Api, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    values = {"rating": data["rating"]} if data["rating"] else {}
    if isinstance(event, Message):
        values["note"] = event.text
    plan = await api.post(f"planning/plans/{data['plan']}/review/", **values)
    result = plan["performance"]
    lines = [
        f"🌙 <b>{day_title(plan['date'])} is closed</b>",
        "",
        f"Planned: {result['planned']}",
        f"Done: {result['done']}",
        f"Missed: {result['missed']}",
        f"Moved: {result['moved']}",
        f"Completion: {rate(result['rate'])}",
    ]
    if plan["review_note"]:
        lines += ["", f"<i>{esc(plan['review_note'])}</i>"]
    await show(event, "\n".join(lines), keyboard([button("📝 Plan another day", "plan:menu")], MENU))


def create_router() -> Router:
    router = Router()
    callback = router.callback_query
    callback.register(open_review, F.data.startswith("review:open:"))
    callback.register(ask_rating, F.data.startswith("review:finish:"))
    callback.register(finish, F.data == "review:close", Reviewing.note)
    callback.register(decide, F.data.regexp(r"^review:(done|move|miss|noop):"))
    callback.register(ask_note, F.data.startswith("rate:"))
    router.message.register(finish, Reviewing.note, F.text & ~F.text.startswith("/"))
    return router
