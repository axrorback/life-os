import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from urllib.parse import parse_qsl

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.core.exceptions import DomainError

from .models import TelegramAccount, TelegramLinkCode, User

LINK_CODE_TTL = timedelta(minutes=10)
WEBAPP_MAX_AGE = timedelta(hours=1)


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def revoke_all_sessions(user: User) -> None:
    """Blacklist every refresh token, e.g. after a password change."""
    tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create([BlacklistedToken(token=t) for t in tokens], ignore_conflicts=True)


@transaction.atomic
def change_password(user: User, current: str, new: str) -> None:
    if not user.check_password(current):
        raise DomainError("The current password is wrong.", "wrong_password")
    user.set_password(new)
    user.save(update_fields=["password", "updated_at"])
    revoke_all_sessions(user)


def create_link_code(user: User) -> tuple[str, TelegramLinkCode]:
    TelegramLinkCode.objects.filter(user=user).delete()
    code = secrets.token_urlsafe(24)
    record = TelegramLinkCode.objects.create(
        user=user, code_hash=_hash(code), expires_at=timezone.now() + LINK_CODE_TTL
    )
    return code, record


@transaction.atomic
def link_telegram(code: str, telegram_id: int, username: str = "", first_name: str = "") -> TelegramAccount:
    record = TelegramLinkCode.objects.select_for_update().filter(code_hash=_hash(code)).first()
    if record is None or record.expires_at < timezone.now():
        raise DomainError("This link has expired. Create a new one in the web app.", "invalid_link_code")
    if TelegramAccount.objects.filter(telegram_id=telegram_id).exclude(user=record.user).exists():
        raise DomainError("This Telegram account is linked to another user.", "already_linked")
    account, _ = TelegramAccount.objects.update_or_create(
        user=record.user,
        defaults={
            "telegram_id": telegram_id,
            "username": username[:64],
            "first_name": first_name[:128],
            "is_blocked": False,
        },
    )
    record.delete()
    return account


def user_from_webapp_init_data(init_data: str) -> User:
    """Verify Telegram Mini App initData.

    https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
    """
    fail = DomainError("Telegram sign-in could not be verified.", "invalid_init_data", 401)
    if not settings.TELEGRAM_BOT_TOKEN:
        raise fail
    data = dict(parse_qsl(init_data, keep_blank_values=True))
    received = data.pop("hash", "")
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    secret = hmac.new(b"WebAppData", settings.TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), received.encode()):
        raise fail
    try:
        age = timezone.now().timestamp() - int(data["auth_date"])
        telegram_id = int(json.loads(data["user"])["id"])
    except (KeyError, ValueError, TypeError) as exc:
        raise fail from exc
    if age > WEBAPP_MAX_AGE.total_seconds():
        raise fail
    account = TelegramAccount.objects.select_related("user").filter(telegram_id=telegram_id).first()
    if account is None or not account.user.is_active:
        raise DomainError("This Telegram account is not linked.", "telegram_not_linked", 401)
    return account.user
