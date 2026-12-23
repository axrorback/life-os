"""Formatting and keyboard helpers. Everything that comes from data goes through esc()."""

import contextlib
import re
from datetime import date, datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

LIMIT = 4000
PRIORITY = {1: "", 2: "", 3: " ❗", 4: " ‼️"}
MARKS = {"planned": "▫️", "done": "✅", "missed": "❌", "moved": "➡️"}


def esc(value: object) -> str:
    return escape(str(value), quote=False)


def cut(value: str, length: int = 40) -> str:
    return value if len(value) <= length else value[: length - 1] + "…"


def button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def keyboard(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


def grid(buttons: list[InlineKeyboardButton], width: int = 2) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + width] for i in range(0, len(buttons), width)]


MENU = [button("🏠 Menu", "menu")]


def rate(value: int | None) -> str:
    return "no data" if value is None else f"{value}%"


def bar(value: int | None) -> str:
    filled = round((value or 0) / 10)
    return "█" * filled + "░" * (10 - filled)


def duration(seconds: int | None) -> str:
    """Two most significant units: "12 days 4 h", "3 h 07 min", "45 s"."""
    if seconds is None:
        return "–"
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days} day{'s' if days != 1 else ''} {hours} h"
    if hours:
        return f"{hours} h {minutes:02d} min"
    return f"{minutes} min" if minutes else f"{secs} s"


def file_size(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{max(1, round(size / 1024))} KB"


def moment(value: str | None, zone: ZoneInfo, pattern: str = "%d %b %Y, %H:%M") -> str:
    return datetime.fromisoformat(value).astimezone(zone).strftime(pattern) if value else "–"


def day_title(value: str | date) -> str:
    day = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{day:%A}, {day.day} {day:%B}"


def clock(value: str | None) -> str:
    return value[:5] if value else ""


def number(value: str | float) -> str:
    """The API sends decimals as strings such as "8.00"."""
    return f"{float(value):g}"


_TIME = r"(\d{1,2})[:.](\d{2})"
_ITEM = re.compile(rf"^{_TIME}(?:\s*[-–—]\s*{_TIME})?\s+(.+)$")


def parse_time(text: str) -> str | None:
    match = re.fullmatch(_TIME, text.strip())
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        return None
    return f"{int(match[1]):02d}:{match[2]}"


def parse_items(text: str) -> list[dict]:
    """One plan item per line: "09:00-10:30 Deep work !!". Times and ! marks are optional."""
    items = []
    for line in filter(None, (raw.strip(" •-*\t") for raw in text.splitlines())):
        item: dict = {}
        title = line
        if match := _ITEM.match(line):
            start = parse_time(f"{match[1]}:{match[2]}")
            end = parse_time(f"{match[3]}:{match[4]}") if match[3] else None
            if start and (end or not match[3]):
                item["start_time"], title = start, match[5]
                if end:
                    item["end_time"] = end
        bare = title.rstrip("! ")
        marks = title[len(bare) :].count("!")
        if marks and bare:
            item["priority"], title = (4 if marks > 1 else 3), bare
        items.append({**item, "title": title[:200]})
    return items


async def show(event: Message | CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    """Answer a command with a new message, and a button press by updating its message."""
    if len(text) > LIMIT:
        text = text[: text.rfind("\n", 0, LIMIT)] + "\n…"  # whole lines, so no tag is split
    if isinstance(event, Message):
        await event.answer(text, reply_markup=markup)
        return
    if isinstance(event.message, Message) and event.message.text:
        try:
            await event.message.edit_text(text, reply_markup=markup)
        except TelegramBadRequest as exc:
            if "not modified" not in str(exc):
                await event.message.answer(text, reply_markup=markup)
    elif event.message:
        await event.message.answer(text, reply_markup=markup)
    with contextlib.suppress(TelegramBadRequest):  # already answered, or too old
        await event.answer()
