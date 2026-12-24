from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

from apps.system.views import HealthView

DOMAINS = [
    "accounts",
    "integrations",
    "activity",
    "projects",
    "github",
    "habits",
    "prayers",
    "planning",
    "tasks",
    "analytics",
    "reports",
    "notifications",
    "backups",
    "files",
    "audit",
    "system",
]

urlpatterns = [
    path("api/health/", HealthView.as_view(), name="health"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    path("api/admin/", admin.site.urls),
    *[path(f"api/v1/{name}/", include((f"apps.{name}.urls", name))) for name in DOMAINS],
]
