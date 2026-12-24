from django.conf import settings
from rest_framework import serializers

from apps.core.api import OwnedRelatedField

from .models import Connection, ImportBatch, SyncRun
from .providers import get_provider


class PermissionSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    description = serializers.CharField()
    required = serializers.BooleanField()


class ConnectionSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField(help_text="Granted permission keys.")
    name = serializers.CharField(read_only=True, help_text="Your label, or the name of the account.")
    key_ending = serializers.SerializerMethodField(help_text="Last characters of a key made here.")
    is_syncing = serializers.SerializerMethodField()

    class Meta:
        model = Connection
        fields = [
            "id",
            "provider",
            "status",
            "name",
            "label",
            "account_name",
            "account_url",
            "key_ending",
            "permissions",
            "auto_sync",
            "sync_interval_minutes",
            "last_synced_at",
            "last_attempt_at",
            "last_error",
            "is_syncing",
            "created_at",
        ]
        read_only_fields = [f for f in fields if f not in ("label", "auto_sync", "sync_interval_minutes")]

    def get_permissions(self, connection) -> list[str]:
        return get_provider(connection.provider).granted_permissions(connection)

    def get_key_ending(self, connection) -> str:
        return connection.config.get("key_ending", "")

    def get_is_syncing(self, connection) -> bool:
        return connection.runs.filter(status=SyncRun.Status.RUNNING).exists()


class ProviderSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    connect_method = serializers.ChoiceField(choices=["oauth", "credentials", "token", "generated"])
    is_configured = serializers.BooleanField()
    permissions = PermissionSerializer(many=True)
    setup_url = serializers.CharField(help_text="Where to get the token, for connect_method token.")
    setup_hint = serializers.CharField()
    has_task_lists = serializers.BooleanField(help_text="You choose which lists hold tasks.")
    connections = serializers.SerializerMethodField(help_text="Every account, disconnected ones last.")

    def get_connections(self, provider) -> ConnectionSerializer(many=True):
        return ConnectionSerializer(self.context["connections"].get(provider.key, []), many=True).data


class LabelSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=60, default="", allow_blank=True, help_text='Such as "Work".')


class StartOAuthSerializer(LabelSerializer):
    connection = OwnedRelatedField(
        queryset=Connection.objects.all(), default=None, help_text="Renew this account instead of adding one."
    )
    permissions = serializers.ListField(child=serializers.CharField(max_length=40), default=list, max_length=20)


class AuthorizeUrlSerializer(serializers.Serializer):
    authorize_url = serializers.URLField()


class FinishOAuthSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=2000)
    state = serializers.CharField(max_length=200)


class ImapCredentialsSerializer(LabelSerializer):
    host = serializers.RegexField(r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$", max_length=253)
    port = serializers.IntegerField(min_value=1, max_value=65535, default=993)
    username = serializers.CharField(max_length=254)
    password = serializers.CharField(max_length=500, trim_whitespace=False, write_only=True)


class TokenSerializer(LabelSerializer):
    token = serializers.CharField(max_length=2000, write_only=True)


class CreateKeySerializer(LabelSerializer):
    label = serializers.CharField(max_length=60, help_text='What will use the key, such as "iPhone".')


class KeySerializer(serializers.Serializer):
    connection = ConnectionSerializer()
    key = serializers.CharField(help_text="Shown only now.")


class TaskListSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()
    selected = serializers.BooleanField()


class ChooseTaskListsSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.CharField(max_length=100), max_length=50)


class SyncAllSerializer(serializers.Serializer):
    provider = serializers.CharField(max_length=20, required=False)


class StartedSerializer(serializers.Serializer):
    started = serializers.IntegerField()


class SyncRunSerializer(serializers.ModelSerializer):
    provider = serializers.CharField(source="connection.provider", read_only=True)
    account_name = serializers.CharField(source="connection.name", read_only=True)

    class Meta:
        model = SyncRun
        fields = ["id", "provider", "account_name", "trigger", "status", "created_at", "finished_at", "result", "error"]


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
