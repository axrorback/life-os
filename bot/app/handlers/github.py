from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, esc, keyboard, moment, show


async def show_github(event: Message | CallbackQuery, api: Api):
    data = await api.get("github/overview/")
    if not data["is_connected"] and not data["contributions_total"]:
        await show(event, "GitHub is not connected. Connect it in the web app under Integrations.", keyboard(MENU))
        return
    streak, zone = data["streak"], await api.zone()
    lines = [
        f"🐙 <b>{esc(data['profile']['login']) if data['profile'] else 'GitHub'}</b>",
        "",
        f"Commits today: {data['commits_today']}",
        f"Contributions today: {data['contributions_today']}",
        f"This week: {data['contributions_week']}",
        f"This month: {data['contributions_month']}",
        f"This year: {data['contributions_year']}",
        f"All time: {data['contributions_total']}",
        "",
        f"🔥 Streak: {streak['current']} days (longest {streak['longest']})",
    ]
    if data["active_repositories"]:
        lines += ["", "<b>Active in the last 30 days</b>"]
        lines += [f"• {esc(r['full_name'])}: {r['recent_commits']} commits" for r in data["active_repositories"][:5]]
    lines += ["", f"<i>Synced {moment(data['last_synced_at'], zone)}</i>"]
    sync = [button("🔄 Sync now", "github:sync")] if data["is_connected"] else []
    await show(event, "\n".join(lines), keyboard(sync, MENU))


async def sync(callback: CallbackQuery, api: Api):
    connections = (await api.get("integrations/connections/"))["results"]
    connection = next((c for c in connections if c["provider"] == "github"), None)
    if connection is None:
        await callback.answer("GitHub is not connected.", show_alert=True)
        return
    await api.post(f"integrations/connections/{connection['id']}/sync/")
    await callback.answer("Synchronisation started. Open GitHub again in a minute.", show_alert=True)


def create_router() -> Router:
    router = Router()
    router.message.register(show_github, Command("github"))
    router.callback_query.register(show_github, F.data == "github:show")
    router.callback_query.register(sync, F.data == "github:sync")
    return router
