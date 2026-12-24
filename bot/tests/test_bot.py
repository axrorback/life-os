import httpx


def error(status, code, message="No"):
    return httpx.Response(status, json={"error": {"code": code, "message": message, "details": None}})


ME = {"email": "me@example.com", "display_name": "", "timezone": "Asia/Tashkent"}


async def test_unlinked_account_is_told_how_to_connect(talk):
    chat = talk(lambda request: error(401, "telegram_not_linked"))
    assert "not linked" in await chat.say("/start")
    assert "not linked" in await chat.say("/today")
    assert "not linked" in await chat.tap("habits:show")


async def test_deep_link_connects_the_account(talk):
    seen = {}

    def handler(request):
        if request.url.path.endswith("/telegram/link/"):
            seen["body"] = request.content
            return httpx.Response(200, json={})
        return httpx.Response(200, json=ME)

    chat = talk(handler)
    assert "Hello" in await chat.say("/start secret-code")
    assert b"secret-code" in seen["body"] and b"777" in seen["body"]


async def test_groups_are_ignored(talk):
    def handler(request):
        raise AssertionError("The API must not be asked for a group.")

    chat = talk(handler)
    assert await chat.say("/today", chat_type="group") == ""


async def test_api_errors_reach_the_user(talk):
    chat = talk(lambda request: error(400, "too_early", "The time for Asr has not come yet."))
    await chat.tap("prayer:done:asr:2026-03-10")
    assert "Asr has not come yet" in chat.alert
    broken = talk(lambda request: httpx.Response(502, text="<html>"))
    assert "had a problem" in await broken.say("/projects")


async def test_unreachable_server(talk):
    def handler(request):
        raise httpx.ConnectError("no route")

    assert "cannot be reached" in await talk(handler).say("/dashboard")


async def test_a_command_ends_an_open_conversation(talk):
    posted = []

    def handler(request):
        if request.method == "POST":
            posted.append(request.url.path)
        return httpx.Response(200, json=[])

    chat = talk(handler)
    await chat.tap("activity:new")
    await chat.say("/habits")
    await chat.say("just chatting")
    assert posted == []


async def test_uptime_view(talk):
    service = {
        "service": "telegram-bot",
        "label": "Telegram bot",
        "online": True,
        "version": "1",
        "uptime_seconds": 7200,
        "started_at": "2026-03-10T10:00:00Z",
        "first_deployed_at": "2026-02-26T06:00:00Z",
        "age_seconds": 1051200,
        "last_seen_at": None,
        "version_deployed_at": None,
        "start_count": 3,
    }
    offline = {**service, "service": "celery-beat", "label": "Celery beat", "online": False, "uptime_seconds": None}

    def handler(request):
        if request.url.path.endswith("/me/"):
            return httpx.Response(200, json=ME)
        return httpx.Response(200, json={"version": "1.0", "services": [service, offline]})

    chat = talk(handler)
    settings = await chat.say("/settings")
    assert "Bot uptime: <b>2 h 00 min</b>" in settings and "On the server for: <b>12 days 4 h</b>" in settings
    details = await chat.press("Uptime details")
    assert "10 Mar 2026, 15:00" in details and "(3 starts)" in details and "Celery beat: 🔴 offline" in details


async def test_mini_app_button_needs_https(talk):
    def has_button(public_url):
        from app.handlers.home import menu_keyboard

        chat = talk(lambda request: httpx.Response(200, json=ME), public_url=public_url)
        return any(b.web_app for row in menu_keyboard(chat.config).inline_keyboard for b in row)

    assert has_button("https://life.example.com") and not has_button("http://localhost:8080")


async def test_start_waits_for_telegram(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from aiogram.exceptions import TelegramNetworkError

    from app import main

    sleep = AsyncMock()
    monkeypatch.setattr(main.asyncio, "sleep", sleep)
    offline = TelegramNetworkError(method=None, message="offline")
    bot = SimpleNamespace(set_my_commands=AsyncMock(side_effect=[offline, offline, True]), delete_webhook=AsyncMock())
    await main.register(bot, SimpleNamespace(mode="polling"), [])
    assert [call.args[0] for call in sleep.await_args_list] == [5, 10]
    bot.delete_webhook.assert_awaited_once()


PERIODS = ("today", "week", "month", "year", "total")


def github_account(name, today, streak):
    return {"id": f"id-{name}", "name": name, "contributions_today": today, "streak": {"current": streak, "longest": 9}}


async def test_github_with_several_accounts(talk):
    accounts, sent = [github_account("Personal", 1, 3), github_account("Work <x>", 4, 2)], []

    def handler(request):
        if request.method == "POST":
            sent.append((request.url.path, request.read()))
            return httpx.Response(202, json={"started": 2})
        if request.url.path.endswith("/me/"):
            return httpx.Response(200, json=ME)
        shown = [a for a in accounts if a["id"] == request.url.params.get("account", a["id"])]
        numbers = dict.fromkeys(["commits_today", *(f"contributions_{p}" for p in PERIODS)], 5)
        rest = {"profile": None, "active_repositories": [], "last_synced_at": None, "is_connected": True}
        return httpx.Response(200, json={**numbers, **rest, "accounts": shown, "streak": {"current": 7, "longest": 9}})

    chat = talk(handler)
    together = await chat.say("/github")
    assert "2 GitHub accounts" in together and "Streak: 7 days" in together
    assert "• Personal: 1 today, 🔥 3" in together and "• Work &lt;x&gt;: 4 today, 🔥 2" in together
    await chat.press("Sync now")
    assert sent == [("/api/v1/integrations/connections/sync-all/", b'{"provider":"github"}')]
    assert "started" in chat.alert
    one = await chat.press("Work")
    assert "🐙 <b>Work &lt;x&gt;</b>" in one and "By account" not in one
    assert "2 GitHub accounts" in await chat.press("All accounts")


async def test_connected_accounts(talk):
    def connection(name, status, error=""):
        return {
            "name": name,
            "status": status,
            "last_error": error,
            "is_syncing": False,
            "last_synced_at": "2026-03-10T10:00:00Z",
        }

    google = [
        connection("Personal", "connected"),
        connection("Work", "needs_reauth", "Connect it again."),
        connection("Old", "disconnected"),
    ]
    providers = [
        {"name": "Google", "connect_method": "oauth", "connections": google},
        {"name": "Notion", "connect_method": "token", "connections": []},
    ]

    def handler(request):
        if request.method == "POST":
            return httpx.Response(202, json={"started": 0})
        return httpx.Response(200, json=ME if request.url.path.endswith("/me/") else providers)

    chat = talk(handler)
    text = await chat.say("/accounts")
    assert "🟢 Personal: 10 Mar 2026, 15:00" in text and "🔴 Work" in text and "Connect it again." in text
    assert "Old" not in text and "Notion" not in text
    await chat.press("Sync all")
    assert "Nothing to sync" in chat.alert
