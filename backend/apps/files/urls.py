from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import ContentView, FileViewSet, FolderViewSet

router = SimpleRouter()
router.register("folders", FolderViewSet)
router.register("", FileViewSet)
urlpatterns = [path("content/<str:token>/", ContentView.as_view(), name="content"), *router.urls]
