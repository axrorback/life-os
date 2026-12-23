from django.conf import settings
from django.db import models

from apps.core.models import BaseModel, OwnedModel


class GitHubProfile(BaseModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="github_profile")
    login = models.CharField(max_length=60)
    name = models.CharField(max_length=255, blank=True)
    bio = models.TextField(blank=True)
    avatar_url = models.URLField(max_length=500, blank=True)
    html_url = models.URLField(max_length=500)
    followers = models.PositiveIntegerField(default=0)
    following = models.PositiveIntegerField(default=0)
    public_repos = models.PositiveIntegerField(default=0)
    account_created_at = models.DateTimeField()


class Repository(OwnedModel):
    github_id = models.BigIntegerField()
    full_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    html_url = models.URLField(max_length=500)
    language = models.CharField(max_length=60, blank=True)
    is_private = models.BooleanField(default=False)
    is_fork = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    stars = models.PositiveIntegerField(default=0)
    forks = models.PositiveIntegerField(default=0)
    open_issues = models.PositiveIntegerField(default=0)
    pushed_at = models.DateTimeField(null=True, blank=True)
    commits_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = [models.F("pushed_at").desc(nulls_last=True)]
        verbose_name_plural = "repositories"
        constraints = [models.UniqueConstraint(fields=["user", "github_id"], name="uniq_repository")]


class Commit(BaseModel):
    repository = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="commits")
    sha = models.CharField(max_length=64)
    message = models.TextField()
    html_url = models.URLField(max_length=500)
    authored_at = models.DateTimeField()

    class Meta:
        ordering = ["-authored_at"]
        constraints = [models.UniqueConstraint(fields=["repository", "sha"], name="uniq_commit")]
        indexes = [models.Index(fields=["-authored_at"])]


class WorkItem(OwnedModel):
    """A pull request or issue opened by the user, in any repository."""

    class Kind(models.TextChoices):
        PULL_REQUEST = "pull_request"
        ISSUE = "issue"

    class State(models.TextChoices):
        OPEN = "open"
        CLOSED = "closed"
        MERGED = "merged"

    kind = models.CharField(max_length=12, choices=Kind)
    node_id = models.CharField(max_length=120)
    repository_name = models.CharField(max_length=200)
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=500)
    html_url = models.URLField(max_length=500)
    state = models.CharField(max_length=6, choices=State)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    remote_updated_at = models.DateTimeField()

    class Meta:
        ordering = ["-opened_at"]
        constraints = [models.UniqueConstraint(fields=["user", "node_id"], name="uniq_work_item")]
        indexes = [models.Index(fields=["user", "kind", "-opened_at"])]


class ContributionDay(OwnedModel):
    """One square of GitHub's contribution calendar, exactly as GitHub reports it."""

    date = models.DateField()
    count = models.PositiveIntegerField()
    level = models.PositiveSmallIntegerField(default=0, help_text="0 to 4, GitHub's own shading.")

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["user", "date"], name="uniq_contribution_day")]


class Star(OwnedModel):
    repository_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    html_url = models.URLField(max_length=500)
    language = models.CharField(max_length=60, blank=True)
    starred_at = models.DateTimeField()

    class Meta:
        ordering = ["-starred_at"]
        constraints = [models.UniqueConstraint(fields=["user", "repository_name"], name="uniq_star")]
