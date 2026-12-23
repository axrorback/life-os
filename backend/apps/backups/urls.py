from rest_framework.routers import SimpleRouter

from .views import BackupViewSet

router = SimpleRouter()
router.register("", BackupViewSet)
urlpatterns = router.urls
