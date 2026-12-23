"""Uptime and health of every part of the deployment."""

import logging
import os
import uuid
from datetime import datetime, timedelta

import redis
from django.conf import settings
from django.db import connection
from django.db.models import Count, Min
from django.utils import timezone

from .models import ServiceName, ServiceRun

logger = logging.getLogger(__name__)

ONLINE_WINDOW = timedelta(seconds=150)
HISTORY_KEPT = timedelta(days=365)
# Identifies this process tree; children forked by gunicorn or Celery inherit it.
INSTANCE_ID = os.environ.setdefault("SERVICE_INSTANCE_ID", uuid.uuid4().hex)


def register_heartbeat(
    service: str, instance_id: str, *, version: str = "", started_at: datetime | None = None
) -> ServiceRun:
    now = timezone.now()
    run, _ = ServiceRun.objects.update_or_create(
        service=service,
        instance_id=instance_id,
        defaults={"last_seen_at": now, "version": version[:64]},
        create_defaults={
            "last_seen_at": now,
            "version": version[:64],
            "started_at": min(started_at or now, now),
        },
    )
    return run


def touch_latest(service: str) -> None:
    latest = ServiceRun.objects.filter(service=service).values("pk")[:1]
    ServiceRun.objects.filter(pk__in=latest).update(last_seen_at=timezone.now())


def _entry(name, label, *, online, started_at=None, now, **extra) -> dict:
    uptime = int((now - started_at).total_seconds()) if online and started_at else None
    return {
        "service": name,
        "label": label,
        "online": online,
        "started_at": started_at,
        "uptime_seconds": max(uptime, 0) if uptime is not None else None,
        "last_seen_at": None,
        "version": "",
        "first_deployed_at": None,
        "age_seconds": None,
        "version_deployed_at": None,
        "start_count": None,
        **extra,
    }


def _application_service(name: str, label: str, now: datetime) -> dict:
    runs = ServiceRun.objects.filter(service=name)
    current = runs.first()
    if current is None:
        return _entry(name, label, online=False, now=now, start_count=0)
    totals = runs.aggregate(first=Min("started_at"), starts=Count("id"))
    return _entry(
        name,
        label,
        online=now - current.last_seen_at <= ONLINE_WINDOW,
        started_at=current.started_at,
        now=now,
        last_seen_at=current.last_seen_at,
        version=current.version,
        first_deployed_at=totals["first"],
        age_seconds=int((now - totals["first"]).total_seconds()),
        version_deployed_at=runs.filter(version=current.version).aggregate(at=Min("started_at"))["at"],
        start_count=totals["starts"],
    )


def _postgres(now) -> dict:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_postmaster_start_time(), current_setting('server_version')")
        started_at, version = cursor.fetchone()
    return _entry(
        "postgres", "PostgreSQL", online=True, started_at=started_at, now=now, last_seen_at=now, version=version
    )


def _redis(now) -> dict:
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
        info = client.info("server")
    except redis.RedisError as exc:
        logger.warning("Redis status check failed: %s", exc)
        return _entry("redis", "Redis", online=False, now=now)
    started_at = now - timedelta(seconds=info["uptime_in_seconds"])
    return _entry(
        "redis",
        "Redis",
        online=True,
        started_at=started_at,
        now=now,
        last_seen_at=now,
        version=info["redis_version"],
    )


def system_status() -> dict:
    # Answering this request is itself proof that the API is alive.
    register_heartbeat(ServiceName.API, INSTANCE_ID, version=settings.APP_VERSION)
    now = timezone.now()
    services = [_application_service(name, label, now) for name, label in ServiceName.choices]
    services += [_postgres(now), _redis(now)]
    first = ServiceRun.objects.aggregate(at=Min("started_at"))["at"]
    return {
        "server_time": now,
        "version": settings.APP_VERSION,
        "platform_first_deployed_at": first,
        "platform_age_seconds": int((now - first).total_seconds()),
        "services": services,
    }


def prune_history() -> int:
    """Drop old runs but keep each service's first one, which dates the original deployment."""
    first_ids = ServiceRun.objects.order_by("service", "started_at").distinct("service").values_list("id", flat=True)
    cutoff = timezone.now() - HISTORY_KEPT
    return ServiceRun.objects.filter(last_seen_at__lt=cutoff).exclude(id__in=list(first_ids)).delete()[0]
