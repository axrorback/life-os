from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, bar, button, cut, duration, esc, keyboard, moment, rate, show


class ProjectNote(StatesGroup):
    body = State()


async def show_projects(event: Message | CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    projects = (await api.get("projects/", status="active", page_size=30))["results"]
    if not projects:
        await show(event, "There are no active projects. Add them in the web app.", keyboard(MENU))
        return
    work = {row["project_id"]: row for row in await api.get("projects/work/", period="week")}
    lines, rows = ["📁 <b>Active projects</b>", ""], []
    for project in projects:
        week = work.get(project["id"])
        note = (
            f", {week['activities']} activities this week"
            if week
            else (" 💤 inactive" if project["is_inactive"] else "")
        )
        lines.append(f"• <b>{esc(project['name'])}</b> {rate(project['progress'])}{note}")
        rows.append([button(cut(project["name"]), f"project:open:{project['id']}")])
    await show(event, "\n".join(lines), keyboard(*rows, MENU))


async def show_project(callback: CallbackQuery, api: Api, state: FSMContext):
    await state.clear()
    await project_view(callback, api, callback.data.split(":")[2])


async def project_view(event, api: Api, pk: str):
    project, zone = await api.get(f"projects/{pk}/"), await api.zone()
    work = next((r for r in await api.get("projects/work/", period="month") if r["project_id"] == pk), None)
    tasks = (await api.get("tasks/", project=pk, is_open=True, page_size=10))["results"]
    commits = await api.get(f"projects/{pk}/commits/")
    lines = [f"📁 <b>{esc(project['name'])}</b>", f"{bar(project['progress'])} {rate(project['progress'])}"]
    if project["target_date"]:
        lines.append(f"Target: {project['target_date']}")
    if work:
        lines.append(f"This month: {work['activities']} activities, {work['commits']} commits")
        if work["tracked_seconds"]:
            lines.append(f"Recorded time this month: {duration(work['tracked_seconds'])}")
    lines.append(f"Last activity: {moment(project['last_activity_at'], zone)}")
    if tasks:
        lines += ["", "<b>Open tasks</b>", *(f"▫️ {esc(t['title'])}" for t in tasks)]
    if commits:
        lines += ["", "<b>Latest commits</b>"]
        lines += [f"• {esc(cut(c['message'].splitlines()[0], 70))}" for c in commits[:5]]
    await show(
        event,
        "\n".join(lines),
        keyboard([button("📝 Add note", f"project:note:{pk}")], [button("◀️ Projects", "projects:show"), *MENU]),
    )


async def ask_note(callback: CallbackQuery, state: FSMContext):
    pk = callback.data.split(":")[2]
    await state.set_state(ProjectNote.body)
    await state.set_data({"project": pk})
    await show(callback, "Send the note for this project.", keyboard([button("◀️ Back", f"project:open:{pk}")]))


async def save_note(message: Message, api: Api, state: FSMContext):
    pk = (await state.get_data())["project"]
    await api.post("projects/notes/", project=pk, body=message.text)
    await state.clear()
    await message.answer("📝 Note saved.")
    await project_view(message, api, pk)


def create_router() -> Router:
    router = Router()
    router.message.register(show_projects, Command("projects"))
    router.callback_query.register(show_projects, F.data == "projects:show")
    router.callback_query.register(show_project, F.data.startswith("project:open:"))
    router.callback_query.register(ask_note, F.data.startswith("project:note:"))
    router.message.register(save_note, ProjectNote.body, F.text & ~F.text.startswith("/"))
    return router
