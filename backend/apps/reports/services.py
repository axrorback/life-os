from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.activity.models import Activity
from apps.analytics.services import combine, daily_metrics, distribution, readable_granularity, timeseries
from apps.core.dates import DateRange, month_end, user_now, user_today, week_start
from apps.core.exceptions import DomainError
from apps.github.models import Commit
from apps.habits.models import Goal, Habit
from apps.habits.services import HabitHistory, completion, streak
from apps.planning.models import Plan
from apps.planning.services import performance
from apps.prayers.services import qazo_balance, statistics
from apps.prayers.services import streaks as prayer_streaks
from apps.projects.models import ProjectNote
from apps.tasks.models import Task

from .charts import column_chart
from .models import Report, ReportSchedule

LIST_LIMIT = 60
STUCK_AFTER = timedelta(minutes=30)
Type, Status = Report.Type, Report.Status


def period_for(type_: str, day: date) -> DateRange:
    """The calendar period of this type that contains ``day``."""
    match type_:
        case Type.DAILY:
            return DateRange(day, day)
        case Type.WEEKLY:
            return DateRange(week_start(day), week_start(day) + timedelta(days=6))
        case Type.MONTHLY:
            return DateRange(day.replace(day=1), month_end(day))
        case Type.YEARLY:
            return DateRange(day.replace(month=1, day=1), day.replace(month=12, day=31))
    raise DomainError("A custom report needs a start and an end date.", "range_required")


def request_report(user, type_: str, *, day: date | None = None, period: DateRange | None = None) -> Report:
    from .tasks import generate

    if type_ != Type.CUSTOM:
        period = period_for(type_, day or user_today(user))
    elif period is None:
        raise DomainError("A custom report needs a start and an end date.", "range_required")
    if period.start > user_today(user):
        raise DomainError("The period has not started yet.", "future_period")
    report = Report.objects.create(user=user, type=type_, start=period.start, end=period.end)
    transaction.on_commit(lambda: generate.delay(str(report.pk)))
    return report


def retry(report: Report) -> Report:
    from .tasks import generate

    if not Report.objects.filter(pk=report.pk, status=Status.FAILED).update(status=Status.PENDING, error=""):
        raise DomainError("Only failed reports can be retried.", "not_failed")
    transaction.on_commit(lambda: generate.delay(str(report.pk)))
    report.refresh_from_db()
    return report


def file_path(report: Report) -> Path:
    return Path(settings.REPORTS_DIR) / str(report.user_id) / f"{report.pk}.pdf"


def delete_report(report: Report) -> None:
    path = file_path(report)
    report.delete()
    path.unlink(missing_ok=True)


def _label(day: date, granularity: str) -> str:
    return day.strftime("%b %Y") if granularity == "month" else f"{day.day} {day:%b}"


def collect(user, period: DateRange) -> dict:
    """Everything the report shows, read from the same services the dashboard uses."""
    start, end = period.bounds(user)
    today = user_today(user)
    visible = DateRange(period.start, max(period.start, min(period.end, today)))
    granularity = readable_granularity(visible)
    series = timeseries(user, visible, granularity)

    def chart(field, **options):
        return column_chart([(_label(row["date"], granularity), row[field]) for row in series], **options)

    tasks = Task.objects.filter(user=user).select_related("project")
    completed = tasks.filter(completed_at__gte=start, completed_at__lt=end).order_by("completed_at")
    incomplete = tasks.filter(
        due_date__range=(period.start, period.end), status__in=[Task.Status.TODO, Task.Status.IN_PROGRESS]
    )
    habits = list(Habit.objects.filter(user=user, start_date__lte=visible.end))
    history = HabitHistory(user, habits)
    prayer_stats, streaks = statistics(user, visible), prayer_streaks(user)
    plans = (
        Plan.objects.filter(user=user, kind=Plan.Kind.DAILY, date__range=(period.start, period.end))
        .prefetch_related("items")
        .order_by("date")
    )
    planned = [{"plan": plan, **performance(plan)} for plan in plans]
    commits = Commit.objects.filter(repository__user=user, authored_at__gte=start, authored_at__lt=end)
    notes = [
        *({"date": p.date, "source": "Day review", "text": p.review_note} for p in plans if p.review_note),
        *(
            {"date": n.created_at.date(), "source": n.project.name, "text": n.body}
            for n in ProjectNote.objects.filter(
                project__user=user, created_at__gte=start, created_at__lt=end
            ).select_related("project")
        ),
        *(
            {"date": a.occurred_at.date(), "source": "Note", "text": a.description or a.title}
            for a in Activity.objects.filter(
                user=user, type=Activity.Type.NOTE, occurred_at__gte=start, occurred_at__lt=end
            )
        ),
    ]
    return {
        "summary": combine(daily_metrics(user, visible)),
        "granularity": granularity,
        "single_day": visible.length == 1,
        "completed_tasks": completed[:LIST_LIMIT],
        "completed_total": completed.count(),
        "incomplete_tasks": incomplete[:LIST_LIMIT],
        "incomplete_total": incomplete.count(),
        "habits": [
            {
                "habit": habit,
                "completion": completion(habit, history.done[habit.id], visible, today).as_dict(),
                "streak": streak(habit, history.done[habit.id], today),
                "unit": "wk" if habit.frequency == Habit.Frequency.WEEKLY else "d",
            }
            for habit in habits
        ],
        "prayers": [{**row, "streak": streaks[row["prayer"]]} for row in prayer_stats["prayers"]],
        "prayer_rate": prayer_stats["rate"],
        "qazo_total": sum(row["balance"] for row in qazo_balance(user).values()),
        "commits_total": commits.count(),
        "distribution": distribution(user, period),
        "plans": [row for row in planned if row["planned"]][:LIST_LIMIT],
        "goals": Goal.objects.filter(user=user).filter(
            Q(status=Goal.Status.ACTIVE) | Q(achieved_at__gte=start, achieved_at__lt=end)
        ),
        "notes": sorted(notes, key=lambda n: n["date"])[:LIST_LIMIT],
        "charts": {
            "activities": chart("activities"),
            "productivity": chart("productivity", maximum=100, unit="%"),
            "contributions": chart("contributions"),
            "prayers": chart("prayers_completed", maximum=5 if granularity == "day" else None),
        },
    }


def render_pdf(report: Report) -> bytes:
    from weasyprint import HTML  # loads Pango, which only the worker needs

    user = report.user
    context = {
        **collect(user, DateRange(report.start, report.end)),
        "report": report,
        "owner": user.display_name or user.email,
        "timezone": user.timezone,
        "generated_at": user_now(user),
    }

    def no_external_urls(url, *args, **kwargs):
        raise ValueError(f"Reports may not load {url}")

    html = render_to_string("reports/report.html", context)
    return HTML(string=html, url_fetcher=no_external_urls).write_pdf()


def build(report: Report) -> None:
    content = render_pdf(report)
    path = file_path(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    partial.write_bytes(content)
    partial.replace(path)  # a reader never sees a half-written file
    report.filename = (
        f"mylifeos-{report.type}-{report.start}" + ("" if report.start == report.end else f"-to-{report.end}") + ".pdf"
    )
    report.size, report.generated_at = len(content), timezone.now()
    report.status, report.error = Status.COMPLETED, ""
    report.save()


def schedule_for(user) -> ReportSchedule:
    return ReportSchedule.objects.get_or_create(user=user)[0]


def create_scheduled(user) -> list[Report]:
    """Create the report of each period that just ended, once."""
    schedule, today = schedule_for(user), user_today(user)
    joined = user.date_joined.date()
    created = []
    for type_ in (Type.DAILY, Type.WEEKLY, Type.MONTHLY, Type.YEARLY):
        if not getattr(schedule, type_):
            continue
        last_day = period_for(type_, today).start - timedelta(days=1)
        period = period_for(type_, last_day)
        if period.end < joined:
            continue  # nothing was recorded before the account existed
        report, is_new = Report.objects.get_or_create(
            user=user, type=type_, start=period.start, is_automatic=True, defaults={"end": period.end}
        )
        if is_new:
            created.append(report)
    return created
