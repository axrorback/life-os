from celery import shared_task

from apps.accounts.models import User
from apps.notifications.services import notify

from .models import Backup
from .services import apply_retention, close_interrupted, create_backup


def _size(size: int) -> str:
    return f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{size / 1024:.0f} KB"


@shared_task(name="backups.run")
def run_backup(trigger: str = Backup.Trigger.SCHEDULED):
    close_interrupted()
    backup = create_backup(trigger)
    if backup.status == Backup.Status.COMPLETED:
        apply_retention()
        title = "Database backup completed"
        offsite = {
            Backup.Offsite.UPLOADED: "Copied off the server.",
            Backup.Offsite.FAILED: "⚠️ The off-server copy failed, so this backup exists only on this server.",
            Backup.Offsite.DISABLED: "Stored only on this server. Set BACKUP_S3_* to keep a copy elsewhere.",
        }[backup.offsite]
        body = f"{backup.filename}\n{_size(backup.size)}\n{offsite}"
    else:
        title, body = "❌ Database backup failed", backup.error[:500]
    for owner in User.objects.filter(is_superuser=True, is_active=True):
        notify(owner, "backup", title, body, dedupe_key=f"backup:{backup.pk}")
