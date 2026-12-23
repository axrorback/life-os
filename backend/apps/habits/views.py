from decimal import Decimal

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.api import OwnedModelViewSet
from apps.core.dates import RangeQuerySerializer, range_from_request, user_today
from apps.core.params import date_param

from . import serializers as s
from . import services
from .models import Goal, Habit


class HabitViewSet(OwnedModelViewSet):
    queryset = Habit.objects.all()
    filterset_fields = ["is_active", "category", "tracking"]
    search_fields = ["name"]

    def get_serializer_class(self):
        return s.HabitWithStatsSerializer if self.action in ("list", "retrieve") else s.HabitSerializer

    def _stats_context(self, habits):
        user = self.request.user
        return {
            **self.get_serializer_context(),
            "history": services.HabitHistory(user, habits),
            "today": user_today(user),
        }

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        data = s.HabitWithStatsSerializer(page, many=True, context=self._stats_context(page)).data
        return self.get_paginated_response(data)

    def retrieve(self, request, *args, **kwargs):
        habit = self.get_object()
        return Response(s.HabitWithStatsSerializer(habit, context=self._stats_context([habit])).data)

    @extend_schema(parameters=[OpenApiParameter("date", str)], responses=s.HabitDaySerializer(many=True))
    @action(detail=False, filter_backends=[], pagination_class=None)
    def day(self, request):
        overview = services.day_overview(request.user, date_param(request))
        return Response(s.HabitDaySerializer(overview, many=True).data)

    @extend_schema(request=s.LogHabitSerializer, responses=s.HabitEntrySerializer)
    @action(detail=True, methods=["post"])
    def log(self, request, pk=None):
        habit = self.get_object()
        query = s.LogHabitSerializer(data=request.data)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        day = data.get("date") or user_today(request.user)
        if "completed" in data:
            value = habit.target if data["completed"] else Decimal(0)
        elif "increment" in data:
            existing = habit.entries.filter(date=day).first()
            value = max(Decimal(0), (existing.value if existing else Decimal(0)) + data["increment"])
        else:
            value = data["value"]
        entry = services.log_entry(habit, day, value, data.get("note"))
        if entry is None:
            return Response(
                {"id": None, "habit": habit.id, "date": day, "value": "0.00", "is_completed": False, "note": ""}
            )
        return Response(s.HabitEntrySerializer(entry).data)

    @extend_schema(parameters=[RangeQuerySerializer], responses=s.HabitEntrySerializer(many=True))
    @action(detail=True, filter_backends=[], pagination_class=None)
    def entries(self, request, pk=None):
        period = range_from_request(request, "month")
        rows = self.get_object().entries.filter(date__range=(period.start, period.end))
        return Response(s.HabitEntrySerializer(rows, many=True).data)


class GoalViewSet(OwnedModelViewSet):
    queryset = Goal.objects.all()
    serializer_class = s.GoalSerializer
    filterset_fields = ["status", "category"]
