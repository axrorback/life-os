from django.db.models import Count
from django.db.models.functions import Lower
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import audit
from apps.core.api import OwnedModelViewSet

from . import serializers as s
from . import services, storage
from .models import File, Folder
from .services import Status

BINARY = {(200, "application/octet-stream"): OpenApiTypes.BINARY}


class FolderViewSet(OwnedModelViewSet):
    """Deleting a folder keeps its files; they are then in no folder."""

    queryset = Folder.objects.all()
    serializer_class = s.FolderSerializer

    def get_queryset(self):
        return super().get_queryset().annotate(file_count=Count("files")).order_by(Lower("name"))


class FileViewSet(OwnedModelViewSet):
    queryset = File.objects.select_related("folder")
    serializer_class = s.FileSerializer
    filterset_fields = {
        "kind": ["exact"],
        "status": ["exact"],
        "source": ["exact"],
        "folder": ["exact", "isnull"],
    }
    search_fields = ["name", "note"]
    ordering_fields = ["created_at", "name", "size"]

    def _answer(self, file, status=200):
        return Response(self.get_serializer(file).data, status=status)

    @extend_schema(request={"multipart/form-data": s.UploadSerializer}, responses={201: s.FileSerializer})
    def create(self, request):
        data = s.UploadSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        values = data.validated_data
        file = services.save_upload(request.user, values["file"], values.get("folder"), values["note"])
        audit(request, "files.upload", file, size=file.size)
        return self._answer(file, 201)

    def perform_destroy(self, instance):
        audit(self.request, "files.delete", instance)
        services.delete_files([instance])

    @extend_schema(request=s.TelegramFileSerializer, responses={202: s.FileSerializer})
    @action(detail=False, methods=["post"])
    def telegram(self, request):
        """Save something that was shared with the bot. The status is "ready" if it already was."""
        data = s.TelegramFileSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        file = services.request_telegram(request.user, data.validated_data)
        audit(request, "files.telegram", file, status=file.status)
        return self._answer(file, 202)

    @extend_schema(request=s.RetrySerializer, responses={202: s.FileSerializer})
    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        data = s.RetrySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return self._answer(services.retry(self.get_object(), data.validated_data["status_message_id"]), 202)

    @extend_schema(responses=BINARY)
    @action(detail=True)
    def download(self, request, pk=None):
        file = self.get_object()
        path = storage.absolute(file.path)
        if file.status != Status.READY or not path.is_file():
            raise Http404
        audit(request, "files.download", file)
        return storage.serve(request, path, file.name, file.content_type, download=True)

    @extend_schema(responses=s.FileSummarySerializer)
    @action(detail=False, filter_backends=[], pagination_class=None)
    def summary(self, request):
        return Response(s.FileSummarySerializer(services.summary(request.user)).data)

    @extend_schema(request=s.MoveFilesSerializer, responses=s.ChangedSerializer)
    @action(detail=False, methods=["post"], url_path="bulk-move")
    def bulk_move(self, request):
        data = s.MoveFilesSerializer(data=request.data, context=self.get_serializer_context())
        data.is_valid(raise_exception=True)
        folder = data.validated_data["folder"]
        changed = File.objects.filter(user=request.user, pk__in=data.validated_data["ids"]).update(folder=folder)
        audit(request, "files.bulk_move", folder, count=changed)
        return Response({"changed": changed})

    @extend_schema(request=s.FileIdsSerializer, responses=s.ChangedSerializer)
    @action(detail=False, methods=["post"], url_path="bulk-delete")
    def bulk_delete(self, request):
        data = s.FileIdsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        files = list(File.objects.filter(user=request.user, pk__in=data.validated_data["ids"]))
        audit(request, "files.bulk_delete", count=len(files), names=[file.name for file in files])
        return Response({"changed": services.delete_files(files)})


class ContentView(APIView):
    """The file behind a signed link. The signature is the permission, so no sign-in is needed."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []  # one page shows dozens of previews, and a video is read in many parts

    @extend_schema(
        parameters=[OpenApiParameter("download", bool, description="Always send it as a download.")], responses=BINARY
    )
    def get(self, request, token):
        reference = storage.read_token(token)
        file = File.objects.filter(pk=reference[0], status=Status.READY).first() if reference else None
        if file is None:
            raise Http404
        thumbnail = reference[1] == "thumbnail"
        path = storage.absolute(file.thumbnail_path if thumbnail else file.path)
        if not path.is_file():
            raise Http404
        if thumbnail:
            return storage.serve(request, path, "preview.webp", "image/webp")
        download = request.query_params.get("download") == "true"
        return storage.serve(request, path, file.name, file.content_type, download=download)
