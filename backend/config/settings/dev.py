from .base import *  # noqa: F403
from .base import FIELD_ENCRYPTION_KEYS, SECRET_KEY

DEBUG = True
ALLOWED_HOSTS = ["*"]
# Throwaway defaults so a fresh checkout starts. Production refuses to boot without real ones.
SECRET_KEY = SECRET_KEY or "dev-only-secret-key-that-is-not-used-in-production"
FIELD_ENCRYPTION_KEYS = FIELD_ENCRYPTION_KEYS or ["ZGV2LW9ubHktZmVybmV0LWtleS0zMi1ieXRlcy1sb24="]
CORS_ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
