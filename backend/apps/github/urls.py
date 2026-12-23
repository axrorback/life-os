from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("repositories", views.RepositoryViewSet)
router.register("commits", views.CommitViewSet)
router.register("work-items", views.WorkItemViewSet)
router.register("stars", views.StarViewSet)
urlpatterns = [
    path("overview/", views.OverviewView.as_view(), name="overview"),
    path("contributions/", views.ContributionsView.as_view(), name="contributions"),
    *router.urls,
]
