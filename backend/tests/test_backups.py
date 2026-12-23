from datetime import timedelta

import pytest
from django.utils import timezone

from apps.backups.models import Backup
from apps.backups.services import apply_retention, create_backup, file_path
from apps.backups.tasks import run_backup
from apps.notifications.models import Notification


@pytest.fixture
def fake_dump(monkeypatch):
    def tool(*command):
        for argument in command:
            if argument.startswith("--file="):
                with open(argument.removeprefix("--file="), "wb") as stream:
                    stream.write(b"PGDMP")
        return ""

    monkeypatch.setattr("apps.backups.services.run_tool", tool)


def test_backup_is_recorded_and_announced(user, fake_dump, settings):
    run_backup()
    backup = Backup.objects.get()
    assert backup.status == "completed" and len(backup.sha256) == 64 and file_path(backup).exists()
    message = Notification.objects.get()
    assert backup.filename in message.body and "only on this server" in message.body


def test_failure_is_recorded_and_announced(user, monkeypatch):
    from apps.backups.services import BackupError

    def broken(*command):
        raise BackupError("connection refused")

    monkeypatch.setattr("apps.backups.services.run_tool", broken)
    run_backup()
    assert Backup.objects.get().status == "failed"
    assert "connection refused" in Notification.objects.get().body


def test_offsite_failure_keeps_the_local_copy(db, fake_dump, settings, monkeypatch):
    settings.BACKUP_S3 = {**settings.BACKUP_S3, "bucket": "b"}

    def broken(path):
        raise RuntimeError("no route")

    monkeypatch.setattr("apps.backups.services.upload_offsite", broken)
    backup = create_backup()
    assert (backup.status, backup.offsite) == ("completed", "failed") and "no route" in backup.error


def test_retention_keeps_the_newest(db, fake_dump, settings):
    settings.BACKUP_RETENTION_DAYS, settings.BACKUP_MIN_KEEP = 7, 2
    backups = [create_backup() for _ in range(4)]
    for age, backup in enumerate(backups):
        Backup.objects.filter(pk=backup.pk).update(created_at=timezone.now() - timedelta(days=30 + age))
    assert apply_retention() == 2
    assert [file_path(b).exists() for b in backups] == [True, True, False, False]
    assert Backup.objects.count() == 4  # the log stays


def test_only_the_owner_sees_backups(api, other_user):
    from rest_framework.test import APIClient

    assert api.get("/api/v1/backups/").status_code == 200
    guest = APIClient()
    guest.force_authenticate(other_user)
    assert guest.get("/api/v1/backups/").status_code == 403


def test_records_match_the_files_after_a_restore(db, fake_dump, settings):
    from apps.backups.services import reconcile

    restored, vanished, orphan = (create_backup() for _ in range(3))
    Backup.objects.filter(pk=restored.pk).update(status="running", size=None, sha256="", finished_at=None)
    file_path(vanished).unlink()
    Backup.objects.filter(pk=orphan.pk).delete()
    reconcile()
    restored.refresh_from_db()
    vanished.refresh_from_db()
    assert restored.status == "completed" and len(restored.sha256) == 64
    assert vanished.file_deleted_at is not None
    assert Backup.objects.get(filename=orphan.filename).status == "completed"


def test_an_interrupted_backup_does_not_block_the_next(api, fake_dump):
    stuck = Backup.objects.create(filename="stuck.dump")
    assert api.post("/api/v1/backups/run/").status_code == 409
    Backup.objects.filter(pk=stuck.pk).update(created_at=timezone.now() - timedelta(hours=2))
    assert api.post("/api/v1/backups/run/").status_code == 202
    stuck.refresh_from_db()
    assert stuck.status == "failed"
