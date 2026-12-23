from django.contrib.auth.password_validation import validate_password
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import TelegramAccount, User


class TelegramAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = TelegramAccount
        fields = ["telegram_id", "username", "first_name", "is_blocked", "linked_at", "last_seen_at"]


class UserSerializer(serializers.ModelSerializer):
    telegram = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "display_name", "timezone", "date_joined", "telegram"]
        read_only_fields = ["email", "date_joined"]

    @extend_schema_field(TelegramAccountSerializer(allow_null=True))
    def get_telegram(self, user):
        account = getattr(user, "telegram", None)
        return TelegramAccountSerializer(account).data if account else None


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


class WebAppLoginSerializer(serializers.Serializer):
    init_data = serializers.CharField(max_length=8192)


class AccessSerializer(serializers.Serializer):
    access = serializers.CharField(read_only=True)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value


class LinkCodeSerializer(serializers.Serializer):
    code = serializers.CharField()
    deep_link = serializers.CharField(allow_null=True)
    expires_at = serializers.DateTimeField()


class LinkTelegramSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=64)
    telegram_id = serializers.IntegerField(min_value=1)
    username = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    first_name = serializers.CharField(max_length=128, required=False, allow_blank=True, default="")
