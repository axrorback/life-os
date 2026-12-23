import hmac

from django.conf import settings
from django.utils import timezone
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication
from rest_framework.permissions import BasePermission

from .models import TelegramAccount

TOKEN_HEADER = "HTTP_X_BOT_TOKEN"  # noqa: S105 - header name
USER_HEADER = "HTTP_X_TELEGRAM_USER_ID"


def valid_bot_token(request) -> bool:
    supplied = request.META.get(TOKEN_HEADER, "")
    expected = settings.BOT_SERVICE_TOKEN
    return bool(expected) and hmac.compare_digest(supplied.encode(), expected.encode())


class BotServiceAuthentication(BaseAuthentication):
    """The bot proves itself with a shared secret and names the Telegram user it acts for.

    Only a Telegram account that was linked from the web dashboard resolves to a user.
    """

    def authenticate(self, request):
        if TOKEN_HEADER not in request.META:
            return None
        if not valid_bot_token(request):
            raise exceptions.AuthenticationFailed("Invalid bot token.")
        telegram_id = request.META.get(USER_HEADER, "")
        if not telegram_id:
            return None  # service-level call, see IsBotService
        account = (
            TelegramAccount.objects.select_related("user")
            .filter(telegram_id=int(telegram_id) if telegram_id.isdigit() else 0, user__is_active=True)
            .first()
        )
        if account is None:
            raise exceptions.AuthenticationFailed("This Telegram account is not linked.", "telegram_not_linked")
        TelegramAccount.objects.filter(pk=account.pk).update(last_seen_at=timezone.now(), is_blocked=False)
        return account.user, "bot"

    def authenticate_header(self, request):
        return "Bearer"


class IsBotService(BasePermission):
    """Calls the bot makes for itself: heartbeats and account linking."""

    def has_permission(self, request, view):
        return valid_bot_token(request)


class BotServiceScheme(OpenApiAuthenticationExtension):
    target_class = BotServiceAuthentication
    name = "botService"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "header", "name": "X-Bot-Token"}
