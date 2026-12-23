from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OwnedQuerysetMixin
from apps.core.dates import RangeQuerySerializer, range_from_request
from apps.habits.serializers import StreakSerializer
from apps.prayers.serializers import PrayerStreaksSerializer
from apps.projects.serializers import ProjectWorkSerializer

from . import services
from .models import DailySnapshot


class MetricsSerializer(serializers.Serializer):
    activities = serializers.IntegerField()
    tracked_seconds = serializers.IntegerField()
    tasks_completed = serializers.IntegerField()
    tasks_due = serializers.IntegerField()
    tasks_due_done = serializers.IntegerField()
    habits_done = serializers.IntegerField()
    habits_expected = serializers.IntegerField()
    prayers_completed = serializers.IntegerField()
    contributions = serializers.IntegerField()
    plan_total = serializers.IntegerField()
    plan_done = serializers.IntegerField()
    habit_rate = serializers.IntegerField(allow_null=True)
    plan_rate = serializers.IntegerField(allow_null=True)
    task_rate = serializers.IntegerField(allow_null=True)
    productivity = serializers.IntegerField(allow_null=True)


class DatedMetricsSerializer(MetricsSerializer):
    date = serializers.DateField()


class HabitStreakSerializer(StreakSerializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    unit = serializers.ChoiceField(choices=["days", "weeks"])


class StreaksSerializer(serializers.Serializer):
    github = StreakSerializer()
    prayers = PrayerStreaksSerializer()
    habits = HabitStreakSerializer(many=True)


class DeadlineSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["project", "milestone", "goal"])
    id = serializers.UUIDField()
    title = serializers.CharField()
    date = serializers.DateField()
    project = serializers.UUIDField(allow_null=True)
    is_overdue = serializers.BooleanField()


class DashboardSerializer(serializers.Serializer):
    date = serializers.DateField()
    today = MetricsSerializer()
    week = MetricsSerializer()
    month = MetricsSerializer()
    streaks = StreaksSerializer()
    active_projects = serializers.IntegerField()
    deadlines = DeadlineSerializer(many=True)


class SourceCountSerializer(serializers.Serializer):
    source = serializers.CharField()
    label = serializers.CharField()
    count = serializers.IntegerField()


class DistributionSerializer(serializers.Serializer):
    projects = ProjectWorkSerializer(many=True)
    sources = SourceCountSerializer(many=True)
    automatic = serializers.IntegerField()
    manual = serializers.IntegerField()


class GranularitySerializer(RangeQuerySerializer):
    granularity = serializers.ChoiceField(choices=["day", "week", "month"], required=False)


class SnapshotSerializer(serializers.ModelSerializer):
    metrics = MetricsSerializer()

    class Meta:
        model = DailySnapshot
        fields = ["date", "metrics", "productivity"]


class DashboardView(APIView):
    @extend_schema(responses=DashboardSerializer)
    def get(self, request):
        return Response(DashboardSerializer(services.dashboard(request.user)).data)


class TimeseriesView(APIView):
    @extend_schema(parameters=[GranularitySerializer], responses=DatedMetricsSerializer(many=True))
    def get(self, request):
        query = GranularitySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        period = range_from_request(request)
        granularity = query.validated_data.get("granularity") or services.readable_granularity(period)
        rows = services.timeseries(request.user, period, granularity)
        return Response(DatedMetricsSerializer(rows, many=True).data)


class DistributionView(APIView):
    @extend_schema(parameters=[RangeQuerySerializer], responses=DistributionSerializer)
    def get(self, request):
        return Response(DistributionSerializer(services.distribution(request.user, range_from_request(request))).data)


class StreaksView(APIView):
    @extend_schema(responses=StreaksSerializer)
    def get(self, request):
        return Response(StreaksSerializer(services.current_streaks(request.user)).data)


class SnapshotViewSet(OwnedQuerysetMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = DailySnapshot.objects.all()
    serializer_class = SnapshotSerializer
    filterset_fields = {"date": ["exact", "gte", "lte"]}
