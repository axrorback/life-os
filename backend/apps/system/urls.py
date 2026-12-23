from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("task-runs", views.TaskRunViewSet)
urlpatterns = [
    path("status/", views.StatusView.as_view(), name="status"),
    path("heartbeat/", views.HeartbeatView.as_view(), name="heartbeat"),
    *router.urls,
]
