from rest_framework.routers import SimpleRouter

from .views import ActivityViewSet

router = SimpleRouter()
router.register("", ActivityViewSet)
urlpatterns = router.urls
