from datetime import date, datetime

from .api import Api


async def today_for(api: Api) -> date:
    return datetime.now(await api.zone()).date()
