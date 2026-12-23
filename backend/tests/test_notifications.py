from datetime import date, time

import httpx
import pytest

from apps.habits.models import Habit
from apps.notifications import telegram as sender
from apps.notifications.models import Notification
from apps.notifications.services import deliver_now, dispatch_for, notify, preferences
from apps.notifications.tasks import retry_failed


@pytest.fixture
def sent(monkeypatch):
    messages = []
    monkeypatch.setattr(sender, "send", lambda *args: messages.append(args))
    return messages


def kinds():
    return sorted(Notification.objects.values_list("kind", flat=True))


def test_daily_messages_go_out_once_at_their_time(user, telegram, freeze, sent, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        for moment in ("06:59", "07:00", "07:01", "07:29", "07:30", "21:00", "21:05", "22:00"):
            freeze(f"2026-03-10 {moment}")
            dispatch_for(user)
    assert kinds() == ["evening", "morning", "review"]
    assert Notification.objects.filter(status="sent").count() == 3 and len(sent) == 3
    evening = Notification.objects.get(kind="evening")
    assert evening.title == "Good evening! Let's plan tomorrow."
    assert "What are your plans for tomorrow? Please enter your schedule." in evening.body
    assert evening.buttons[0][0]["data"] == "plan:open:2026-03-11"


def test_switches_are_respected(user, freeze):
    prefs = preferences(user)
    prefs.morning_enabled = False
    prefs.backups_enabled = False
    prefs.save()
    freeze("2026-03-10 07:00")
    dispatch_for(user)
    assert notify(user, "backup", "x", dedupe_key="b") is None
    assert kinds() == []


def test_habit_reminder_only_while_open(user, freeze):
    from apps.habits.services import log_entry

    freeze("2026-03-10 18:00")
    read = Habit.objects.create(user=user, name="Read", start_date=date(2026, 3, 1), reminder_time=time(18, 0))
    done = Habit.objects.create(user=user, name="Run", start_date=date(2026, 3, 1), reminder_time=time(18, 0))
    log_entry(done, date(2026, 3, 10), 1)
    dispatch_for(user)
    assert Notification.objects.get().buttons == [[{"text": "✅ Done", "data": f"habit:done:{read.pk}"}]]


def test_prayer_reminders_are_opt_in(user, freeze):
    freeze("2026-03-20 18:36")
    dispatch_for(user)
    assert "prayer" not in kinds()
    prefs = preferences(user)
    prefs.prayers_enabled = True
    prefs.save()
    dispatch_for(user)
    assert Notification.objects.get(kind="prayer").title == "Shom · 18:35"


def test_callback_data_fits_telegrams_limit(user, freeze):
    freeze("2026-03-10 18:00")
    Habit.objects.create(user=user, name="x", start_date=date(2026, 3, 1), reminder_time=time(18, 0))
    dispatch_for(user)
    for notification in Notification.objects.all():
        for button in sum(notification.buttons, []):
            assert len(button["data"].encode()) <= 64


def answer(monkeypatch, status, body):
    calls = []

    def post(url, json, timeout):
        calls.append(json)
        return httpx.Response(status, json=body)

    monkeypatch.setattr(httpx, "post", post)
    return calls


def test_text_is_escaped(user, telegram, monkeypatch):
    calls = answer(monkeypatch, 200, {"ok": True})
    notify(user, "test", "<b>", "a & b", dedupe_key="1")
    assert deliver_now(Notification.objects.get()).status == "sent"
    assert calls[0]["text"] == "<b>&lt;b&gt;</b>\n\na &amp; b" and calls[0]["parse_mode"] == "HTML"


def test_failure_is_kept_and_retried(user, telegram, monkeypatch, freeze):
    freeze("2026-03-10 10:00")
    answer(monkeypatch, 500, {"ok": False, "description": "oops"})
    notify(user, "test", "x", dedupe_key="1")
    failed = deliver_now(Notification.objects.get())
    assert failed.status == "failed" and "oops" in failed.error
    answer(monkeypatch, 200, {"ok": True})
    freeze("2026-03-10 10:05")
    retry_failed()
    failed.refresh_from_db()
    assert failed.status == "sent" and failed.attempts == 2


def test_blocked_bot_is_not_hammered(user, telegram, monkeypatch):
    answer(monkeypatch, 403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})
    notify(user, "test", "x", dedupe_key="1")
    deliver_now(Notification.objects.get())
    telegram.refresh_from_db()
    assert telegram.is_blocked
    notify(user, "test", "y", dedupe_key="2")
    assert deliver_now(Notification.objects.get(dedupe_key="2")).status == "skipped"
