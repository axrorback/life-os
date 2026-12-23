from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import ReportViewSet, ScheduleView

router = SimpleRouter()
router.register("", ReportViewSet)
urlpatterns = [path("schedule/", ScheduleView.as_view(), name="schedule"), *router.urls]
