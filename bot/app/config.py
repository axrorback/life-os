import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Environment variable {name} is required.")
    return value


@dataclass(frozen=True)
class Config:
    token: str
    service_token: str
    api_url: str
    redis_url: str
    public_url: str
    mode: str
    webhook_secret: str
    port: int
    version: str
    instance_id: str
    started_at: datetime
    telegram_api_url: str = ""

    @property
    def web_app_url(self) -> str | None:
        """Telegram opens Mini Apps over HTTPS only."""
        return self.public_url if urlsplit(self.public_url).scheme == "https" else None

    @property
    def webhook_url(self) -> str:
        return f"{self.public_url}/telegram/webhook"


def load() -> Config:
    mode = os.environ.get("BOT_MODE", "polling").strip().lower() or "polling"
    if mode not in ("polling", "webhook"):
        raise SystemExit("BOT_MODE must be 'polling' or 'webhook'.")
    config = Config(
        token=_required("TELEGRAM_BOT_TOKEN"),
        service_token=_required("BOT_SERVICE_TOKEN"),
        api_url=os.environ.get("API_URL", "http://django-api:8000").rstrip("/"),
        redis_url=os.environ.get("REDIS_URL", "redis://redis:6379").rstrip("/"),
        public_url=os.environ.get("PUBLIC_URL", "").rstrip("/"),
        mode=mode,
        webhook_secret=_required("TELEGRAM_WEBHOOK_SECRET") if mode == "webhook" else "",
        port=int(os.environ.get("BOT_PORT", "8081")),
        version=os.environ.get("APP_VERSION", "dev"),
        instance_id=uuid.uuid4().hex,
        started_at=datetime.now(UTC),
        telegram_api_url=os.environ.get("TELEGRAM_API_URL", "").strip().rstrip("/"),
    )
    if mode == "webhook" and not config.web_app_url:
        raise SystemExit("Webhook mode needs PUBLIC_URL to be an https:// address.")
    return config
