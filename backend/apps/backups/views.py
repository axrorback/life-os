from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.services import audit
from apps.core.api import NotBot, SyncThrottle
from apps.core.exceptions import DomainError

from .models import Backup
from .services import close_interrupted, file_path, offsite_enabled
from .tasks import run_backup


class BackupSerializer(serializers.ModelSerializer):
    is_available = serializers.SerializerMethodField(help_text="The file is still on this server.")

    class Meta:
        model = Backup
        fields = [
            "id",
            "filename",
            "trigger",
            "status",
            "size",
            "sha256",
            "created_at",
            "finished_at",
            "offsite",
            "error",
            "is_available",
        ]

    def get_is_available(self, backup) -> bool:
        return backup.status == Backup.Status.COMPLETED and backup.file_deleted_at is None


class BackupStatusSerializer(serializers.Serializer):
    offsite_enabled = serializers.BooleanField()


class BackupViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """A dump holds every user's data, so only the instance owner may see it. Restoring is
    deliberately a server command and not an API call."""

    queryset = Backup.objects.all()
    serializer_class = BackupSerializer
    permission_classes = [NotBot, permissions.IsAdminUser]

    @extend_schema(responses=BackupStatusSerializer)
    @action(detail=False, filter_backends=[], pagination_class=None)
    def configuration(self, request):
        return Response({"offsite_enabled": offsite_enabled()})

    @extend_schema(request=None, responses={202: None})
    @action(detail=False, methods=["post"], throttle_classes=[SyncThrottle])
    def run(self, request):
        close_interrupted()
        if Backup.objects.filter(status=Backup.Status.RUNNING).exists():
            raise DomainError("A backup is already running.", "already_running", 409)
        audit(request, "backups.run")
        run_backup.delay(Backup.Trigger.MANUAL)
        return Response(status=202)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=True)
    def download(self, request, pk=None):
        backup = self.get_object()
        path = file_path(backup)
        if backup.status != Backup.Status.COMPLETED or not path.exists():
            raise Http404
        audit(request, "backups.download", backup, filename=backup.filename)
        return FileResponse(path.open("rb"), as_attachment=True, filename=backup.filename)
