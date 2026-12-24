import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("mylifeos")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

# Times are in CELERY_TIMEZONE (Asia/Tashkent by default).
app.conf.beat_schedule = {
    "service-heartbeat": {"task": "system.heartbeat", "schedule": 60.0},
    "dispatch-reminders": {"task": "notifications.dispatch_due", "schedule": 60.0},
    "retry-notifications": {"task": "notifications.retry_failed", "schedule": 300.0},
    "sync-due-integrations": {"task": "integrations.sync_due", "schedule": 300.0},
    "integration-health": {"task": "integrations.health_check", "schedule": crontab(minute=20, hour="*/6")},
    "recurring-tasks": {"task": "tasks.generate_recurring", "schedule": crontab(minute=5)},
    "daily-snapshots": {"task": "analytics.snapshot_days", "schedule": crontab(minute=15)},
    "scheduled-reports": {"task": "reports.generate_scheduled", "schedule": crontab(minute=30)},
    "recover-stuck-reports": {"task": "reports.recover_stuck", "schedule": 600.0},
    "recover-stuck-files": {"task": "files.recover_stuck", "schedule": 600.0},
    "database-backup": {"task": "backups.run", "schedule": crontab(minute=0, hour=12)},
    "housekeeping": {"task": "system.housekeeping", "schedule": crontab(minute=40, hour=3)},
}
