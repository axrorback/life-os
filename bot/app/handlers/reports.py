from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from ..api import Api
from ..ui import MENU, button, keyboard, show

MARKS = {"pending": "🕒", "processing": "⚙️", "completed": "📄", "failed": "⚠️"}


def period(report: dict) -> str:
    return report["start"] if report["start"] == report["end"] else f"{report['start']} – {report['end']}"


async def show_reports(event: Message | CallbackQuery, api: Api, note: str = ""):
    reports = (await api.get("reports/", page_size=8))["results"]
    lines = ["📄 <b>Reports</b>", "", note or "Choose a report to generate for the current period.", ""]
    lines += [f"{MARKS[r['status']]} {r['type'].capitalize()}: {period(r)}" for r in reports]
    rows = [
        [
            button("Day", "reports:new:daily"),
            button("Week", "reports:new:weekly"),
            button("Month", "reports:new:monthly"),
            button("Year", "reports:new:yearly"),
        ],
        *(
            [button(f"⬇️ {r['type'].capitalize()} {period(r)}", f"report:get:{r['id']}")]
            for r in reports
            if r["status"] == "completed"
        ),
        [button("🔄 Refresh", "reports:show")],
        MENU,
    ]
    await show(event, "\n".join(lines), keyboard(*rows))


async def create(callback: CallbackQuery, api: Api):
    await api.post("reports/", type=callback.data.split(":")[2])
    await show_reports(callback, api, "The report is being generated. I will message you when it is ready.")


async def send(callback: CallbackQuery, api: Api):
    pk = callback.data.split(":")[2]
    report = await api.get(f"reports/{pk}/")
    content = await api.download(f"reports/{pk}/download/")
    await callback.message.answer_document(BufferedInputFile(content, filename=report["filename"]))
    await callback.answer()


def create_router() -> Router:
    router = Router()
    router.message.register(show_reports, Command("reports"))
    router.callback_query.register(show_reports, F.data == "reports:show")
    router.callback_query.register(create, F.data.startswith("reports:new:"))
    router.callback_query.register(send, F.data.startswith("report:get:"))
    return router
