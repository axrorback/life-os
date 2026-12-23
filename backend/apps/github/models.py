from django.db import models

from apps.core.models import BaseModel, OwnedModel

CONNECTION = "integrations.Connection"


class GitHubProfile(OwnedModel):
    connection = models.OneToOneField(CONNECTION, on_delete=models.CASCADE, related_name="github_profile")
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
    connections = models.ManyToManyField(CONNECTION, through="RepositoryAccess", related_name="+")

    class Meta:
        ordering = [models.F("pushed_at").desc(nulls_last=True)]
        verbose_name_plural = "repositories"
        constraints = [models.UniqueConstraint(fields=["user", "github_id"], name="uniq_repository")]


class RepositoryAccess(models.Model):
    """An account that can see a repository. Each account's own commits are synced separately."""

    connection = models.ForeignKey(CONNECTION, on_delete=models.CASCADE, related_name="+")
    repository = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="access")
    commits_synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["connection", "repository"], name="uniq_repository_access")]


class Commit(BaseModel):
    repository = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="commits")
    sha = models.CharField(max_length=64)
    message = models.TextField()
    html_url = models.URLField(max_length=500)
    authored_at = models.DateTimeField()
    connections = models.ManyToManyField(CONNECTION, related_name="+")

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

    connection = models.ForeignKey(CONNECTION, on_delete=models.CASCADE, related_name="+")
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
    """One square of an account's contribution calendar, exactly as GitHub reports it."""

    connection = models.ForeignKey(CONNECTION, on_delete=models.CASCADE, related_name="+")
    date = models.DateField()
    count = models.PositiveIntegerField()
    level = models.PositiveSmallIntegerField(default=0, help_text="0 to 4, GitHub's own shading.")

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["connection", "date"], name="uniq_contribution_day")]
        indexes = [models.Index(fields=["user", "date"])]


class Star(OwnedModel):
    repository_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    html_url = models.URLField(max_length=500)
    language = models.CharField(max_length=60, blank=True)
    starred_at = models.DateTimeField()
    connections = models.ManyToManyField(CONNECTION, related_name="+")

    class Meta:
        ordering = ["-starred_at"]
        constraints = [models.UniqueConstraint(fields=["user", "repository_name"], name="uniq_star")]
