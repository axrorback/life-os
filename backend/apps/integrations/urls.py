from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views
from .incoming import IncomingView

router = SimpleRouter()
router.register("connections", views.ConnectionViewSet)
router.register("sync-runs", views.SyncRunViewSet)
router.register("imports", views.ImportViewSet)
urlpatterns = [
    path("incoming/", IncomingView.as_view(), name="incoming"),
    path("providers/", views.ProviderListView.as_view(), name="providers"),
    path("imap/connect/", views.ImapConnectView.as_view(), name="imap-connect"),
    path("<slug:provider>/authorize/", views.StartOAuthView.as_view(), name="authorize"),
    path("<slug:provider>/callback/", views.FinishOAuthView.as_view(), name="callback"),
    path("<slug:provider>/connect/", views.TokenConnectView.as_view(), name="token-connect"),
    path("<slug:provider>/keys/", views.CreateKeyView.as_view(), name="keys"),
    *router.urls,
]
