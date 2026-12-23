from collections import defaultdict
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
    if not services.is_pulled(connection):
        raise DomainError("This source sends its data by itself.", "not_pulled")
    if connection.status == Connection.Status.DISCONNECTED:
        raise DomainError("Connect this account again first.", "disconnected")
    run = services.begin_run(connection, trigger)
    if run is None:
        raise DomainError("A synchronisation is already running.", "already_running", 409)
    transaction.on_commit(lambda: run_sync_task.delay(str(run.pk)))
    return run


def _connected(request, connection: Connection) -> Response:
    audit(
        request,
        "integrations.connect",
        connection,
        provider=connection.provider,
        account=connection.account_name,
    )
    # A sync that is still running, for example with the old token, does not need a second one.
    run = services.begin_run(connection, SyncRun.Trigger.CONNECT)
    if run:
        transaction.on_commit(lambda: run_sync_task.delay(str(run.pk)))
    return Response(s.ConnectionSerializer(connection).data)


class ProviderListView(APIView):
    @extend_schema(responses=s.ProviderSerializer(many=True))
    def get(self, request):
        connections = defaultdict(list)
        for connection in Connection.objects.filter(user=request.user):
            connections[connection.provider].append(connection)
        for rows in connections.values():
            rows.sort(key=lambda c: c.status == Connection.Status.DISCONNECTED)
        return Response(s.ProviderSerializer(all_providers(), many=True, context={"connections": connections}).data)


class StartOAuthView(APIView):
    permission_classes = [NotBot]

    @extend_schema(request=s.StartOAuthSerializer, responses=s.AuthorizeUrlSerializer)
    def post(self, request, provider):
        data = s.StartOAuthSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        url = services.start_oauth(request.user, provider, **data.validated_data)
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
        return _connected(request, connection)


class ImapConnectView(APIView):
    permission_classes = [NotBot]
    throttle_classes = [SyncThrottle]

    @extend_schema(request=s.ImapCredentialsSerializer, responses=s.ConnectionSerializer)
    def post(self, request):
        data = s.ImapCredentialsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        config = dict(data.validated_data)
        label, password = config.pop("label"), config.pop("password")
        return _connected(
            request, services.connect_with_credentials(request.user, "imap", config, password, label=label)
        )


class TokenConnectView(APIView):
    """Connect an account with a token that the person copied from the provider."""

    permission_classes = [NotBot]
    throttle_classes = [SyncThrottle]

    @extend_schema(request=s.TokenSerializer, responses=s.ConnectionSerializer)
    def post(self, request, provider):
        data = s.TokenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        connection = services.connect_with_credentials(
            request.user, provider, {}, data.validated_data["token"], label=data.validated_data["label"], method="token"
        )
        return _connected(request, connection)


class CreateKeyView(APIView):
    """Create a key with which a phone, script or the browser extension sends activities."""

    permission_classes = [NotBot]

    @extend_schema(request=s.CreateKeySerializer, responses={201: s.KeySerializer})
    def post(self, request, provider):
        data = s.CreateKeySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        connection, key = services.create_key(request.user, provider, data.validated_data["label"])
        audit(request, "integrations.key_created", connection, provider=provider)
        return Response(s.KeySerializer({"connection": connection, "key": key}).data, status=201)


class ConnectionViewSet(
    OwnedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Connection.objects.all()
    filterset_fields = ["provider", "status"]
    serializer_class = s.ConnectionSerializer
    http_method_names = ["get", "patch", "post", "delete", "head", "options"]

    def get_permissions(self):
        open_to_bot = ("list", "retrieve", "sync", "sync_all")
        return super().get_permissions() if self.action in open_to_bot else [NotBot()]

    def get_throttles(self):
        return [SyncThrottle()] if self.action in ("sync", "sync_all", "task_lists") else [UserRateThrottle()]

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

    @extend_schema(request=s.SyncAllSerializer, responses={202: s.StartedSerializer})
    @action(detail=False, methods=["post"], url_path="sync-all")
    def sync_all(self, request):
        """Sync every account, or every account of one provider. Ones already running are left alone."""
        data = s.SyncAllSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        connections = services.checkable_connections().filter(user=request.user, **data.validated_data)
        runs = [run for c in connections if (run := services.begin_run(c, SyncRun.Trigger.MANUAL))]
        for run in runs:
            transaction.on_commit(lambda pk=str(run.pk): run_sync_task.delay(pk))
        return Response({"started": len(runs)}, status=202)

    @extend_schema(request=None, responses=s.KeySerializer)
    @action(detail=True, methods=["post"], url_path="renew-key")
    def renew_key(self, request, pk=None):
        """Replace the key of a webhook or browser extension. The old one stops working."""
        connection, key = services.renew_key(self.get_object())
        audit(request, "integrations.key_renewed", connection, provider=connection.provider)
        return Response(s.KeySerializer({"connection": connection, "key": key}).data)

    @extend_schema(responses=s.TaskListSerializer(many=True), filters=False)
    @action(detail=True, url_path="task-lists", pagination_class=None)
    def task_lists(self, request, pk=None):
        """The lists of this account that can hold tasks, asked from the provider now."""
        return Response(s.TaskListSerializer(services.task_lists(self.get_object()), many=True).data)

    @extend_schema(request=s.ChooseTaskListsSerializer, responses=s.ConnectionSerializer)
    @task_lists.mapping.patch
    def choose_task_lists(self, request, pk=None):
        """Import tasks from these lists. Open tasks of a list you remove disappear at the next sync."""
        connection = self.get_object()
        data = s.ChooseTaskListsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.choose_task_lists(connection, data.validated_data["ids"])
        audit(request, "integrations.settings", connection, fields=["task_lists"])
        run = services.begin_run(connection, SyncRun.Trigger.MANUAL)
        if run:
            transaction.on_commit(lambda: run_sync_task.delay(str(run.pk)))
        return Response(s.ConnectionSerializer(connection).data)


class SyncRunViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = SyncRun.objects.select_related("connection")
    serializer_class = s.SyncRunSerializer
    filterset_fields = {"status": ["exact"], "connection__provider": ["exact"], "connection": ["exact"]}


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
