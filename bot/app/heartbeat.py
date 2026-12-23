import asyncio
import logging

from .api import ApiError, ServiceApi
from .config import Config

logger = logging.getLogger(__name__)
INTERVAL = 30


async def beat_forever(api: ServiceApi, config: Config) -> None:
    """Tell the API that the bot is alive, so Settings can show how long it has been running."""
    while True:
        try:
            await api.heartbeat(config.instance_id, config.started_at.isoformat(), config.version)
        except ApiError as exc:
            logger.warning("Heartbeat failed: %s", exc)
        await asyncio.sleep(INTERVAL)
