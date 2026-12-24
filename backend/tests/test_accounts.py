"""Several accounts of the same service: kept apart, and counted together without doubles."""

from datetime import date, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.activity.models import Activity
from apps.activity.services import ingest, withdraw
from apps.github.client import GitHubClient
from apps.github.models import Commit, ContributionDay, GitHubProfile, Repository, Star
from apps.integrations.models import Connection, SyncRun
from apps.integrations.providers.base import Account, SyncStep, Tokens
from apps.integrations.providers.github import GitHubProvider
from apps.integrations.services import begin_run, disconnect, due_connections, run_sync

from .test_integrations import fake_github

URL = "/api/v1/integrations/"


def account(user, name, provider="github", **values):
    return Connection.objects.create(
        user=user, provider=provider, account_id=name, account_name=name, access_token="t", **values
    )


@pytest.fixture
def me(user):
    return account(user, "me", label="Personal")


@pytest.fixture
def work(user):
    return account(user, "work-me")


@pytest.fixture(autouse=True)
def no_revocation(monkeypatch):
    monkeypatch.setattr(GitHubProvider, "revoke", lambda self, connection: None)


def sync(monkeypatch, connection):
    """Sync against a fake GitHub where both accounts see the same repositories and commits."""

    def handler(request: httpx.Request):
        if request.url.path == "/user":
            body = fake_github(request).json()
            return httpx.Response(200, json={**body, "login": connection.account_name})
        if request.url.path == "/repos/me/app/commits":
            assert "page" in request.url.params or request.url.params["author"] == connection.account_name
            request = httpx.Request("GET", request.url.copy_set_param("author", "me"))
        return fake_github(request)

    client = GitHubClient("t", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(GitHubProvider, "client", lambda self, c: client)
    run = run_sync(begin_run(connection, "manual"))
    assert run.error == ""
    return run


# --- Connecting -------------------------------------------------------------------------


@pytest.fixture
def oauth(monkeypatch):
    """The authorization code doubles as the name of the account that approved."""
    monkeypatch.setattr(GitHubProvider, "exchange_code", lambda self, code, verifier: Tokens(code))
    monkeypatch.setattr(
        GitHubProvider, "fetch_account", lambda self, c: Account(f"id-{c.access_token}", c.access_token)
    )
    monkeypatch.setattr(GitHubProvider, "steps", lambda self, c: [])


def connect(api, login, **body):
    url = api.post(f"{URL}github/authorize/", body).data["authorize_url"]
    query = parse_qs(urlsplit(url).query)
    return query, api.post(f"{URL}github/callback/", {"code": login, "state": query["state"][0]})


def test_any_number_of_accounts_with_their_own_names(api, oauth):
    query, first = connect(api, "me", label="Personal")
    assert query["prompt"] == ["select_account"]  # GitHub would reuse the signed-in account
    connect(api, "work-me", label="Work")
    connect(api, "third")
    github = next(p for p in api.get(f"{URL}providers/").data if p["key"] == "github")
    assert [c["name"] for c in github["connections"]] == ["Personal", "Work", "third"]
    api.patch(f"{URL}connections/{first.data['id']}/", {"label": "Home"})
    assert Connection.objects.get(pk=first.data["id"]).name == "Home"


def test_connecting_a_known_account_renews_it(api, oauth):
    pk = connect(api, "me", label="Personal")[1].data["id"]
    again = connect(api, "me")[1].data
    assert again["id"] == pk and again["label"] == "Personal"


def test_renewing_with_the_wrong_account_changes_nothing(api, oauth):
    pk = connect(api, "me")[1].data["id"]
    query, wrong = connect(api, "someone", connection=pk)
    assert query["login"] == ["me"] and wrong.data["error"]["code"] == "different_account"
    assert Connection.objects.get().account_name == "me"


def test_foreign_accounts_are_out_of_reach(api, other_user):
    theirs = account(other_user, "them")
    assert api.post(f"{URL}github/authorize/", {"connection": str(theirs.pk)}).status_code == 400
    assert api.get(f"/api/v1/github/overview/?account={theirs.pk}").status_code == 400
    assert api.get(f"/api/v1/activity/?account={theirs.pk}").data["count"] == 0
    assert api.post(f"{URL}connections/{theirs.pk}/renew-key/").status_code == 404


def test_sync_all_and_bot_permissions(bot, me, work, monkeypatch, django_capture_on_commit_callbacks):
    monkeypatch.setattr(GitHubProvider, "steps", lambda self, c: [SyncStep("a", lambda c: 1)])
    with django_capture_on_commit_callbacks(execute=True):
        assert bot.post(f"{URL}connections/sync-all/", {"provider": "github"}).data == {"started": 2}
    assert SyncRun.objects.filter(status="succeeded").count() == 2
    assert bot.patch(f"{URL}connections/{me.pk}/", {"label": "x"}).status_code == 403
    assert bot.post(f"{URL}connections/{me.pk}/renew-key/").status_code == 403
    assert bot.post(f"{URL}webhook/keys/", {"label": "x"}).status_code == 403


# --- Counting ---------------------------------------------------------------------------


def test_shared_repositories_and_commits_count_once(monkeypatch, me, work, freeze, api):
    freeze("2026-03-02 12:00")
    first, second = sync(monkeypatch, me), sync(monkeypatch, work)
    assert first.result["commits"] == 2 and second.result["commits"] == 0
    assert (Repository.objects.count(), Commit.objects.count(), Star.objects.count()) == (2, 2, 1)
    commits = Activity.objects.filter(type="commit")
    assert commits.count() == 2 and all(row.connections.count() == 2 for row in commits)
    for connection in (me, work):
        assert api.get(f"/api/v1/github/commits/?account={connection.pk}").data["count"] == 2
        assert api.get(f"/api/v1/activity/?type=commit&account={connection.pk}").data["count"] == 2
    row = api.get("/api/v1/activity/?type=commit").data["results"][0]
    assert sorted(a["name"] for a in row["accounts"]) == ["Personal", "work-me"]


def test_active_repositories_count_each_commit_once(monkeypatch, me, work, freeze, api):
    freeze("2026-02-05 12:00")
    sync(monkeypatch, me)
    sync(monkeypatch, work)
    for query in ("", f"?account={me.pk}"):
        [active] = api.get(f"/api/v1/github/overview/{query}").data["active_repositories"]
        assert active["recent_commits"] == 2


def test_streak_covers_all_accounts_and_each_one(user, me, work, freeze, api):
    freeze("2026-03-10 20:00")

    def contribute(connection, *days):
        for day in days:
            ContributionDay.objects.create(
                user=user, connection=connection, date=date(2026, 3, day), count=2, level=day % 4
            )

    contribute(me, 7, 8, 10)
    contribute(work, 9, 10)
    together = api.get("/api/v1/github/overview/").data
    assert together["streak"]["current"] == 4 and together["contributions_today"] == 4
    assert together["contributions_total"] == 10 and together["best_day"]["count"] == 4
    assert {a["name"]: a["streak"]["current"] for a in together["accounts"]} == {"Personal": 1, "work-me": 2}
    only_work = api.get(f"/api/v1/github/overview/?account={work.pk}").data
    assert only_work["streak"]["current"] == 2 and only_work["contributions_total"] == 4
    days = api.get("/api/v1/github/contributions/?start=2026-03-01&end=2026-03-31").data
    assert [(d["date"], d["count"]) for d in days][-1] == ("2026-03-10", 4) and len(days) == 4
    dashboard = api.get("/api/v1/analytics/dashboard/").data
    assert dashboard["today"]["contributions"] == 4 and dashboard["streaks"]["github"]["current"] == 4


def test_a_meeting_stays_until_every_account_dropped_it(user):
    a, b = account(user, "a", "google"), account(user, "b", "google")
    event = {"external_id": "e", "title": "Call", "occurred_at": timezone.now()}
    assert ingest(user, "google_calendar", [event], connection=a) == 1
    assert ingest(user, "google_calendar", [event], connection=b) == 0
    withdraw(a, "google_calendar", "e")
    assert Activity.objects.get().connections.get() == b
    withdraw(a, "google_calendar", "e")  # repeated by the next sync
    assert Activity.objects.exists()
    withdraw(b, "google_calendar", "e")
    assert not Activity.objects.exists()


# --- Disconnecting ----------------------------------------------------------------------


def test_disconnecting_keeps_history_and_reconnecting_continues_it(monkeypatch, me, freeze, api, oauth):
    freeze("2026-03-02 12:00")
    monkeypatch.undo()
    monkeypatch.setattr(GitHubProvider, "revoke", lambda self, connection: None)
    freeze("2026-03-02 12:00")
    sync(monkeypatch, me)
    assert api.delete(f"{URL}connections/{me.pk}/").data == {"revoked": True}
    me.refresh_from_db()
    assert me.status == "disconnected" and me.access_token == "" and due_connections() == []
    body = api.get("/api/v1/github/overview/").data
    assert not body["is_connected"] and body["contributions_total"] == 3
    assert api.post(f"{URL}connections/{me.pk}/sync/").data["error"]["code"] == "disconnected"

    monkeypatch.setattr(GitHubProvider, "exchange_code", lambda self, code, verifier: Tokens(code))
    monkeypatch.setattr(GitHubProvider, "fetch_account", lambda self, c: Account("me", "me"))
    monkeypatch.setattr(GitHubProvider, "steps", lambda self, c: [])
    assert connect(api, "me")[1].data["id"] == str(me.pk)
    SyncRun.objects.all().delete()
    monkeypatch.undo()
    freeze("2026-03-02 12:00")
    me.refresh_from_db()
    sync(monkeypatch, me)
    assert api.get("/api/v1/github/overview/").data["contributions_total"] == 3


def test_deleting_one_account_keeps_what_the_other_one_saw(monkeypatch, me, work, user, api, freeze):
    freeze("2026-03-02 12:00")
    sync(monkeypatch, me)
    sync(monkeypatch, work)
    manual = Activity.objects.create(user=user, title="Mine", occurred_at=timezone.now())
    api.delete(f"{URL}connections/{me.pk}/?delete_data=true")
    assert Commit.objects.count() == 2 and Repository.objects.count() == 2 and Star.objects.count() == 1
    assert set(ContributionDay.objects.values_list("connection", flat=True)) == {work.pk}
    api.delete(f"{URL}connections/{work.pk}/?delete_data=true")
    assert not Commit.objects.exists() and not Repository.objects.exists() and not Star.objects.exists()
    assert not ContributionDay.objects.exists() and not GitHubProfile.objects.exists()
    assert list(Activity.objects.all()) == [manual] and not Connection.objects.exists()


def test_disconnecting_during_a_sync(monkeypatch, me, user):
    """The sync that is still running must not bring the account back."""

    def steps(delete_data):
        def step(connection):
            disconnect(Connection.objects.get(pk=connection.pk), delete_data=delete_data)
            return 0

        return lambda self, c: [SyncStep("a", step)]

    monkeypatch.setattr(GitHubProvider, "steps", steps(False))
    run_sync(begin_run(me, "manual"))
    me.refresh_from_db()
    assert me.status == "disconnected"
    other = account(user, "other")
    monkeypatch.setattr(GitHubProvider, "steps", steps(True))
    run_sync(begin_run(other, "manual"))
    assert not Connection.objects.filter(pk=other.pk).exists()


def test_the_database_refuses_the_same_account_twice(user, me):
    with pytest.raises(IntegrityError), transaction.atomic():
        account(user, "me")


def test_unstarring_in_one_account_keeps_the_star_of_the_other(monkeypatch, me, work, freeze):
    from apps.github.sync import sync_stars

    freeze("2026-03-02 12:00")
    sync(monkeypatch, me)
    sync(monkeypatch, work)
    empty = GitHubClient("t", transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[])))
    sync_stars(me, empty)
    assert Star.objects.get().connections.get() == work
    sync_stars(work, empty)
    assert not Star.objects.exists()


def test_due_accounts_are_synced_independently(me, work):
    me.last_attempt_at = timezone.now()
    me.save()
    work.last_attempt_at = timezone.now() - timedelta(hours=2)
    work.save()
    assert due_connections() == [work]
