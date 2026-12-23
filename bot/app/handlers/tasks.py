"""Today: tick off plan items and tasks, and add new tasks."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..dates import today_for
from ..ui import MARKS, MENU, PRIORITY, button, cut, esc, keyboard, parse_items, show
from .plan import open_plan, plan_text


class NewTask(StatesGroup):
    title = State()


async def today_view(event, api: Api, note: str = ""):
    today = await today_for(api)
    plan = await open_plan(api, str(today))
    planned = {item["task"] for item in plan["items"]}
    overdue = (await api.get("tasks/", bucket="overdue", page_size=20))["results"]
    due = (await api.get("tasks/", bucket="today", page_size=50))["results"]
    extra = [task for task in [*overdue, *due] if task["id"] not in planned]
    text = (f"{note}\n\n" if note else "") + plan_text(plan)
    if extra:
        text += "\n\n<b>Other tasks</b>"
        for task in extra:
            mark = "✅" if task["status"] == "done" else "▫️"
            late = f" (due {task['due_date']})" if task in overdue else ""
            text += f"\n{mark} {esc(task['title'])}{PRIORITY[task['priority']]}{late}"
    rows = [
        [button(f"{MARKS[i['status']]} {cut(i['title'])}", f"item:toggle:{i['id']}")]
        for i in plan["items"]
        if i["status"] != "moved"
    ]
    rows += [
        [button(f"{'✅' if t['status'] == 'done' else '▫️'} {cut(t['title'])}", f"task:toggle:{t['id']}")] for t in extra
    ]
    await show(
        event,
        text,
        keyboard(
            *rows[:40],
            [button("➕ Add task", "task:new"), button("✏️ Edit plan", f"plan:view:{plan['id']}")],
            [button("🌙 Review day", f"review:open:{today}"), *MENU],
        ),
    )


async def show_today(event: Message | CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await today_view(event, api)


async def toggle_item(callback: CallbackQuery, api: Api):
    path = f"planning/items/{callback.data.split(':')[2]}/"
    item = await api.get(path)
    await api.post(f"{path}status/", status="planned" if item["status"] == "done" else "done")
    await today_view(callback, api)


async def toggle_task(callback: CallbackQuery, api: Api):
    path = f"tasks/{callback.data.split(':')[2]}/"
    task = await api.get(path)
    await api.patch(path, status="todo" if task["status"] == "done" else "done")
    await today_view(callback, api)


async def ask_task(callback: CallbackQuery, state: FSMContext):
    await state.set_state(NewTask.title)
    await show(
        callback,
        "Send the task for today. Several lines add several tasks.",
        keyboard([button("◀️ Back", "today:show")]),
    )


async def add_task(message: Message, api: Api, state: FSMContext):
    today = await today_for(api)
    plan = await open_plan(api, str(today))
    items = parse_items(message.text)[:30]
    for item in items:
        values = {"title": item["title"], "due_date": str(today)}
        if "priority" in item:
            values["priority"] = item["priority"]
        if "start_time" in item:
            values["due_time"] = item["start_time"]
        task = await api.post("tasks/", **values)
        times = {key: item[key] for key in ("start_time", "end_time") if key in item}
        await api.post("planning/items/", plan=plan["id"], task=task["id"], priority=task["priority"], **times)
    await state.clear()
    await today_view(message, api, "Added.")


def create_router() -> Router:
    router = Router()
    router.message.register(show_today, Command("today"))
    router.callback_query.register(show_today, F.data == "today:show")
    router.callback_query.register(toggle_item, F.data.startswith("item:toggle:"))
    router.callback_query.register(toggle_task, F.data.startswith("task:toggle:"))
    router.callback_query.register(ask_task, F.data == "task:new")
    router.message.register(add_task, NewTask.title, F.text & ~F.text.startswith("/"))
    return router
