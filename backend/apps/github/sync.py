"""Copies GitHub data into PostgreSQL. Every function is idempotent and returns the number of
new records."""

from datetime import date, timedelta

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.activity.models import Activity
from apps.activity.services import ingest
from apps.core.accounts import link, only_from
from apps.projects.services import project_for_repository

from .client import GitHubClient
from .models import Commit, ContributionDay, GitHubProfile, Repository, RepositoryAccess, Star, WorkItem

LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
COMMIT_OVERLAP = timedelta(days=2)

YEARS_QUERY = "query { viewer { contributionsCollection { contributionYears } } }"
CALENDAR_QUERY = """
query($from: DateTime!, $to: DateTime!) {
  viewer { contributionsCollection(from: $from, to: $to) {
    contributionCalendar { weeks { contributionDays { date contributionCount contributionLevel } } }
  } }
}"""
ITEMS_QUERY = """
query($cursor: String) {
  viewer { %(field)s(first: 100, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
    pageInfo { hasNextPage endCursor }
    nodes { id number title url state createdAt closedAt updatedAt repository { nameWithOwner } }
  } }
}"""


def sync_profile(connection, client: GitHubClient) -> int:
    data = client.get("/user")
    _, created = GitHubProfile.objects.update_or_create(
        connection=connection,
        defaults={
            "user": connection.user,
            "login": data["login"],
            "name": data.get("name") or "",
            "bio": data.get("bio") or "",
            "avatar_url": data["avatar_url"],
            "html_url": data["html_url"],
            "followers": data["followers"],
            "following": data["following"],
            "public_repos": data["public_repos"],
            "account_created_at": parse_datetime(data["created_at"]),
        },
    )
    return int(created)


def sync_repositories(connection, client: GitHubClient) -> int:
    user, visible = connection.user, RepositoryAccess.objects.filter(connection=connection)
    before = visible.count()
    for page in client.pages("/user/repos", sort="pushed"):
        rows = [
            Repository(
                user=user,
                github_id=r["id"],
                full_name=r["full_name"],
                description=r.get("description") or "",
                html_url=r["html_url"],
                language=r.get("language") or "",
                is_private=r["private"],
                is_fork=r["fork"],
                is_archived=r["archived"],
                stars=r["stargazers_count"],
                forks=r["forks_count"],
                open_issues=r["open_issues_count"],
                pushed_at=parse_datetime(r["pushed_at"] or ""),
                updated_at=timezone.now(),
            )
            for r in page
        ]
        Repository.objects.bulk_create(
            rows,
            update_conflicts=True,
            unique_fields=["user", "github_id"],
            update_fields=[
                "full_name",
                "description",
                "html_url",
                "language",
                "is_private",
                "is_fork",
                "is_archived",
                "stars",
                "forks",
                "open_issues",
                "pushed_at",
                "updated_at",
            ],
        )
        stored = Repository.objects.filter(user=user, github_id__in=[row.github_id for row in rows])
        link(Repository, connection, stored.order_by().values_list("pk", flat=True))
    # Repositories that vanished keep their rows: their history stays part of the user's past.
    return visible.count() - before


def sync_contributions(connection, client: GitHubClient) -> int:
    """The first run loads every year GitHub has. Later runs refresh this year and the last one."""
    today = timezone.now().date()
    years = client.graphql(YEARS_QUERY)["viewer"]["contributionsCollection"]["contributionYears"]
    existing = ContributionDay.objects.filter(connection=connection)
    if existing.exists():
        years = [year for year in years if year >= today.year - 1]
    before = existing.count()
    for year in years:
        data = client.graphql(CALENDAR_QUERY, **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"})
        calendar = data["viewer"]["contributionsCollection"]["contributionCalendar"]
        rows = [
            ContributionDay(
                user=connection.user,
                connection=connection,
                date=date.fromisoformat(d["date"]),
                count=d["contributionCount"],
                level=LEVELS.get(d["contributionLevel"], 0),
                updated_at=timezone.now(),
            )
            for week in calendar["weeks"]
            for d in week["contributionDays"]
            # A day ahead of UTC can already exist in the user's own timezone.
            if date.fromisoformat(d["date"]) <= today + timedelta(days=1)
        ]
        ContributionDay.objects.bulk_create(
            rows,
            update_conflicts=True,
            unique_fields=["connection", "date"],
            update_fields=["count", "level", "updated_at"],
        )
    return existing.count() - before


def sync_commits(connection, client: GitHubClient) -> int:
    """Commits the account authored, from repositories pushed to since their last sync. Progress is
    saved per repository, so hitting the rate limit half-way loses nothing."""
    login = GitHubProfile.objects.get(connection=connection).login
    projects = project_for_repository(connection.user)
    stale = (
        RepositoryAccess.objects.filter(connection=connection, repository__pushed_at__isnull=False)
        .filter(Q(commits_synced_at__isnull=True) | Q(repository__pushed_at__gt=F("commits_synced_at")))
        .select_related("repository")
        .order_by("-repository__pushed_at")
    )
    created = 0
    for access in stale:
        repository, started = access.repository, timezone.now()
        params = {"author": login}
        if access.commits_synced_at:
            params["since"] = (access.commits_synced_at - COMMIT_OVERLAP).strftime("%Y-%m-%dT%H:%M:%SZ")
        path = f"/repos/{repository.full_name}/commits"
        # 409: empty repository. 404 and 451: gone, or access lost.
        for page in client.pages(path, empty_statuses=(404, 409, 451), **params):
            with transaction.atomic():
                created += _store_commits(connection, repository, page, projects.get(repository.full_name.lower()))
        RepositoryAccess.objects.filter(pk=access.pk).update(commits_synced_at=started)
    return created


def _store_commits(connection, repository, page: list[dict], project) -> int:
    rows = [
        Commit(
            repository=repository,
            sha=c["sha"],
            message=c["commit"]["message"],
            html_url=c["html_url"],
            authored_at=parse_datetime(c["commit"]["author"]["date"]),
        )
        for c in page
    ]
    stored = repository.commits.filter(sha__in=[r.sha for r in rows]).order_by()
    known = set(stored.values_list("sha", flat=True))
    Commit.objects.bulk_create(rows, ignore_conflicts=True)
    link(Commit, connection, stored.values_list("pk", flat=True))
    ingest(
        connection.user,
        Activity.Source.GITHUB,
        [
            {
                "external_id": f"commit:{row.sha}",
                "title": row.message.split("\n", 1)[0],
                "type": Activity.Type.COMMIT,
                "occurred_at": row.authored_at,
                "project": project,
                "metadata": {"repository": repository.full_name, "url": row.html_url, "sha": row.sha[:7]},
            }
            for row in rows
        ],
        connection=connection,
    )
    return sum(row.sha not in known for row in rows)


def sync_work_items(connection, client: GitHubClient, kind: str) -> int:
    """Newest-updated first, stopping where the last sync left off."""
    field = {"pull_request": "pullRequests", "issue": "issues"}[kind]
    user = connection.user
    existing = WorkItem.objects.filter(connection=connection, kind=kind)
    latest = existing.order_by("-remote_updated_at").values_list("remote_updated_at", flat=True).first()
    before, projects, cursor = existing.count(), project_for_repository(user), None
    while True:
        data = client.graphql(ITEMS_QUERY % {"field": field}, cursor=cursor)["viewer"][field]
        rows = [
            WorkItem(
                user=user,
                connection=connection,
                kind=kind,
                node_id=n["id"],
                repository_name=n["repository"]["nameWithOwner"],
                number=n["number"],
                title=n["title"][:500],
                html_url=n["url"],
                state=n["state"].lower(),
                opened_at=parse_datetime(n["createdAt"]),
                closed_at=parse_datetime(n["closedAt"] or ""),
                remote_updated_at=parse_datetime(n["updatedAt"]),
                updated_at=timezone.now(),
            )
            for n in data["nodes"]
        ]
        with transaction.atomic():
            WorkItem.objects.bulk_create(
                rows,
                update_conflicts=True,
                unique_fields=["user", "node_id"],
                update_fields=["title", "state", "closed_at", "remote_updated_at", "repository_name", "updated_at"],
            )
            ingest(
                user,
                Activity.Source.GITHUB,
                [
                    {
                        "external_id": f"{kind}:{row.node_id}",
                        "title": f"Opened {'PR' if kind == 'pull_request' else 'issue'} #{row.number}: {row.title}",
                        "type": kind,
                        "occurred_at": row.opened_at,
                        "project": projects.get(row.repository_name.lower()),
                        "metadata": {"repository": row.repository_name, "url": row.html_url},
                    }
                    for row in rows
                ],
                connection=connection,
            )
        reached_known = latest and rows and rows[-1].remote_updated_at < latest
        if reached_known or not data["pageInfo"]["hasNextPage"]:
            return existing.count() - before
        cursor = data["pageInfo"]["endCursor"]


def sync_stars(connection, client: GitHubClient) -> int:
    user = connection.user
    links = Star.connections.through.objects.filter(connection=connection)
    seen, before = set(), links.count()
    for page in client.pages("/user/starred", accept="application/vnd.github.star+json"):
        rows = [
            Star(
                user=user,
                repository_name=s["repo"]["full_name"],
                description=s["repo"].get("description") or "",
                html_url=s["repo"]["html_url"],
                language=s["repo"].get("language") or "",
                starred_at=parse_datetime(s["starred_at"]),
            )
            for s in page
        ]
        Star.objects.bulk_create(rows, ignore_conflicts=True)
        names = {row.repository_name for row in rows}
        stored = Star.objects.filter(user=user, repository_name__in=names).order_by()
        link(Star, connection, stored.values_list("pk", flat=True))
        seen |= names
    links.exclude(star__repository_name__in=seen).delete()  # unstarred
    Star.objects.filter(user=user, connections=None).delete()
    return max(0, links.count() - before)


@transaction.atomic
def delete_collected(connection) -> None:
    """Delete what only this account knows. The rows that belong to it alone go with the connection."""
    for rows in (
        Star.objects.filter(user=connection.user),
        Commit.objects.filter(repository__user=connection.user),
        Repository.objects.filter(user=connection.user),
    ):
        only_from(rows, connection).delete()
