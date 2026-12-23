from datetime import date

import pytest

from apps.prayers.models import PrayerRecord, PrayerSettings
from apps.prayers.times import prayer_times

URL = "/api/v1/prayers/"


@pytest.fixture(autouse=True)
def evening(freeze):
    return freeze("2026-03-10 23:30")


def record(api, prayer, status="completed", **extra):
    return api.post(f"{URL}records/", {"prayer": prayer, "status": status, **extra}, format="json")


def balance(api, prayer="bomdod"):
    return api.get(f"{URL}qazo/balance/").data[prayer]["balance"]


def test_calculated_times_for_tashkent(user):
    times = {k: v.strftime("%H:%M") for k, v in prayer_times(user, date(2026, 3, 20)).items()}
    # Reference values from the independent astral library, with the same 15 degree angles.
    reference = {"bomdod": "05:11", "sunrise": "06:27", "shom": "18:35", "xufton": "19:51"}
    assert {k: times[k] for k in reference} == reference
    order = [times[k] for k in ("bomdod", "sunrise", "peshin", "asr", "shom", "xufton")]
    assert order == sorted(order)


def test_offsets_and_manual_times(api, user):
    before = prayer_times(user, date(2026, 3, 20))["shom"]
    api.patch(f"{URL}settings/", {"offsets": {"shom": 5}}, format="json")
    assert (prayer_times(user, date(2026, 3, 20))["shom"] - before).seconds == 300
    incomplete = api.patch(f"{URL}settings/", {"source": "manual"}, format="json")
    assert incomplete.status_code == 400 and PrayerSettings.objects.get().source == "calculated"
    clock = {
        "bomdod": "5:30",
        "sunrise": "06:50",
        "peshin": "12:40",
        "asr": "16:20",
        "shom": "18:30",
        "xufton": "20:00",
    }
    clock["bomdod"] = "05:30"
    saved = api.patch(f"{URL}settings/", {"source": "manual", "manual_times": clock, "offsets": {}}, format="json")
    assert saved.status_code == 200
    assert prayer_times(user, date(2026, 3, 20))["asr"].strftime("%H:%M") == "16:20"


def test_nothing_is_marked_automatically(api):
    day = api.get(f"{URL}day/").data
    assert day["completed"] == 0 and all(p["record"] is None for p in day["prayers"])
    assert not PrayerRecord.objects.exists()


def test_on_time_and_late(api):
    assert record(api, "xufton").data["timeliness"] == "on_time"
    assert record(api, "bomdod").data["timeliness"] == "late"
    assert record(api, "peshin", timeliness="on_time").data["timeliness"] == "on_time"
    assert record(api, "asr", completed_at="2026-03-10T12:30:00Z").data["timeliness"] == "on_time"


def test_a_prayer_whose_time_has_not_come_is_refused(api, freeze):
    freeze("2026-03-10 10:00")
    assert record(api, "asr").status_code == 400
    assert record(api, "bomdod", date="2026-03-11").status_code == 400


def test_streaks_are_per_prayer(api):
    for day in ("2026-03-08", "2026-03-09", "2026-03-10"):
        record(api, "bomdod", date=day)
    record(api, "peshin", date="2026-03-10")
    streaks = api.get(f"{URL}streaks/").data
    assert (streaks["bomdod"]["current"], streaks["peshin"]["current"], streaks["asr"]["current"]) == (3, 1, 0)


def test_missed_prayer_creates_one_debt(api):
    record(api, "bomdod", "missed")
    record(api, "bomdod", "missed")
    assert balance(api) == 1
    record(api, "bomdod", "completed")
    assert balance(api) == 0


def test_qazo_cannot_go_negative(api):
    assert api.post(f"{URL}qazo/", {"prayer": "bomdod", "kind": "completed"}).status_code == 400
    api.post(f"{URL}qazo/", {"prayer": "bomdod", "kind": "owed", "count": 10})
    api.post(f"{URL}qazo/", {"prayer": "bomdod", "kind": "completed", "count": 4})
    assert balance(api) == 6 and balance(api, "asr") == 0
    assert api.post(f"{URL}qazo/", {"prayer": "bomdod", "kind": "completed", "count": 7}).status_code == 400


def test_a_made_up_debt_cannot_be_withdrawn(api):
    record(api, "bomdod", "missed")
    api.post(f"{URL}qazo/", {"prayer": "bomdod", "kind": "completed"})
    assert record(api, "bomdod", "completed").status_code == 400
    assert api.delete(f"{URL}records/?prayer=bomdod&date=2026-03-10").status_code == 400
    assert balance(api) == 0 and PrayerRecord.objects.get().status == "missed"


def test_statistics_separate_missed_from_unrecorded(api):
    record(api, "bomdod", date="2026-03-08")
    record(api, "bomdod", "missed", date="2026-03-09")
    stats = api.get(f"{URL}statistics/", {"start": "2026-03-01", "end": "2026-03-31"}).data
    bomdod, asr = stats["prayers"][0], stats["prayers"][2]
    assert (bomdod["expected"], bomdod["completed"], bomdod["missed"], bomdod["unrecorded"]) == (2, 1, 1, 0)
    assert (asr["expected"], asr["unrecorded"]) == (2, 2)
