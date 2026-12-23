from collections import defaultdict
from datetime import date, datetime, timedelta

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.accounts.models import User
from apps.core.dates import DateRange, user_today
from apps.core.exceptions import DomainError
from apps.core.streaks import daily_streak

from .models import Prayer, PrayerRecord, QazoEntry
from .times import SUNRISE, prayer_times, window_end

Status = PrayerRecord.Status
Timeliness = PrayerRecord.Timeliness


@transaction.atomic
def record_prayer(
    user,
    prayer: str,
    day: date,
    status: str,
    *,
    completed_at: datetime | None = None,
    timeliness: str | None = None,
    note: str | None = None,
) -> PrayerRecord:
    """Store what the user explicitly confirmed. A missed prayer adds one to the qazo ledger;
    correcting it to completed takes that debt back."""
    now = timezone.now()
    if day > user_today(user):
        raise DomainError("A future prayer cannot be recorded.", "future_date")
    scheduled = prayer_times(user, day)[prayer]
    if scheduled > now:
        raise DomainError(f"The time for {Prayer(prayer).label} has not come yet.", "too_early")

    values = {"status": status, "scheduled_at": scheduled, "completed_at": None, "timeliness": ""}
    if status == Status.COMPLETED:
        completed_at = completed_at or now
        if completed_at > now + timedelta(minutes=1):
            raise DomainError("The completion time is in the future.", "future_date")
        if completed_at < scheduled:
            raise DomainError("The completion time is before the prayer time.", "too_early")
        if timeliness is None:
            on_time = completed_at <= window_end(user, prayer, day)
            timeliness = Timeliness.ON_TIME if on_time else Timeliness.LATE
        values |= {"completed_at": completed_at, "timeliness": timeliness}
    if note is not None:
        values["note"] = note
    record, _ = PrayerRecord.objects.update_or_create(user=user, prayer=prayer, date=day, defaults=values)

    if status == Status.MISSED:
        QazoEntry.objects.get_or_create(
            record=record, defaults={"user": user, "prayer": prayer, "kind": QazoEntry.Kind.OWED, "date": day}
        )
    else:
        _forgive(user, record)
    return record


def _forgive(user, record: PrayerRecord) -> None:
    """Remove the debt created by a record, unless it was already made up."""
    debt = QazoEntry.objects.filter(record=record).first()
    if debt is None:
        return
    _lock(user)
    if qazo_balance(user)[record.prayer]["balance"] < 1:
        raise DomainError("This prayer was already made up. Delete the qazo completion first.", "qazo_made_up")
    debt.delete()


@transaction.atomic
def clear_record(user, prayer: str, day: date) -> None:
    record = PrayerRecord.objects.filter(user=user, prayer=prayer, date=day).first()
    if record:
        _forgive(user, record)
        record.delete()


def _lock(user) -> None:
    """Serialise ledger changes so two requests cannot both spend the last debt."""
    User.objects.select_for_update().get(pk=user.pk)


def qazo_balance(user) -> dict[str, dict]:
    rows = (
        QazoEntry.objects.filter(user=user)
        .order_by()
        .values("prayer")
        .annotate(
            owed=Sum("count", filter=Q(kind=QazoEntry.Kind.OWED), default=0),
            completed=Sum("count", filter=Q(kind=QazoEntry.Kind.COMPLETED), default=0),
        )
    )
    found = {row["prayer"]: row for row in rows}
    result = {}
    for prayer in Prayer.values:
        row = found.get(prayer, {"owed": 0, "completed": 0})
        result[prayer] = {"owed": row["owed"], "completed": row["completed"], "balance": row["owed"] - row["completed"]}
    return result


@transaction.atomic
def add_qazo(user, prayer: str, kind: str, count: int = 1, day: date | None = None, note: str = "") -> QazoEntry:
    _lock(user)
    if kind == QazoEntry.Kind.COMPLETED:
        balance = qazo_balance(user)[prayer]["balance"]
        if count > balance:
            raise DomainError(f"Only {balance} {Prayer(prayer).label} qazo left.", "qazo_exceeds_balance")
    return QazoEntry.objects.create(
        user=user, prayer=prayer, kind=kind, count=count, date=day or user_today(user), note=note
    )


@transaction.atomic
def delete_qazo(entry: QazoEntry) -> None:
    _lock(entry.user)
    if entry.record_id:
        raise DomainError("This entry comes from a missed prayer. Change that prayer instead.", "linked_entry")
    if entry.kind == QazoEntry.Kind.OWED and qazo_balance(entry.user)[entry.prayer]["balance"] < entry.count:
        raise DomainError("Some of these prayers were already made up.", "qazo_made_up")
    entry.delete()


def day_overview(user, day: date) -> dict:
    times = prayer_times(user, day)
    records = {r.prayer: r for r in PrayerRecord.objects.filter(user=user, date=day)}
    now = timezone.now()
    prayers = [
        {
            "prayer": value,
            "label": label,
            "time": times[value],
            "has_started": times[value] <= now,
            "record": records.get(value),
        }
        for value, label in Prayer.choices
    ]
    done = sum(1 for r in records.values() if r.status == Status.COMPLETED)
    upcoming = next((p["prayer"] for p in prayers if not p["has_started"]), None)
    return {
        "date": day,
        "sunrise": times[SUNRISE],
        "prayers": prayers,
        "completed": done,
        "rate": round(100 * done / len(Prayer.values)),
        "next_prayer": upcoming,
    }


def streaks(user) -> dict[str, dict]:
    """One independent streak per prayer."""
    today = user_today(user)
    days = defaultdict(list)
    done = PrayerRecord.objects.filter(user=user, status=Status.COMPLETED)
    for prayer, day in done.values_list("prayer", "date"):
        days[prayer].append(day)
    return {prayer: daily_streak(days[prayer], today).as_dict() for prayer in Prayer.values}


def _expected_days(user, period: DateRange) -> DateRange | None:
    """The part of the period between the first record ever and today. Days before tracking began
    are unknown, so they are not counted against the user."""
    first = PrayerRecord.objects.filter(user=user).order_by("date").values_list("date", flat=True).first()
    if first is None:
        return None
    start, end = max(period.start, first), min(period.end, user_today(user))
    return DateRange(start, end) if start <= end else None


def statistics(user, period: DateRange) -> dict:
    tracked = _expected_days(user, period)
    records = PrayerRecord.objects.filter(user=user, date__range=(period.start, period.end))
    counts = {
        row["prayer"]: row
        for row in records.order_by()
        .values("prayer")
        .annotate(
            completed=Count("id", filter=Q(status=Status.COMPLETED)),
            on_time=Count("id", filter=Q(timeliness=Timeliness.ON_TIME)),
            late=Count("id", filter=Q(timeliness=Timeliness.LATE)),
            missed=Count("id", filter=Q(status=Status.MISSED)),
        )
    }
    today = user_today(user)
    includes_today = tracked is not None and tracked.end == today
    recorded_today = set(records.filter(date=today).values_list("prayer", flat=True))
    prayers = []
    for value, label in Prayer.choices:
        row = counts.get(value, {"completed": 0, "on_time": 0, "late": 0, "missed": 0})
        expected = tracked.length if tracked else 0
        if includes_today and value not in recorded_today:
            expected -= 1  # today's prayer is still open
        prayers.append(
            {
                "prayer": value,
                "label": label,
                "completed": row["completed"],
                "on_time": row["on_time"],
                "late": row["late"],
                "missed": row["missed"],
                "unrecorded": expected - row["completed"] - row["missed"],
                "expected": expected,
                "rate": round(100 * row["completed"] / expected) if expected else None,
            }
        )
    done, expected = sum(p["completed"] for p in prayers), sum(p["expected"] for p in prayers)
    return {
        "start": period.start,
        "end": period.end,
        "completed": done,
        "expected": expected,
        "rate": round(100 * done / expected) if expected else None,
        "on_time": sum(p["on_time"] for p in prayers),
        "prayers": prayers,
        "daily": [{"date": day, "completed": count} for day, count in daily_completed(user, period).items()],
    }


def daily_completed(user, period: DateRange) -> dict[date, int]:
    rows = (
        PrayerRecord.objects.filter(user=user, status=Status.COMPLETED, date__range=(period.start, period.end))
        .order_by()
        .values("date")
        .annotate(n=Count("id"))
        .values_list("date", "n")
    )
    counts = dict(rows)
    return {day: counts.get(day, 0) for day in period.days()}
