from datetime import date

import pytest

from apps.activity.models import Activity
from apps.planning.models import PlanItem
from apps.tasks.models import RecurringTask, Task
from apps.tasks.services import generate_recurring

URL = "/api/v1/planning/"


@pytest.fixture(autouse=True)
def evening(freeze):
    return freeze("2026-03-10 21:00")


def plan(api, day="2026-03-11", kind="daily"):
    return api.post(f"{URL}plans/", {"date": day, "kind": kind}).data


def add(api, plan_id, title, **extra):
    return api.post(f"{URL}items/", {"plan": plan_id, "title": title, **extra}).data


def test_new_plan_starts_with_due_tasks(api, user):
    Task.objects.create(user=user, title="Ship release", due_date=date(2026, 3, 11))
    Task.objects.create(user=user, title="Another day", due_date=date(2026, 3, 12))
    first = plan(api)
    assert [i["title"] for i in first["items"]] == ["Ship release"]
    assert plan(api)["id"] == first["id"]  # asking again returns the same plan


def test_weekly_plan_is_keyed_by_monday(api):
    assert plan(api, "2026-03-13", "weekly")["date"] == "2026-03-09"


def test_item_and_task_stay_in_step(api, user):
    task = Task.objects.create(user=user, title="Write tests", due_date=date(2026, 3, 11))
    item = plan(api)["items"][0]
    api.post(f"{URL}items/{item['id']}/status/", {"status": "done"})
    task.refresh_from_db()
    assert task.status == "done" and task.completed_at
    assert Activity.objects.filter(source="task", title="Write tests").count() == 1
    api.patch(f"/api/v1/tasks/{task.pk}/", {"status": "todo"})
    assert PlanItem.objects.get(pk=item["id"]).status == "planned"
    assert not Activity.objects.filter(source="task").exists()


def test_moving_keeps_the_day_truthful(api, user):
    today = plan(api, "2026-03-10")
    done, moved = add(api, today["id"], "A"), add(api, today["id"], "B")
    api.post(f"{URL}items/{done['id']}/status/", {"status": "done"})
    assert api.post(f"{URL}items/{moved['id']}/move/", {}).status_code == 200
    result = api.get(f"{URL}plans/{today['id']}/").data["performance"]
    assert result == {"planned": 2, "done": 1, "missed": 0, "moved": 1, "open": 0, "rate": 50}
    assert [i["title"] for i in plan(api, "2026-03-11")["items"]] == ["B"]
    assert api.post(f"{URL}items/{done['id']}/move/", {}).status_code == 400


def test_review_closes_open_items(api):
    today = plan(api, "2026-03-10")
    add(api, today["id"], "Forgotten")
    result = api.post(f"{URL}plans/{today['id']}/review/", {"note": "Tired", "rating": 3}).data
    assert result["performance"]["missed"] == 1 and result["reviewed_at"] and result["rating"] == 3


def test_sections_are_optional_and_reorderable(api):
    current = plan(api)
    assert current["sections"] == []
    ids = [
        api.post(f"{URL}sections/", {"plan": current["id"], "title": title}).data["id"] for title in ("Work", "Sleep")
    ]
    reordered = api.post(f"{URL}plans/{current['id']}/reorder-sections/", {"ids": ids[::-1]}, format="json").data
    assert [s["title"] for s in reordered["sections"]] == ["Sleep", "Work"]
    assert api.post(f"{URL}plans/{current['id']}/reorder-sections/", {"ids": ids[:1]}, format="json").status_code == 400


def test_template_round_trip(api):
    source = plan(api)
    api.post(f"{URL}sections/", {"plan": source["id"], "title": "Work", "start_time": "09:00", "content": "Deep work"})
    add(api, source["id"], "Stand-up", start_time="10:00", end_time="10:15")
    template = api.post(f"{URL}plans/{source['id']}/save-as-template/", {"name": "Workday"}).data
    target = plan(api, "2026-03-12")
    for _ in range(2):  # applying twice adds nothing the second time
        result = api.post(f"{URL}plans/{target['id']}/apply-template/", {"template": template["id"]}).data
    assert [s["start_time"] for s in result["sections"]] == ["09:00:00"]
    assert [(i["title"], i["end_time"]) for i in result["items"]] == [("Stand-up", "10:15:00")]


def test_time_block_must_end_after_it_starts(api):
    bad = api.post(f"{URL}items/", {"plan": plan(api)["id"], "title": "x", "start_time": "10:00", "end_time": "09:00"})
    assert bad.status_code == 400


def test_recurring_tasks_are_created_once(user):
    RecurringTask.objects.create(
        user=user, title="Weekly review", frequency="weekly", weekdays=[1], start_date=date(2026, 1, 1)
    )
    RecurringTask.objects.create(
        user=user, title="Rent", frequency="monthly", day_of_month=31, start_date=date(2026, 1, 1)
    )
    assert generate_recurring(user, date(2026, 4, 30)) == 8 + 2  # Tuesdays, plus 31 March and 30 April
    assert generate_recurring(user, date(2026, 4, 30)) == 0


def test_task_buckets(api, user):
    for title, due in (
        ("late", date(2026, 3, 1)),
        ("now", date(2026, 3, 10)),
        ("soon", date(2026, 3, 20)),
        ("some", None),
    ):
        Task.objects.create(user=user, title=title, due_date=due)
    for bucket, title in (("overdue", "late"), ("today", "now"), ("upcoming", "soon"), ("someday", "some")):
        assert [t["title"] for t in api.get("/api/v1/tasks/", {"bucket": bucket}).data["results"]] == [title]
