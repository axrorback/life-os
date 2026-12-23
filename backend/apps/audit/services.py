import ipaddress

from django.conf import settings

from .models import AuditLog


def client_ip(request) -> str | None:
    """The address our own proxy saw. Entries further left are client-supplied and forgeable."""
    forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]
    proxies = settings.REST_FRAMEWORK["NUM_PROXIES"]
    value = forwarded[-min(proxies, len(forwarded))] if forwarded and proxies else request.META.get("REMOTE_ADDR")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def audit(request, action: str, obj=None, *, user=None, **metadata) -> AuditLog:
    """Record an action. ``request`` is None for background jobs."""
    actor = user or (request.user if request is not None and request.user.is_authenticated else None)
    channel = "system"
    if request is not None:
        channel = "bot" if getattr(request, "auth", None) == "bot" else "web"
    return AuditLog.objects.create(
        user=actor,
        action=action[:100],
        object_type=obj._meta.label_lower if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        object_label=str(getattr(obj, "name", "") or getattr(obj, "title", ""))[:200] if obj is not None else "",
        channel=channel,
        ip_address=client_ip(request) if request is not None else None,
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:300] if request is not None else "",
        metadata=metadata,
    )
