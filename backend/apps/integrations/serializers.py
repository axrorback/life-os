from django.conf import settings
from rest_framework import serializers

from .models import Connection, ImportBatch, SyncRun
from .providers import get_provider


class PermissionSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    description = serializers.CharField()
    required = serializers.BooleanField()


class ConnectionSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField(help_text="Granted permission keys.")
    is_syncing = serializers.SerializerMethodField()

    class Meta:
        model = Connection
        fields = [
            "id",
            "provider",
            "status",
            "account_name",
            "account_url",
            "permissions",
            "auto_sync",
            "sync_interval_minutes",
            "last_synced_at",
            "last_attempt_at",
            "last_error",
            "is_syncing",
            "created_at",
        ]
        read_only_fields = [f for f in fields if f not in ("auto_sync", "sync_interval_minutes")]

    def get_permissions(self, connection) -> list[str]:
        return get_provider(connection.provider).granted_permissions(connection)

    def get_is_syncing(self, connection) -> bool:
        return connection.runs.filter(status=SyncRun.Status.RUNNING).exists()


class ProviderSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    connect_method = serializers.ChoiceField(choices=["oauth", "credentials"])
    is_configured = serializers.BooleanField()
    permissions = PermissionSerializer(many=True)
    connection = serializers.SerializerMethodField()

    def get_connection(self, provider) -> ConnectionSerializer(allow_null=True):
        connection = self.context["connections"].get(provider.key)
        return ConnectionSerializer(connection).data if connection else None


class StartOAuthSerializer(serializers.Serializer):
    permissions = serializers.ListField(child=serializers.CharField(max_length=40), default=list, max_length=20)


class AuthorizeUrlSerializer(serializers.Serializer):
    authorize_url = serializers.URLField()


class FinishOAuthSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=2000)
    state = serializers.CharField(max_length=200)


class ImapCredentialsSerializer(serializers.Serializer):
    host = serializers.RegexField(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", max_length=253)
    port = serializers.IntegerField(min_value=1, max_value=65535, default=993)
    username = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=500, trim_whitespace=False, write_only=True)


class SyncRunSerializer(serializers.ModelSerializer):
    provider = serializers.CharField(source="connection.provider", read_only=True)

    class Meta:
        model = SyncRun
        fields = ["id", "provider", "trigger", "status", "created_at", "finished_at", "result", "error"]


class ImportBatchSerializer(serializers.ModelSerializer):
    file = serializers.FileField(write_only=True)

    class Meta:
        model = ImportBatch
        exclude = ["user", "updated_at"]
        read_only_fields = ["original_name", "status", "found", "created", "skipped", "error", "finished_at"]

    def validate_file(self, value):
        if not value.name.lower().endswith((".json", ".zip")):
            raise serializers.ValidationError("Upload a .json or .zip file.")
        if value.size > settings.IMPORT_MAX_UPLOAD_BYTES:
            limit = settings.IMPORT_MAX_UPLOAD_BYTES // 1024 // 1024
            raise serializers.ValidationError(f"The file is larger than {limit} MB.")
        return value
