from uuid import uuid4

from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.audit.services import audit
from apps.core.api import NotBot, OwnedQuerysetMixin, SyncThrottle
from apps.core.exceptions import DomainError

from . import serializers as s
from . import services
from .models import Connection, ImportBatch, SyncRun
from .providers import all_providers
from .tasks import process_import, run_sync_task


def _queue_sync(connection: Connection, trigger: str) -> SyncRun:
    run = services.begin_run(connection, trigger)
    if run is None:
        raise DomainError("A synchronisation is already running.", "already_running", 409)
    transaction.on_commit(lambda: run_sync_task.delay(str(run.pk)))
    return run


class ProviderListView(APIView):
    @extend_schema(responses=s.ProviderSerializer(many=True))
    def get(self, request):
        connections = {c.provider: c for c in Connection.objects.filter(user=request.user)}
        return Response(s.ProviderSerializer(all_providers(), many=True, context={"connections": connections}).data)


class StartOAuthView(APIView):
    permission_classes = [NotBot]

    @extend_schema(request=s.StartOAuthSerializer, responses=s.AuthorizeUrlSerializer)
    def post(self, request, provider):
        data = s.StartOAuthSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        url = services.start_oauth(request.user, provider, data.validated_data["permissions"])
        return Response({"authorize_url": url})


class FinishOAuthView(APIView):
    """The React callback page posts the provider's code here, so the state is checked against
    the signed-in user and not only against a cookie."""

    permission_classes = [NotBot]

    @extend_schema(request=s.FinishOAuthSerializer, responses=s.ConnectionSerializer)
    def post(self, request, provider):
        data = s.FinishOAuthSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        connection = services.finish_oauth(request.user, provider, **data.validated_data)
        audit(request, "integrations.connect", connection, provider=provider, account=connection.account_name)
        _queue_sync(connection, SyncRun.Trigger.CONNECT)
        return Response(s.ConnectionSerializer(connection).data)


class ImapConnectView(APIView):
    permission_classes = [NotBot]
    throttle_classes = [SyncThrottle]

    @extend_schema(request=s.ImapCredentialsSerializer, responses=s.ConnectionSerializer)
    def post(self, request):
        data = s.ImapCredentialsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        config = dict(data.validated_data)
        connection = services.connect_with_credentials(request.user, "imap", config, config.pop("password"))
        audit(request, "integrations.connect", connection, provider="imap", account=connection.account_name)
        _queue_sync(connection, SyncRun.Trigger.CONNECT)
        return Response(s.ConnectionSerializer(connection).data)


class ConnectionViewSet(
    OwnedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Connection.objects.all()
    serializer_class = s.ConnectionSerializer
    http_method_names = ["get", "patch", "post", "delete", "head", "options"]

    def get_permissions(self):
        return [NotBot()] if self.action in ("partial_update", "destroy") else super().get_permissions()

    def get_throttles(self):
        return [SyncThrottle()] if self.action == "sync" else [UserRateThrottle()]

    def perform_update(self, serializer):
        serializer.save()
        audit(self.request, "integrations.settings", serializer.instance, fields=sorted(serializer.validated_data))

    @extend_schema(
        parameters=[OpenApiParameter("delete_data", bool, description="Also delete everything it collected.")],
        responses={200: {"type": "object", "properties": {"revoked": {"type": "boolean"}}}},
    )
    def destroy(self, request, *args, **kwargs):
        connection = self.get_object()
        delete_data = request.query_params.get("delete_data") == "true"
        audit(request, "integrations.disconnect", connection, provider=connection.provider, delete_data=delete_data)
        return Response({"revoked": services.disconnect(connection, delete_data=delete_data)})

    @extend_schema(request=None, responses={202: s.SyncRunSerializer})
    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        run = _queue_sync(self.get_object(), SyncRun.Trigger.MANUAL)
        return Response(s.SyncRunSerializer(run).data, status=202)


class SyncRunViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = SyncRun.objects.select_related("connection")
    serializer_class = s.SyncRunSerializer
    filterset_fields = {"status": ["exact"], "connection__provider": ["exact"]}


class ImportViewSet(
    OwnedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    queryset = ImportBatch.objects.all()
    serializer_class = s.ImportBatchSerializer
    permission_classes = [NotBot]
    parser_classes = [MultiPartParser]

    def perform_create(self, serializer):
        upload = serializer.validated_data["file"]
        name = upload.name[:255]
        upload.name = f"{uuid4().hex}{'.zip' if name.lower().endswith('.zip') else '.json'}"
        batch = serializer.save(user=self.request.user, original_name=name)
        audit(self.request, "integrations.import", batch, file=name)
        transaction.on_commit(lambda: process_import.delay(str(batch.pk)))
