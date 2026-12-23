"""The webhook address: anything that holds a key can add activities to the timeline.

A key can do nothing else. It cannot read, and it is refused everywhere except here.
"""

from datetime import timedelta
from uuid import uuid4

from django.utils import timezone
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework import exceptions, serializers
from rest_framework.authentication import BaseAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.activity.services import ingest
from apps.activity.views import MAX_SECONDS
from apps.core.dates import user_zone
from apps.projects.services import projects_by_name

from .models import Connection
from .providers import get_provider
from .services import connection_for_key

MAX_ITEMS = 500
TYPES = ("general", "work", "study", "meeting", "note", "coding", "document", "page_visit")


class KeyAuthentication(BaseAuthentication):
    """``Authorization: Bearer mlo_…`` or, for tools that reserve that header, ``X-Api-Key``."""

    def authenticate(self, request):
        scheme, _, bearer = request.headers.get("Authorization", "").partition(" ")
        key = request.headers.get("X-Api-Key") or (bearer if scheme.lower() == "bearer" else "")
        connection = connection_for_key(key.strip())
        if connection is None:
            raise exceptions.AuthenticationFailed("Missing or unknown key.", "invalid_key")
        return connection.user, connection

    def authenticate_header(self, request):
        return "Bearer"


class KeyScheme(OpenApiAuthenticationExtension):
    target_class = KeyAuthentication
    name = "sourceKey"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer"}


class IncomingActivitySerializer(serializers.Serializer):
    title = serializers.CharField(max_length=300)
    description = serializers.CharField(max_length=5000, allow_blank=True, default="")
    type = serializers.ChoiceField(choices=TYPES, default="general")
    occurred_at = serializers.DateTimeField(required=False, help_text="Now, when left out.")
    duration_seconds = serializers.IntegerField(
        min_value=1, max_value=MAX_SECONDS, allow_null=True, default=None, help_text="Only when it was measured."
    )
    project = serializers.CharField(
        max_length=120, allow_blank=True, default="", help_text="Name of a project or of its linked repository."
    )
    category = serializers.CharField(max_length=60, allow_blank=True, default="")
    tags = serializers.ListField(child=serializers.CharField(max_length=40), max_length=20, default=list)
    url = serializers.URLField(max_length=1000, allow_blank=True, default="")
    id = serializers.CharField(
        max_length=120, required=False, help_text="Your own id. Sending it again updates that activity."
    )

    def validate_occurred_at(self, value):
        if value > timezone.now() + timedelta(days=1):
            raise serializers.ValidationError("This is in the future.")
        return value

    def validate_project(self, value):
        if not value:
            return None
        project = self.context["projects"].get(value.lower())
        if project is None:
            raise serializers.ValidationError(f"There is no project called “{value}”.")
        return project


class IncomingResultSerializer(serializers.Serializer):
    received = serializers.IntegerField()
    created = serializers.IntegerField(help_text="The rest updated activities that were already there.")


class IncomingView(APIView):
    authentication_classes = [KeyAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "incoming"

    @extend_schema(
        request=IncomingActivitySerializer,
        responses=IncomingResultSerializer,
        description=f"Send one activity, or a JSON list of up to {MAX_ITEMS}.",
        examples=[
            OpenApiExample("One activity", {"title": "Gym", "duration_seconds": 3600, "category": "Sport"}),
        ],
    )
    def post(self, request):
        user, connection = request.user, request.auth
        many = isinstance(request.data, list)
        if many and len(request.data) > MAX_ITEMS:
            raise exceptions.ValidationError(f"Send at most {MAX_ITEMS} activities at once.")
        with timezone.override(user_zone(user)):  # a time without an offset is the person's local time
            context = {"projects": projects_by_name(user)}
            data = IncomingActivitySerializer(data=request.data, many=many, context=context)
            data.is_valid(raise_exception=True)
        rows = [self._row(connection, item) for item in (data.validated_data if many else [data.validated_data])]
        source = get_provider(connection.provider).source
        created = ingest(user, source, rows, refresh=True, connection=connection)
        Connection.objects.filter(pk=connection.pk).update(last_synced_at=timezone.now())
        return Response({"received": len(rows), "created": created})

    @staticmethod
    def _row(connection, item: dict) -> dict:
        seconds, url = item["duration_seconds"], item["url"]
        return {
            "external_id": f"{connection.pk}:{item.get('id') or uuid4()}",
            "occurred_at": item.get("occurred_at") or timezone.now(),
            "duration": timedelta(seconds=seconds) if seconds else None,
            "metadata": {"url": url} if url else {},
            **{key: item[key] for key in ("title", "description", "type", "project", "category", "tags")},
        }
