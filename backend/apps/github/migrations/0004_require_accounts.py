"""Part 3 of 3: every row has its account now, so the database can insist on it."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("github", "0003_assign_accounts"),
        ("integrations", "0002_accounts"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveField(
            model_name="repository",
            name="commits_synced_at",
        ),
        migrations.AlterField(
            model_name="contributionday",
            name="connection",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="integrations.connection",
            ),
        ),
        migrations.AlterField(
            model_name="githubprofile",
            name="connection",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="github_profile",
                to="integrations.connection",
            ),
        ),
        migrations.AlterField(
            model_name="workitem",
            name="connection",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="integrations.connection",
            ),
        ),
        migrations.AddIndex(
            model_name="contributionday",
            index=models.Index(fields=["user", "date"], name="github_cont_user_id_c03bfd_idx"),
        ),
        migrations.AddConstraint(
            model_name="contributionday",
            constraint=models.UniqueConstraint(fields=("connection", "date"), name="uniq_contribution_day"),
        ),
    ]
