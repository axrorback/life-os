import contextlib

from django.conf import settings
from django.contrib.auth import authenticate
from drf_spectacular.utils import extend_schema
from rest_framework import exceptions, generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.audit.services import audit
from apps.core.api import NotBot

from . import serializers as s
from . import services
from .authentication import IsBotService


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        token,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        path=settings.REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite="Strict",
    )


def _session_response(user) -> Response:
    refresh = RefreshToken.for_user(user)
    response = Response({"access": str(refresh.access_token)})
    _set_refresh_cookie(response, str(refresh))
    return response


class PublicAuthView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def get_authenticate_header(self, request):
        return "Bearer"  # without it DRF would turn a failed sign-in into 403


class CookieAuthView(PublicAuthView):
    """Cookie-authenticated, so guard against CSRF: SameSite=Strict plus a header that a
    cross-site form cannot send without a CORS preflight."""

    throttle_scope = "user"

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.headers.get("X-Requested-With") != "mylifeos":
            raise exceptions.PermissionDenied("Missing X-Requested-With header.")


class LoginView(PublicAuthView):
    @extend_schema(request=s.LoginSerializer, responses=s.AccessSerializer)
    def post(self, request):
        data = s.LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        email = data.validated_data["email"].lower()
        user = authenticate(request, username=email, password=data.validated_data["password"])
        if user is None:
            audit(request, "auth.login_failed", email=email)
            raise exceptions.AuthenticationFailed("Wrong email or password.", "invalid_credentials")
        audit(request, "auth.login", user=user)
        return _session_response(user)


class TelegramWebAppLoginView(PublicAuthView):
    @extend_schema(request=s.WebAppLoginSerializer, responses=s.AccessSerializer)
    def post(self, request):
        data = s.WebAppLoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.user_from_webapp_init_data(data.validated_data["init_data"])
        audit(request, "auth.telegram_webapp_login", user=user)
        return _session_response(user)


class RefreshView(CookieAuthView):
    @extend_schema(request=None, responses=s.AccessSerializer)
    def post(self, request):
        serializer = TokenRefreshSerializer(data={"refresh": request.COOKIES.get(settings.REFRESH_COOKIE_NAME, "")})
        try:
            serializer.is_valid(raise_exception=True)
        except (TokenError, exceptions.APIException) as exc:
            raise exceptions.AuthenticationFailed("Please sign in again.", "session_expired") from exc
        response = Response({"access": serializer.validated_data["access"]})
        _set_refresh_cookie(response, serializer.validated_data["refresh"])
        return response


class LogoutView(CookieAuthView):
    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        with contextlib.suppress(TokenError):  # already expired or revoked: signing out still succeeds
            RefreshToken(request.COOKIES.get(settings.REFRESH_COOKIE_NAME, "")).blacklist()
        response = Response(status=status.HTTP_204_NO_CONTENT)
        response.delete_cookie(settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH, samesite="Strict")
        return response


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = s.UserSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user

    def perform_update(self, serializer):
        serializer.save()
        audit(self.request, "accounts.profile_update", fields=sorted(serializer.validated_data))


class ChangePasswordView(APIView):
    permission_classes = [NotBot]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=s.ChangePasswordSerializer, responses=s.AccessSerializer)
    def post(self, request):
        data = s.ChangePasswordSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        services.change_password(
            request.user,
            **{
                "current": data.validated_data["current_password"],
                "new": data.validated_data["new_password"],
            },
        )
        audit(request, "auth.password_changed")
        return _session_response(request.user)


class TelegramLinkCodeView(APIView):
    permission_classes = [NotBot]

    @extend_schema(request=None, responses=s.LinkCodeSerializer)
    def post(self, request):
        code, record = services.create_link_code(request.user)
        username = settings.TELEGRAM_BOT_USERNAME
        body = {
            "code": code,
            "deep_link": f"https://t.me/{username}?start={code}" if username else None,
            "expires_at": record.expires_at,
        }
        return Response(s.LinkCodeSerializer(body).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request):
        services.TelegramAccount.objects.filter(user=request.user).delete()
        audit(request, "telegram.unlink")
        return Response(status=status.HTTP_204_NO_CONTENT)


class TelegramLinkView(APIView):
    """Called by the bot when someone opens it through a deep link."""

    authentication_classes = []
    permission_classes = [IsBotService]

    @extend_schema(request=s.LinkTelegramSerializer, responses=s.TelegramAccountSerializer)
    def post(self, request):
        data = s.LinkTelegramSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        account = services.link_telegram(**data.validated_data)
        audit(request, "telegram.link", user=account.user)
        return Response(s.TelegramAccountSerializer(account).data)
