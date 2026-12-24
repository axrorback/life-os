from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message, WebAppInfo

from ..api import Api, NotLinked, ServiceApi
from ..config import Config
from ..middleware import NOT_LINKED
from ..ui import MENU, bar, button, day_title, esc, keyboard, rate, show

COMMANDS = {
    "dashboard": "Overview of today",
    "today": "Today's plan and tasks",
    "plan": "Plan a day",
    "habits": "Habits",
    "prayers": "Prayers and qazo",
    "github": "GitHub statistics",
    "projects": "Projects",
    "activity": "Activity timeline",
    "reports": "PDF reports",
    "save": "Save photos, videos and files",
    "files": "Saved files",
    "accounts": "Connected accounts",
    "settings": "Settings and uptime",
    "cancel": "Stop the current step",
}


def menu_keyboard(config: Config):
    rows = [
        [button("📋 Today", "today:show"), button("🗓 Plan", "plan:menu")],
        [button("🔁 Habits", "habits:show"), button("🕌 Prayers", "prayers:show")],
        [button("📁 Projects", "projects:show"), button("🐙 GitHub", "github:show")],
        [button("🕒 Activity", "activity:show"), button("📄 Reports", "reports:show")],
        [button("🗂 Files", "files:all"), button("⚙️ Settings", "settings:show")],
    ]
    if config.web_app_url:
        rows.append([InlineKeyboardButton(text="🌐 Open web app", web_app=WebAppInfo(url=config.web_app_url))])
    return keyboard(*rows)


def dashboard_text(data: dict) -> str:
    today, streaks = data["today"], data["streaks"]
    lines = [
        f"<b>{day_title(data['date'])}</b>",
        "",
        f"Productivity  {bar(today['productivity'])}  {rate(today['productivity'])}",
        "",
        f"✅ Tasks completed: {today['tasks_completed']}",
        f"🗓 Plan: {today['plan_done']}/{today['plan_total']}",
        f"🔁 Habits: {today['habits_done']}/{today['habits_expected']}",
        f"🕌 Prayers: {today['prayers_completed']}/5",
        f"🐙 Contributions: {today['contributions']}",
        f"🕒 Activities: {today['activities']}",
        "",
        f"This week: {rate(data['week']['productivity'])} productivity",
        f"GitHub streak: {streaks['github']['current']} days",
    ]
    if data["deadlines"]:
        lines += ["", "<b>Deadlines</b>"]
        for row in data["deadlines"][:5]:
            lines.append(f"{'⚠️' if row['is_overdue'] else '•'} {esc(row['title'])} ({row['date']})")
    return "\n".join(lines)


async def dashboard(event: Message | CallbackQuery, api: Api, config: Config, state: FSMContext):
    await state.set_state(None)
    await show(event, dashboard_text(await api.get("analytics/dashboard/")), menu_keyboard(config))


async def start(
    message: Message, command: CommandObject, api: Api, service: ServiceApi, config: Config, state: FSMContext
):
    await state.clear()
    if command.args:
        user = message.from_user
        await service.link(command.args, user.id, user.username or "", user.first_name)
        await message.answer("✅ Your account is linked.")
    try:
        me = await api.me()
    except NotLinked:
        await message.answer(NOT_LINKED)
        return
    name = esc(me["display_name"] or message.from_user.first_name)
    await message.answer(f"Hello, {name}! What would you like to do?", reply_markup=menu_keyboard(config))


async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Cancelled.", reply_markup=keyboard(MENU))


def create_router() -> Router:
    router = Router()
    router.message.register(start, CommandStart())
    router.message.register(cancel, Command("cancel"))
    router.message.register(dashboard, Command("dashboard", "menu"))
    router.callback_query.register(dashboard, F.data == "menu")
    return router
