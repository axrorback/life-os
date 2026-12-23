from rest_framework.routers import SimpleRouter

from .views import RecurringTaskViewSet, TaskViewSet

router = SimpleRouter()
router.register("recurring", RecurringTaskViewSet)
router.register("", TaskViewSet)
urlpatterns = router.urls
