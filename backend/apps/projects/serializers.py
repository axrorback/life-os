from rest_framework import serializers

from apps.core.api import OwnedRelatedField

from . import services
from .models import Milestone, Project, ProjectNote, ProjectRepository


class ProjectRepositorySerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = ProjectRepository
        fields = ["id", "full_name", "url"]

    def get_url(self, link) -> str:
        return f"https://github.com/{link.full_name}"


class ProjectSerializer(serializers.ModelSerializer):
    technologies = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=30)
    repositories = ProjectRepositorySerializer(many=True, read_only=True)
    progress = serializers.SerializerMethodField()
    is_inactive = serializers.SerializerMethodField()
    tasks_total = serializers.IntegerField(read_only=True)
    tasks_done = serializers.IntegerField(read_only=True)
    milestones_total = serializers.IntegerField(read_only=True)
    milestones_done = serializers.IntegerField(read_only=True)
    last_activity_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = Project
        exclude = ["user"]
        read_only_fields = ["completed_at"]

    def get_progress(self, project) -> int | None:
        return services.progress(project)

    def get_is_inactive(self, project) -> bool:
        return services.is_inactive(project)

    def validate_name(self, value):
        others = Project.objects.filter(user=self.context["request"].user, name__iexact=value)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise serializers.ValidationError("You already have a project with this name.")
        return value

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        target = attrs.get("target_date", getattr(self.instance, "target_date", None))
        if start and target and target < start:
            raise serializers.ValidationError({"target_date": "The target date is before the start date."})
        return attrs

    def update(self, instance, validated_data):
        if "status" in validated_data:
            services.set_status(instance, validated_data.pop("status"))
        return super().update(instance, validated_data)


class ProjectChildSerializer(serializers.ModelSerializer):
    project = OwnedRelatedField(queryset=Project.objects.all())


class MilestoneSerializer(ProjectChildSerializer):
    class Meta:
        model = Milestone
        fields = "__all__"


class ProjectNoteSerializer(ProjectChildSerializer):
    class Meta:
        model = ProjectNote
        fields = "__all__"


class LinkRepositorySerializer(serializers.Serializer):
    repository = serializers.CharField(max_length=300, help_text="owner/name or a github.com URL")


class ProjectWorkSerializer(serializers.Serializer):
    project_id = serializers.UUIDField()
    name = serializers.CharField()
    activities = serializers.IntegerField()
    commits = serializers.IntegerField()
    tasks_completed = serializers.IntegerField()
    tracked_seconds = serializers.IntegerField(allow_null=True)
