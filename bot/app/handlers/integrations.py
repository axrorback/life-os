"""Connected accounts: their state, and synchronisation by hand. Connecting happens in the web app."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, esc, keyboard, moment, show

NOTHING_TO_SYNC = "Nothing to sync: no account is connected, or a sync is already running."
MARKS = {"connected": "🟢", "error": "🟠", "needs_reauth": "🔴"}


async def show_integrations(event: Message | CallbackQuery, api: Api):
    providers, zone = await api.get("integrations/providers/"), await api.zone()
    lines, syncable = ["🔌 <b>Connected accounts</b>"], False
    for provider in providers:
        active = [c for c in provider["connections"] if c["status"] != "disconnected"]
        if not active:
            continue
        lines += ["", f"<b>{esc(provider['name'])}</b>"]
        for connection in active:
            state = "syncing now" if connection["is_syncing"] else moment(connection["last_synced_at"], zone)
            lines.append(f"{MARKS[connection['status']]} {esc(connection['name'])}: {state}")
            if connection["last_error"]:
                lines.append(f"<i>{esc(connection['last_error'])}</i>")
        syncable = syncable or provider["connect_method"] != "generated"
    if len(lines) == 1:
        lines += ["", "None yet."]
    lines += ["", "Add and remove accounts in the web app under Integrations."]
    sync = [button("🔄 Sync all", "accounts:sync")] if syncable else []
    await show(event, "\n".join(lines), keyboard(sync, [button("◀️ Settings", "settings:show"), *MENU]))


async def sync_all(callback: CallbackQuery, api: Api):
    started = (await api.post("integrations/connections/sync-all/"))["started"]
    text = f"Synchronisation started for {started} account{'s' if started != 1 else ''}."
    await callback.answer(text if started else NOTHING_TO_SYNC, show_alert=True)


def create_router() -> Router:
    router = Router()
    router.message.register(show_integrations, Command("accounts"))
    router.callback_query.register(show_integrations, F.data == "accounts:show")
    router.callback_query.register(sync_all, F.data == "accounts:sync")
    return router
