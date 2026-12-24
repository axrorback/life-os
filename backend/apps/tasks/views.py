import django_filters
from django.db.models import Q
from rest_framework import serializers

from apps.audit.services import audit
from apps.core.api import OwnedModelViewSet, OwnedRelatedField
from apps.core.dates import user_today
from apps.projects.models import Project

from . import services
from .models import RecurringTask, Task


class TaskSerializer(serializers.ModelSerializer):
    project = OwnedRelatedField(queryset=Project.objects.all(), allow_null=True, required=False)
    project_name = serializers.CharField(source="project.name", read_only=True, default=None)

    account = serializers.UUIDField(source="link.connection_id", read_only=True, default=None)
    account_name = serializers.CharField(source="link.connection.name", read_only=True, default=None)
    provider = serializers.CharField(source="link.connection.provider", read_only=True, default=None)
    external_url = serializers.CharField(source="link.url", read_only=True, default=None)

    class Meta:
        model = Task
        exclude = ["user"]
        read_only_fields = ["completed_at", "recurrence"]

    def create(self, validated_data):
        status = validated_data.pop("status", Task.Status.TODO)
        return services.set_status(Task(**validated_data), status)

    def update(self, instance, validated_data):
        status = validated_data.pop("status", instance.status)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        return services.set_status(instance, status)


class RecurringTaskSerializer(serializers.ModelSerializer):
    project = OwnedRelatedField(queryset=Project.objects.all(), allow_null=True, required=False)
    weekdays = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=6), required=False, max_length=7
    )

    class Meta:
        model = RecurringTask
        exclude = ["user"]

    def validate(self, attrs):
        def value(name):
            return attrs.get(name, getattr(self.instance or RecurringTask(), name))

        if value("frequency") == RecurringTask.Frequency.WEEKLY and not value("weekdays"):
            raise serializers.ValidationError({"weekdays": "Choose at least one weekday."})
        if value("frequency") == RecurringTask.Frequency.MONTHLY and not value("day_of_month"):
            raise serializers.ValidationError({"day_of_month": "Choose a day of the month."})
        return attrs


class TaskFilter(django_filters.FilterSet):
    status = django_filters.MultipleChoiceFilter(choices=Task.Status.choices)
    is_open = django_filters.BooleanFilter(method="filter_open")
    bucket = django_filters.ChoiceFilter(
        choices=[(b, b) for b in ("today", "overdue", "upcoming", "someday")],
        method="filter_bucket",
        help_text="Open tasks by due date. 'today' also contains tasks completed today.",
    )
    due_after = django_filters.DateFilter(field_name="due_date", lookup_expr="gte")
    due_before = django_filters.DateFilter(field_name="due_date", lookup_expr="lte")

    account = django_filters.UUIDFilter(field_name="link__connection", help_text="Imported from this account.")

    class Meta:
        model = Task
        fields = ["project", "priority", "due_date"]

    def filter_open(self, queryset, name, value):
        condition = Q(status__in=[Task.Status.TODO, Task.Status.IN_PROGRESS])
        return queryset.filter(condition if value else ~condition)

    def filter_bucket(self, queryset, name, value):
        today = user_today(self.request.user)
        if value == "today":
            return queryset.filter(due_date=today).exclude(status=Task.Status.CANCELLED)
        queryset = self.filter_open(queryset, name, True)
        return {
            "overdue": queryset.filter(due_date__lt=today),
            "upcoming": queryset.filter(due_date__gt=today),
            "someday": queryset.filter(due_date__isnull=True),
        }[value]


class TaskViewSet(OwnedModelViewSet):
    queryset = Task.objects.select_related("project", "link__connection")
    serializer_class = TaskSerializer
    filterset_class = TaskFilter
    search_fields = ["title", "description"]
    ordering_fields = ["due_date", "priority", "created_at", "completed_at"]

    def perform_destroy(self, instance):
        audit(self.request, f"{self.audit_name}.delete", instance)
        services.delete_task(instance)


class RecurringTaskViewSet(OwnedModelViewSet):
    queryset = RecurringTask.objects.all()
    serializer_class = RecurringTaskSerializer
    filterset_fields = ["is_active"]

    def perform_create(self, serializer):
        super().perform_create(serializer)
        services.generate_recurring(self.request.user)
