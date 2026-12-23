import logging
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import TelegramAccount, User
from apps.core.dates import user_now, user_zone
from apps.core.exceptions import DomainError
from apps.habits.services import day_overview as habits_for_day
from apps.prayers.models import Prayer
from apps.prayers.services import day_overview as prayers_for_day

from . import messages, telegram
from .models import Notification, NotificationPreference

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
# A reminder may still go out this long after its time, e.g. when a worker was restarting.
GRACE = timedelta(minutes=30)
SWITCHES = {
    "backup": "backups_enabled",
    "report": "reports_enabled",
    "integration_problem": "integrations_enabled",
}


def preferences(user) -> NotificationPreference:
    return NotificationPreference.objects.get_or_create(user=user)[0]


def notify(user, kind: str, title: str, body: str = "", *, dedupe_key: str, buttons=None) -> Notification | None:
    """Create a notification once per ``dedupe_key`` and queue its delivery."""
    from .tasks import deliver

    switch = SWITCHES.get(kind)
    if switch and not getattr(preferences(user), switch):
        return None
    notification, created = Notification.objects.get_or_create(
        user=user,
        dedupe_key=dedupe_key,
        defaults={"kind": kind, "title": title, "body": body, "buttons": buttons or []},
    )
    if created:
        transaction.on_commit(lambda: deliver.delay(str(notification.pk)))
    return notification


def deliver_now(notification: Notification) -> Notification:
    """One delivery attempt. Failures stay on the record and are retried by a periodic job."""
    account = TelegramAccount.objects.filter(user=notification.user).first()
    notification.attempts += 1
    if account is None or account.is_blocked:
        notification.status = Notification.Status.SKIPPED
    else:
        try:
            telegram.send(account.telegram_id, notification.title, notification.body, notification.buttons)
        except telegram.RecipientBlocked as exc:
            TelegramAccount.objects.filter(pk=account.pk).update(is_blocked=True)
            notification.status, notification.error = Notification.Status.FAILED, str(exc)
            notification.attempts = MAX_ATTEMPTS
        except telegram.DeliveryError as exc:
            notification.status, notification.error = Notification.Status.FAILED, str(exc)
        else:
            notification.status, notification.error = Notification.Status.SENT, ""
            notification.sent_at = timezone.now()
    notification.save()
    return notification


def _is_due(user, at: datetime, now: datetime) -> bool:
    return at <= now < at + GRACE


def dispatch_for(user: User) -> None:
    """Queue every reminder whose time has come. Runs each minute; dedupe keys make it idempotent."""
    prefs, now = preferences(user), user_now(user)
    today = now.date()

    def at(moment):
        return datetime.combine(today, moment, tzinfo=user_zone(user))

    daily = [
        ("morning", prefs.morning_enabled, prefs.morning_time, messages.morning),
        ("evening", prefs.evening_enabled, prefs.evening_time, messages.evening),
        ("review", prefs.review_enabled, prefs.review_time, messages.review),
    ]
    for kind, enabled, moment, build in daily:
        key = f"{kind}:{today}"
        if enabled and _is_due(user, at(moment), now) and not _exists(user, key):
            title, body, buttons = build(user, today)
            notify(user, kind, title, body, dedupe_key=key, buttons=buttons)

    if prefs.habits_enabled:
        for row in habits_for_day(user, today):
            habit = row["habit"]
            if habit.reminder_time and not row["is_completed"] and _is_due(user, at(habit.reminder_time), now):
                notify(
                    user,
                    "habit",
                    f"Time for: {habit.name}",
                    messages.habit_line(row),
                    dedupe_key=f"habit:{habit.pk}:{today}",
                    buttons=[[{"text": "✅ Done", "data": f"habit:done:{habit.pk}"}]],
                )

    if prefs.prayers_enabled:
        _dispatch_prayers(user, prefs, now)


def _dispatch_prayers(user, prefs, now) -> None:
    lead = timedelta(minutes=prefs.prayer_minutes_before)
    try:
        overview = prayers_for_day(user, now.date())
    except DomainError as exc:
        logger.warning("No prayer reminders for %s: %s", user.pk, exc)
        return
    for slot in overview["prayers"]:
        if slot["record"] or not _is_due(user, slot["time"] - lead, now):
            continue
        label = Prayer(slot["prayer"]).label
        # Before its time a prayer cannot be confirmed, so the button only comes with a reminder at the time.
        buttons = [] if lead else [[{"text": "✅ Prayed", "data": f"prayer:done:{slot['prayer']}:{now.date()}"}]]
        when = f"in {prefs.prayer_minutes_before} min" if lead else "now"
        notify(
            user,
            "prayer",
            f"{label} · {slot['time']:%H:%M}",
            f"{label} time is {when}.",
            dedupe_key=f"prayer:{slot['prayer']}:{now.date()}",
            buttons=buttons,
        )


def _exists(user, dedupe_key: str) -> bool:
    return Notification.objects.filter(user=user, dedupe_key=dedupe_key).exists()
