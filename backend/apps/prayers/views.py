from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import audit
from apps.core.api import OwnedQuerysetMixin
from apps.core.dates import RangeQuerySerializer, range_from_request, user_today
from apps.core.params import date_param

from . import serializers as s
from . import services
from .models import QazoEntry
from .times import settings_for


class PrayerDayView(APIView):
    @extend_schema(parameters=[OpenApiParameter("date", str)], responses=s.PrayerDaySerializer)
    def get(self, request):
        return Response(s.PrayerDaySerializer(services.day_overview(request.user, date_param(request))).data)


class PrayerRecordView(APIView):
    @extend_schema(request=s.RecordPrayerSerializer, responses=s.PrayerRecordSerializer)
    def post(self, request):
        query = s.RecordPrayerSerializer(data=request.data)
        query.is_valid(raise_exception=True)
        data = dict(query.validated_data)
        day = data.pop("date", None) or user_today(request.user)
        record = services.record_prayer(request.user, data.pop("prayer"), day, data.pop("status"), **data)
        audit(request, "prayers.record", record, prayer=record.prayer, date=str(day), status=record.status)
        return Response(s.PrayerRecordSerializer(record).data)

    @extend_schema(
        parameters=[OpenApiParameter("prayer", str, required=True), OpenApiParameter("date", str, required=True)],
        responses={204: None},
    )
    def delete(self, request):
        query = s.ClearPrayerSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        services.clear_record(request.user, query.validated_data["prayer"], query.validated_data["date"])
        audit(request, "prayers.clear", prayer=query.validated_data["prayer"], date=str(query.validated_data["date"]))
        return Response(status=204)


class PrayerStatisticsView(APIView):
    @extend_schema(parameters=[RangeQuerySerializer], responses=s.PrayerStatisticsSerializer)
    def get(self, request):
        stats = services.statistics(request.user, range_from_request(request))
        return Response(s.PrayerStatisticsSerializer(stats).data)


class PrayerStreaksView(APIView):
    @extend_schema(responses=s.PrayerStreaksSerializer)
    def get(self, request):
        return Response(s.PrayerStreaksSerializer(services.streaks(request.user)).data)


class PrayerSettingsView(APIView):
    @extend_schema(responses=s.PrayerSettingsSerializer)
    def get(self, request):
        return Response(s.PrayerSettingsSerializer(settings_for(request.user)).data)

    @extend_schema(request=s.PrayerSettingsSerializer, responses=s.PrayerSettingsSerializer)
    def patch(self, request):
        context = {"request": request, "today": user_today(request.user)}
        serializer = s.PrayerSettingsSerializer(
            settings_for(request.user), data=request.data, partial=True, context=context
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit(request, "prayers.settings_update", fields=sorted(serializer.validated_data))
        return Response(serializer.data)


class QazoBalanceView(APIView):
    @extend_schema(responses=s.QazoBalanceSerializer)
    def get(self, request):
        return Response(s.QazoBalanceSerializer(services.qazo_balance(request.user)).data)


class QazoEntryViewSet(
    OwnedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = QazoEntry.objects.all()
    serializer_class = s.QazoEntrySerializer
    filterset_fields = ["prayer", "kind"]

    def perform_create(self, serializer):
        data = dict(serializer.validated_data)
        serializer.instance = services.add_qazo(self.request.user, day=data.pop("date", None), **data)
        audit(self.request, "prayers.qazo_add", serializer.instance, kind=data["kind"])

    def perform_destroy(self, instance):
        audit(self.request, "prayers.qazo_delete", instance)
        services.delete_qazo(instance)
