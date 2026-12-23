from collections.abc import Iterable
from itertools import batched

from django.utils import timezone

from .models import Activity


def ingest(user, source: str, items: Iterable[dict], *, refresh: bool = False) -> int:
    """Insert collected activities, skipping ones already stored. Returns how many were new.

    Idempotent through the (user, source, external_id) constraint, so a sync may safely replay a
    window it has seen. ``refresh`` also updates titles and times that changed at the source.
    """
    created = 0
    for chunk in batched(items, 1000):
        rows = {}
        for item in chunk:
            values = {**item, "title": (item["title"] or "Untitled")[:300], "external_id": item["external_id"][:255]}
            rows[values["external_id"]] = Activity(user=user, source=source, is_automatic=True, **values)
        known = set(
            Activity.objects.filter(user=user, source=source, external_id__in=rows).values_list(
                "external_id", flat=True
            )
        )
        fresh = [row for key, row in rows.items() if key not in known]
        Activity.objects.bulk_create(fresh, ignore_conflicts=True)
        created += len(fresh)
        if refresh and known:
            changed = []
            stored = Activity.objects.filter(user=user, source=source, external_id__in=known)
            for row in stored:
                new = rows[row.external_id]
                fields = ("title", "description", "occurred_at", "duration", "metadata")
                if any(getattr(row, f) != getattr(new, f) for f in fields):
                    for field in fields:
                        setattr(row, field, getattr(new, field))
                    row.updated_at = timezone.now()
                    changed.append(row)
            Activity.objects.bulk_update(
                changed, ["title", "description", "occurred_at", "duration", "metadata", "updated_at"]
            )
    return created


def record_event(user, source: str, external_id: str, **values) -> Activity:
    """Mirror something done inside MyLife OS (a finished task, a kept habit) on the timeline."""
    activity, _ = Activity.objects.update_or_create(user=user, source=source, external_id=external_id, defaults=values)
    return activity


def remove_event(user, source: str, external_id: str) -> None:
    Activity.objects.filter(user=user, source=source, external_id=external_id).delete()
