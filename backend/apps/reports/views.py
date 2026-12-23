from django.http import FileResponse, Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import audit
from apps.core.api import OwnedQuerysetMixin
from apps.core.dates import DateRange

from . import services
from .models import Report, ReportSchedule


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = [
            "id",
            "type",
            "start",
            "end",
            "status",
            "is_automatic",
            "filename",
            "size",
            "created_at",
            "generated_at",
            "error",
        ]


class RequestReportSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=Report.Type.choices)
    date = serializers.DateField(required=False, help_text="Any day inside the period. Defaults to today.")
    start = serializers.DateField(required=False, help_text="Custom reports only.")
    end = serializers.DateField(required=False, help_text="Custom reports only.")

    def validate(self, attrs):
        if attrs["type"] == Report.Type.CUSTOM and not ("start" in attrs and "end" in attrs):
            raise serializers.ValidationError("A custom report needs a start and an end date.")
        return attrs


class ScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportSchedule
        fields = ["daily", "weekly", "monthly", "yearly"]


class ReportViewSet(
    OwnedQuerysetMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Report.objects.all()
    serializer_class = ReportSerializer
    filterset_fields = ["type", "status", "is_automatic"]

    @extend_schema(request=RequestReportSerializer, responses={202: ReportSerializer})
    def create(self, request):
        query = RequestReportSerializer(data=request.data)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        period = DateRange(data["start"], data["end"]) if data["type"] == Report.Type.CUSTOM else None
        report = services.request_report(request.user, data["type"], day=data.get("date"), period=period)
        audit(request, "reports.request", report, type=report.type)
        return Response(ReportSerializer(report).data, status=202)

    def perform_destroy(self, instance):
        audit(self.request, "reports.delete", instance)
        services.delete_report(instance)

    @extend_schema(request=None, responses={202: ReportSerializer})
    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        return Response(ReportSerializer(services.retry(self.get_object())).data, status=202)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True)
    def download(self, request, pk=None):
        report = self.get_object()
        path = services.file_path(report)
        if report.status != Report.Status.COMPLETED or not path.exists():
            raise Http404
        audit(request, "reports.download", report)
        return FileResponse(
            path.open("rb"), as_attachment=True, filename=report.filename, content_type="application/pdf"
        )


class ScheduleView(APIView):
    @extend_schema(responses=ScheduleSerializer)
    def get(self, request):
        return Response(ScheduleSerializer(services.schedule_for(request.user)).data)

    @extend_schema(request=ScheduleSerializer, responses=ScheduleSerializer)
    def patch(self, request):
        serializer = ScheduleSerializer(services.schedule_for(request.user), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        audit(request, "reports.schedule", fields=sorted(serializer.validated_data))
        return Response(serializer.data)
