"""The bot against a running API. CI starts one; locally see docs/development.md.

Needs E2E_API_URL, E2E_EMAIL, E2E_PASSWORD and BOT_SERVICE_TOKEN.
"""

import os
import re

import httpx
import pytest

from app.api import create_http
from app.handlers.home import COMMANDS

from .conftest import Conversation

API = os.environ.get("E2E_API_URL")
pytestmark = pytest.mark.skipif(not API, reason="E2E_API_URL is not set")


@pytest.fixture
async def web():
    async with httpx.AsyncClient(base_url=f"{API}/api/v1/") as client:
        credentials = {"email": os.environ["E2E_EMAIL"], "password": os.environ["E2E_PASSWORD"]}
        login = await client.post("accounts/auth/login/", json=credentials)
        client.headers["Authorization"] = f"Bearer {login.json()['access']}"
        yield client


@pytest.fixture
async def chat(web):
    async with create_http(API, os.environ["BOT_SERVICE_TOKEN"]) as http:
        conversation = Conversation(http)
        code = (await web.post("accounts/telegram/link-code/")).json()["code"]
        assert "Hello" in await conversation.say(f"/start {code}")
        yield conversation


async def test_every_menu_screen_opens(chat):
    for command in COMMANDS.keys() - {"cancel"}:
        text = await chat.say(f"/{command}")
        assert text and "⚠️" not in text.splitlines()[0], (command, text)


async def test_plan_do_and_review_a_day(chat):
    await chat.say("/plan")
    await chat.press("Today")
    await chat.press("Add items")
    assert "Lecture &lt;1&gt;" in await chat.say("09:00-10:30 Lecture <1>\nWrite report !!")
    await chat.press("Step by step")
    assert "Step 2 of" in await chat.say("06:30")
    await chat.press("Skip")
    assert "Wake-up time</b>: 06:30" in await chat.press("Finish")

    await chat.press("Templates")
    assert "Saved as" in await chat.press("Save this plan")

    await chat.say("/today")
    assert "✅ 09:00–10:30  Lecture" in await chat.press("Lecture")
    await chat.press("Review day")
    assert "Write report" in await chat.press("Tomorrow")
    await chat.press("Finish review")
    await chat.press("🙂")
    result = await chat.say("Good day")
    assert "Moved: 1" in result and "Good day" in result

    await chat.say("/plan")
    assert "Write report" in await chat.press("Tomorrow")


async def test_task_is_added_and_completed(chat):
    await chat.say("/today")
    await chat.press("Add task")
    assert "▫️ 18:00  Buy bread" in await chat.say("18:00 Buy bread")
    assert "✅ 18:00  Buy bread" in await chat.press("Buy bread")


async def test_habits(chat, web):
    for payload in ({"name": "E2E read"}, {"name": "E2E water", "tracking": "numeric", "unit": "glasses", "target": 8}):
        assert (await web.post("habits/", json={"start_date": "2026-01-01", **payload})).status_code == 201
    await chat.say("/habits")
    assert "✅ E2E read" in await chat.press("E2E read")
    await chat.press("E2E water")
    assert "E2E water: 5/8 glasses" in await chat.press("+5")
    await chat.press("E2E water")
    assert "✅ E2E water: 8/8" in await chat.say("+3")


async def test_prayers_and_qazo(chat):
    await chat.say("/prayers")
    await chat.press("Previous day")
    await chat.press("Bomdod")
    assert "❌ <b>Bomdod</b>" in await chat.press("Missed")
    left = int(re.search(r"Bomdod: <b>(\d+)", await chat.press("Qazo"))[1])
    assert left >= 1
    assert f"Bomdod: <b>{left - 1}</b> left" in await chat.press("✅ Bomdod")


async def test_activity_note_and_project(chat, web):
    await chat.say("/activity")
    await chat.press("➕ Activity")
    assert "Studied Go (45 min)" in await chat.say("Studied Go (45 min)")
    project = (await web.post("projects/", json={"name": f"E2E {os.urandom(3).hex()}"})).json()
    await chat.say("/projects")
    await chat.press(project["name"])
    await chat.press("Add note")
    assert project["name"] in await chat.say("Remember this")
    notes = (await web.get("projects/notes/", params={"project": project["id"]})).json()
    assert notes["results"][0]["body"] == "Remember this"


async def test_settings_change_through_the_api(chat, web):
    await chat.say("/settings")
    await chat.press("Times")
    await chat.press("Evening planning")
    await chat.say("20:45")
    assert any("Evening planning: 20:45" in b.text for b in chat.buttons)
    assert (await web.get("notifications/preferences/")).json()["evening_time"] == "20:45:00"
    await chat.tap("notify:prayers")
    before = (await web.get("notifications/preferences/")).json()["prayers_enabled"]
    await chat.tap("notify:prayers")
    assert (await web.get("notifications/preferences/")).json()["prayers_enabled"] is not before


async def test_files(chat, web):
    from .test_files import photo

    await chat.say("/save")
    assert "Saving" in await chat.share(photo=photo(f"e2e-{os.urandom(4).hex()}"), caption="E2E board")
    assert "at most 20.0 MB" in await chat.share(photo=photo("big", size=30 * 1024 * 1024))
    files = {"file": ("e2e plan.txt", b"plan")}
    assert (await web.post("files/", files=files)).status_code == 201
    await chat.say("/files e2e plan")
    assert "Document, 1 KB" in await chat.press("e2e plan.txt")
    await chat.press("Send it to me")
    assert chat.session.calls[-1].document.data == b"plan"
    await chat.press("Rename")
    assert "e2e final.txt" in await chat.say("e2e final")
    await chat.press("Move")
    await chat.press("New folder")
    folder = f"E2E {os.urandom(3).hex()}"
    assert f"📁 {folder}" in await chat.say(folder)
    await chat.press("Delete")
    await chat.press("Yes, delete")
    await chat.press("Folders")
    assert "Nothing here" in await chat.press(folder)


async def test_report_is_requested(chat):
    await chat.say("/reports")
    assert "being generated" in await chat.press("Day")
