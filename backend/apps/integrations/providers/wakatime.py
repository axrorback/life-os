"""Coding time measured by the WakaTime editor plugins.

WakaTime's API key is write-only, so reading needs an OAuth token. For one's own account WakaTime
hands one out directly, without registering an OAuth app: https://wakatime.com/api#authentication
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from apps.activity.models import Activity
from apps.activity.services import ingest
from apps.core.dates import user_today, user_zone
from apps.projects.services import projects_by_name

from ..errors import ProviderResponseError
from .base import Account, JsonClient, Provider, SyncStep, register

HISTORY_DAYS = 30


def sync_coding(connection, client: JsonClient) -> int:
    """One activity per project and day with the time WakaTime measured. Recent days are read again,
    because editors also deliver offline work late."""
    user = connection.user
    today, zone = user_today(user), user_zone(user)
    first = today - timedelta(days=HISTORY_DAYS)
    if connection.last_synced_at:
        first = max(first, connection.last_synced_at.astimezone(zone).date() - timedelta(days=1))
    projects = projects_by_name(user)
    created, day = 0, today
    while day >= first:
        try:
            body = client.request(
                "GET", "users/current/durations", params={"date": day.isoformat(), "timezone": user.timezone}
            )
        except ProviderResponseError as exc:
            if day < today and exc.status in (402, 403):
                break  # the plan does not include older days
            raise
        created += ingest(
            user,
            Activity.Source.WAKATIME,
            _by_project(connection, day, body.get("data") or [], projects),
            refresh=True,
            connection=connection,
        )
        day -= timedelta(days=1)
    return created


def _by_project(connection, day, slices: list[dict], projects: dict) -> list[dict]:
    seconds, started = defaultdict(float), {}
    for piece in slices:
        name = piece.get("project") or "Unknown project"
        seconds[name] += piece["duration"]
        started[name] = min(started.get(name, piece["time"]), piece["time"])
    return [
        {
            "external_id": f"{connection.pk}:{day}:{name}",
            "title": f"Coding: {name}",
            "type": Activity.Type.CODING,
            "occurred_at": datetime.fromtimestamp(started[name], tz=UTC),
            "duration": timedelta(seconds=round(total)),
            "project": projects.get(name.lower()),
            "metadata": {"project": name, "duration_basis": "measured"},
        }
        for name, total in seconds.items()
        if total >= 1
    ]


@register
class WakaTimeProvider(Provider):
    key = "wakatime"
    name = "WakaTime"
    description = "How long you coded, per project and day, measured in your editor."
    connect_method = "token"
    setup_url = "https://wakatime.com/api#authentication"
    setup_hint = (
        "Under Authentication choose the OAuth token for your own account, with the read_heartbeats scope. "
        "The API key (waka_…) of the editor plugin can only send data and does not work here."
    )

    def client(self, connection) -> JsonClient:
        return JsonClient(self.name, "https://wakatime.com/api/v1/", connection.access_token)

    def fetch_account(self, connection):
        user = self.client(connection).request("GET", "users/current")["data"]
        name = user.get("username") or user.get("email") or user.get("display_name") or "WakaTime"
        return Account(user["id"], name, f"https://wakatime.com/@{user['username']}" if user.get("username") else "")

    def steps(self, connection):
        client = self.client(connection)
        return [SyncStep("coding", lambda c: sync_coding(c, client))]
