"""Read-only calculations across domains. Nothing here is estimated: a value without data is
null, so clients can tell "zero" from "not recorded"."""

from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate

from apps.activity.models import Activity
from apps.core.dates import DateRange, user_today, user_zone, week_start
from apps.github.models import ContributionDay
from apps.github.services import contribution_streak
from apps.habits.models import Goal, Habit
from apps.habits.services import HabitHistory, daily_totals, streak
from apps.planning.models import Plan, PlanItem
from apps.prayers.services import daily_completed
from apps.prayers.services import streaks as prayer_streaks
from apps.projects.models import Milestone, Project
from apps.projects.services import work_summary
from apps.tasks.models import Task

from .models import DailySnapshot

SUM_FIELDS = (
    "activities",
    "tracked_seconds",
    "tasks_completed",
    "tasks_due",
    "tasks_due_done",
    "habits_done",
    "habits_expected",
    "prayers_completed",
    "contributions",
    "plan_total",
    "plan_done",
)


def percent(part: int, whole: int) -> int | None:
    return round(100 * part / whole) if whole else None


def productivity(row: dict) -> int | None:
    """Mean of the completion rates that exist: due tasks, habits and planned items.

    Prayers and GitHub are shown on their own and deliberately not folded into this number.
    """
    rates = [
        percent(row["tasks_due_done"], row["tasks_due"]),
        percent(row["habits_done"], row["habits_expected"]),
        percent(row["plan_done"], row["plan_total"]),
    ]
    known = [rate for rate in rates if rate is not None]
    return round(sum(known) / len(known)) if known else None


def _finish(row: dict) -> dict:
    row["habit_rate"] = percent(row["habits_done"], row["habits_expected"])
    row["plan_rate"] = percent(row["plan_done"], row["plan_total"])
    row["task_rate"] = percent(row["tasks_due_done"], row["tasks_due"])
    row["productivity"] = productivity(row)
    return row


def daily_metrics(user, period: DateRange) -> list[dict]:
    """One row per day, using a fixed number of queries however long the period is."""
    start, end = period.bounds(user)
    zone = user_zone(user)
    rows = {day: {"date": day, **dict.fromkeys(SUM_FIELDS, 0)} for day in period.days()}

    activities = (
        Activity.objects.filter(user=user, occurred_at__gte=start, occurred_at__lt=end)
        .order_by()
        .values(day=TruncDate("occurred_at", tzinfo=zone))
        .annotate(n=Count("id"), tracked=Sum("duration"))
    )
    for item in activities:
        rows[item["day"]]["activities"] = item["n"]
        rows[item["day"]]["tracked_seconds"] = int(item["tracked"].total_seconds()) if item["tracked"] else 0

    completed = (
        Task.objects.filter(user=user, completed_at__gte=start, completed_at__lt=end)
        .order_by()
        .values(day=TruncDate("completed_at", tzinfo=zone))
        .annotate(n=Count("id"))
    )
    for item in completed:
        rows[item["day"]]["tasks_completed"] = item["n"]

    due = (
        Task.objects.filter(user=user, due_date__range=(period.start, period.end))
        .exclude(status=Task.Status.CANCELLED)
        .order_by()
        .values("due_date")
        .annotate(n=Count("id"), done=Count("id", filter=Q(status=Task.Status.DONE)))
    )
    for item in due:
        rows[item["due_date"]].update(tasks_due=item["n"], tasks_due_done=item["done"])

    planned = (
        PlanItem.objects.filter(
            plan__user=user, plan__kind=Plan.Kind.DAILY, plan__date__range=(period.start, period.end)
        )
        .order_by()
        .values(day=F("plan__date"))
        .annotate(n=Count("id"), done=Count("id", filter=Q(status=PlanItem.Status.DONE)))
    )
    for item in planned:
        rows[item["day"]].update(plan_total=item["n"], plan_done=item["done"])

    contributions = ContributionDay.objects.filter(user=user, date__range=(period.start, period.end))
    for day, count in contributions.values_list("date", "count"):
        rows[day]["contributions"] = count
    for day, count in daily_completed(user, period).items():
        rows[day]["prayers_completed"] = count
    for day, total in daily_totals(user, period).items():
        rows[day].update(habits_done=total.done, habits_expected=total.expected)
    return [_finish(row) for row in rows.values()]


def combine(rows: list[dict], **extra) -> dict:
    """Add rows up. Rates are recalculated from the totals, never averaged from rounded rates."""
    return _finish({**extra, **{field: sum(row[field] for row in rows) for field in SUM_FIELDS}})


def day_summary(user, day: date) -> dict:
    return daily_metrics(user, DateRange(day, day))[0]


def timeseries(user, period: DateRange, granularity: str = "day") -> list[dict]:
    rows = daily_metrics(user, period)
    if granularity == "day":
        return rows
    groups = defaultdict(list)
    for row in rows:
        key = week_start(row["date"]) if granularity == "week" else row["date"].replace(day=1)
        groups[key].append(row)
    return [combine(group, date=key) for key, group in groups.items()]


def distribution(user, period: DateRange) -> dict:
    start, end = period.bounds(user)
    activities = Activity.objects.filter(user=user, occurred_at__gte=start, occurred_at__lt=end).order_by()
    sources = activities.values("source").annotate(count=Count("id")).order_by("-count")
    labels = dict(Activity.Source.choices)
    return {
        "projects": work_summary(user, period),
        "sources": [{**row, "label": labels.get(row["source"], row["source"])} for row in sources],
        "automatic": activities.filter(is_automatic=True).count(),
        "manual": activities.filter(is_automatic=False).count(),
    }


def current_streaks(user) -> dict:
    """Every streak side by side. They are listed, never added together."""
    today = user_today(user)
    habits = list(Habit.objects.filter(user=user, is_active=True))
    history = HabitHistory(user, habits)
    return {
        "github": contribution_streak(user),
        "prayers": prayer_streaks(user),
        "habits": [
            {
                "id": habit.id,
                "name": habit.name,
                "unit": "weeks" if habit.frequency == Habit.Frequency.WEEKLY else "days",
                **streak(habit, history.done[habit.id], today).as_dict(),
            }
            for habit in habits
        ],
    }


def upcoming_deadlines(user, days: int = 14) -> list[dict]:
    today = user_today(user)
    until = today + timedelta(days=days)
    projects = Project.objects.filter(user=user, status=Project.Status.ACTIVE, target_date__lte=until)
    milestones = (
        Milestone.objects.filter(project__user=user, completed_at=None, due_date__lte=until)
        .exclude(project__status__in=[Project.Status.ARCHIVED, Project.Status.COMPLETED])
        .select_related("project")
    )
    goals = Goal.objects.filter(user=user, status=Goal.Status.ACTIVE, target_date__lte=until)
    rows = [
        *({"kind": "project", "id": p.id, "title": p.name, "date": p.target_date, "project": p.id} for p in projects),
        *(
            {
                "kind": "milestone",
                "id": m.id,
                "title": f"{m.project.name}: {m.title}",
                "date": m.due_date,
                "project": m.project_id,
            }
            for m in milestones
        ),
        *({"kind": "goal", "id": g.id, "title": g.title, "date": g.target_date, "project": None} for g in goals),
    ]
    return sorted(({**r, "is_overdue": r["date"] < today} for r in rows), key=lambda r: r["date"])


def dashboard(user) -> dict:
    today = user_today(user)
    week = DateRange(week_start(today), today)
    month = DateRange(today.replace(day=1), today)
    rows = daily_metrics(user, DateRange(min(week.start, month.start), today))
    return {
        "date": today,
        "today": rows[-1],
        "week": combine([r for r in rows if r["date"] >= week.start]),
        "month": combine([r for r in rows if r["date"] >= month.start]),
        "streaks": current_streaks(user),
        "active_projects": Project.objects.filter(user=user, status=Project.Status.ACTIVE).count(),
        "deadlines": upcoming_deadlines(user),
    }


def snapshot_day(user, day: date) -> DailySnapshot:
    row = day_summary(user, day)
    metrics = {key: value for key, value in row.items() if key != "date"}
    return DailySnapshot.objects.update_or_create(
        user=user, date=day, defaults={"metrics": metrics, "productivity": row["productivity"]}
    )[0]


def snapshot_missing(user, days: int = 7) -> int:
    """Close yesterday, plus any day missed while the server was down."""
    yesterday = user_today(user) - timedelta(days=1)
    first = max(yesterday - timedelta(days=days - 1), user.date_joined.astimezone(user_zone(user)).date())
    if first > yesterday:
        return 0
    period = DateRange(first, yesterday)
    known = set(DailySnapshot.objects.filter(user=user, date__gte=first).values_list("date", flat=True))
    missing = [day for day in period.days() if day not in known]
    for day in missing:
        snapshot_day(user, day)
    return len(missing)


def readable_granularity(period: DateRange) -> str:
    """Granularity that keeps a chart readable for the period."""
    if period.length <= 45:
        return "day"
    return "week" if period.length <= 200 else "month"
