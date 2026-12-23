from rest_framework import serializers

from apps.core.api import OwnedRelatedField

from . import services, storage
from .models import File, Folder


class FolderSerializer(serializers.ModelSerializer):
    file_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Folder
        fields = ["id", "name", "file_count", "created_at"]

    def validate_name(self, value):
        others = Folder.objects.filter(user=self.context["request"].user, name__iexact=value)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise serializers.ValidationError("You already have a folder with this name.")
        return value


class FileSerializer(serializers.ModelSerializer):
    folder = OwnedRelatedField(queryset=Folder.objects.all(), allow_null=True, required=False)
    folder_name = serializers.CharField(source="folder.name", read_only=True, default=None, allow_null=True)
    url = serializers.SerializerMethodField(help_text="Signed link. Expires within two hours.")
    thumbnail_url = serializers.SerializerMethodField(help_text="Signed link to a small preview.")
    can_preview = serializers.SerializerMethodField(help_text="The browser may show it instead of downloading it.")

    class Meta:
        model = File
        fields = [
            "id",
            "name",
            "note",
            "folder",
            "folder_name",
            "kind",
            "content_type",
            "size",
            "status",
            "error",
            "source",
            "telegram_type",
            "telegram_file_id",
            "url",
            "thumbnail_url",
            "can_preview",
            "created_at",
        ]
        read_only_fields = [
            "kind",
            "content_type",
            "size",
            "status",
            "error",
            "source",
            "telegram_type",
            "telegram_file_id",
        ]

    def get_url(self, file) -> str | None:
        return storage.signed_url(file) if file.status == File.Status.READY else None

    def get_thumbnail_url(self, file) -> str | None:
        return storage.signed_url(file, "thumbnail") if file.thumbnail_path else None

    def get_can_preview(self, file) -> bool:
        return file.status == File.Status.READY and file.content_type in storage.INLINE_TYPES

    def update(self, instance, validated_data):
        # Only what was sent: a worker may be filling in the other fields at the same time.
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=[*validated_data, "updated_at"])
        return instance

    def validate_name(self, value):
        name = services.rename(self.instance, value)
        if not name:
            raise serializers.ValidationError("Enter a name.")
        return name


class UploadSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=1000, allow_empty_file=True)
    folder = OwnedRelatedField(queryset=Folder.objects.all(), allow_null=True, required=False)
    note = serializers.CharField(max_length=4096, allow_blank=True, default="")


class TelegramFileSerializer(serializers.Serializer):
    file_id = serializers.CharField(max_length=255)
    unique_id = serializers.CharField(max_length=64)
    telegram_type = serializers.ChoiceField(choices=File.TelegramType.choices)
    thumbnail_id = serializers.CharField(max_length=255, allow_blank=True, default="")
    name = serializers.CharField(max_length=1000, allow_blank=True, default="")
    content_type = serializers.CharField(max_length=255, allow_blank=True, default="")
    size = serializers.IntegerField(min_value=0, allow_null=True, default=None)
    note = serializers.CharField(max_length=4096, allow_blank=True, default="")
    status_message_id = serializers.IntegerField(
        allow_null=True, default=None, help_text="A message of the bot that is edited when the file is saved."
    )


class RetrySerializer(serializers.Serializer):
    status_message_id = serializers.IntegerField(allow_null=True, default=None)


class FileIdsSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)


class MoveFilesSerializer(FileIdsSerializer):
    folder = OwnedRelatedField(queryset=Folder.objects.all(), allow_null=True)


class ChangedSerializer(serializers.Serializer):
    changed = serializers.IntegerField()


class KindSummarySerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=File.Kind.choices)
    count = serializers.IntegerField()
    size = serializers.IntegerField()


class FileSummarySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    size = serializers.IntegerField()
    kinds = KindSummarySerializer(many=True)
    free = serializers.IntegerField(help_text="Bytes that may still be used on the server.")
    max_size = serializers.IntegerField(help_text="Largest upload in bytes.")
    telegram_max_size = serializers.IntegerField(help_text="Largest file the bot can receive.")
