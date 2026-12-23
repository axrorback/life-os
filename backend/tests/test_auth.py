import hashlib
import hmac
import json
import time
from datetime import timedelta
from urllib.parse import urlencode

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import TelegramAccount, TelegramLinkCode
from apps.audit.models import AuditLog

LOGIN = "/api/v1/accounts/auth/login/"
REFRESH = "/api/v1/accounts/auth/refresh/"
ME = "/api/v1/accounts/me/"
HEADER = {"HTTP_X_REQUESTED_WITH": "mylifeos"}


@pytest.fixture
def client(user):
    return APIClient()


def login(client, password="correct-horse-battery"):
    return client.post(LOGIN, {"email": "Owner@example.com", "password": password})


def test_login_gives_access_token_and_httponly_cookie(client):
    response = login(client)
    assert response.status_code == 200
    assert set(response.data) == {"access"}  # the refresh token must never reach JavaScript
    cookie = response.cookies["mylifeos_refresh"]
    assert cookie["httponly"] and cookie["samesite"] == "Strict"
    me = client.get(ME, HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert me.data["email"] == "owner@example.com"


def test_wrong_password_is_refused_and_audited(client):
    response = login(client, "nope")
    assert response.status_code == 401
    assert response.data["error"]["code"] == "invalid_credentials"
    assert AuditLog.objects.filter(action="auth.login_failed").exists()


def test_refresh_rotates_and_old_token_stops_working(client):
    login(client)
    old = client.cookies["mylifeos_refresh"].value
    assert client.post(REFRESH, **HEADER).status_code == 200
    assert client.cookies["mylifeos_refresh"].value != old
    client.cookies["mylifeos_refresh"] = old
    assert client.post(REFRESH, **HEADER).status_code == 401


def test_refresh_requires_the_csrf_header(client):
    login(client)
    assert client.post(REFRESH).status_code == 403


def test_logout_revokes_the_session(client):
    login(client)
    token = client.cookies["mylifeos_refresh"].value
    assert client.post("/api/v1/accounts/auth/logout/", **HEADER).status_code == 204
    client.cookies["mylifeos_refresh"] = token
    assert client.post(REFRESH, **HEADER).status_code == 401


def test_password_change_signs_out_other_sessions(client, user):
    other = APIClient()
    login(other)
    access = login(client).data["access"]
    response = client.post(
        "/api/v1/accounts/change-password/",
        {"current_password": "correct-horse-battery", "new_password": "a-much-better-secret"},
        HTTP_AUTHORIZATION=f"Bearer {access}",
    )
    assert response.status_code == 200
    assert other.post(REFRESH, **HEADER).status_code == 401
    assert client.post(REFRESH, **HEADER).status_code == 200


@pytest.mark.parametrize("path", ["activity/", "projects/", "tasks/", "prayers/day/", "system/status/", "backups/"])
def test_everything_needs_authentication(client, path):
    assert client.get(f"/api/v1/{path}").status_code == 401


def test_telegram_linking_works_once(api, user, settings):
    code = api.post("/api/v1/accounts/telegram/link-code/").data["code"]
    bot = APIClient(HTTP_X_BOT_TOKEN=settings.BOT_SERVICE_TOKEN)
    payload = {"code": code, "telegram_id": 555, "first_name": "Me"}
    assert bot.post("/api/v1/accounts/telegram/link/", payload).status_code == 200
    assert user.telegram.telegram_id == 555
    assert bot.post("/api/v1/accounts/telegram/link/", payload).status_code == 400


def test_expired_link_code_is_refused(api, user, settings):
    code = api.post("/api/v1/accounts/telegram/link-code/").data["code"]
    record = TelegramLinkCode.objects.get()
    record.expires_at -= timedelta(hours=1)
    record.save()
    bot = APIClient(HTTP_X_BOT_TOKEN=settings.BOT_SERVICE_TOKEN)
    assert bot.post("/api/v1/accounts/telegram/link/", {"code": code, "telegram_id": 5}).status_code == 400
    assert not TelegramAccount.objects.exists()


def test_bot_acts_only_for_linked_accounts(bot, settings):
    assert bot.get(ME).data["email"] == "owner@example.com"
    stranger = APIClient(HTTP_X_BOT_TOKEN=settings.BOT_SERVICE_TOKEN, HTTP_X_TELEGRAM_USER_ID="999")
    response = stranger.get(ME)
    assert response.status_code == 401 and response.data["error"]["code"] == "telegram_not_linked"


def test_wrong_bot_token_is_refused(telegram):
    forged = APIClient(HTTP_X_BOT_TOKEN="guess", HTTP_X_TELEGRAM_USER_ID="777")
    assert forged.get(ME).status_code == 401
    assert APIClient(HTTP_X_TELEGRAM_USER_ID="777").get(ME).status_code == 401


def test_bot_cannot_reach_account_level_actions(bot):
    assert bot.get("/api/v1/backups/").status_code == 403
    assert bot.post("/api/v1/accounts/telegram/link-code/").status_code == 403
    assert bot.post("/api/v1/integrations/github/authorize/").status_code == 403


def init_data(token, telegram_id=777, auth_date=None):
    data = {"auth_date": str(auth_date or int(time.time())), "user": json.dumps({"id": telegram_id})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)


def test_mini_app_sign_in(client, telegram, settings):
    url, token = "/api/v1/accounts/auth/telegram-webapp/", settings.TELEGRAM_BOT_TOKEN
    assert client.post(url, {"init_data": init_data(token)}).status_code == 200
    assert client.post(url, {"init_data": init_data("1:forged")}).status_code == 401
    assert client.post(url, {"init_data": init_data(token, telegram_id=1)}).status_code == 401
    assert client.post(url, {"init_data": init_data(token, auth_date=int(time.time()) - 7200)}).status_code == 401
