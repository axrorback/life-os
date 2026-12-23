from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("milestones", views.MilestoneViewSet)
router.register("notes", views.ProjectNoteViewSet)
router.register("", views.ProjectViewSet)
urlpatterns = router.urls
