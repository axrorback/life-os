from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("qazo", views.QazoEntryViewSet)
urlpatterns = [
    path("day/", views.PrayerDayView.as_view(), name="day"),
    path("records/", views.PrayerRecordView.as_view(), name="records"),
    path("statistics/", views.PrayerStatisticsView.as_view(), name="statistics"),
    path("streaks/", views.PrayerStreaksView.as_view(), name="streaks"),
    path("settings/", views.PrayerSettingsView.as_view(), name="settings"),
    path("qazo/balance/", views.QazoBalanceView.as_view(), name="qazo-balance"),
    *router.urls,
]
