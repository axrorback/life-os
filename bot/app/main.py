import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.fsm.storage.base import BaseStorage
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import BotCommand
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

from .api import ServiceApi, create_http
from .config import Config, load
from .handlers import create_router
from .handlers.home import COMMANDS
from .heartbeat import beat_forever
from .middleware import ApiMiddleware, on_error

logger = logging.getLogger(__name__)
CONVERSATION_TTL = 60 * 60 * 24


def create_dispatcher(config: Config, http, storage: BaseStorage) -> Dispatcher:
    dispatcher = Dispatcher(storage=storage, config=config, service=ServiceApi(http))
    middleware = ApiMiddleware(http)
    dispatcher.message.outer_middleware(middleware)
    dispatcher.callback_query.outer_middleware(middleware)
    dispatcher.errors.register(on_error)
    dispatcher.include_router(create_router())
    return dispatcher


async def serve(bot: Bot, dispatcher: Dispatcher, config: Config) -> web.AppRunner:
    """/health for Docker in both modes, plus Telegram's updates in webhook mode."""
    app = web.Application()
    app.router.add_get("/health", lambda request: web.json_response({"status": "ok"}))
    if config.mode == "webhook":
        handler = SimpleRequestHandler(dispatcher, bot, secret_token=config.webhook_secret)
        handler.register(app, path="/telegram/webhook")
        setup_application(app, dispatcher, bot=bot)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", config.port).start()  # noqa: S104 - reachable inside Docker only
    return runner


async def register(bot: Bot, config: Config, updates: list[str]) -> None:
    """Announce the commands and choose polling or webhook. Waits while Telegram is unreachable:
    exiting instead would restart the container and reset its uptime."""
    delay = 5
    while True:
        try:
            await bot.set_my_commands([BotCommand(command=name, description=text) for name, text in COMMANDS.items()])
            if config.mode == "webhook":
                await bot.set_webhook(config.webhook_url, secret_token=config.webhook_secret, allowed_updates=updates)
            else:
                await bot.delete_webhook()
            return
        except (TelegramNetworkError, TelegramServerError) as exc:
            logger.warning("Telegram is unreachable, trying again in %s s: %s", delay, exc)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 300)
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)


def create_bot(config: Config) -> Bot:
    """Talks to Telegram's server, or to a Bot API server of your own when one is configured."""
    session = None
    if config.telegram_api_url:
        session = AiohttpSession(api=TelegramAPIServer.from_base(config.telegram_api_url, is_local=True))
    return Bot(config.token, session=session, default=DefaultBotProperties(parse_mode="HTML"))


async def run(config: Config) -> None:
    http = create_http(config.api_url, config.service_token)
    storage = RedisStorage.from_url(f"{config.redis_url}/2", state_ttl=CONVERSATION_TTL, data_ttl=CONVERSATION_TTL)
    bot = create_bot(config)
    dispatcher = create_dispatcher(config, http, storage)
    heartbeat = asyncio.create_task(beat_forever(ServiceApi(http), config))
    server = await serve(bot, dispatcher, config)
    try:
        await register(bot, config, dispatcher.resolve_used_update_types())
        if config.mode == "webhook":
            logger.info("Listening for webhooks at %s", config.webhook_url)
            await asyncio.Event().wait()
        else:
            await dispatcher.start_polling(bot)
    finally:
        await server.cleanup()
        heartbeat.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await heartbeat
        await http.aclose()
        await bot.session.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(run(load()))


if __name__ == "__main__":
    main()
