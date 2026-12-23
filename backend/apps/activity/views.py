from datetime import timedelta

import django_filters
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.core.api import OwnedModelViewSet, OwnedRelatedField
from apps.core.dates import PERIODS, DateRange, day_start, period_range
from apps.projects.models import Project

from .models import Activity

MAX_SECONDS = 7 * 24 * 3600


class SecondsField(serializers.IntegerField):
    """A stored duration, exchanged as whole seconds."""

    def to_internal_value(self, data):
        seconds = super().to_internal_value(data)
        if not 1 <= seconds <= MAX_SECONDS:
            raise ValidationError("A duration is between one second and seven days.")
        return timedelta(seconds=seconds)

    def to_representation(self, value):
        return int(value.total_seconds())


class ActivityAccountSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class ActivitySerializer(serializers.ModelSerializer):
    project = OwnedRelatedField(queryset=Project.objects.all(), allow_null=True, required=False)
    project_name = serializers.CharField(source="project.name", read_only=True, default=None)
    duration_seconds = SecondsField(source="duration", allow_null=True, required=False)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=20)

    accounts = ActivityAccountSerializer(source="connections", many=True, read_only=True)

    class Meta:
        model = Activity
        exclude = ["user", "external_id", "duration", "connections"]
        read_only_fields = ["source", "is_automatic", "metadata"]

    def validate(self, attrs):
        if self.instance and self.instance.is_automatic:
            blocked = set(attrs) - {"project", "category", "tags"}
            if blocked:
                raise ValidationError("Synced activities only allow changing project, category and tags.")
        return attrs


class ActivityFilter(django_filters.FilterSet):
    period = django_filters.ChoiceFilter(choices=[(p, p) for p in PERIODS], method="filter_period")
    start = django_filters.DateFilter(method="filter_start")
    end = django_filters.DateFilter(method="filter_end")
    source = django_filters.MultipleChoiceFilter(choices=Activity.Source.choices)
    type = django_filters.MultipleChoiceFilter(choices=Activity.Type.choices)
    account = django_filters.UUIDFilter(field_name="connections", help_text="Reported by this account.")
    tag = django_filters.CharFilter(field_name="tags", method="filter_tag")

    class Meta:
        model = Activity
        fields = ["project", "category", "is_automatic"]

    def filter_period(self, queryset, name, value):
        start, end = period_range(self.request.user, value).bounds(self.request.user)
        return queryset.filter(occurred_at__gte=start, occurred_at__lt=end)

    def filter_start(self, queryset, name, value):
        return queryset.filter(occurred_at__gte=day_start(self.request.user, value))

    def filter_end(self, queryset, name, value):
        return queryset.filter(occurred_at__lt=DateRange(value, value).bounds(self.request.user)[1])

    def filter_tag(self, queryset, name, value):
        return queryset.filter(tags__contains=[value])


class ActivityViewSet(OwnedModelViewSet):
    queryset = Activity.objects.select_related("project").prefetch_related("connections")
    serializer_class = ActivitySerializer
    filterset_class = ActivityFilter
    search_fields = ["title", "description"]
    ordering_fields = ["occurred_at", "created_at"]

    def owner_kwargs(self):
        source = Activity.Source.TELEGRAM if self.request.auth == "bot" else Activity.Source.MANUAL
        return {**super().owner_kwargs(), "source": source}
