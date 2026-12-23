from config.env import env, env_int

from .base import *  # noqa: F403
from .base import FIELD_ENCRYPTION_KEYS, PUBLIC_URL

SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
env("POSTGRES_PASSWORD", required=True)
env("FIELD_ENCRYPTION_KEYS", required=True)
assert FIELD_ENCRYPTION_KEYS  # noqa: S101 - guaranteed by the line above

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
if PUBLIC_URL.startswith("https://"):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 60 * 60 * 24 * 30)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
