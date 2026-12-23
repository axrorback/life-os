from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("plans", views.PlanViewSet)
router.register("sections", views.PlanSectionViewSet)
router.register("items", views.PlanItemViewSet)
router.register("templates", views.PlanTemplateViewSet)
urlpatterns = router.urls
