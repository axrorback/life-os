from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("daily-summaries", views.SnapshotViewSet)
urlpatterns = [
    path("dashboard/", views.DashboardView.as_view(), name="dashboard"),
    path("timeseries/", views.TimeseriesView.as_view(), name="timeseries"),
    path("distribution/", views.DistributionView.as_view(), name="distribution"),
    path("streaks/", views.StreaksView.as_view(), name="streaks"),
    *router.urls,
]
