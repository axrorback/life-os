"""Planning a day: free-form items, guided sections, templates and editing."""

from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from ..api import Api
from ..dates import today_for
from ..ui import (
    MARKS,
    MENU,
    PRIORITY,
    button,
    clock,
    cut,
    day_title,
    esc,
    grid,
    keyboard,
    parse_items,
    parse_time,
    show,
)

ITEM_HELP = (
    "Send your plans, one per line. Times and priority are optional:\n\n"
    "<code>09:00-10:30 Lecture\n14:00 Gym\nFinish the API !!</code>"
)


class Planning(StatesGroup):
    items = State()
    section = State()
    guided = State()


async def open_plan(api: Api, day: str, kind: str = "daily") -> dict:
    return await api.post("planning/plans/", date=day, kind=kind)


def item_line(item: dict) -> str:
    when = clock(item["start_time"])
    if item["end_time"]:
        when += f"–{clock(item['end_time'])}"
    project = f" <i>{esc(item['project_name'])}</i>" if item["project_name"] else ""
    title = f"{esc(item['title'])}{PRIORITY[item['priority']]}"
    return f"{MARKS[item['status']]} {when + '  ' if when else ''}{title}{project}"


def section_line(section: dict) -> str:
    when = clock(section["start_time"])
    if section["end_time"]:
        when += f"–{clock(section['end_time'])}"
    body = " · ".join(filter(None, [when, esc(section["content"])]))
    return f"<b>{esc(section['title'])}</b>" + (f": {body}" if body else "")


def plan_text(plan: dict) -> str:
    heading = f"Week of {plan['date']}" if plan["kind"] == "weekly" else day_title(plan["date"])
    lines = [f"🗓 <b>{heading}</b>", ""]
    lines += [item_line(item) for item in plan["items"]] or ["Nothing planned yet."]
    if plan["sections"]:
        lines += ["", *(section_line(section) for section in plan["sections"])]
    if plan["items"]:
        result = plan["performance"]
        lines += ["", f"{result['done']} of {result['planned']} done"]
    return "\n".join(lines)


def plan_keyboard(plan: dict) -> InlineKeyboardMarkup:
    pk = plan["id"]
    return keyboard(
        [button("➕ Add items", f"plan:add:{pk}"), button("🧭 Step by step", f"plan:guide:{pk}")],
        [button("🧩 Sections", f"plan:sections:{pk}"), button("📑 Templates", f"plan:templates:{pk}")],
        [button("✏️ Edit items", f"plan:edit:{pk}")] if plan["items"] else [],
        MENU,
    )


async def show_plan(event, plan: dict, note: str = ""):
    await show(event, (f"{note}\n\n" if note else "") + plan_text(plan), plan_keyboard(plan))


async def menu(event: Message | CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    today = await today_for(api)
    markup = keyboard(
        [button("Today", f"plan:open:{today}"), button("Tomorrow", f"plan:open:{today + timedelta(days=1)}")],
        [button("This week", f"plan:week:{today}"), button("Next week", f"plan:week:{today + timedelta(days=7)}")],
        MENU,
    )
    await show(event, "What are you planning?", markup)


async def open_day(callback: CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    _, action, day = callback.data.split(":")
    date.fromisoformat(day)
    await show_plan(callback, await open_plan(api, day, "weekly" if action == "week" else "daily"))


async def view(callback: CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await show_plan(callback, await api.get(f"planning/plans/{callback.data.split(':')[2]}/"))


# --- Adding items ---


async def ask_items(callback: CallbackQuery, state: FSMContext):
    pk = callback.data.split(":")[2]
    await state.set_state(Planning.items)
    await state.update_data(plan=pk)
    await show(callback, ITEM_HELP, keyboard([button("✔️ Finished", f"plan:view:{pk}")]))


async def add_items(message: Message, api: Api, state: FSMContext):
    pk = (await state.get_data())["plan"]
    for item in parse_items(message.text)[:30]:
        await api.post("planning/items/", plan=pk, **item)
    await show_plan(message, await api.get(f"planning/plans/{pk}/"), "Added. Send more, or use the buttons.")


# --- Sections ---


def split_section(text: str) -> dict:
    """ "07:00" or "09:00-17:00 Office" fill the times; the rest becomes the content."""
    text = text.strip()
    if only_time := parse_time(text):
        return {"start_time": only_time, "content": ""}
    first = parse_items(text)[0] if text and "\n" not in text else {}
    if "start_time" in first:
        fields = {key: first[key] for key in ("start_time", "end_time") if key in first}
        return {**fields, "content": first["title"]}
    parts = text.replace("–", "-").split("-")
    if len(parts) == 2 and (start := parse_time(parts[0])) and (end := parse_time(parts[1])):
        return {"start_time": start, "end_time": end, "content": ""}
    return {"content": text}


async def save_section(api: Api, plan: dict, title: str, text: str, key: str = "") -> None:
    values = split_section(text)
    existing = next((s for s in plan["sections"] if s["title"] == title), None)
    if existing:
        cleared = {"start_time": None, "end_time": None}
        await api.patch(f"planning/sections/{existing['id']}/", **{**cleared, **values})
    else:
        await api.post("planning/sections/", plan=plan["id"], key=key, title=title, **values)


async def list_sections(callback: CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    plan = await api.get(f"planning/plans/{callback.data.split(':')[2]}/")
    used = {s["title"] for s in plan["sections"]}
    suggestions = [s for s in await api.get("planning/plans/section-suggestions/") if s["title"] not in used]
    await state.update_data(plan=plan["id"], suggestions=suggestions)
    rows = [
        [
            button(f"✏️ {cut(s['title'], 24)}", f"sec:edit:{s['id']}"),
            button("⬆️", f"sec:up:{s['id']}"),
            button("🗑", f"sec:del:{s['id']}"),
        ]
        for s in plan["sections"]
    ]
    rows += grid([button(f"➕ {s['title']}", f"sec:new:{i}") for i, s in enumerate(suggestions)])
    rows += [[button("➕ Own section", "sec:own")], [button("◀️ Back", f"plan:view:{plan['id']}")]]
    await show(callback, "Choose a section to fill in. Every section is optional.", keyboard(*rows))


async def ask_section(callback: CallbackQuery, api: Api, state: FSMContext):
    parts, data = callback.data.split(":"), await state.get_data()
    if parts[1] == "edit":
        section = await api.get(f"planning/sections/{parts[2]}/")
        title, key, plan = section["title"], section["key"], section["plan"]
    elif "suggestions" not in data:
        await callback.answer("This list is out of date. Open Sections again.", show_alert=True)
        return
    elif parts[1] == "own":
        title, key, plan = "", "", data["plan"]
    else:
        suggestion = data["suggestions"][int(parts[2])]
        title, key, plan = suggestion["title"], suggestion["key"], data["plan"]
    await state.set_state(Planning.section)
    await state.set_data({"plan": plan, "title": title, "key": key})
    prompt = (
        f"<b>{esc(title)}</b>\nSend a time, a text, or both, such as <code>09:00-17:00 Office</code>."
        if title
        else "Send the section as <code>Title: text</code>."
    )
    await show(callback, prompt, keyboard([button("◀️ Back", f"plan:sections:{plan}")]))


async def receive_section(message: Message, api: Api, state: FSMContext):
    data = await state.get_data()
    title, text = data["title"], message.text
    if not title:
        title, _, text = message.text.partition(":")
        title = title.strip()[:80]
    plan = await api.get(f"planning/plans/{data['plan']}/")
    await save_section(api, plan, title, text, data["key"])
    await state.clear()
    await show_plan(message, await api.get(f"planning/plans/{data['plan']}/"), "Saved.")


async def change_section(callback: CallbackQuery, api: Api, state: FSMContext):
    _, action, pk = callback.data.split(":")
    section = await api.get(f"planning/sections/{pk}/")
    if action == "del":
        await api.delete(f"planning/sections/{pk}/")
    else:
        plan = await api.get(f"planning/plans/{section['plan']}/")
        ids = [s["id"] for s in plan["sections"]]
        index = ids.index(pk)
        if index:
            ids[index - 1], ids[index] = ids[index], ids[index - 1]
            await api.post(f"planning/plans/{plan['id']}/reorder-sections/", ids=ids)
    await list_sections(callback.model_copy(update={"data": f"plan:sections:{section['plan']}"}), api, state)


# --- Step by step ---


async def start_guide(callback: CallbackQuery, api: Api, state: FSMContext):
    steps = await api.get("planning/plans/section-suggestions/")
    await state.set_state(Planning.guided)
    await state.set_data({"plan": callback.data.split(":")[2], "steps": steps, "index": 0})
    await show_step(callback, state)


async def show_step(event, state: FSMContext):
    data = await state.get_data()
    step = data["steps"][data["index"]]
    text = (
        f"Step {data['index'] + 1} of {len(data['steps'])}\n\n<b>{esc(step['title'])}</b>\n"
        "Send a time, a text, or both. Skip what you do not need."
    )
    markup = keyboard([button("⏭ Skip", "guide:skip"), button("✔️ Finish", f"plan:view:{data['plan']}")])
    await show(event, text, markup)


async def next_step(event, api: Api, state: FSMContext):
    data = await state.get_data()
    if data["index"] + 1 < len(data["steps"]):
        await state.update_data(index=data["index"] + 1)
        await show_step(event, state)
        return
    await state.clear()
    await show_plan(event, await api.get(f"planning/plans/{data['plan']}/"), "Your plan is ready.")


async def receive_step(message: Message, api: Api, state: FSMContext):
    data = await state.get_data()
    step = data["steps"][data["index"]]
    plan = await api.get(f"planning/plans/{data['plan']}/")
    await save_section(api, plan, step["title"], message.text, step["key"])
    await next_step(message, api, state)


# --- Editing and templates ---


async def edit_items(callback: CallbackQuery, api: Api):
    plan = await api.get(f"planning/plans/{callback.data.split(':')[2]}/")
    rows = [[button(f"🗑 {cut(item['title'])}", f"plan:drop:{item['id']}")] for item in plan["items"][:40]]
    await show(
        callback,
        "Tap an item to remove it from the plan.",
        keyboard(*rows, [button("◀️ Back", f"plan:view:{plan['id']}")]),
    )


async def drop_item(callback: CallbackQuery, api: Api):
    pk = callback.data.split(":")[2]
    item = await api.get(f"planning/items/{pk}/")
    await api.delete(f"planning/items/{pk}/")
    await edit_items(callback.model_copy(update={"data": f"plan:edit:{item['plan']}"}), api)


async def list_templates(callback: CallbackQuery, api: Api, state: FSMContext):
    pk = callback.data.split(":")[2]
    await state.clear()
    await state.update_data(plan=pk)
    templates = (await api.get("planning/templates/", page_size=30))["results"]
    rows = [[button(cut(t["name"]), f"tpl:use:{t['id']}")] for t in templates]
    text = (
        "Choose a template to add to this plan."
        if templates
        else ("There are no templates yet. Save this plan as one to reuse it.")
    )
    await show(
        callback,
        text,
        keyboard(*rows, [button("💾 Save this plan", f"tpl:save:{pk}")], [button("◀️ Back", f"plan:view:{pk}")]),
    )


async def use_template(callback: CallbackQuery, api: Api, state: FSMContext):
    plan = (await state.get_data()).get("plan")
    if not plan:
        await callback.answer("Open the plan again first.", show_alert=True)
        return
    result = await api.post(f"planning/plans/{plan}/apply-template/", template=callback.data.split(":")[2])
    await show_plan(callback, result, "Template added.")


async def save_template(callback: CallbackQuery, api: Api):
    pk = callback.data.split(":")[2]
    plan = await api.get(f"planning/plans/{pk}/")
    kind = "week" if plan["kind"] == "weekly" else f"{date.fromisoformat(plan['date']):%A}"
    await api.post(f"planning/plans/{pk}/save-as-template/", name=f"My {kind}")
    await show_plan(callback, plan, f"Saved as “My {kind}”. You can rename it in the web app.")


def create_router() -> Router:
    router = Router()
    router.message.register(menu, Command("plan"))
    callback = router.callback_query
    callback.register(menu, F.data == "plan:menu")
    callback.register(open_day, F.data.startswith("plan:open:") | F.data.startswith("plan:week:"))
    callback.register(view, F.data.startswith("plan:view:"))
    callback.register(ask_items, F.data.startswith("plan:add:"))
    callback.register(list_sections, F.data.startswith("plan:sections:"))
    callback.register(change_section, F.data.startswith("sec:del:") | F.data.startswith("sec:up:"))
    callback.register(ask_section, F.data.startswith("sec:"))
    callback.register(start_guide, F.data.startswith("plan:guide:"))
    callback.register(next_step, F.data == "guide:skip", Planning.guided)
    callback.register(edit_items, F.data.startswith("plan:edit:"))
    callback.register(drop_item, F.data.startswith("plan:drop:"))
    callback.register(list_templates, F.data.startswith("plan:templates:"))
    callback.register(use_template, F.data.startswith("tpl:use:"))
    callback.register(save_template, F.data.startswith("tpl:save:"))
    typed = F.text & ~F.text.startswith("/")
    router.message.register(add_items, Planning.items, typed)
    router.message.register(receive_section, Planning.section, typed)
    router.message.register(receive_step, Planning.guided, typed)
    return router
