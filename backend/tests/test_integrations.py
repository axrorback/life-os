import json
import zipfile
from datetime import timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection as db
from django.utils import timezone

from apps.activity.models import Activity
from apps.github.client import GitHubClient
from apps.github.models import Commit, ContributionDay, Repository, WorkItem
from apps.integrations.errors import IntegrationError, RateLimited, ReauthRequired
from apps.integrations.models import Connection, ImportBatch, OAuthState, SyncRun
from apps.integrations.providers.base import Account, SyncStep, Tokens
from apps.integrations.providers.github import GitHubProvider
from apps.integrations.providers.google import GoogleClient, GoogleProvider, sync_calendar, sync_gmail
from apps.integrations.services import begin_run, check_health, due_connections, run_sync
from apps.integrations.tasks import run_sync_task
from apps.notifications.models import Notification

URL = "/api/v1/integrations/"


@pytest.fixture
def github(user):
    return Connection.objects.create(
        user=user, provider="github", account_id="1", account_name="me", access_token="gho_secret", scopes=["read:user"]
    )


def test_tokens_are_encrypted_at_rest(github):
    with db.cursor() as cursor:
        cursor.execute("SELECT access_token FROM integrations_connection")
        stored = cursor.fetchone()[0]
    assert "gho_secret" not in stored
    github.refresh_from_db()
    assert github.access_token == "gho_secret"


def test_tokens_never_leave_the_api(api, github):
    body = api.get(f"{URL}providers/").content.decode() + api.get(f"{URL}connections/").content.decode()
    assert "gho_secret" not in body and "access_token" not in body


# --- OAuth ------------------------------------------------------------------------------


@pytest.fixture
def oauth(monkeypatch):
    monkeypatch.setattr(GitHubProvider, "exchange_code", lambda self, code, verifier: Tokens("t", scopes=["read:user"]))
    monkeypatch.setattr(GitHubProvider, "fetch_account", lambda self, connection: Account("1", "me"))
    monkeypatch.setattr(GitHubProvider, "steps", lambda self, connection: [])


def start(api, permissions=()):
    response = api.post(f"{URL}github/authorize/", {"permissions": list(permissions)}, format="json")
    return parse_qs(urlsplit(response.data["authorize_url"]).query)


def test_authorize_url_uses_state_and_pkce(api):
    query = start(api)
    assert query["scope"] == ["read:user"] and query["code_challenge_method"] == ["S256"]
    assert start(api, ["private_repos"])["scope"] == ["read:user repo"]
    assert query["state"][0] not in OAuthState.objects.values_list("state_hash", flat=True)


def test_state_is_single_use_and_bound_to_the_user(api, other_user, oauth, django_capture_on_commit_callbacks):
    from rest_framework.test import APIClient

    state = start(api)["state"][0]
    attacker = APIClient()
    attacker.force_authenticate(other_user)
    payload = {"code": "c", "state": state}
    assert attacker.post(f"{URL}github/callback/", payload).data["error"]["code"] == "invalid_state"
    with django_capture_on_commit_callbacks(execute=True):
        assert api.post(f"{URL}github/callback/", payload).status_code == 200
    assert SyncRun.objects.get().trigger == "connect"
    assert api.post(f"{URL}github/callback/", payload).data["error"]["code"] == "invalid_state"


def test_expired_state(api, oauth):
    state = start(api)["state"][0]
    OAuthState.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert api.post(f"{URL}github/callback/", {"code": "c", "state": state}).data["error"]["code"] == "expired_state"


def test_unconfigured_provider_says_so(api, settings):
    settings.GOOGLE_CLIENT_ID = ""
    assert api.post(f"{URL}google/authorize/", {}).data["error"]["code"] == "not_configured"
    assert api.post(f"{URL}nope/authorize/", {}).status_code == 404


# --- Sync engine ------------------------------------------------------------------------


def run_with(monkeypatch, connection, *steps):
    monkeypatch.setattr(GitHubProvider, "steps", lambda self, c: [SyncStep(n, f) for n, f in steps])
    run = run_sync(begin_run(connection, "manual"))
    connection.refresh_from_db()
    return run


def fail(error):
    def step(connection):
        raise error

    return step


def test_one_failed_step_does_not_hide_or_stop_the_others(monkeypatch, github):
    run = run_with(
        monkeypatch, github, ("a", fail(IntegrationError("boom"))), ("b", lambda c: 3), ("c", fail(KeyError("x")))
    )
    assert run.status == "partial" and run.result == {"b": 3}
    assert "a: boom" in run.error and "KeyError" in run.error
    assert github.status == "error" and github.last_synced_at is None


def test_revoked_access_stops_and_notifies(monkeypatch, github):
    monkeypatch.setattr(GitHubProvider, "steps", lambda self, c: [SyncStep("a", fail(ReauthRequired("gone")))])
    run_sync_task(str(begin_run(github, "automatic").pk))
    github.refresh_from_db()
    assert github.status == "needs_reauth" and due_connections() == []
    assert Notification.objects.get().kind == "integration_problem"


def test_only_one_sync_at_a_time(github):
    first = begin_run(github, "manual")
    assert begin_run(github, "manual") is None
    SyncRun.objects.filter(pk=first.pk).update(created_at=timezone.now() - timedelta(hours=1))
    assert begin_run(github, "manual") is not None  # the worker died: take over
    first.refresh_from_db()
    assert first.status == "failed"


def test_schedule(github):
    assert due_connections() == [github]
    begin_run(github, "automatic")
    assert due_connections() == []


def test_health_check(monkeypatch, github):
    monkeypatch.setattr(GitHubProvider, "fetch_account", lambda self, c: fail(ReauthRequired("gone"))(c))
    assert check_health(github) is False
    github.refresh_from_db()
    assert github.status == "needs_reauth"


def test_disconnect_can_keep_or_delete_history(api, user, github, monkeypatch):
    monkeypatch.setattr(GitHubProvider, "revoke", lambda self, c: None)
    Activity.objects.create(user=user, source="github", external_id="1", title="c", occurred_at=timezone.now())
    ContributionDay.objects.create(user=user, date="2026-01-01", count=1)
    assert api.delete(f"{URL}connections/{github.pk}/").data == {"revoked": True}
    assert Activity.objects.exists() and ContributionDay.objects.exists()
    github.pk = None
    github.save()
    api.delete(f"{URL}connections/{github.pk}/?delete_data=true")
    assert not Activity.objects.exists() and not ContributionDay.objects.exists()


# --- GitHub -----------------------------------------------------------------------------


def repo(**extra):
    return {
        "id": 10,
        "full_name": "me/app",
        "html_url": "https://github.com/me/app",
        "private": False,
        "fork": False,
        "archived": False,
        "stargazers_count": 1,
        "forks_count": 0,
        "open_issues_count": 0,
        "pushed_at": "2026-03-01T10:00:00Z",
        "description": None,
        "language": "Python",
        **extra,
    }


def fake_github(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/user":
        return httpx.Response(
            200,
            json={
                "id": 1,
                "login": "me",
                "name": None,
                "bio": None,
                "avatar_url": "https://a/b",
                "followers": 1,
                "html_url": "https://github.com/me",
                "following": 2,
                "public_repos": 1,
                "created_at": "2020-01-01T00:00:00Z",
            },
        )
    if path == "/user/repos":
        return httpx.Response(200, json=[repo(), repo(id=11, full_name="me/empty")])
    if path == "/repos/me/empty/commits":
        return httpx.Response(409, json={"message": "Git Repository is empty."})
    if path == "/repos/me/app/commits":
        assert request.url.params["author"] == "me"
        page = int(request.url.params.get("page", 1))
        body = [
            {
                "sha": f"{page}" * 40,
                "html_url": "https://github.com/c",
                "commit": {"message": f"Commit {page}\n\nbody", "author": {"date": f"2026-02-0{page}T10:00:00Z"}},
            }
        ]
        link = {"Link": f'<{request.url.copy_merge_params({"page": "2"})}>; rel="next"'} if page == 1 else {}
        return httpx.Response(200, json=body, headers=link)
    if path == "/user/starred":
        return httpx.Response(200, json=[{"starred_at": "2026-01-01T00:00:00Z", "repo": repo(full_name="x/y")}])
    query = json.loads(request.content)["query"]
    if "contributionYears" in query:
        data = {"contributionsCollection": {"contributionYears": [2026]}}
    elif "contributionCalendar" in query:
        days = [
            {"date": f"2026-03-0{d}", "contributionCount": d, "contributionLevel": "FIRST_QUARTILE"} for d in (1, 2)
        ]
        future = {"date": "2026-12-31", "contributionCount": 0, "contributionLevel": "NONE"}
        weeks = [{"contributionDays": [*days, future]}]
        data = {"contributionsCollection": {"contributionCalendar": {"weeks": weeks}}}
    else:
        kind = "pullRequests" if "pullRequests" in query else "issues"
        data = {
            kind: {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [
                    {
                        "id": kind,
                        "number": 7,
                        "title": "Add X",
                        "url": "https://github.com/p",
                        "createdAt": "2026-02-01T00:00:00Z",
                        "state": "MERGED" if kind == "pullRequests" else "OPEN",
                        "closedAt": None,
                        "updatedAt": "2026-02-02T00:00:00Z",
                        "repository": {"nameWithOwner": "me/app"},
                    }
                ],
            }
        }
    return httpx.Response(200, json={"data": {"viewer": data}})


def test_github_sync_is_complete_and_idempotent(monkeypatch, github, freeze, api):
    freeze("2026-03-02 12:00")
    client = GitHubClient("t", transport=httpx.MockTransport(fake_github))
    monkeypatch.setattr(GitHubProvider, "client", lambda self, c: client)
    first = run_sync(begin_run(github, "manual"))
    assert first.error == "" and first.result == {
        "profile": 1,
        "repositories": 2,
        "contributions": 2,
        "commits": 2,
        "pull_requests": 1,
        "issues": 1,
        "stars": 1,
    }
    Repository.objects.update(commits_synced_at=None)
    again = run_sync(begin_run(github, "manual"))
    assert again.error == "" and set(again.result.values()) == {0}
    assert Commit.objects.count() == 2 and Activity.objects.filter(source="github").count() == 4
    assert WorkItem.objects.get(kind="pull_request").state == "merged"

    overview = api.get("/api/v1/github/overview/").data
    assert overview["contributions_today"] == 2 and overview["contributions_total"] == 3
    assert overview["streak"] == {"current": 2, "longest": 2, "last_date": "2026-03-02"}


def test_github_rate_limit_and_auth_errors():
    def client(status, **headers):
        response = httpx.Response(status, json={"message": "no"}, headers=headers)
        return GitHubClient("t", transport=httpx.MockTransport(lambda request: response))

    with pytest.raises(RateLimited) as error:
        client(403, **{"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1900000000"}).get("/user")
    assert error.value.retry_at.timestamp() == 1900000000
    with pytest.raises(ReauthRequired):
        client(401).get("/user")
    with pytest.raises(IntegrationError):
        client(403).get("/user")


# --- Google -----------------------------------------------------------------------------


@pytest.fixture
def google(user):
    return Connection.objects.create(
        user=user,
        provider="google",
        account_id="g",
        access_token="old",
        refresh_token="r",
        token_expires_at=timezone.now() - timedelta(minutes=1),
    )


def google_client(handler):
    client = GoogleClient("t")
    client.http = httpx.Client(transport=httpx.MockTransport(handler))
    return client


def test_google_token_is_refreshed_and_keeps_the_refresh_token(monkeypatch, google):
    monkeypatch.setattr(
        GoogleProvider, "refresh", lambda self, c: Tokens("new", expires_at=timezone.now() + timedelta(hours=1))
    )
    assert GoogleProvider().access_token(google) == "new"
    google.refresh_from_db()
    assert (google.access_token, google.refresh_token) == ("new", "r")


def test_calendar_records_real_durations_only(google, freeze):
    freeze("2026-03-10 20:00")
    events = [
        {
            "id": "a",
            "summary": "Lecture",
            "start": {"dateTime": "2026-03-10T09:00:00+05:00"},
            "end": {"dateTime": "2026-03-10T10:30:00+05:00"},
        },
        {"id": "b", "summary": "Holiday", "start": {"date": "2026-03-08"}, "end": {"date": "2026-03-09"}},
        {
            "id": "c",
            "summary": "Declined",
            "start": {"dateTime": "2026-03-10T09:00:00+05:00"},
            "end": {},
            "attendees": [{"self": True, "responseStatus": "declined"}],
        },
    ]
    client = google_client(lambda request: httpx.Response(200, json={"items": events}))
    assert sync_calendar(google, client) == 2
    assert Activity.objects.get(external_id="a").duration == timedelta(minutes=90)
    assert Activity.objects.get(external_id="b").duration is None
    events[0]["status"] = "cancelled"
    assert sync_calendar(google, client) == 0
    assert not Activity.objects.filter(external_id="a").exists()


def test_gmail_stores_headers_only(google):
    now = int(timezone.now().timestamp() * 1000)

    def handler(request):
        if request.url.path.endswith("/messages"):
            assert "q" not in request.url.params  # not allowed with the metadata scope
            return httpx.Response(200, json={"messages": [{"id": "1"}, {"id": "2"}, {"id": "3"}]})
        number = request.url.path[-1]
        labels = {"1": ["INBOX"], "2": ["SENT"], "3": ["SPAM"]}[number]
        headers = [{"name": "Subject", "value": f"S{number}"}, {"name": "From", "value": "a@b.c"}]
        return httpx.Response(
            200,
            json={
                "internalDate": str(now),
                "labelIds": labels,
                "threadId": "t",
                "payload": {"headers": headers},
            },
        )

    assert sync_gmail(google, google_client(handler)) == 2
    assert set(Activity.objects.values_list("metadata__direction", flat=True)) == {"sent", "received"}
    assert sync_gmail(google, google_client(handler)) == 0


# --- Takeout imports --------------------------------------------------------------------


def upload(api, name, content, callbacks):
    with callbacks(execute=True):
        response = api.post(f"{URL}imports/", {"file": SimpleUploadedFile(name, content)}, format="multipart")
    assert response.status_code == 201, response.data
    return ImportBatch.objects.get(pk=response.data["id"])


SEARCHES = [
    {
        "header": "Search",
        "title": "Searched for celery beat",
        "titleUrl": "https://www.google.com/search?q=celery+beat",
        "time": "2026-03-01T10:00:00.123Z",
        "products": ["Search"],
    },
    {"header": "YouTube", "title": "Watched", "time": "2026-03-01T10:00:00Z", "products": ["YouTube"]},
    {
        "header": "Поиск",
        "title": "Вы искали: django",
        "titleUrl": "https://www.google.com/search?q=django",
        "time": "2026-03-01T11:00:00Z",
        "products": ["Поиск"],
    },
    {"header": "Search", "title": "Broken", "time": "", "products": ["Search"]},
]


def test_takeout_archive(api, django_capture_on_commit_callbacks):
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("Takeout/My Activity/Search/MyActivity.json", json.dumps(SEARCHES))
        history = [
            {"title": "Docs", "url": "https://docs.djangoproject.com/en/?token=secret", "time_usec": 1772000000000000}
        ]
        z.writestr("Takeout/Chrome/History.json", json.dumps({"Browser History": history}))
    batch = upload(api, "takeout.zip", archive.getvalue(), django_capture_on_commit_callbacks)
    assert (batch.status, batch.found, batch.created, batch.skipped) == ("completed", 4, 3, 1)
    assert not batch.file  # the raw export is removed
    assert Activity.objects.get(source="browser").metadata["url"] == "https://docs.djangoproject.com/en/"
    again = upload(api, "takeout.zip", archive.getvalue(), django_capture_on_commit_callbacks)
    assert (again.status, again.created) == ("completed", 0)


def test_useful_import_errors(api, django_capture_on_commit_callbacks):
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("Takeout/My Activity/Search/MyActivity.html", "<html>")
    batch = upload(api, "takeout.zip", archive.getvalue(), django_capture_on_commit_callbacks)
    assert batch.status == "failed" and "JSON" in batch.error
    batch = upload(api, "x.json", b"not json", django_capture_on_commit_callbacks)
    assert batch.status == "failed"
    bad = api.post(f"{URL}imports/", {"file": SimpleUploadedFile("x.exe", b"1")}, format="multipart")
    assert bad.status_code == 400
