from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.backups.models import Backup
from apps.backups.services import BackupError, create_backup, directory, download_offsite, reconcile, restore


class Command(BaseCommand):
    help = "Replace the database with a backup. Stop the bot, worker and beat first (docs/backups.md)."

    def add_arguments(self, parser):
        parser.add_argument("filename", nargs="?", help="Name inside the backup directory. Omit to list them.")
        parser.add_argument("--from-s3", action="store_true", help="Download the file from off-server storage first.")
        parser.add_argument("--yes", action="store_true", help="Do not ask for confirmation.")
        parser.add_argument("--skip-safety-backup", action="store_true", help="For a database that is already broken.")

    def handle(self, *args, filename, from_s3, yes, skip_safety_backup, **options):
        if not filename:
            for path in sorted(directory().glob("*.dump"), reverse=True):
                self.stdout.write(f"{path.name}  {path.stat().st_size} bytes")
            return
        path = download_offsite(filename) if from_s3 else directory() / Path(filename).name
        if not path.exists():
            raise CommandError(f"{path} does not exist.")
        if not yes and input(f"Replace ALL current data with {path.name}? Type 'restore': ") != "restore":
            raise CommandError("Cancelled.")
        if not skip_safety_backup:
            safety = create_backup(Backup.Trigger.PRE_RESTORE)
            if safety.status != Backup.Status.COMPLETED:
                raise CommandError(f"The safety backup failed, so nothing was changed: {safety.error}")
            self.stdout.write(f"Current data saved as {safety.filename}")
        try:
            restore(path)
        except BackupError as exc:
            raise CommandError(f"Restore failed: {exc}") from exc
        call_command("migrate", interactive=False)  # the backup may come from an older version
        reconcile()
        self.stdout.write(self.style.SUCCESS("Restored."))
