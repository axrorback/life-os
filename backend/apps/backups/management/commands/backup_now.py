from django.core.management.base import BaseCommand, CommandError

from apps.backups.models import Backup
from apps.backups.services import create_backup


class Command(BaseCommand):
    help = "Create a database backup right now."

    def handle(self, *args, **options):
        backup = create_backup(Backup.Trigger.MANUAL)
        if backup.status != Backup.Status.COMPLETED:
            raise CommandError(backup.error)
        self.stdout.write(f"{backup.filename} ({backup.size} bytes, off-server copy: {backup.offsite})")
