from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, cut, esc, grid, keyboard, moment, show
from .integrations import NOTHING_TO_SYNC


async def show_github(event: Message | CallbackQuery, api: Api):
    """All accounts together, or one of them after a tap on its name."""
    account = event.data.split(":")[2] if isinstance(event, CallbackQuery) and event.data.count(":") == 2 else ""
    await github_view(event, api, account)


async def github_view(event: Message | CallbackQuery, api: Api, account: str = ""):
    data = await api.get("github/overview/", **({"account": account} if account else {}))
    if not data["is_connected"] and not data["contributions_total"] and not account:
        await show(event, "GitHub is not connected. Connect it in the web app under Integrations.", keyboard(MENU))
        return
    accounts, streak, zone = data["accounts"], data["streak"], await api.zone()
    several = not account and len(accounts) > 1
    name = f"{len(accounts)} GitHub accounts" if several else accounts[0]["name"] if accounts else "GitHub"
    lines = [
        f"🐙 <b>{esc(name)}</b>",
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
    if several:
        lines += ["", "<b>By account</b>"]
        lines += [
            f"• {esc(a['name'])}: {a['contributions_today']} today, 🔥 {a['streak']['current']}" for a in accounts
        ]
    if data["active_repositories"]:
        lines += ["", "<b>Active in the last 30 days</b>"]
        lines += [f"• {esc(r['full_name'])}: {r['recent_commits']} commits" for r in data["active_repositories"][:5]]
    lines += ["", f"<i>Synced {moment(data['last_synced_at'], zone)}</i>"]
    choices = [button(cut(a["name"], 24), f"github:show:{a['id']}") for a in accounts] if several else []
    sync = [button("🔄 Sync now", "github:sync")] if data["is_connected"] and not account else []
    back = [button("◀️ All accounts", "github:show")] if account else []
    await show(event, "\n".join(lines), keyboard(*grid(choices), sync, back, MENU))


async def sync(callback: CallbackQuery, api: Api):
    result = await api.post("integrations/connections/sync-all/", provider="github")
    text = "Synchronisation started. Open GitHub again in a minute." if result["started"] else NOTHING_TO_SYNC
    await callback.answer(text, show_alert=True)


def create_router() -> Router:
    router = Router()
    router.message.register(show_github, Command("github"))
    router.callback_query.register(show_github, F.data.startswith("github:show"))
    router.callback_query.register(sync, F.data == "github:sync")
    return router
