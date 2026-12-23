from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import audit
from apps.core.api import OwnedQuerysetMixin, SyncThrottle
from apps.core.exceptions import DomainError

from .models import Notification, NotificationPreference
from .services import notify, preferences


class PreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        exclude = ["id", "user", "created_at", "updated_at"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "title", "body", "status", "created_at", "sent_at", "read_at", "error"]


class UnreadSerializer(serializers.Serializer):
    unread = serializers.IntegerField()


class PreferenceView(APIView):
    @extend_schema(responses=PreferenceSerializer)
    def get(self, request):
        return Response(PreferenceSerializer(preferences(request.user)).data)

    @extend_schema(request=PreferenceSerializer, responses=PreferenceSerializer)
    def patch(self, request):
        serializer = PreferenceSerializer(preferences(request.user), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit(request, "notifications.preferences", fields=sorted(serializer.validated_data))
        return Response(serializer.data)


class TestNotificationView(APIView):
    throttle_classes = [SyncThrottle]

    @extend_schema(request=None, responses=NotificationSerializer)
    def post(self, request):
        if getattr(request.user, "telegram", None) is None:
            raise DomainError("Link your Telegram account first.", "telegram_not_linked")
        notification = notify(
            request.user,
            "test",
            "Test notification",
            "MyLife OS can reach you here.",
            dedupe_key=f"test:{timezone.now().timestamp()}",
        )
        return Response(NotificationSerializer(notification).data, status=202)


class NotificationViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Notification.objects.all()
    serializer_class = NotificationSerializer
    filterset_fields = {"kind": ["exact"], "status": ["exact"], "read_at": ["isnull"]}

    @extend_schema(responses=UnreadSerializer)
    @action(detail=False, filter_backends=[], pagination_class=None)
    def unread(self, request):
        return Response({"unread": self.get_queryset().filter(read_at=None).count()})

    @extend_schema(request=None, responses=UnreadSerializer)
    @action(detail=False, methods=["post"], url_path="mark-read")
    def mark_read(self, request):
        self.get_queryset().filter(read_at=None).update(read_at=timezone.now())
        return Response({"unread": 0})
