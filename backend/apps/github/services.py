from datetime import timedelta

from django.db.models import Count, Max, Sum
from django.db.models.functions import ExtractIsoWeekDay

from apps.core.dates import DateRange, day_start, user_today, week_start
from apps.core.streaks import daily_streak

from .models import Commit, ContributionDay, Repository, WorkItem

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def contribution_streak(user) -> dict:
    """Consecutive calendar days with at least one contribution, from GitHub's own calendar."""
    days = ContributionDay.objects.filter(user=user, count__gt=0).values_list("date", flat=True)
    return daily_streak(days, user_today(user)).as_dict()


def contributions_between(user, start, end) -> int:
    rows = ContributionDay.objects.filter(user=user, date__range=(start, end))
    return rows.aggregate(total=Sum("count", default=0))["total"]


def commits_on(user, day) -> int:
    start, end = DateRange(day, day).bounds(user)
    return Commit.objects.filter(repository__user=user, authored_at__gte=start, authored_at__lt=end).count()


def overview(user) -> dict:
    today = user_today(user)
    contributions = ContributionDay.objects.filter(user=user)
    by_weekday = dict(
        contributions.filter(date__gt=today - timedelta(days=365))
        .annotate(day=ExtractIsoWeekDay("date"))
        .order_by()
        .values("day")
        .annotate(n=Sum("count"))
        .values_list("day", "n")
    )
    recent = day_start(user, today - timedelta(days=30))
    active = (
        Repository.objects.filter(user=user, commits__authored_at__gte=recent)
        .annotate(recent_commits=Count("commits"), last_commit_at=Max("commits__authored_at"))
        .order_by("-recent_commits")
    )
    return {
        "commits_today": commits_on(user, today),
        "contributions_today": contributions_between(user, today, today),
        "contributions_week": contributions_between(user, week_start(today), today),
        "contributions_month": contributions_between(user, today.replace(day=1), today),
        "contributions_year": contributions_between(user, today.replace(month=1, day=1), today),
        "contributions_total": contributions.aggregate(total=Sum("count", default=0))["total"],
        "streak": contribution_streak(user),
        "best_day": contributions.filter(count__gt=0).order_by("-count", "-date").values("date", "count").first(),
        "weekdays": [{"weekday": name, "count": by_weekday.get(i + 1, 0)} for i, name in enumerate(WEEKDAYS)],
        "active_repositories": list(active[:10]),
        "open_pull_requests": WorkItem.objects.filter(user=user, kind="pull_request", state="open").count(),
        "open_issues": WorkItem.objects.filter(user=user, kind="issue", state="open").count(),
        "years": sorted({d.year for d in contributions.dates("date", "year")}, reverse=True),
    }
