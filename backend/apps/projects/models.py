from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator
from django.db import models

from apps.core.models import BaseModel, OwnedModel


class Project(OwnedModel):
    class Status(models.TextChoices):
        IDEA = "idea"
        ACTIVE = "active"
        PAUSED = "paused"
        COMPLETED = "completed"
        ARCHIVED = "archived"

    class ProgressMode(models.TextChoices):
        AUTO = "auto", "From tasks and milestones"
        MANUAL = "manual", "Entered by hand"

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.ACTIVE)
    category = models.CharField(max_length=60, blank=True)
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    technologies = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    progress_mode = models.CharField(max_length=6, choices=ProgressMode, default=ProgressMode.AUTO)
    manual_progress = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("user", models.functions.Lower("name"), name="uniq_project_name"),
            models.CheckConstraint(condition=models.Q(manual_progress__lte=100), name="project_progress_lte_100"),
        ]

    def __str__(self):
        return self.name


class ProjectRepository(BaseModel):
    """A GitHub repository linked to a project. Matching is by full name, so a link can be made
    before GitHub is connected and starts working after the first sync."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="repositories")
    full_name = models.CharField(max_length=200)

    class Meta:
        ordering = ["full_name"]
        constraints = [
            models.UniqueConstraint("project", models.functions.Lower("full_name"), name="uniq_project_repo")
        ]

    def __str__(self):
        return self.full_name


class Milestone(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = [models.F("due_date").asc(nulls_last=True), "created_at"]

    def __str__(self):
        return self.title


class ProjectNote(BaseModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="notes")
    body = models.TextField()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.body[:60]
