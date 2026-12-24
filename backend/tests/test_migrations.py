"""The upgrade to several accounts must not lose or double anything on a server that has data."""

from datetime import date

import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

BEFORE = [("integrations", "0001_initial"), ("github", "0001_initial"), ("activity", "0001_initial")]
AFTER = [
    ("integrations", "0002_accounts"),
    ("github", "0004_require_accounts"),
    ("activity", "0003_link_accounts"),
    ("tasks", "0002_tasklink"),
]


@pytest.fixture
def old_apps(transactional_db):
    executor = MigrationExecutor(connection)
    executor.migrate([("tasks", "0001_initial"), *BEFORE])
    yield MigrationExecutor(connection).loader.project_state(BEFORE).apps
    call_command("migrate", verbosity=0)


def fill(apps, email, login, connected):
    now = timezone.now()

    def make(app, model, **values):
        return apps.get_model(app, model).objects.create(**values)

    user = make("accounts", "User", email=email)
    if connected:
        for provider in ("github", "google", "imap"):
            make(
                "integrations",
                "Connection",
                user=user,
                provider=provider,
                account_id="1",
                account_name=login,
                access_token="secret",
                sync_interval_minutes=15,
            )
    make("github", "GitHubProfile", user=user, login=login, html_url="https://github.com/x", account_created_at=now)
    repository = make(
        "github",
        "Repository",
        user=user,
        github_id=1,
        full_name="x/y",
        html_url="https://github.com/x/y",
        commits_synced_at=now,
    )
    make("github", "Commit", repository=repository, sha="a", message="m", html_url="https://x.y", authored_at=now)
    make("github", "Star", user=user, repository_name="s/t", html_url="https://x.y", starred_at=now)
    make("github", "ContributionDay", user=user, date=date(2026, 3, 1), count=3)
    make(
        "github",
        "WorkItem",
        user=user,
        kind="issue",
        node_id="n",
        repository_name="x/y",
        number=1,
        title="t",
        html_url="https://x.y",
        state="open",
        opened_at=now,
        remote_updated_at=now,
    )
    for source in ("github", "gmail", "google_calendar", "email", "google_search"):
        make(
            "activity",
            "Activity",
            user=user,
            source=source,
            external_id="1",
            title=source,
            occurred_at=now,
            is_automatic=True,
        )
    make("activity", "Activity", user=user, source="manual", title="mine", occurred_at=now)
    return user.pk


def test_existing_data_moves_to_its_account(old_apps):
    connected = fill(old_apps, "a@example.com", "me", connected=True)
    disconnected = fill(old_apps, "b@example.com", "Gone", connected=False)
    MigrationExecutor(connection).migrate(AFTER)

    from apps.accounts.models import User
    from apps.activity.models import Activity
    from apps.github.models import Commit, ContributionDay, GitHubProfile, RepositoryAccess, Star, WorkItem
    from apps.github.services import overview
    from apps.integrations.models import Connection
    from apps.integrations.providers import get_provider
    from apps.integrations.providers.base import Account
    from apps.integrations.services import _find

    assert Activity.objects.count() == 12
    for pk in (connected, disconnected):
        user = User.objects.get(pk=pk)
        account = Connection.objects.get(user=user, provider="github")
        for model in (GitHubProfile, ContributionDay, WorkItem):
            assert model.objects.get(user=user).connection == account
        assert Star.objects.get(user=user).connections.get() == account
        assert Commit.objects.get(repository__user=user).connections.get() == account
        assert RepositoryAccess.objects.get(connection=account).commits_synced_at is not None
        assert Activity.objects.get(user=user, source="github").connections.get() == account
        assert overview(user)["contributions_total"] == 3

    first = Connection.objects.get(user=connected, provider="github")
    assert (first.status, first.access_token, first.sync_interval_minutes) == ("connected", "secret", 15)
    for source, provider in (("gmail", "google"), ("google_calendar", "google"), ("email", "imap")):
        assert Activity.objects.get(user=connected, source=source).connections.get().provider == provider
    assert not Activity.objects.filter(source__in=["manual", "google_search"], connections__isnull=False).exists()

    # Connecting that login again picks its old history up.
    gone = Connection.objects.get(user=disconnected, provider="github")
    assert gone.status == "disconnected"
    assert _find(gone.user, get_provider("github"), Account("77", "gone")) == gone
