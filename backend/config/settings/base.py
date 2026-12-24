from datetime import timedelta
from pathlib import Path

from config.env import env, env_int, env_list

BASE_DIR = Path(__file__).resolve().parents[2]
APP_VERSION = env("APP_VERSION", "dev")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,django-api")
PUBLIC_URL = env("PUBLIC_URL", "http://localhost:8080").rstrip("/")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    "apps.core",
    "apps.system",
    "apps.audit",
    "apps.accounts",
    "apps.integrations",
    "apps.projects",
    "apps.activity",
    "apps.github",
    "apps.tasks",
    "apps.habits",
    "apps.prayers",
    "apps.planning",
    "apps.analytics",
    "apps.reports",
    "apps.notifications",
    "apps.backups",
    "apps.files",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "mylifeos"),
        "USER": env("POSTGRES_USER", "mylifeos"),
        "PASSWORD": env("POSTGRES_PASSWORD"),
        "HOST": env("POSTGRES_HOST", "postgres"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

REDIS_URL = env("REDIS_URL", "redis://redis:6379")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": f"{REDIS_URL}/1",
        "KEY_PREFIX": "mylifeos",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
AUTH_PASSWORD_VALIDATORS[1]["OPTIONS"] = {"min_length": 10}

LANGUAGE_CODE = "en-us"
TIME_ZONE = env("DEFAULT_TIMEZONE", "Asia/Tashkent")
USE_I18N = True
USE_TZ = True

# Everything the platform writes lives under DATA_DIR. Nothing here is served statically:
# reports, uploads and backups are only reachable through authenticated endpoints.
DATA_DIR = Path(env("DATA_DIR", str(BASE_DIR / "var")))
MEDIA_ROOT = DATA_DIR / "uploads"
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
IMPORT_MAX_UPLOAD_BYTES = env_int("IMPORT_MAX_UPLOAD_MB", 200) * 1024 * 1024
FILES_MAX_BYTES = env_int("FILES_MAX_MB", 500) * 1024 * 1024
FILES_KEEP_FREE_BYTES = env_int("FILES_KEEP_FREE_MB", 1024) * 1024 * 1024

# --- API -------------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.BotServiceAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.exceptions.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("THROTTLE_ANON", "60/min"),
        "user": env("THROTTLE_USER", "600/min"),
        "login": env("THROTTLE_LOGIN", "10/min"),
        "sync": env("THROTTLE_SYNC", "12/min"),
        "incoming": env("THROTTLE_INCOMING", "120/min"),
    },
    # nginx is the one proxy in front of gunicorn; add one per extra reverse proxy.
    "NUM_PROXIES": env_int("NUM_PROXIES", 1),
}
SPECTACULAR_SETTINGS = {
    "TITLE": "MyLife OS API",
    "DESCRIPTION": "Single source of truth for the MyLife OS web dashboard and Telegram bot.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "SCHEMA_PATH_PREFIX": "/api/v1",
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "PrayerNameEnum": "apps.prayers.models.Prayer",
        "StreakUnitEnum": ["days", "weeks"],
        "HabitFrequencyEnum": "apps.habits.models.Habit.Frequency",
        "RecurrenceFrequencyEnum": "apps.tasks.models.RecurringTask.Frequency",
        "PlanKindEnum": "apps.planning.models.Plan.Kind",
        "WorkItemKindEnum": "apps.github.models.WorkItem.Kind",
        "QazoKindEnum": "apps.prayers.models.QazoEntry.Kind",
        "ProjectStatusEnum": "apps.projects.models.Project.Status",
        "TaskStatusEnum": "apps.tasks.models.Task.Status",
        "ReportStatusEnum": "apps.reports.models.Report.Status",
        "BackupStatusEnum": "apps.backups.models.Backup.Status",
        "ConnectionStatusEnum": "apps.integrations.models.Connection.Status",
        "ActivityTypeEnum": "apps.activity.models.Activity.Type",
        "FileKindEnum": "apps.files.models.File.Kind",
        "FileStatusEnum": "apps.files.models.File.Status",
        "FileSourceEnum": "apps.files.models.File.Source",
        "TelegramTypeEnum": "apps.files.models.File.TelegramType",
        "ReportTypeEnum": "apps.reports.models.Report.Type",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env_int("JWT_ACCESS_MINUTES", 15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("JWT_REFRESH_DAYS", 30)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
}
REFRESH_COOKIE_NAME = "mylifeos_refresh"
REFRESH_COOKIE_PATH = "/api/v1/accounts/auth/"
REFRESH_COOKIE_SECURE = PUBLIC_URL.startswith("https://")

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = [PUBLIC_URL]

# Comma separated Fernet keys. The first encrypts; all of them can decrypt (key rotation).
FIELD_ENCRYPTION_KEYS = env_list("FIELD_ENCRYPTION_KEYS")

# --- Integrations -----------------------------------------------------------------------
GITHUB_CLIENT_ID = env("GITHUB_CLIENT_ID")
GITHUB_CLIENT_SECRET = env("GITHUB_CLIENT_SECRET")
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET")
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")
TELEGRAM_BOT_USERNAME = env("TELEGRAM_BOT_USERNAME").lstrip("@")
# Empty for Telegram's own server. Set by docker-compose.telegram-api.yml.
TELEGRAM_API_URL = env("TELEGRAM_API_URL").rstrip("/")
BOT_SERVICE_TOKEN = env("BOT_SERVICE_TOKEN")

# --- Backups ----------------------------------------------------------------------------
BACKUP_RETENTION_DAYS = env_int("BACKUP_RETENTION_DAYS", 14)
BACKUP_MIN_KEEP = env_int("BACKUP_MIN_KEEP", 3)
BACKUP_S3 = {
    "bucket": env("BACKUP_S3_BUCKET"),
    "endpoint_url": env("BACKUP_S3_ENDPOINT_URL"),
    "region": env("BACKUP_S3_REGION"),
    "access_key": env("BACKUP_S3_ACCESS_KEY_ID"),
    "secret_key": env("BACKUP_S3_SECRET_ACCESS_KEY"),
    "prefix": env("BACKUP_S3_PREFIX", "mylifeos/"),
}

# --- Celery -----------------------------------------------------------------------------
CELERY_BROKER_URL = f"{REDIS_URL}/0"
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 60 * 30
CELERY_TASK_SOFT_TIME_LIMIT = 60 * 25
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 60 * 60}
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "line"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    # httpx logs full URLs at INFO, and Telegram URLs contain the bot token.
    "loggers": {"httpx": {"level": "WARNING"}, "fontTools": {"level": "WARNING"}},
}
