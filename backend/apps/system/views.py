from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.authentication import IsBotService
from apps.core.api import NotBot

from .models import ServiceName, TaskRun
from .services import register_heartbeat, system_status


class ServiceStatusSerializer(serializers.Serializer):
    service = serializers.CharField()
    label = serializers.CharField()
    online = serializers.BooleanField()
    version = serializers.CharField(allow_blank=True)
    started_at = serializers.DateTimeField(allow_null=True, help_text="Start of the current run.")
    uptime_seconds = serializers.IntegerField(allow_null=True, help_text="Null while offline.")
    last_seen_at = serializers.DateTimeField(allow_null=True)
    first_deployed_at = serializers.DateTimeField(allow_null=True, help_text="First start ever recorded.")
    age_seconds = serializers.IntegerField(allow_null=True, help_text="Time since first_deployed_at.")
    version_deployed_at = serializers.DateTimeField(allow_null=True)
    start_count = serializers.IntegerField(allow_null=True)


class SystemStatusSerializer(serializers.Serializer):
    server_time = serializers.DateTimeField()
    version = serializers.CharField()
    platform_first_deployed_at = serializers.DateTimeField()
    platform_age_seconds = serializers.IntegerField()
    services = ServiceStatusSerializer(many=True)


class HeartbeatSerializer(serializers.Serializer):
    service = serializers.ChoiceField(choices=[ServiceName.BOT])
    instance_id = serializers.CharField(max_length=64)
    started_at = serializers.DateTimeField()
    version = serializers.CharField(max_length=64, allow_blank=True, default="")


class TaskRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskRun
        exclude = ["id"]


class HealthView(APIView):
    """Liveness probe for Docker. Reveals nothing about the system."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(responses={200: {"type": "object", "properties": {"status": {"type": "string"}}}})
    def get(self, request):
        return Response({"status": "ok"})


class StatusView(APIView):
    @extend_schema(responses=SystemStatusSerializer)
    def get(self, request):
        return Response(SystemStatusSerializer(system_status()).data)


class HeartbeatView(APIView):
    authentication_classes = []
    permission_classes = [IsBotService]
    throttle_classes = []

    @extend_schema(request=HeartbeatSerializer, responses={204: None})
    def post(self, request):
        data = HeartbeatSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        register_heartbeat(**data.validated_data)
        return Response(status=204)


class TaskRunViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = TaskRun.objects.all()
    serializer_class = TaskRunSerializer
    permission_classes = [NotBot]
    filterset_fields = ["status", "name"]
