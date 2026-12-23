"""WakaTime, Google Tasks, Notion and everything that sends data with a key."""

import json
from datetime import date, timedelta

import httpx
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.activity.models import Activity
from apps.integrations.errors import IntegrationError, ReauthRequired
from apps.integrations.models import Connection
from apps.integrations.providers.base import JsonClient
from apps.integrations.providers.google import GoogleClient, GoogleProvider, sync_tasks
from apps.integrations.providers.notion import NotionClient, NotionProvider
from apps.integrations.providers.wakatime import WakaTimeProvider, sync_coding
from apps.integrations.services import begin_run, check_health, checkable_connections, due_connections, run_sync
from apps.planning.services import ensure_plan
from apps.projects.models import Project
from apps.tasks.models import Task, TaskLink
from apps.tasks.services import set_status

URL = "/api/v1/integrations/"


def connection(user, provider, **values):
    return Connection.objects.create(user=user, provider=provider, account_id="1", account_name="me", **values)


def fake(client, handler):
    client.http = httpx.Client(base_url=client.http.base_url, transport=httpx.MockTransport(handler))
    return client


# --- WakaTime ---------------------------------------------------------------------------


def test_wakatime_adds_up_measured_time_per_project(user, freeze):
    now = freeze("2026-03-10 20:00")
    project = Project.objects.create(user=user, name="Life OS")
    project.repositories.create(full_name="axrorback/life-os")
    waka, asked = connection(user, "wakatime"), []
    start = now.timestamp() - 3600
    slices = [
        {"project": "life-os", "time": start + 900, "duration": 600.4},
        {"project": "life-os", "time": start, "duration": 300},
        {"project": None, "time": start, "duration": 60},
        {"project": "blink", "time": start, "duration": 0.2},
    ]

    def handler(request):
        day = request.url.params["date"]
        asked.append(day)
        assert request.url.params["timezone"] == "Asia/Tashkent"
        if day < "2026-03-04":
            return httpx.Response(402, json={"error": "Upgrade"})
        return httpx.Response(200, json={"data": slices if day == "2026-03-10" else []})

    client = fake(JsonClient("WakaTime", "https://wakatime.com/api/v1/", "t"), handler)
    assert sync_coding(waka, client) == 2
    assert len(asked) == 8  # seven days that the free plan has, and the refusal
    coding = Activity.objects.get(title="Coding: life-os")
    assert coding.duration == timedelta(seconds=900) and coding.project == project
    assert coding.occurred_at.timestamp() == start

    slices[0]["duration"] = 1200
    waka.last_synced_at = now
    asked.clear()
    assert sync_coding(waka, client) == 0 and asked == ["2026-03-10", "2026-03-09"]
    coding.refresh_from_db()
    assert coding.duration == timedelta(seconds=1500)


def test_wakatime_api_key_is_refused_with_a_reason(user):
    client = fake(JsonClient("WakaTime", "https://x/", "t"), lambda r: httpx.Response(401, json={"error": "no"}))
    with pytest.raises(ReauthRequired):
        sync_coding(connection(user, "wakatime"), client)
    denied = fake(JsonClient("WakaTime", "https://x/", "t"), lambda r: httpx.Response(403, json={"error": "scope"}))
    with pytest.raises(IntegrationError, match="scope"):  # not "no data" when today itself is refused
        sync_coding(Connection.objects.get(), denied)


def test_connect_with_a_token(api, monkeypatch, django_capture_on_commit_callbacks):
    def client(self, c):
        body = {"data": {"id": "u1", "username": "ahror"}}
        return fake(JsonClient("WakaTime", "https://x/", c.access_token), lambda r: httpx.Response(200, json=body))

    monkeypatch.setattr(WakaTimeProvider, "client", client)
    monkeypatch.setattr(WakaTimeProvider, "steps", lambda self, c: [])
    with django_capture_on_commit_callbacks(execute=True):
        response = api.post(f"{URL}wakatime/connect/", {"token": "waka_tok_1", "label": "Work"})
    assert response.data["name"] == "Work" and response.data["account_name"] == "ahror"
    assert "waka_tok_1" not in response.content.decode()
    assert api.post(f"{URL}github/connect/", {"token": "x"}).data["error"]["code"] == "wrong_method"


# --- Google Tasks -----------------------------------------------------------------------


class FakeGoogleTasks:
    def __init__(self):
        self.tasks = {}

    def put(self, pk, title, updated, **values):
        self.tasks[pk] = {"id": pk, "title": title, "updated": updated, "status": "needsAction", **values}

    def __call__(self, request):
        if request.url.path.endswith("/lists"):
            return httpx.Response(200, json={"items": [{"id": "L"}]})
        params = request.url.params
        if params.get("showCompleted") == "false":
            items = [t for t in self.tasks.values() if t["status"] == "needsAction"]
        else:
            assert params["showHidden"] == "true"
            items = [t for t in self.tasks.values() if t.get("completed", "") >= params["completedMin"][:10]]
        return httpx.Response(200, json={"items": items})


@pytest.fixture
def google_tasks(user, freeze):
    freeze("2026-03-10 08:00")
    remote, google = FakeGoogleTasks(), connection(user, "google")
    client = GoogleClient("t")
    client.http = httpx.Client(transport=httpx.MockTransport(remote))
    return remote, lambda: sync_tasks(google, client)


def test_google_tasks_reach_the_tasks_and_todays_plan(google_tasks, user, api):
    remote, sync = google_tasks
    plan = ensure_plan(user, date(2026, 3, 10))  # opened before the task arrived
    remote.put("1", "Pay rent", "2026-03-09T00:00:00Z", due="2026-03-10T00:00:00.000Z", notes="card", webViewLink="u")
    remote.put(
        "2", "Old win", "2026-03-08T00:00:00Z", status="completed", completed="2026-03-08T09:00:00Z", hidden=True
    )
    remote.put("3", "", "2026-03-08T00:00:00Z")
    assert sync() == 2 and sync() == 0
    task = Task.objects.get(title="Pay rent")
    assert task.due_date == date(2026, 3, 10) and plan.items.get().task == task
    done = Task.objects.get(title="Old win")
    assert done.completed_at.isoformat() == "2026-03-08T09:00:00+00:00"
    assert Activity.objects.get(source="task").occurred_at == done.completed_at
    row = api.get("/api/v1/tasks/?search=rent").data["results"][0]
    assert (row["provider"], row["account_name"], row["external_url"]) == ("google", "me", "u")
    assert api.get(f"/api/v1/tasks/?account={row['account']}").data["count"] == 2


def test_the_newer_change_wins(google_tasks):
    remote, sync = google_tasks
    remote.put("1", "Call", "2026-03-09T00:00:00Z")
    sync()
    set_status(Task.objects.get(), "done")
    sync()
    assert Task.objects.get().status == "done"  # nothing changed at Google since
    remote.put("1", "Call again", "2026-03-10T00:00:00Z")
    sync()
    assert (Task.objects.get().status, Task.objects.get().title) == ("todo", "Call again")


def test_deleted_tasks_stay_deleted_on_both_sides(google_tasks, api):
    remote, sync = google_tasks
    remote.put("1", "Here", "2026-03-09T00:00:00Z")
    remote.put("2", "There", "2026-03-09T00:00:00Z")
    remote.put("3", "Finished", "2026-03-09T00:00:00Z")
    sync()
    api.delete(f"/api/v1/tasks/{Task.objects.get(title='Here').pk}/")
    set_status(Task.objects.get(title="Finished"), "done")
    del remote.tasks["2"], remote.tasks["3"]
    assert sync() == 0
    assert Task.objects.get().title == "Finished"  # what you did stays part of your history


def test_deleting_the_account_removes_its_tasks(google_tasks, api, monkeypatch, user):
    remote, sync = google_tasks
    remote.put("1", "Theirs", "2026-03-09T00:00:00Z")
    sync()
    set_status(Task.objects.get(), "done")
    Task.objects.create(user=user, title="Mine")
    monkeypatch.setattr(GoogleProvider, "revoke", lambda self, c: None)
    api.delete(f"{URL}connections/{Connection.objects.get().pk}/?delete_data=true")
    assert Task.objects.get().title == "Mine"
    assert not TaskLink.objects.exists() and not Activity.objects.exists()


# --- Notion -----------------------------------------------------------------------------


def page(pk, title, edited, *, by="me", created="2026-01-01T00:00:00Z", parent=None, **properties):
    return {
        "id": pk,
        "url": f"https://notion.so/{pk}",
        "created_time": created,
        "last_edited_time": edited,
        "created_by": {"id": by},
        "last_edited_by": {"id": by},
        "in_trash": False,
        "parent": parent or {"type": "workspace"},
        "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}, **properties},
    }


def status(option):
    return {"type": "status", "status": {"id": option}}


SCHEMA = {
    "Name": {"type": "title"},
    "Holat": {
        "type": "status",
        "status": {
            "groups": [
                {"name": "To-do", "option_ids": ["a"]},
                {"name": "In progress", "option_ids": ["b"]},
                {"name": "Complete", "option_ids": ["c"]},
            ]
        },
    },
    "Boshlanish": {"type": "date"},
    "Muddat": {"type": "date"},
    "Assignee": {"type": "people"},
}


def test_notion_pages_and_chosen_databases(user, api, freeze, monkeypatch, django_capture_on_commit_callbacks):
    freeze("2026-03-10 20:00")
    row = {"type": "data_source_id", "data_source_id": "db"}
    due = {"type": "date", "date": {"start": "2026-03-12T09:00:00Z"}}
    rows = [
        page("t1", "Write", "2026-03-10T01:00:00Z", parent=row, Holat=status("b"), Muddat=due),
        page("t2", "Ship", "2026-03-09T01:00:00Z", parent=row, Holat=status("c")),
        page(
            "t3",
            "Not mine",
            "2026-03-09T01:00:00Z",
            parent=row,
            Holat=status("a"),
            Assignee={"type": "people", "people": [{"id": "x"}]},
        ),
    ]
    pages = [
        page("p1", "Diary", "2026-03-10T10:00:00Z"),
        page("p2", "New", "2026-03-10T09:00:00Z", created="2026-03-10T09:00:00Z"),
        page("p3", "Colleague", "2026-03-10T08:00:00Z", by="x"),
        rows[0],
        page("p4", "Ancient", "2025-01-01T00:00:00Z"),
    ]

    def handler(request):
        path = request.url.path.removeprefix("/v1/")
        if path == "users/me":
            bot = {"owner": {"type": "user", "user": {"id": "me"}}, "workspace_id": "w", "workspace_name": "Uy"}
            return httpx.Response(200, json={"id": "bot", "type": "bot", "bot": bot})
        if path == "data_sources/db":
            return httpx.Response(200, json={"properties": SCHEMA})
        body = json.loads(request.content)
        if path == "data_sources/db/query":
            return httpx.Response(200, json={"results": rows, "has_more": False})
        if body["filter"]["value"] == "data_source":
            sources = [
                {"id": "db", "title": [{"plain_text": "Vazifalar"}], "properties": SCHEMA},
                {"id": "plain", "title": [], "properties": {"Name": {"type": "title"}}},
            ]
            return httpx.Response(200, json={"results": sources, "has_more": False})
        first = "start_cursor" not in body
        return httpx.Response(
            200, json={"results": pages[:2] if first else pages[2:], "has_more": first, "next_cursor": "2"}
        )

    monkeypatch.setattr(NotionProvider, "client", lambda self, c: fake(NotionClient("t"), handler))
    with django_capture_on_commit_callbacks(execute=True):
        pk = api.post(f"{URL}notion/connect/", {"token": "ntn_x"}).data["id"]
    assert not Task.objects.exists()
    assert set(Activity.objects.values_list("title", flat=True)) == {
        "Edited page: Diary",
        "Created page: New",
        "Edited page: Write",
    }

    lists = f"{URL}connections/{pk}/task-lists/"
    assert api.get(lists).data == [{"id": "db", "name": "Vazifalar", "selected": False}]
    with django_capture_on_commit_callbacks(execute=True):
        api.patch(lists, {"ids": ["db"]})
    assert api.get(lists).data[0]["selected"]
    write, ship = Task.objects.get(title="Write"), Task.objects.get(title="Ship")
    assert Task.objects.count() == 2
    assert (write.status, write.due_date) == ("in_progress", date(2026, 3, 12)) and ship.status == "done"
    with django_capture_on_commit_callbacks(execute=True):
        api.patch(lists, {"ids": []})
    assert Task.objects.get() == ship
    # A renewed token keeps the account and its settings.
    api.patch(lists, {"ids": ["db"]})
    assert api.post(f"{URL}notion/connect/", {"token": "ntn_y"}).data["id"] == pk
    assert Connection.objects.get().config == {"task_lists": ["db"]}


def test_an_incomplete_notion_list_deletes_nothing(user, monkeypatch):
    notion = connection(user, "notion", config={"task_lists": ["db"]})
    task = Task.objects.create(user=user, title="Keep")
    TaskLink.objects.create(user=user, connection=notion, external_id="t", task=task, remote_updated_at=timezone.now())

    def handler(request):
        if request.url.path.endswith("/query"):
            cut = {"type": "incomplete", "incomplete_reason": "query_result_limit_reached"}
            return httpx.Response(200, json={"results": [], "has_more": False, "request_status": cut})
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json={"results": [], "has_more": False})
        return httpx.Response(200, json={"id": "b", "type": "bot", "properties": SCHEMA})

    monkeypatch.setattr(NotionProvider, "client", lambda self, c: fake(NotionClient("t"), handler))
    run = run_sync(begin_run(notion, "manual"))
    assert run.status == "partial" and Task.objects.get() == task


# --- Keys: webhook and browser extension ------------------------------------------------


@pytest.fixture
def key(api):
    return api.post(f"{URL}webhook/keys/", {"label": "iPhone"}).data


def sender(value, header="HTTP_AUTHORIZATION"):
    return APIClient(**{header: f"Bearer {value}" if header == "HTTP_AUTHORIZATION" else value})


def test_a_key_adds_activities_and_nothing_else(key, user):
    project = Project.objects.create(user=user, name="Diplom")
    phone = sender(key["key"])
    body = {
        "title": "Gym",
        "duration_seconds": 3600,
        "project": "diplom",
        "tags": ["sport"],
        "url": "https://gym.example.com/c",
    }
    assert phone.post(f"{URL}incoming/", body).data == {"received": 1, "created": 1}
    row = Activity.objects.get()
    assert (row.source, row.project, row.duration) == ("webhook", project, timedelta(hours=1))
    assert row.is_automatic and str(row.connections.get().pk) == key["connection"]["id"]
    assert sender(key["key"], "HTTP_X_API_KEY").post(f"{URL}incoming/", {"title": "x"}).status_code == 200
    for path in ("activity/", "tasks/", "integrations/connections/", "accounts/me/"):
        assert phone.get(f"/api/v1/{path}").status_code == 401, path


def test_the_key_is_shown_once_and_stored_as_a_hash(key, api):
    stored = Connection.objects.get()
    assert key["key"] not in (stored.account_id, stored.access_token) and key["key"].endswith(
        stored.config["key_ending"]
    )
    assert key["key"] not in api.get(f"{URL}providers/").content.decode()


def test_sending_the_same_id_again_updates(key, user):
    phone = sender(key["key"])
    items = [{"id": "walk", "title": "Walk", "duration_seconds": s} for s in (60, 120)]
    assert phone.post(f"{URL}incoming/", [items[0]]).data["created"] == 1
    assert phone.post(f"{URL}incoming/", [items[1]]).data["created"] == 0
    assert Activity.objects.get().duration == timedelta(minutes=2)


def test_local_times_and_useful_errors(key, user):
    phone = sender(key["key"])
    phone.post(f"{URL}incoming/", {"title": "x", "occurred_at": "2026-03-10T09:00"})
    assert Activity.objects.get().occurred_at.isoformat() == "2026-03-10T04:00:00+00:00"
    for bad in (
        {},
        {"title": "x", "project": "nope"},
        {"title": "x", "occurred_at": "2999-01-01T00:00Z"},
        {"title": "x", "type": "task"},
        [{"title": "x"}] * 501,
        "text",
    ):
        assert phone.post(f"{URL}incoming/", bad, format="json").status_code == 400, bad
    error = phone.post(f"{URL}incoming/", {"title": "x", "project": "nope"}).data["error"]
    assert error["message"] == "project: There is no project called “nope”."
    assert Activity.objects.count() == 1


def test_renewed_and_disconnected_keys_stop_working(key, api):
    pk = key["connection"]["id"]
    new = api.post(f"{URL}connections/{pk}/renew-key/").data["key"]
    assert sender(key["key"]).post(f"{URL}incoming/", {"title": "x"}).status_code == 401
    assert sender(new).post(f"{URL}incoming/", {"title": "x"}).status_code == 200
    api.delete(f"{URL}connections/{pk}/")
    assert sender(new).post(f"{URL}incoming/", {"title": "x"}).status_code == 401
    assert Activity.objects.exists()
    again = api.post(f"{URL}connections/{pk}/renew-key/").data["key"]
    assert sender(again).post(f"{URL}incoming/", {"title": "x"}).status_code == 200


def test_key_sources_are_never_synced(key, api):
    source = Connection.objects.get()
    Connection.objects.update(auto_sync=True)
    assert due_connections() == [] and not checkable_connections().exists()
    assert api.post(f"{URL}connections/{source.pk}/sync/").data["error"]["code"] == "not_pulled"
    assert api.post(f"{URL}connections/sync-all/", {}).data == {"started": 0}


def test_browser_extension_has_its_own_source(api):
    key = api.post(f"{URL}browser_extension/keys/", {"label": "Laptop"}).data["key"]
    sender(key).post(f"{URL}incoming/", {"id": "d:h", "title": "github.com", "type": "page_visit"})
    assert Activity.objects.get().source == "browser_extension"


def test_health_check_of_a_token(user, monkeypatch):
    waka = connection(user, "wakatime")
    client = fake(JsonClient("WakaTime", "https://x/", "t"), lambda r: httpx.Response(401, json={}))
    monkeypatch.setattr(WakaTimeProvider, "client", lambda self, c: client)
    assert check_health(waka) is False
