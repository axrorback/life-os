from datetime import datetime

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import TelegramAccount, User


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    """Any test that reaches the network without a stub must fail loudly."""

    def refuse(*args, **kwargs):
        raise AssertionError("A test tried to use the network.")

    monkeypatch.setattr("httpx.HTTPTransport.handle_request", refuse)
    cache.clear()


@pytest.fixture
def user(db):
    return User.objects.create_user("owner@example.com", "correct-horse-battery", is_staff=True, is_superuser=True)


@pytest.fixture
def other_user(db):
    return User.objects.create_user("other@example.com", "correct-horse-battery")


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def telegram(user):
    return TelegramAccount.objects.create(user=user, telegram_id=777, first_name="Owner")


@pytest.fixture
def bot(telegram, settings):
    return APIClient(HTTP_X_BOT_TOKEN=settings.BOT_SERVICE_TOKEN, HTTP_X_TELEGRAM_USER_ID="777")


@pytest.fixture
def freeze(monkeypatch):
    """freeze("2026-03-10 20:00") sets the clock, in Asia/Tashkent time."""

    def set_now(text: str):
        moment = timezone.make_aware(datetime.fromisoformat(text))
        monkeypatch.setattr(timezone, "now", lambda: moment)
        return moment

    return set_now
