from datetime import timedelta

import pytest
import redis
from django.utils import timezone
from rest_framework.test import APIClient

from apps.system import services
from apps.system.models import ServiceRun
from apps.system.tasks import heartbeat


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    class Client:
        def info(self, section):
            return {"uptime_in_seconds": 90, "redis_version": "8.0"}

    monkeypatch.setattr(redis.Redis, "from_url", lambda *a, **k: Client())


def status(api, name):
    data = api.get("/api/v1/system/status/").data
    return next(s for s in data["services"] if s["service"] == name)


@pytest.fixture
def service(settings):
    return APIClient(HTTP_X_BOT_TOKEN=settings.BOT_SERVICE_TOKEN)


def beat(client, instance, started):
    return client.post(
        "/api/v1/system/heartbeat/",
        {"service": "telegram-bot", "instance_id": instance, "started_at": started, "version": "1.2"},
    )


def test_bot_uptime_survives_restarts(api, service):
    now = timezone.now()
    ServiceRun.objects.create(
        service="telegram-bot",
        instance_id="old",
        started_at=now - timedelta(days=10),
        last_seen_at=now - timedelta(days=1),
    )
    assert beat(service, "new", now - timedelta(hours=2)).status_code == 204
    beat(service, "new", now)  # a repeated heartbeat must not move the start
    bot = status(api, "telegram-bot")
    assert bot["online"] and bot["version"] == "1.2"
    assert 7200 <= bot["uptime_seconds"] < 7260
    assert 864000 <= bot["age_seconds"] < 864060
    assert bot["start_count"] == 2


def test_silent_service_is_offline_without_uptime(api):
    now = timezone.now()
    ServiceRun.objects.create(
        service="telegram-bot",
        instance_id="x",
        started_at=now - timedelta(days=1),
        last_seen_at=now - timedelta(hours=1),
    )
    bot = status(api, "telegram-bot")
    assert bot["online"] is False and bot["uptime_seconds"] is None
    assert status(api, "celery-beat")["online"] is False


def test_infrastructure_uptime_is_read_from_the_source(api):
    assert status(api, "postgres")["uptime_seconds"] > 0
    assert 90 <= status(api, "redis")["uptime_seconds"] < 95
    assert status(api, "django-api")["online"]


def test_heartbeat_needs_the_service_token(api, db):
    assert beat(APIClient(), "x", timezone.now()).status_code == 403
    assert beat(api, "x", timezone.now()).status_code == 403


def test_worker_heartbeat_touches_only_the_latest_run(db):
    now = timezone.now()
    old = now - timedelta(days=2)
    for name, started in (("a", old), ("b", old + timedelta(days=1))):
        ServiceRun.objects.create(service="celery-worker", instance_id=name, started_at=started, last_seen_at=old)
    heartbeat()
    assert ServiceRun.objects.get(instance_id="a").last_seen_at == old
    assert ServiceRun.objects.get(instance_id="b").last_seen_at > now - timedelta(minutes=1)


def test_pruning_keeps_the_first_deployment(db):
    old = timezone.now() - timedelta(days=800)
    for i in range(3):
        ServiceRun.objects.create(
            service="telegram-bot", instance_id=str(i), started_at=old + timedelta(days=i), last_seen_at=old
        )
    assert services.prune_history() == 2
    assert ServiceRun.objects.get().instance_id == "0"


def test_schema_and_health(db, client):
    assert client.get("/api/health/").json() == {"status": "ok"}
    assert client.get("/api/schema/").status_code == 200
    assert client.get("/api/docs/").status_code == 200
