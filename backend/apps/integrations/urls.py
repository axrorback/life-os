from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("connections", views.ConnectionViewSet)
router.register("sync-runs", views.SyncRunViewSet)
router.register("imports", views.ImportViewSet)
urlpatterns = [
    path("providers/", views.ProviderListView.as_view(), name="providers"),
    path("imap/connect/", views.ImapConnectView.as_view(), name="imap-connect"),
    path("<slug:provider>/authorize/", views.StartOAuthView.as_view(), name="authorize"),
    path("<slug:provider>/callback/", views.FinishOAuthView.as_view(), name="callback"),
    *router.urls,
]
