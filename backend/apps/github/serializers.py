from rest_framework import serializers

from apps.habits.serializers import StreakSerializer
from apps.integrations.models import Connection

from .models import Commit, GitHubProfile, Repository, Star, WorkItem


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = GitHubProfile
        exclude = ["id", "user", "connection", "created_at", "updated_at"]


class RepositorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Repository
        exclude = ["user", "connections", "created_at", "updated_at", "github_id"]


class ActiveRepositorySerializer(serializers.ModelSerializer):
    recent_commits = serializers.IntegerField()
    last_commit_at = serializers.DateTimeField()

    class Meta:
        model = Repository
        fields = ["id", "full_name", "html_url", "language", "recent_commits", "last_commit_at"]


class CommitSerializer(serializers.ModelSerializer):
    repository_name = serializers.CharField(source="repository.full_name", read_only=True)

    class Meta:
        model = Commit
        fields = ["id", "sha", "message", "html_url", "authored_at", "repository", "repository_name"]


class WorkItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkItem
        exclude = ["user", "connection", "node_id", "created_at", "updated_at"]


class StarSerializer(serializers.ModelSerializer):
    class Meta:
        model = Star
        exclude = ["user", "connections", "created_at", "updated_at"]


class ContributionDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    count = serializers.IntegerField(source="total")
    level = serializers.IntegerField(source="shade", help_text="0 to 4, GitHub's own shading.")


class WeekdaySerializer(serializers.Serializer):
    weekday = serializers.CharField()
    count = serializers.IntegerField()


class BestDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    count = serializers.IntegerField()


class TotalsSerializer(serializers.Serializer):
    contributions_today = serializers.IntegerField()
    contributions_week = serializers.IntegerField()
    contributions_month = serializers.IntegerField()
    contributions_year = serializers.IntegerField()
    contributions_total = serializers.IntegerField()
    streak = StreakSerializer()


class AccountSummarySerializer(TotalsSerializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    status = serializers.ChoiceField(choices=Connection.Status.choices)
    last_synced_at = serializers.DateTimeField(allow_null=True)
    profile = ProfileSerializer(allow_null=True)


class OverviewSerializer(TotalsSerializer):
    is_connected = serializers.BooleanField()
    last_synced_at = serializers.DateTimeField(allow_null=True)
    profile = ProfileSerializer(allow_null=True, help_text="Null while several accounts are shown together.")
    commits_today = serializers.IntegerField()
    best_day = BestDaySerializer(allow_null=True)
    weekdays = WeekdaySerializer(many=True)
    active_repositories = ActiveRepositorySerializer(many=True)
    open_pull_requests = serializers.IntegerField()
    open_issues = serializers.IntegerField()
    years = serializers.ListField(child=serializers.IntegerField())
    accounts = AccountSummarySerializer(many=True)
