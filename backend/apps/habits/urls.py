from rest_framework.routers import SimpleRouter

from .views import GoalViewSet, HabitViewSet

router = SimpleRouter()
router.register("goals", GoalViewSet)
router.register("", HabitViewSet)
urlpatterns = router.urls
