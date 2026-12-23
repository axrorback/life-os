from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OwnedQuerysetMixin
from apps.core.dates import RangeQuerySerializer, range_from_request
from apps.integrations.models import Connection

from . import serializers as s
from . import services
from .models import Commit, ContributionDay, GitHubProfile, Repository, Star, WorkItem


class OverviewView(APIView):
    @extend_schema(responses=s.OverviewSerializer)
    def get(self, request):
        connection = Connection.objects.filter(user=request.user, provider="github").first()
        data = {
            **services.overview(request.user),
            "is_connected": connection is not None,
            "last_synced_at": connection.last_synced_at if connection else None,
            "profile": GitHubProfile.objects.filter(user=request.user).first(),
        }
        return Response(s.OverviewSerializer(data).data)


class ContributionsView(APIView):
    @extend_schema(parameters=[RangeQuerySerializer], responses=s.ContributionDaySerializer(many=True))
    def get(self, request):
        period = range_from_request(request, "year")
        rows = ContributionDay.objects.filter(user=request.user, date__range=(period.start, period.end))
        return Response(s.ContributionDaySerializer(rows, many=True).data)


class ReadOnlyOwnedViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    pass


class RepositoryViewSet(ReadOnlyOwnedViewSet):
    queryset = Repository.objects.all()
    serializer_class = s.RepositorySerializer
    filterset_fields = ["is_private", "is_fork", "is_archived", "language"]
    search_fields = ["full_name", "description"]
    ordering_fields = ["pushed_at", "stars", "full_name"]


class CommitViewSet(ReadOnlyOwnedViewSet):
    queryset = Commit.objects.select_related("repository")
    serializer_class = s.CommitSerializer
    owner_field = "repository__user"
    filterset_fields = {"repository": ["exact"], "authored_at": ["gte", "lt"]}
    search_fields = ["message"]


class WorkItemViewSet(ReadOnlyOwnedViewSet):
    queryset = WorkItem.objects.all()
    serializer_class = s.WorkItemSerializer
    filterset_fields = ["kind", "state"]
    search_fields = ["title", "repository_name"]


class StarViewSet(ReadOnlyOwnedViewSet):
    queryset = Star.objects.all()
    serializer_class = s.StarSerializer
    search_fields = ["repository_name", "description"]
