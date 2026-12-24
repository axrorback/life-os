"""One user must never see or touch another user's data."""

import pytest

from apps.activity.models import Activity
from apps.core.dates import user_today
from apps.files.models import File, Folder
from apps.habits.models import Goal, Habit
from apps.planning.services import ensure_plan
from apps.projects.models import Project
from apps.reports.models import Report
from apps.tasks.models import Task


@pytest.fixture
def theirs(other_user):
    from django.utils import timezone

    today = user_today(other_user)
    project = Project.objects.create(user=other_user, name="Secret")
    return {
        "projects": project,
        "tasks": Task.objects.create(user=other_user, title="Secret"),
        "habits": Habit.objects.create(user=other_user, name="Secret", start_date=today),
        "habits/goals": Goal.objects.create(user=other_user, title="Secret"),
        "activity": Activity.objects.create(user=other_user, title="Secret", occurred_at=timezone.now()),
        "planning/plans": ensure_plan(other_user, today),
        "reports": Report.objects.create(user=other_user, type="daily", start=today, end=today),
        "files": File.objects.create(user=other_user, name="Secret", kind="document", source="web", status="ready"),
        "files/folders": Folder.objects.create(user=other_user, name="Secret"),
        "projects/milestones": project.milestones.create(title="Secret"),
        "projects/notes": project.notes.create(body="Secret"),
    }


def test_foreign_records_are_invisible(api, theirs):
    for path, record in theirs.items():
        assert api.get(f"/api/v1/{path}/").data["count"] == 0, path
        assert api.delete(f"/api/v1/{path}/{record.pk}/").status_code == 404, path
        assert type(record).objects.filter(pk=record.pk).exists(), path


def test_foreign_ids_cannot_be_referenced(api, theirs):
    project = str(theirs["projects"].pk)
    assert api.post("/api/v1/tasks/", {"title": "x", "project": project}).status_code == 400
    assert api.post("/api/v1/projects/notes/", {"body": "x", "project": project}).status_code == 400
    folder = str(theirs["files/folders"].pk)
    assert api.post("/api/v1/files/bulk-move/", {"ids": [project], "folder": folder}).status_code == 400
    plan = str(theirs["planning/plans"].pk)
    assert api.post("/api/v1/planning/items/", {"title": "x", "plan": plan}).status_code == 400
