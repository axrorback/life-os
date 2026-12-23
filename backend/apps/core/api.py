"""Building blocks shared by the domain APIs."""

from django.utils.functional import cached_property
from rest_framework import permissions, serializers, viewsets
from rest_framework.throttling import ScopedRateThrottle

from apps.audit.services import audit


class NotBot(permissions.BasePermission):
    """For account-level actions that must come from a signed-in browser, not the bot token."""

    message = "This action is only available in the web app."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.auth != "bot")


class SyncThrottle(ScopedRateThrottle):
    scope = "sync"

    def allow_request(self, request, view):
        view.throttle_scope = self.scope
        return super().allow_request(request, view)


class OwnedRelatedField(serializers.PrimaryKeyRelatedField):
    """Only accepts objects that belong to the caller, so ids of other users are "not found"."""

    def get_queryset(self):
        request = self.context.get("request")
        queryset = super().get_queryset()
        return queryset.filter(user=request.user) if request else queryset.none()


class OwnedQuerysetMixin:
    """Scopes a viewset to request.user. ``queryset`` stays the unfiltered base queryset."""

    owner_field = "user"

    def get_queryset(self):
        queryset = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):
            return queryset.none()
        return queryset.filter(**{self.owner_field: self.request.user})


class OwnedModelViewSet(OwnedQuerysetMixin, viewsets.ModelViewSet):
    """CRUD on the caller's own records, with every write audited."""

    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @cached_property
    def audit_name(self) -> str:
        return self.queryset.model._meta.label_lower

    def owner_kwargs(self) -> dict:
        return {"user": self.request.user} if self.owner_field == "user" else {}

    def perform_create(self, serializer):
        instance = serializer.save(**self.owner_kwargs())
        audit(self.request, f"{self.audit_name}.create", instance)

    def perform_update(self, serializer):
        instance = serializer.save()
        audit(self.request, f"{self.audit_name}.update", instance, fields=sorted(serializer.validated_data))

    def perform_destroy(self, instance):
        audit(self.request, f"{self.audit_name}.delete", instance)
        instance.delete()
