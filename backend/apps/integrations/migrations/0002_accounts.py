"""Any number of accounts per provider. Existing connections stay as they are."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("integrations", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="connection",
            name="label",
            field=models.CharField(blank=True, help_text='Your own name for it, such as "Work".', max_length=60),
        ),
        migrations.AlterField(
            model_name="connection",
            name="status",
            field=models.CharField(
                choices=[
                    ("connected", "Connected"),
                    ("error", "Last sync failed"),
                    ("needs_reauth", "Access was revoked or expired"),
                    ("disconnected", "Disconnected, history kept"),
                ],
                default="connected",
                max_length=12,
            ),
        ),
        migrations.AlterModelOptions(name="connection", options={"ordering": ["provider", "created_at"]}),
        migrations.RemoveConstraint(model_name="connection", name="uniq_connection_per_provider"),
        migrations.AddConstraint(
            model_name="connection",
            constraint=models.UniqueConstraint(
                fields=("user", "provider", "account_id"), name="uniq_connection_per_account"
            ),
        ),
        migrations.AddField(
            model_name="oauthstate",
            name="connection",
            field=models.ForeignKey(
                help_text="Set when renewing one account.",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to="integrations.connection",
            ),
        ),
        migrations.AddField(model_name="oauthstate", name="label", field=models.CharField(blank=True, max_length=60)),
    ]
