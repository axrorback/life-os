"""Prayer times. Each source returns aware datetimes for the five prayers and sunrise."""

import math
from datetime import UTC, date, datetime, time, timedelta

from apps.core.dates import user_zone
from apps.core.exceptions import DomainError

from .models import Prayer, PrayerSettings

SUNRISE = "sunrise"
KEYS = [*Prayer.values, SUNRISE]


def _sun_position(day: date, utc_hours: float) -> tuple[float, float]:
    """Solar declination (degrees) and equation of time (hours), US Naval Observatory formula."""
    d = (datetime.combine(day, time.min) - datetime(2000, 1, 1, 12)).total_seconds() / 86400 + utc_hours / 24
    g = math.radians((357.529 + 0.98560028 * d) % 360)
    q = (280.459 + 0.98564736 * d) % 360
    ecliptic = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    tilt = math.radians(23.439 - 0.00000036 * d)
    right_ascension = math.degrees(math.atan2(math.cos(tilt) * math.sin(ecliptic), math.cos(ecliptic))) / 15
    declination = math.degrees(math.asin(math.sin(tilt) * math.sin(ecliptic)))
    equation = (q / 15 - right_ascension + 12) % 24 - 12
    return declination, equation


def _hour_angle(altitude: float, latitude: float, declination: float) -> float:
    """Hours between solar noon and the sun reaching ``altitude`` degrees."""
    lat, dec = math.radians(latitude), math.radians(declination)
    cosine = (math.sin(math.radians(altitude)) - math.sin(lat) * math.sin(dec)) / (math.cos(lat) * math.cos(dec))
    if not -1 <= cosine <= 1:
        raise DomainError(
            "The sun does not reach this angle at your latitude today. Use a smaller angle or manual times.",
            "no_prayer_time",
        )
    return math.degrees(math.acos(cosine)) / 15


def calculated(settings: PrayerSettings, day: date) -> dict[str, datetime]:
    def noon(guess: float) -> float:
        return 12 - settings.longitude / 15 - _sun_position(day, guess)[1]

    def solve(altitude_of, sign: int) -> float:
        hours = noon(12 - settings.longitude / 15)
        for _ in range(3):  # the sun moves during the day, so refine around the found moment
            declination, _eq = _sun_position(day, hours)
            hours = noon(hours) + sign * _hour_angle(altitude_of(declination), settings.latitude, declination)
        return hours

    def asr_altitude(declination: float) -> float:
        noon_shadow = math.tan(math.radians(abs(settings.latitude - declination)))
        return math.degrees(math.atan(1 / (settings.asr_method + noon_shadow)))

    horizon = -0.833  # refraction plus the sun's radius
    hours = {
        Prayer.BOMDOD: solve(lambda _d: -settings.fajr_angle, -1),
        SUNRISE: solve(lambda _d: horizon, -1),
        Prayer.PESHIN: noon(12 - settings.longitude / 15) + 1 / 60,  # just past the zenith
        Prayer.ASR: solve(asr_altitude, 1),
        Prayer.SHOM: solve(lambda _d: horizon, 1),
        Prayer.XUFTON: solve(lambda _d: -settings.isha_angle, 1),
    }
    midnight = datetime.combine(day, time.min, tzinfo=UTC)
    return {key: midnight + timedelta(minutes=round(value * 60)) for key, value in hours.items()}


def manual(settings: PrayerSettings, day: date) -> dict[str, datetime]:
    missing = [key for key in KEYS if key not in settings.manual_times]
    if missing:
        raise DomainError(f"Enter a time for: {', '.join(missing)}.", "manual_times_incomplete")
    zone = user_zone(settings.user)
    return {key: datetime.combine(day, time.fromisoformat(settings.manual_times[key]), tzinfo=zone) for key in KEYS}


SOURCES = {PrayerSettings.Source.CALCULATED: calculated, PrayerSettings.Source.MANUAL: manual}


def settings_for(user) -> PrayerSettings:
    return PrayerSettings.objects.get_or_create(user=user)[0]


def prayer_times(user, day: date, settings: PrayerSettings | None = None) -> dict[str, datetime]:
    settings = settings or settings_for(user)
    zone = user_zone(user)
    times = SOURCES[settings.source](settings, day)
    return {
        key: (moment + timedelta(minutes=settings.offsets.get(key, 0))).astimezone(zone)
        for key, moment in times.items()
    }


def window_end(user, prayer: str, day: date) -> datetime:
    """When the prayer's own time ends and praying it becomes late."""
    if prayer == Prayer.XUFTON:
        return prayer_times(user, day + timedelta(days=1))[Prayer.BOMDOD]
    following = {
        Prayer.BOMDOD: SUNRISE,
        Prayer.PESHIN: Prayer.ASR,
        Prayer.ASR: Prayer.SHOM,
        Prayer.SHOM: Prayer.XUFTON,
    }
    return prayer_times(user, day)[following[prayer]]
