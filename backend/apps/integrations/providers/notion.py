"""Notion pages on the timeline, and tasks from the databases the person chooses.

A token sees what its owner (personal access token) or its connection (internal connection) may see.
"""

from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from apps.activity.models import Activity
from apps.activity.services import ingest
from apps.core.dates import user_zone

from .. import remote_tasks
from ..errors import IntegrationError
from .base import Account, JsonClient, Provider, SyncStep, TaskList, register

VERSION = "2026-03-11"
HISTORY = timedelta(days=30)
OVERLAP = timedelta(hours=1)
DUE_NAMES = ("due", "deadline", "muddat", "срок")


class NotionClient(JsonClient):
    def __init__(self, token: str):
        super().__init__("Notion", "https://api.notion.com/v1/", token, **{"Notion-Version": VERSION})

    def pages(self, path: str, **body):
        while True:
            answer = self.request("POST", path, json={"page_size": 100, **body})
            yield answer["results"]
            if (answer.get("request_status") or {}).get("type") == "incomplete":
                raise IntegrationError("Notion cut the list short because it is too long.")
            if not answer.get("has_more"):
                return
            body["start_cursor"] = answer["next_cursor"]


def _plain(parts: list[dict]) -> str:
    return "".join(part.get("plain_text", "") for part in parts).strip()


def _title(page: dict) -> str:
    return next((_plain(p["title"]) for p in page["properties"].values() if p["type"] == "title"), "") or "Untitled"


def _owner(client: NotionClient) -> str | None:
    """The person behind the token. An internal connection belongs to a workspace and has none."""
    me = client.request("GET", "users/me")
    if me.get("type") == "person":
        return me["id"]
    return (((me.get("bot") or {}).get("owner") or {}).get("user") or {}).get("id")


def sync_pages(connection, client: NotionClient) -> int:
    """Pages created or edited since the last sync, by the token's owner when it has one. Notion only
    knows the last edit, so a page has at most one edit per day here."""
    since = timezone.now() - HISTORY
    if connection.last_synced_at:
        since = max(since, connection.last_synced_at - OVERLAP)
    owner, zone = _owner(client), user_zone(connection.user)
    chosen = set(connection.config.get("task_lists", []))
    created = 0
    for pages in client.pages(
        "search",
        filter={"property": "object", "value": "page"},
        sort={"timestamp": "last_edited_time", "direction": "descending"},
    ):
        items, reached_end = [], False
        for page in pages:
            edited = parse_datetime(page["last_edited_time"])
            if edited < since:
                reached_end = True
                break
            if page.get("in_trash") or page["parent"].get("data_source_id") in chosen:
                continue  # its rows arrive as tasks
            base = {"type": Activity.Type.DOCUMENT, "metadata": {"url": page.get("url", "")}}
            began = parse_datetime(page["created_time"])
            if began >= since and owner in (None, page["created_by"]["id"]):
                items.append(
                    {
                        **base,
                        "external_id": f"created:{page['id']}",
                        "title": f"Created page: {_title(page)}",
                        "occurred_at": began,
                    }
                )
            if edited != began and owner in (None, page["last_edited_by"]["id"]):
                items.append(
                    {
                        **base,
                        "external_id": f"edited:{page['id']}:{edited.astimezone(zone).date()}",
                        "title": f"Edited page: {_title(page)}",
                        "occurred_at": edited,
                    }
                )
        created += ingest(connection.user, Activity.Source.NOTION, items, refresh=True, connection=connection)
        if reached_end:
            break
    return created


def _named(properties: dict, kind: str, preferred: tuple[str, ...] = ()) -> str | None:
    names = [name for name, value in properties.items() if value["type"] == kind]
    return next((n for n in names if any(word in n.lower() for word in preferred)), names[0] if names else None)


def _remote_task(page: dict, schema: dict) -> remote_tasks.RemoteTask:
    values = page["properties"]
    status, done, due = _named(schema, "status"), _named(schema, "checkbox"), _named(schema, "date", DUE_NAMES)
    state = "todo"
    if status:
        chosen = (values.get(status) or {}).get("status") or {}
        groups = {option: g["name"] for g in schema[status]["status"]["groups"] for option in g["option_ids"]}
        # Notion fixes the names of the three groups; only the options inside can be renamed.
        state = {"Complete": "done", "In progress": "in_progress"}.get(groups.get(chosen.get("id")), "todo")
    elif done and (values.get(done) or {}).get("checkbox"):
        state = "done"
    date = ((values.get(due) or {}).get("date") or {}).get("start") if due else None
    edited = parse_datetime(page["last_edited_time"])
    return remote_tasks.RemoteTask(
        id=page["id"],
        title=_title(page),
        url=page.get("url", ""),
        status=state,
        due_date=parse_date(date[:10]) if date else None,
        completed_at=edited if state == "done" else None,
        updated_at=edited,
    )


def _is_mine(page: dict, schema: dict, owner: str | None) -> bool:
    """In a shared database, tasks that are given to somebody else are not yours."""
    people = _named(schema, "people", ("assign", "owner", "mas"))
    given_to = (page["properties"].get(people) or {}).get("people") if people else None
    return not owner or not given_to or owner in [person["id"] for person in given_to]


def sync_tasks(connection, client: NotionClient) -> int:
    owner, found = _owner(client), []
    for source in connection.config.get("task_lists", []):
        schema = client.request("GET", f"data_sources/{source}")["properties"]
        for pages in client.pages(f"data_sources/{source}/query"):
            found += [
                _remote_task(page, schema)
                for page in pages
                if not page.get("in_trash") and _is_mine(page, schema, owner)
            ]
    return remote_tasks.apply(connection, found)


@register
class NotionProvider(Provider):
    key = "notion"
    name = "Notion"
    description = "Pages you create and edit, and tasks from the databases you choose."
    connect_method = "token"
    setup_url = "https://app.notion.com/developers/connections"
    setup_hint = (
        "Create a personal access token with the Notion API capability. It works for at most a year. "
        "An internal connection works too, but only sees pages you add it to."
    )
    has_task_lists = True

    def client(self, connection) -> NotionClient:
        return NotionClient(connection.access_token)

    def fetch_account(self, connection):
        me = self.client(connection).request("GET", "users/me")
        bot = me.get("bot") or {}
        # One workspace is one account, so a renewed token continues where the old one stopped.
        return Account(bot.get("workspace_id") or me["id"], bot.get("workspace_name") or me.get("name") or "Notion")

    def steps(self, connection):
        client = self.client(connection)
        return [
            SyncStep("pages", lambda c: sync_pages(c, client)),
            SyncStep("tasks", lambda c: sync_tasks(c, client)),
        ]

    def task_lists(self, connection):
        """Databases that can hold tasks: they have a status or a checkbox."""
        found = []
        for sources in self.client(connection).pages("search", filter={"property": "object", "value": "data_source"}):
            for source in sources:
                kinds = {p["type"] for p in source.get("properties", {}).values()}
                if kinds & {"status", "checkbox"} and not source.get("in_trash"):
                    found.append(TaskList(source["id"], _plain(source.get("title", [])) or "Untitled"))
        return sorted(found, key=lambda task_list: task_list.name.lower())
