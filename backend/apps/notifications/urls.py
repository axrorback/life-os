from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("messages", views.NotificationViewSet)
urlpatterns = [
    path("preferences/", views.PreferenceView.as_view(), name="preferences"),
    path("test/", views.TestNotificationView.as_view(), name="test"),
    *router.urls,
]
