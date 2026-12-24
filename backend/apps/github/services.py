"""GitHub statistics. ``account`` limits them to one connected account; without it they cover all of
them together, and a day with contributions from any account keeps the streak alive."""

from datetime import date, timedelta

from django.db.models import Count, Max, Q, QuerySet, Sum

from apps.core.dates import DateRange, day_start, user_today, week_start
from apps.core.streaks import daily_streak
from apps.integrations.models import Connection

from .models import Commit, ContributionDay, GitHubProfile, Repository, WorkItem

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def contribution_days(user, account=None) -> QuerySet:
    """One row per date with the ``count`` and ``level`` of the chosen accounts together. GitHub's
    shading cannot be added up, so a shared day takes the strongest one."""
    days = ContributionDay.objects.filter(user=user)
    if account:
        days = days.filter(connection=account)
    return days.order_by("date").values("date").annotate(total=Sum("count"), shade=Max("level"))


def contributions_by_date(user, period: DateRange | None = None, account=None) -> dict[date, int]:
    days = contribution_days(user, account)
    if period:
        days = days.filter(date__range=(period.start, period.end))
    return dict(days.values_list("date", "total"))


def contribution_streak(user, account=None) -> dict:
    """Consecutive calendar days with at least one contribution, from GitHub's own calendar."""
    return _streak(contributions_by_date(user, account=account), user_today(user))


def _streak(days: dict[date, int], today: date) -> dict:
    return daily_streak([day for day, count in days.items() if count], today).as_dict()


def commits_between(user, period: DateRange, account=None) -> int:
    """Different commits: the same one in a fork, or seen by two accounts, counts once."""
    start, end = period.bounds(user)
    commits = Commit.objects.filter(repository__user=user, authored_at__gte=start, authored_at__lt=end)
    if account:
        commits = commits.filter(connections=account)
    return commits.aggregate(n=Count("sha", distinct=True))["n"]


def _totals(days: dict[date, int], today: date) -> dict:
    def since(start: date) -> int:
        return sum(count for day, count in days.items() if start <= day <= today)

    return {
        "contributions_today": days.get(today, 0),
        "contributions_week": since(week_start(today)),
        "contributions_month": since(today.replace(day=1)),
        "contributions_year": since(today.replace(month=1, day=1)),
        "contributions_total": sum(days.values()),
        "streak": _streak(days, today),
    }


def account_summaries(user) -> list[dict]:
    """Every GitHub account side by side, including disconnected ones whose history was kept."""
    today = user_today(user)
    connections = Connection.objects.filter(user=user, provider="github").select_related("github_profile")
    return [
        {
            "id": connection.pk,
            "name": connection.name,
            "status": connection.status,
            "last_synced_at": connection.last_synced_at,
            "profile": getattr(connection, "github_profile", None),
            **_totals(contributions_by_date(user, account=connection), today),
        }
        for connection in connections
    ]


def overview(user, account=None) -> dict:
    today = user_today(user)
    days = contributions_by_date(user, account=account)
    weekdays = [0] * 7
    for day, count in days.items():
        if today - timedelta(days=365) < day <= today:
            weekdays[day.weekday()] += count
    best = max((day for day, count in days.items() if count), key=lambda day: (days[day], day), default=None)

    recent = Q(commits__authored_at__gte=day_start(user, today - timedelta(days=30)))
    items = WorkItem.objects.filter(user=user, state="open")
    profiles = GitHubProfile.objects.filter(user=user)
    if account:
        recent &= Q(commits__connections=account)
        items, profiles = items.filter(connection=account), profiles.filter(connection=account)
    active = (
        Repository.objects.filter(recent, user=user)
        .annotate(
            recent_commits=Count("commits", filter=recent, distinct=True),
            last_commit_at=Max("commits__authored_at", filter=recent),
        )
        .order_by("-recent_commits")
    )
    profiles = list(profiles[:2])
    return {
        **_totals(days, today),
        "commits_today": commits_between(user, DateRange(today, today), account),
        "best_day": {"date": best, "count": days[best]} if best else None,
        "weekdays": [{"weekday": name, "count": weekdays[i]} for i, name in enumerate(WEEKDAYS)],
        "active_repositories": list(active[:10]),
        "open_pull_requests": items.filter(kind="pull_request").count(),
        "open_issues": items.filter(kind="issue").count(),
        "years": sorted({day.year for day in days}, reverse=True),
        "profile": profiles[0] if len(profiles) == 1 else None,
        "accounts": account_summaries(user),
    }
