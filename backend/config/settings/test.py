import tempfile
from pathlib import Path

from .dev import *  # noqa: F403
from .dev import REST_FRAMEWORK

DEBUG = False
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
BOT_SERVICE_TOKEN = "test-bot-service-token"
TELEGRAM_BOT_TOKEN = "123456:test-token"
TELEGRAM_API_URL = ""
TELEGRAM_BOT_USERNAME = "mylifeos_test_bot"
GITHUB_CLIENT_ID = GITHUB_CLIENT_SECRET = "gh-test"
GOOGLE_CLIENT_ID = GOOGLE_CLIENT_SECRET = "google-test"
DATA_DIR = Path(tempfile.mkdtemp(prefix="mylifeos-test-"))
MEDIA_ROOT = DATA_DIR / "uploads"
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"
FILES_KEEP_FREE_BYTES = 0
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    "DEFAULT_THROTTLE_RATES": dict.fromkeys(REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "10000/min"),
}
