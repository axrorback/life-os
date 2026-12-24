from datetime import date

import pytest

from apps.analytics.models import DailySnapshot
from apps.analytics.services import snapshot_missing
from apps.github.models import ContributionDay
from apps.habits.models import Habit
from apps.habits.services import log_entry
from apps.integrations.models import Connection
from apps.reports.models import Report
from apps.reports.services import create_scheduled, file_path
from apps.reports.tasks import recover_stuck
from apps.tasks.models import Task

URL = "/api/v1/analytics/"


@pytest.fixture(autouse=True)
def now(freeze):
    return freeze("2026-03-10 20:00")


@pytest.fixture
def data(user):
    Task.objects.create(user=user, title="Open", due_date=date(2026, 3, 10))
    done = Task.objects.create(user=user, title="Done <b>&", due_date=date(2026, 3, 10))
    from apps.tasks.services import set_status

    set_status(done, "done")
    habit = Habit.objects.create(user=user, name="Oʻqish / Чтение", start_date=date(2026, 3, 9))
    log_entry(habit, date(2026, 3, 10), 1)
    github = Connection.objects.create(user=user, provider="github", account_id="1")
    ContributionDay.objects.create(user=user, connection=github, date=date(2026, 3, 10), count=4)
    ContributionDay.objects.create(user=user, connection=github, date=date(2024, 7, 1), count=9)


def test_dashboard_reports_real_numbers(api, data):
    body = api.get(f"{URL}dashboard/").data
    today = body["today"]
    assert (today["tasks_due"], today["tasks_due_done"], today["task_rate"]) == (2, 1, 50)
    assert (today["habit_rate"], today["contributions"]) == (100, 4)
    assert today["plan_rate"] is None  # no plan is "no data", not zero
    assert today["productivity"] == 75
    assert body["week"]["habits_expected"] == 2 and body["week"]["habits_done"] == 1
    assert body["streaks"]["habits"][0]["current"] == 1


def test_empty_account_has_no_invented_values(api):
    today = api.get(f"{URL}dashboard/").data["today"]
    assert today["productivity"] is None and today["habit_rate"] is None and today["activities"] == 0


def test_history_is_open_ended(api, data):
    rows = api.get(f"{URL}timeseries/", {"start": "2024-01-01", "end": "2024-12-31"}).data
    assert len(rows) == 12 and rows[6]["contributions"] == 9
    assert api.get(f"{URL}timeseries/", {"start": "2024-01-02", "end": "2024-01-01"}).status_code == 400


def test_query_count_does_not_grow_with_the_period(api, data, django_assert_max_num_queries):
    with django_assert_max_num_queries(14):
        api.get(f"{URL}timeseries/", {"start": "2023-01-01", "end": "2026-03-10"})


def test_snapshots_fill_gaps_once(user, freeze):
    user.date_joined = freeze("2026-03-07 09:00")
    user.save()
    freeze("2026-03-10 00:15")
    assert snapshot_missing(user) == 3
    assert snapshot_missing(user) == 0
    assert DailySnapshot.objects.first().date == date(2026, 3, 9)


REPORTS = "/api/v1/reports/"


def request(api, callbacks, **payload):
    with callbacks(execute=True):
        response = api.post(REPORTS, payload)
    assert response.status_code == 202 and response.data["status"] == "pending"
    return Report.objects.get(pk=response.data["id"])


@pytest.mark.parametrize("type_", ["daily", "weekly", "monthly", "yearly"])
def test_pdf_is_generated_and_downloadable(api, data, type_, django_capture_on_commit_callbacks):
    report = request(api, django_capture_on_commit_callbacks, type=type_)
    assert report.status == "completed", report.error
    response = api.get(f"{REPORTS}{report.pk}/download/")
    assert b"".join(response.streaming_content).startswith(b"%PDF-")
    assert report.filename in response["Content-Disposition"]


def test_failure_is_visible_and_can_be_retried(api, monkeypatch, django_capture_on_commit_callbacks):
    def broken(report):
        raise RuntimeError("no fonts")

    with monkeypatch.context() as patch:
        patch.setattr("apps.reports.services.render_pdf", broken)
        report = request(api, django_capture_on_commit_callbacks, type="custom", start="2026-03-01", end="2026-03-05")
    assert report.status == "failed" and "no fonts" in report.error
    with django_capture_on_commit_callbacks(execute=True):
        assert api.post(f"{REPORTS}{report.pk}/retry/").status_code == 202
    report.refresh_from_db()
    assert report.status == "completed"
    path = file_path(report)
    assert path.exists() and api.delete(f"{REPORTS}{report.pk}/").status_code == 204 and not path.exists()


def test_another_users_report_cannot_be_downloaded(api, other_user):
    report = Report.objects.create(
        user=other_user, type="daily", start=date(2026, 3, 1), end=date(2026, 3, 1), status="completed"
    )
    path = file_path(report)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-")
    assert api.get(f"{REPORTS}{report.pk}/download/").status_code == 404


def test_scheduled_reports_are_created_once(user, freeze):
    user.date_joined = freeze("2025-06-01 09:00")
    user.save()
    freeze("2026-03-10 00:30")
    assert {(r.type, str(r.start)) for r in create_scheduled(user)} == {
        ("weekly", "2026-03-02"),
        ("monthly", "2026-02-01"),
        ("yearly", "2025-01-01"),
    }
    assert create_scheduled(user) == []


def test_stuck_report_is_recovered(user, freeze):
    report = Report.objects.create(
        user=user,
        type="daily",
        start=date(2026, 3, 9),
        end=date(2026, 3, 9),
        status="processing",
        started_at=freeze("2026-03-10 18:00"),
    )
    freeze("2026-03-10 20:00")
    recover_stuck()
    report.refresh_from_db()
    assert report.status == "completed"
