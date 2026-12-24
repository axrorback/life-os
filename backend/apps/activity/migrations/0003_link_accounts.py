"""Link synced activities to the account they came from."""

from itertools import batched

from django.db import migrations

PROVIDERS = {"github": "github", "google_calendar": "google", "gmail": "google", "email": "imap"}


def link(apps, schema_editor):
    Activity = apps.get_model("activity", "Activity")
    Connection = apps.get_model("integrations", "Connection")
    through = Activity.connections.through
    for source, provider in PROVIDERS.items():
        # Until now there was at most one account per person and provider.
        for connection in Connection.objects.filter(provider=provider):
            rows = Activity.objects.filter(user_id=connection.user_id, source=source, is_automatic=True)
            for keys in batched(rows.order_by().values_list("pk", flat=True), 5000):
                through.objects.bulk_create(through(activity_id=pk, connection_id=connection.pk) for pk in keys)


class Migration(migrations.Migration):
    dependencies = [("activity", "0002_accounts"), ("github", "0003_assign_accounts")]

    operations = [migrations.RunPython(link, migrations.RunPython.noop)]
