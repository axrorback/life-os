from collections.abc import Iterable
from itertools import batched

from django.db import transaction
from django.utils import timezone

from apps.core.accounts import link, only_from

from .models import Activity


def ingest(user, source: str, items: Iterable[dict], *, refresh: bool = False, connection=None) -> int:
    """Insert collected activities, skipping ones already stored. Returns how many were new.

    Idempotent through the (user, source, external_id) constraint, so a sync may safely replay a
    window it has seen. ``refresh`` also updates titles and times that changed at the source.
    ``connection`` is the account that reported them: two accounts that see the same commit or
    meeting share one activity.
    """
    created = 0
    for chunk in batched(items, 1000):
        rows = {}
        for item in chunk:
            values = {**item, "title": (item["title"] or "Untitled")[:300], "external_id": item["external_id"][:255]}
            rows[values["external_id"]] = Activity(user=user, source=source, is_automatic=True, **values)
        with transaction.atomic():
            created += _store(user, source, rows, refresh, connection)
    return created


def _store(user, source: str, rows: dict[str, Activity], refresh: bool, connection) -> int:
    stored = Activity.objects.filter(user=user, source=source, external_id__in=rows)
    known = set(stored.values_list("external_id", flat=True))
    fresh = [row for key, row in rows.items() if key not in known]
    Activity.objects.bulk_create(fresh, ignore_conflicts=True)
    if connection:
        link(Activity, connection, stored.values_list("pk", flat=True))
    if refresh and known:
        fields = ("title", "description", "occurred_at", "duration", "metadata")
        changed = []
        for row in stored.filter(external_id__in=known):
            new = rows[row.external_id]
            if any(getattr(row, f) != getattr(new, f) for f in fields):
                for field in fields:
                    setattr(row, field, getattr(new, field))
                row.updated_at = timezone.now()
                changed.append(row)
        Activity.objects.bulk_update(changed, [*fields, "updated_at"])
    return len(fresh)


@transaction.atomic
def withdraw(connection, source: str, external_id: str) -> None:
    """The account no longer reports this. It stays while another account still does."""
    rows = Activity.objects.filter(user=connection.user, source=source, external_id=external_id)
    only_from(rows, connection).delete()
    Activity.connections.through.objects.filter(connection=connection, activity__in=rows).delete()


def delete_collected(connection) -> None:
    only_from(Activity.objects.filter(user=connection.user), connection).delete()


def record_event(user, source: str, external_id: str, **values) -> Activity:
    """Mirror something done inside MyLife OS (a finished task, a kept habit) on the timeline."""
    activity, _ = Activity.objects.update_or_create(user=user, source=source, external_id=external_id, defaults=values)
    return activity


def remove_event(user, source: str, external_id: str) -> None:
    Activity.objects.filter(user=user, source=source, external_id=external_id).delete()
