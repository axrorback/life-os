"""pg_dump backups. The password reaches the PostgreSQL tools through the environment only."""

import hashlib
import logging
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone

from .models import Backup

logger = logging.getLogger(__name__)


class BackupError(Exception):
    pass


def directory() -> Path:
    path = Path(settings.BACKUPS_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def file_path(backup: Backup) -> Path:
    return directory() / backup.filename


def run_tool(*command: str) -> str:
    database = connection.settings_dict  # the live one, so tests use the test database
    env = {
        **os.environ,
        "PGHOST": database["HOST"],
        "PGPORT": str(database["PORT"]),
        "PGUSER": database["USER"],
        "PGPASSWORD": database["PASSWORD"],
        "PGDATABASE": database["NAME"],
    }
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=1500)  # noqa: S603
    except FileNotFoundError as exc:
        raise BackupError(f"{command[0]} is not installed.") from exc
    except subprocess.TimeoutExpired as exc:
        raise BackupError(f"{command[0]} took too long.") from exc
    if result.returncode:
        raise BackupError(result.stderr.strip()[-2000:] or f"{command[0]} failed.")
    return result.stdout


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def offsite_enabled() -> bool:
    return bool(settings.BACKUP_S3["bucket"])


def _s3():
    import boto3

    options = settings.BACKUP_S3
    return boto3.client(
        "s3",
        endpoint_url=options["endpoint_url"] or None,
        region_name=options["region"] or None,
        aws_access_key_id=options["access_key"],
        aws_secret_access_key=options["secret_key"],
    )


def upload_offsite(path: Path) -> None:
    _s3().upload_file(str(path), settings.BACKUP_S3["bucket"], settings.BACKUP_S3["prefix"] + path.name)


def download_offsite(filename: str) -> Path:
    path = directory() / Path(filename).name
    _s3().download_file(settings.BACKUP_S3["bucket"], settings.BACKUP_S3["prefix"] + path.name, str(path))
    return path


def create_backup(trigger: str = Backup.Trigger.SCHEDULED) -> Backup:
    """Dump, verify and optionally copy off the server. The outcome is always on the record."""
    now = timezone.localtime()
    backup = Backup.objects.create(filename=f"mylifeos-{now:%Y%m%d-%H%M%S-%f}.dump", trigger=trigger)
    path = file_path(backup)
    partial = path.with_suffix(".partial")
    try:
        # The custom format is compressed and lets pg_restore pick single tables.
        run_tool("pg_dump", "--format=custom", "--compress=9", "--no-owner", "--no-privileges", f"--file={partial}")
        run_tool("pg_restore", "--list", str(partial))  # proves the archive is readable
        partial.chmod(0o600)
        partial.replace(path)
        backup.size, backup.sha256 = path.stat().st_size, _sha256(path)
        backup.status = Backup.Status.COMPLETED
    except (BackupError, OSError) as exc:
        logger.error("Backup %s failed: %s", backup.filename, exc)
        partial.unlink(missing_ok=True)
        backup.status, backup.error = Backup.Status.FAILED, str(exc)
    else:
        if offsite_enabled():
            try:
                upload_offsite(path)
                backup.offsite = Backup.Offsite.UPLOADED
            except Exception as exc:  # boto3 raises many types; the local backup is still good
                logger.exception("Off-server copy of %s failed", backup.filename)
                backup.offsite, backup.error = Backup.Offsite.FAILED, f"Off-server copy failed: {exc}"[:2000]
    backup.finished_at = timezone.now()
    backup.save()
    return backup


def apply_retention() -> int:
    """Delete old local files, always keeping the newest few. Records stay as a log. Off-server
    copies follow the bucket's own lifecycle rules."""
    kept = Backup.objects.filter(status=Backup.Status.COMPLETED, file_deleted_at=None)
    newest = list(kept.values_list("pk", flat=True)[: settings.BACKUP_MIN_KEEP])
    limit = timezone.now() - timedelta(days=settings.BACKUP_RETENTION_DAYS)
    removed = 0
    for backup in kept.filter(created_at__lt=limit).exclude(pk__in=newest):
        file_path(backup).unlink(missing_ok=True)
        Backup.objects.filter(pk=backup.pk).update(file_deleted_at=timezone.now())
        removed += 1
    return removed


def close_interrupted() -> int:
    """A backup whose worker died would look as if it were running forever and block new ones."""
    return Backup.objects.filter(
        status=Backup.Status.RUNNING, created_at__lt=timezone.now() - timedelta(hours=1)
    ).update(status=Backup.Status.FAILED, error="Interrupted before it finished.", finished_at=timezone.now())


def reconcile() -> None:
    """Make the records match the files after a restore. The restored table is older than the
    directory, and it holds its own backup as still running, because pg_dump saw it that way."""
    files = {path.name: path for path in directory().glob("*.dump")}
    for backup in Backup.objects.filter(status__in=[Backup.Status.RUNNING, Backup.Status.COMPLETED]):
        path = files.pop(backup.filename, None)
        if path is None:
            if backup.status == Backup.Status.RUNNING:
                backup.status, backup.error = Backup.Status.FAILED, "Interrupted before it finished."
            backup.file_deleted_at = backup.file_deleted_at or timezone.now()
        else:
            backup.status, backup.size, backup.sha256 = Backup.Status.COMPLETED, path.stat().st_size, _sha256(path)
            backup.file_deleted_at = None
        backup.finished_at = backup.finished_at or timezone.now()
        backup.save()
    for path in files.values():
        made = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        backup, _ = Backup.objects.update_or_create(
            filename=path.name,
            defaults={
                "status": Backup.Status.COMPLETED,
                "size": path.stat().st_size,
                "sha256": _sha256(path),
                "finished_at": made,
            },
        )
        Backup.objects.filter(pk=backup.pk).update(created_at=made)


def restore(path: Path) -> None:
    """Replace the whole database with a backup. Verify first, then swap the schema."""
    run_tool("pg_restore", "--list", str(path))
    connection.close()
    run_tool(
        "psql",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE datname = current_database() AND pid <> pg_backend_pid() AND usename = current_user;",
        "-c",
        "DROP SCHEMA public CASCADE; CREATE SCHEMA public;",
    )
    run_tool(
        "pg_restore",
        "--no-owner",
        "--no-privileges",
        "--single-transaction",
        "--exit-on-error",
        f"--dbname={connection.settings_dict['NAME']}",
        str(path),
    )
