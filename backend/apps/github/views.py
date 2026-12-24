from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OwnedQuerysetMixin, OwnedRelatedField
from apps.core.dates import RangeQuerySerializer, range_from_request
from apps.integrations.models import Connection

from . import serializers as s
from . import services
from .models import Commit, Repository, Star, WorkItem


class AccountQuerySerializer(serializers.Serializer):
    account = OwnedRelatedField(
        queryset=Connection.objects.filter(provider="github"),
        required=False,
        help_text="Only this connected account. All accounts together when left out.",
    )


def _account(request) -> Connection | None:
    query = AccountQuerySerializer(data=request.query_params, context={"request": request})
    query.is_valid(raise_exception=True)
    return query.validated_data.get("account")


class OverviewView(APIView):
    @extend_schema(parameters=[AccountQuerySerializer], responses=s.OverviewSerializer)
    def get(self, request):
        data = services.overview(request.user, _account(request))
        connected = [a for a in data["accounts"] if a["status"] != Connection.Status.DISCONNECTED]
        synced = [a["last_synced_at"] for a in connected if a["last_synced_at"]]
        # The oldest one: everything on the page is at least this fresh.
        data |= {"is_connected": bool(connected), "last_synced_at": min(synced, default=None)}
        return Response(s.OverviewSerializer(data).data)


class ContributionsView(APIView):
    @extend_schema(
        parameters=[RangeQuerySerializer, AccountQuerySerializer], responses=s.ContributionDaySerializer(many=True)
    )
    def get(self, request):
        period = range_from_request(request, "year")
        rows = services.contribution_days(request.user, _account(request))
        rows = rows.filter(date__range=(period.start, period.end))
        return Response(s.ContributionDaySerializer(rows, many=True).data)


class ReadOnlyOwnedViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """``?account=`` limits a list to one connected account."""

    account_field = "connections"

    def filter_queryset(self, queryset):
        account = _account(self.request)
        queryset = super().filter_queryset(queryset)
        return queryset.filter(**{self.account_field: account}) if account else queryset


def _with_account(view):
    return extend_schema_view(list=extend_schema(parameters=[AccountQuerySerializer]))(view)


@_with_account
class RepositoryViewSet(ReadOnlyOwnedViewSet):
    queryset = Repository.objects.all()
    serializer_class = s.RepositorySerializer
    filterset_fields = ["is_private", "is_fork", "is_archived", "language"]
    search_fields = ["full_name", "description"]
    ordering_fields = ["pushed_at", "stars", "full_name"]


@_with_account
class CommitViewSet(ReadOnlyOwnedViewSet):
    queryset = Commit.objects.select_related("repository")
    serializer_class = s.CommitSerializer
    owner_field = "repository__user"
    filterset_fields = {"repository": ["exact"], "authored_at": ["gte", "lt"]}
    search_fields = ["message"]


@_with_account
class WorkItemViewSet(ReadOnlyOwnedViewSet):
    queryset = WorkItem.objects.all()
    serializer_class = s.WorkItemSerializer
    account_field = "connection"
    filterset_fields = ["kind", "state"]
    search_fields = ["title", "repository_name"]


@_with_account
class StarViewSet(ReadOnlyOwnedViewSet):
    queryset = Star.objects.all()
    serializer_class = s.StarSerializer
    search_fields = ["repository_name", "description"]
