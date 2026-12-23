from rest_framework import serializers

from apps.core.api import OwnedRelatedField
from apps.tasks.models import Priority, Task

from . import services
from .models import Plan, PlanItem, PlanSection, PlanTemplate


class OwnPlanField(serializers.PrimaryKeyRelatedField):
    def get_queryset(self):
        request = self.context.get("request")
        return Plan.objects.filter(user=request.user) if request else Plan.objects.none()


class TimeBlockMixin:
    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if end and not start:
            raise serializers.ValidationError({"start_time": "Enter a start time too."})
        if start and end and end <= start:
            raise serializers.ValidationError({"end_time": "The end time must be after the start time."})
        return attrs


class PlanSectionSerializer(TimeBlockMixin, serializers.ModelSerializer):
    plan = OwnPlanField()

    class Meta:
        model = PlanSection
        fields = ["id", "plan", "key", "title", "content", "start_time", "end_time", "position"]
        read_only_fields = ["position"]

    def create(self, validated_data):
        return super().create({**validated_data, "position": services.next_position(validated_data["plan"].sections)})


class PlanItemSerializer(TimeBlockMixin, serializers.ModelSerializer):
    plan = OwnPlanField()
    title = serializers.CharField(max_length=200, required=False)
    task = OwnedRelatedField(queryset=Task.objects.all(), allow_null=True, required=False)
    project_name = serializers.CharField(source="task.project.name", read_only=True, default=None)

    class Meta:
        model = PlanItem
        fields = [
            "id",
            "plan",
            "section",
            "task",
            "project_name",
            "title",
            "start_time",
            "end_time",
            "priority",
            "status",
            "completed_at",
            "position",
        ]
        read_only_fields = ["completed_at", "position", "status"]
        validators = []  # DRF would make "task" required; validate() checks for duplicates instead

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance:
            attrs.pop("plan", None)
            attrs.pop("task", None)
        elif attrs.get("task"):
            attrs.setdefault("title", attrs["task"].title)
        elif not attrs.get("title"):
            raise serializers.ValidationError({"title": "Enter a title or choose a task."})
        plan = self.instance.plan if self.instance else attrs["plan"]
        if attrs.get("section") and attrs["section"].plan_id != plan.id:
            raise serializers.ValidationError({"section": "This section belongs to another plan."})
        if attrs.get("task") and plan.items.filter(task=attrs["task"]).exists():
            raise serializers.ValidationError({"task": "This task is already in the plan."})
        return attrs

    def create(self, validated_data):
        return super().create({**validated_data, "position": services.next_position(validated_data["plan"].items)})


class PerformanceSerializer(serializers.Serializer):
    planned = serializers.IntegerField()
    done = serializers.IntegerField()
    missed = serializers.IntegerField()
    moved = serializers.IntegerField()
    open = serializers.IntegerField()
    rate = serializers.IntegerField(allow_null=True)


class PlanSerializer(serializers.ModelSerializer):
    sections = PlanSectionSerializer(many=True, read_only=True)
    items = PlanItemSerializer(many=True, read_only=True)
    performance = serializers.SerializerMethodField()

    class Meta:
        model = Plan
        fields = ["id", "kind", "date", "sections", "items", "performance", "reviewed_at", "review_note", "rating"]
        read_only_fields = ["reviewed_at", "review_note", "rating"]
        validators = []  # creating an existing plan returns it

    def get_performance(self, plan) -> PerformanceSerializer:
        return PerformanceSerializer(services.performance(plan)).data


class ReviewSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True)
    rating = serializers.IntegerField(min_value=1, max_value=5, required=False, allow_null=True)
    close_open_items = serializers.BooleanField(default=True, help_text="Mark what is still open as missed.")


class ItemStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["planned", "done", "missed"])


class MoveItemSerializer(serializers.Serializer):
    date = serializers.DateField(required=False, allow_null=True, help_text="Defaults to the next day or week.")


class ReorderSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.UUIDField(), max_length=200)


class TemplateNameSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)


class ApplyTemplateSerializer(serializers.Serializer):
    template = OwnedRelatedField(queryset=PlanTemplate.objects.all())


class SectionSuggestionSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()


class TemplateSectionSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=40, allow_blank=True, default="")
    title = serializers.CharField(max_length=80)
    content = serializers.CharField(allow_blank=True, default="")
    start_time = serializers.TimeField(allow_null=True, default=None, format="%H:%M")
    end_time = serializers.TimeField(allow_null=True, default=None, format="%H:%M")


class TemplateItemSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    start_time = serializers.TimeField(allow_null=True, default=None, format="%H:%M")
    end_time = serializers.TimeField(allow_null=True, default=None, format="%H:%M")
    priority = serializers.ChoiceField(choices=Priority.choices, default=Priority.MEDIUM)


class PlanTemplateSerializer(serializers.ModelSerializer):
    sections = TemplateSectionSerializer(many=True, required=False)
    items = TemplateItemSerializer(many=True, required=False)

    class Meta:
        model = PlanTemplate
        exclude = ["user"]

    def validate(self, attrs):
        for name, child in (("sections", TemplateSectionSerializer), ("items", TemplateItemSerializer)):
            if name in attrs:  # store JSON-safe values
                attrs[name] = [dict(row) for row in child(attrs[name], many=True).data]
        return attrs

    def create(self, validated_data):
        return PlanTemplate.objects.create(**validated_data)

    def update(self, instance, validated_data):
        for name, value in validated_data.items():
            setattr(instance, name, value)
        instance.save()
        return instance

    def validate_name(self, value):
        others = PlanTemplate.objects.filter(user=self.context["request"].user, name=value)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise serializers.ValidationError("A template with this name exists.")
        return value
