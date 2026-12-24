"""Part 2 of 3: everything synced so far belongs to the one account that was connected.

Data whose account was already disconnected gets a disconnected account of its own. It carries the
login only, and connecting that login again picks it up (see integrations.services).
"""

from itertools import batched

from django.db import migrations


def assign(apps, schema_editor):
    Connection = apps.get_model("integrations", "Connection")
    Profile, Repository, Commit, WorkItem, Day, Star, Access = (
        apps.get_model("github", name)
        for name in (
            "GitHubProfile",
            "Repository",
            "Commit",
            "WorkItem",
            "ContributionDay",
            "Star",
            "RepositoryAccess",
        )
    )
    owners = set()
    for model in (Profile, Repository, WorkItem, Day, Star):
        owners |= set(model.objects.order_by().values_list("user_id", flat=True).distinct())
    for user_id in owners:
        connection = Connection.objects.filter(user_id=user_id, provider="github").first()
        if connection is None:
            profile = Profile.objects.filter(user_id=user_id).first()
            connection = Connection.objects.create(
                user_id=user_id,
                provider="github",
                status="disconnected",
                account_id="",
                account_name=profile.login if profile else "Earlier account",
                account_url=profile.html_url if profile else "",
            )
        for model in (Profile, WorkItem, Day):
            model.objects.filter(user_id=user_id).update(connection=connection)
        Access.objects.bulk_create(
            Access(connection=connection, repository_id=pk, commits_synced_at=synced_at)
            for pk, synced_at in Repository.objects.filter(user_id=user_id).values_list("pk", "commits_synced_at")
        )
        for model, rows in (
            (Commit, Commit.objects.filter(repository__user_id=user_id)),
            (Star, Star.objects.filter(user_id=user_id)),
        ):
            through = model.connections.through
            column = f"{model._meta.model_name}_id"
            for keys in batched(rows.order_by().values_list("pk", flat=True), 5000):
                through.objects.bulk_create(through(connection_id=connection.pk, **{column: pk}) for pk in keys)


class Migration(migrations.Migration):
    dependencies = [("github", "0002_accounts")]

    operations = [migrations.RunPython(assign, migrations.RunPython.noop)]
