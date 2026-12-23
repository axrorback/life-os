import pytest

from app.handlers.plan import split_section
from app.ui import cut, duration, esc, parse_items, parse_time


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(None, "–"), (45, "45 s"), (600, "10 min"), (7620, "2 h 07 min"), (86400, "1 day 0 h"), (1051200, "12 days 4 h")],
)
def test_uptime_is_readable(seconds, text):
    assert duration(seconds) == text


def test_items_with_times_and_priorities():
    assert parse_items("09:00-10:30 Lecture\n• 14.00 Gym\n\nFinish the API !!\nCall mum!") == [
        {"start_time": "09:00", "end_time": "10:30", "title": "Lecture"},
        {"start_time": "14:00", "title": "Gym"},
        {"title": "Finish the API", "priority": 4},
        {"title": "Call mum", "priority": 3},
    ]


def test_text_that_only_looks_like_a_time_is_kept():
    assert parse_items("99:99 Red balloons") == [{"title": "99:99 Red balloons"}]
    assert parse_items("!!!") == [{"title": "!!!"}]


def test_time():
    assert parse_time("7:05") == "07:05"
    assert parse_time("24:00") is None and parse_time("soon") is None


def test_section_input():
    assert split_section("06:30") == {"start_time": "06:30", "content": ""}
    assert split_section("09:00-17:00") == {"start_time": "09:00", "end_time": "17:00", "content": ""}
    assert split_section("09:00-17:00 Office") == {"start_time": "09:00", "end_time": "17:00", "content": "Office"}
    assert split_section("Read\nWrite") == {"content": "Read\nWrite"}


def test_escaping_and_cutting():
    assert esc("<b>&") == "&lt;b&gt;&amp;"
    assert len(cut("x" * 100)) == 40
