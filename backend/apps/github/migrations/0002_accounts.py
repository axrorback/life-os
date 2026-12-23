"""Several GitHub accounts per person, part 1 of 3: new columns and tables, still empty."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

CONNECTION = "integrations.connection"


def connection(field=models.ForeignKey, **options):
    return field(null=True, on_delete=django.db.models.deletion.CASCADE, related_name="+", to=CONNECTION, **options)


class Migration(migrations.Migration):
    dependencies = [
        ("github", "0001_initial"),
        ("integrations", "0002_accounts"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="githubprofile",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL
            ),
        ),
        migrations.AddField(
            model_name="githubprofile",
            name="connection",
            field=models.OneToOneField(
                null=True, on_delete=django.db.models.deletion.CASCADE, related_name="github_profile", to=CONNECTION
            ),
        ),
        migrations.CreateModel(
            name="RepositoryAccess",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("commits_synced_at", models.DateTimeField(blank=True, null=True)),
                (
                    "connection",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to=CONNECTION),
                ),
                (
                    "repository",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE, related_name="access", to="github.repository"
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("connection", "repository"), name="uniq_repository_access")
                ],
            },
        ),
        migrations.AddField(
            model_name="repository",
            name="connections",
            field=models.ManyToManyField(related_name="+", through="github.RepositoryAccess", to=CONNECTION),
        ),
        migrations.AddField(
            model_name="commit",
            name="connections",
            field=models.ManyToManyField(related_name="+", to=CONNECTION),
        ),
        migrations.AddField(
            model_name="star",
            name="connections",
            field=models.ManyToManyField(related_name="+", to=CONNECTION),
        ),
        migrations.AddField(model_name="workitem", name="connection", field=connection()),
        migrations.AddField(model_name="contributionday", name="connection", field=connection()),
        migrations.RemoveConstraint(model_name="contributionday", name="uniq_contribution_day"),
    ]
