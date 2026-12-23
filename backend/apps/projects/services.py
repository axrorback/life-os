import re
from datetime import timedelta

from django.db.models import Count, DurationField, F, Max, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce, Lower
from django.utils import timezone

from apps.activity.models import Activity
from apps.core.dates import DateRange
from apps.core.exceptions import DomainError
from apps.github.models import Commit, Repository
from apps.tasks.models import Task

from .models import Milestone, Project, ProjectRepository

INACTIVE_AFTER = timedelta(days=14)
_REPO = re.compile(r"^(?:(?:https?://)?(?:www\.)?github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def parse_repository(value: str) -> str:
    """Accepts "owner/name" or a github.com URL and returns "owner/name"."""
    match = _REPO.match(value.strip())
    if not match:
        raise DomainError("Enter a repository as owner/name or a github.com URL.", "invalid_repository")
    return match.group(1)


def _count(model, condition: Q):
    rows = model.objects.filter(condition, project=OuterRef("pk")).order_by().values("project")
    return Coalesce(Subquery(rows.annotate(n=Count("pk")).values("n")), 0)


def with_stats(queryset):
    """Annotate task and milestone counts and the last recorded activity."""
    last_activity = (
        Activity.objects.filter(project=OuterRef("pk")).order_by().values("project").annotate(at=Max("occurred_at"))
    )
    return queryset.annotate(
        tasks_total=_count(Task, ~Q(status=Task.Status.CANCELLED)),
        tasks_done=_count(Task, Q(status=Task.Status.DONE)),
        milestones_total=_count(Milestone, Q()),
        milestones_done=_count(Milestone, Q(completed_at__isnull=False)),
        last_activity_at=Subquery(last_activity.values("at")),
    )


def progress(project) -> int | None:
    """Percent complete. None in auto mode when there is nothing to measure yet."""
    if project.status == Project.Status.COMPLETED:
        return 100
    if project.progress_mode == Project.ProgressMode.MANUAL:
        return project.manual_progress
    total = project.tasks_total + project.milestones_total
    return round(100 * (project.tasks_done + project.milestones_done) / total) if total else None


def is_inactive(project) -> bool:
    if project.status != Project.Status.ACTIVE:
        return False
    return (project.last_activity_at or project.created_at) < timezone.now() - INACTIVE_AFTER


def set_status(project: Project, status: str) -> None:
    project.status = status
    done = status == Project.Status.COMPLETED
    project.completed_at = (project.completed_at or timezone.now()) if done else None


def link_repository(project: Project, value: str) -> ProjectRepository:
    full_name = parse_repository(value)
    link = project.repositories.filter(full_name__iexact=full_name).first()
    link = link or ProjectRepository.objects.create(project=project, full_name=full_name)
    # Activity synced before the link existed belongs to the project too.
    Activity.objects.filter(
        user=project.user, source=Activity.Source.GITHUB, project=None, metadata__repository__iexact=full_name
    ).update(project=project)
    return link


def project_for_repository(user) -> dict[str, "Project"]:
    """Map of lower-case repository name to the project it is linked to."""
    links = ProjectRepository.objects.filter(project__user=user).select_related("project").order_by("-created_at")
    return {link.full_name.lower(): link.project for link in links}


def work_summary(user, period: DateRange) -> list[dict]:
    """What was worked on in a period. ``tracked_seconds`` sums recorded durations only and stays
    null when none was recorded: time is never guessed from timestamps."""
    start, end = period.bounds(user)
    rows = (
        Activity.objects.filter(user=user, project__isnull=False, occurred_at__gte=start, occurred_at__lt=end)
        .order_by()
        .values("project_id", name=F("project__name"))
        .annotate(
            activities=Count("id"),
            commits=Count("id", filter=Q(type=Activity.Type.COMMIT)),
            tasks_completed=Count("id", filter=Q(type=Activity.Type.TASK)),
            tracked=Sum("duration", output_field=DurationField()),
        )
        .order_by("-activities")
    )
    return [
        {
            **{k: v for k, v in row.items() if k != "tracked"},
            "tracked_seconds": int(row["tracked"].total_seconds()) if row["tracked"] else None,
        }
        for row in rows
    ]


def linked_repositories(project):
    names = [name.lower() for name in project.repositories.values_list("full_name", flat=True)]
    return Repository.objects.annotate(key=Lower("full_name")).filter(user=project.user, key__in=names)


def recent_commits(project, limit: int = 20):
    return (
        Commit.objects.filter(repository__in=linked_repositories(project))
        .select_related("repository")
        .order_by("-authored_at")[:limit]
    )


def projects_by_name(user) -> dict[str, Project]:
    """Projects by lower-case name, and by the short name of a linked repository, which is what
    editors and other tools call them."""
    repositories = {name.split("/")[-1]: project for name, project in project_for_repository(user).items()}
    return repositories | {project.name.lower(): project for project in Project.objects.filter(user=user)}
