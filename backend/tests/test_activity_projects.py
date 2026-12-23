from datetime import timedelta

import pytest
from django.utils import timezone

from apps.activity.models import Activity
from apps.activity.services import ingest
from apps.projects.services import parse_repository

URL = "/api/v1/activity/"


@pytest.fixture(autouse=True)
def now(freeze):
    return freeze("2026-03-10 02:00")  # still 9 March in UTC


def test_days_follow_the_users_timezone(api):
    api.post(URL, {"title": "Late work", "occurred_at": "2026-03-09T20:30:00Z"})  # 01:30 on the 10th in Tashkent
    api.post(URL, {"title": "Evening", "occurred_at": "2026-03-09T15:00:00Z"})
    assert [a["title"] for a in api.get(URL, {"period": "today"}).data["results"]] == ["Late work"]
    assert [a["title"] for a in api.get(URL, {"period": "yesterday"}).data["results"]] == ["Evening"]
    both = api.get(URL, {"start": "2026-03-09", "end": "2026-03-10"}).data
    assert both["count"] == 2


def test_duration_is_never_invented(api):
    data = api.post(URL, {"title": "Coding", "occurred_at": "2026-03-09T15:00:00Z"}).data
    assert data["duration_seconds"] is None
    timed = api.post(URL, {"title": "Coding", "occurred_at": "2026-03-09T15:00:00Z", "duration_seconds": 5400}).data
    assert timed["duration_seconds"] == 5400


def test_origin_is_recorded(api, bot):
    assert api.post(URL, {"title": "Web", "occurred_at": "2026-03-09T15:00:00Z"}).data["source"] == "manual"
    assert bot.post(URL, {"title": "Bot", "occurred_at": "2026-03-09T15:00:00Z"}).data["source"] == "telegram"


def test_ingest_is_idempotent_and_synced_records_are_protected(api, user):
    items = [{"external_id": "1", "title": "Commit", "type": "commit", "occurred_at": timezone.now()}]
    assert ingest(user, "github", items) == 1
    assert ingest(user, "github", items) == 0
    ingest(user, "github", [{**items[0], "title": "Renamed"}], refresh=True)
    activity = Activity.objects.get()
    assert activity.title == "Renamed" and activity.is_automatic
    assert api.patch(f"{URL}{activity.pk}/", {"title": "Mine"}).status_code == 400
    assert api.patch(f"{URL}{activity.pk}/", {"tags": ["work"]}, format="json").status_code == 200
    assert api.get(URL, {"tag": "work"}).data["count"] == 1


@pytest.mark.parametrize(
    "value", ["axrorback/life-os", "https://github.com/axrorback/life-os", "github.com/axrorback/life-os.git"]
)
def test_repository_forms(value):
    assert parse_repository(value) == "axrorback/life-os"


def test_project_progress_and_work(api, user):
    project = api.post("/api/v1/projects/", {"name": "AgroPulse", "technologies": ["Go"]}, format="json").data
    assert project["progress"] is None  # nothing to measure is not 0%
    url = f"/api/v1/projects/{project['id']}/"
    task = api.post("/api/v1/tasks/", {"title": "API", "project": project["id"]}).data
    api.post("/api/v1/projects/milestones/", {"title": "MVP", "project": project["id"]})
    api.patch(f"/api/v1/tasks/{task['id']}/", {"status": "done"})
    assert api.get(url).data["progress"] == 50
    api.post(URL, {"title": "Design", "occurred_at": timezone.now(), "project": project["id"], "duration_seconds": 600})
    [work] = api.get("/api/v1/projects/work/", {"period": "today"}).data
    assert (work["activities"], work["tasks_completed"], work["tracked_seconds"]) == (2, 1, 600)
    assert api.post("/api/v1/projects/", {"name": "agropulse"}).status_code == 400


def test_linking_a_repository_claims_earlier_commits(api, user):
    ingest(
        user,
        "github",
        [{"external_id": "c1", "title": "x", "occurred_at": timezone.now(), "metadata": {"repository": "me/Repo"}}],
    )
    project = api.post("/api/v1/projects/", {"name": "P"}).data
    assert api.post(f"/api/v1/projects/{project['id']}/repositories/", {"repository": "me/repo"}).status_code == 201
    assert str(Activity.objects.get().project_id) == project["id"]
    assert api.post(f"/api/v1/projects/{project['id']}/repositories/", {"repository": "nope"}).status_code == 400


def test_inactive_projects(api, user, freeze):
    api.post("/api/v1/projects/", {"name": "Quiet"})
    assert api.get("/api/v1/projects/").data["results"][0]["is_inactive"] is False
    from apps.projects.models import Project

    Project.objects.update(created_at=timezone.now() - timedelta(days=30))
    assert api.get("/api/v1/projects/").data["results"][0]["is_inactive"] is True
