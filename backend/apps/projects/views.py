from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from apps.audit.services import audit
from apps.core.api import OwnedModelViewSet
from apps.core.dates import RangeQuerySerializer, range_from_request
from apps.github.serializers import CommitSerializer

from . import serializers as s
from . import services
from .models import Milestone, Project, ProjectNote


class ProjectViewSet(OwnedModelViewSet):
    queryset = Project.objects.prefetch_related("repositories")
    serializer_class = s.ProjectSerializer
    filterset_fields = {"status": ["exact", "in"], "category": ["exact"]}
    search_fields = ["name", "description"]
    ordering_fields = ["name", "created_at", "target_date", "last_activity_at"]

    def get_queryset(self):
        return services.with_stats(super().get_queryset())

    def perform_create(self, serializer):
        super().perform_create(serializer)
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)

    @extend_schema(parameters=[RangeQuerySerializer], responses=s.ProjectWorkSerializer(many=True))
    @action(detail=False, filter_backends=[], pagination_class=None)
    def work(self, request):
        rows = services.work_summary(request.user, range_from_request(request))
        return Response(s.ProjectWorkSerializer(rows, many=True).data)

    @extend_schema(responses=CommitSerializer(many=True))
    @action(detail=True, filter_backends=[], pagination_class=None)
    def commits(self, request, pk=None):
        return Response(CommitSerializer(services.recent_commits(self.get_object()), many=True).data)

    @extend_schema(request=s.LinkRepositorySerializer, responses=s.ProjectRepositorySerializer)
    @action(detail=True, methods=["post"], url_path="repositories")
    def link_repository(self, request, pk=None):
        data = s.LinkRepositorySerializer(data=request.data)
        data.is_valid(raise_exception=True)
        project = self.get_object()
        link = services.link_repository(project, data.validated_data["repository"])
        audit(request, "projects.link_repository", project, repository=link.full_name)
        return Response(s.ProjectRepositorySerializer(link).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=None, responses={204: None})
    @action(detail=True, methods=["delete"], url_path=r"repositories/(?P<link_id>[0-9a-f-]{36})")
    def unlink_repository(self, request, pk=None, link_id=None):
        project = self.get_object()
        link = get_object_or_404(project.repositories, pk=link_id)
        audit(request, "projects.unlink_repository", project, repository=link.full_name)
        link.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MilestoneViewSet(OwnedModelViewSet):
    queryset = Milestone.objects.all()
    serializer_class = s.MilestoneSerializer
    owner_field = "project__user"
    filterset_fields = ["project"]


class ProjectNoteViewSet(OwnedModelViewSet):
    queryset = ProjectNote.objects.all()
    serializer_class = s.ProjectNoteSerializer
    owner_field = "project__user"
    filterset_fields = ["project"]
