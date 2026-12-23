from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("activity", "0001_initial"),
        ("integrations", "0002_accounts"),
    ]

    operations = [
        migrations.AddField(
            model_name="activity",
            name="connections",
            field=models.ManyToManyField(
                blank=True,
                help_text="Every account that reported it. A meeting or commit seen by two accounts is one activity.",
                related_name="+",
                to="integrations.connection",
            ),
        ),
        migrations.AlterField(
            model_name="activity",
            name="source",
            field=models.CharField(
                choices=[
                    ("manual", "Manual"),
                    ("github", "GitHub"),
                    ("google_calendar", "Google Calendar"),
                    ("gmail", "Gmail"),
                    ("email", "Email (IMAP)"),
                    ("google_search", "Google Search import"),
                    ("browser", "Browser history import"),
                    ("browser_extension", "Browser extension"),
                    ("wakatime", "WakaTime"),
                    ("notion", "Notion"),
                    ("webhook", "Webhook"),
                    ("task", "Tasks"),
                    ("habit", "Habits"),
                    ("project", "Projects"),
                    ("telegram", "Telegram bot"),
                ],
                default="manual",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="activity",
            name="type",
            field=models.CharField(
                choices=[
                    ("general", "General"),
                    ("work", "Work"),
                    ("study", "Study"),
                    ("meeting", "Meeting"),
                    ("commit", "Commit"),
                    ("pull_request", "Pull Request"),
                    ("issue", "Issue"),
                    ("email", "Email"),
                    ("search", "Search"),
                    ("page_visit", "Page Visit"),
                    ("coding", "Coding"),
                    ("document", "Document"),
                    ("task", "Task"),
                    ("habit", "Habit"),
                    ("note", "Note"),
                ],
                default="general",
                max_length=20,
            ),
        ),
    ]
