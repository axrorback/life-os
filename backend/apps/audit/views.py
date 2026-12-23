from rest_framework import mixins, serializers, viewsets

from apps.core.api import NotBot, OwnedQuerysetMixin

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        exclude = ["user"]


class AuditLogViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = AuditLog.objects.all()
    serializer_class = AuditLogSerializer
    permission_classes = [NotBot]
    filterset_fields = ["action", "object_type", "channel"]
    search_fields = ["action", "object_label"]
