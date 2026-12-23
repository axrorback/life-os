"""Date helpers. A "day" always means the user's local day, never the UTC day."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework import serializers

from .exceptions import DomainError

MAX_RANGE_DAYS = 366 * 10


def user_zone(user) -> ZoneInfo:
    return ZoneInfo(user.timezone)


def user_now(user) -> datetime:
    return timezone.now().astimezone(user_zone(user))


def user_today(user) -> date:
    return user_now(user).date()


def day_start(user, day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=user_zone(user))


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def month_end(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


@dataclass(frozen=True)
class DateRange:
    """Inclusive range of local dates."""

    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise DomainError("The end date is before the start date.", "invalid_range")
        if self.length > MAX_RANGE_DAYS:
            raise DomainError("The date range is limited to ten years.", "range_too_long")

    @property
    def length(self) -> int:
        return (self.end - self.start).days + 1

    def days(self):
        return (self.start + timedelta(days=i) for i in range(self.length))

    def bounds(self, user) -> tuple[datetime, datetime]:
        """Half-open [start, end) datetimes for filtering timestamps."""
        return day_start(user, self.start), day_start(user, self.end + timedelta(days=1))


PERIODS = ("today", "yesterday", "week", "month", "year")


def period_range(user, period: str) -> DateRange:
    today = user_today(user)
    match period:
        case "today":
            return DateRange(today, today)
        case "yesterday":
            return DateRange(today - timedelta(days=1), today - timedelta(days=1))
        case "week":
            return DateRange(week_start(today), week_start(today) + timedelta(days=6))
        case "month":
            return DateRange(today.replace(day=1), month_end(today))
        case "year":
            return DateRange(today.replace(month=1, day=1), today.replace(month=12, day=31))
    raise DomainError(f"Unknown period. Use one of: {', '.join(PERIODS)}.", "invalid_period")


class RangeQuerySerializer(serializers.Serializer):
    """Query parameters shared by every endpoint that takes a date range."""

    period = serializers.ChoiceField(choices=PERIODS, required=False)
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)

    def validate(self, attrs):
        if ("start" in attrs) != ("end" in attrs):
            raise serializers.ValidationError("Pass both start and end.")
        return attrs


def range_from_request(request, default: str = "week") -> DateRange:
    query = RangeQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    data = query.validated_data
    if "start" in data:
        return DateRange(data["start"], data["end"])
    return period_range(request.user, data.get("period", default))
