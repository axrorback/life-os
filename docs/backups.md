# Backups

Every day at **12:00 Asia/Tashkent** a worker runs `pg_dump`, checks that the archive can be read, stores its size and SHA-256, deletes files past the retention time and reports the result in Telegram. "Back up now" in Settings → Backups, or `make backup`, does the same at once.

- Files: volume `mylifeos_backups`, names like `mylifeos-20260310-120000-123456.dump`, PostgreSQL custom format.
- Retention: `BACKUP_RETENTION_DAYS` (14). The newest `BACKUP_MIN_KEEP` (3) are never deleted.
- The database password reaches `pg_dump` through its environment only. It is in no script and no command line.

**What a backup does not contain:** files from the file manager (see below), PDF reports (create them again), `.env`, and `FIELD_ENCRYPTION_KEYS`. Store `.env` in a password manager. Without the old encryption key a restored database works, but GitHub, Google and email must be connected again.

## A copy off the server

**A backup on the same server does not protect you from losing the server.** Any S3 compatible storage works (Cloudflare R2, Backblaze B2, AWS S3, MinIO). Set in `.env`:

```
BACKUP_S3_BUCKET=my-backups
BACKUP_S3_ENDPOINT_URL=https://…      # leave empty for AWS
BACKUP_S3_REGION=auto
BACKUP_S3_ACCESS_KEY_ID=…
BACKUP_S3_SECRET_ACCESS_KEY=…
```

Then run `make up` and "Back up now". Use a key that may only read and write this bucket. Old copies there are deleted by the bucket's own lifecycle rule, not by MyLife OS, so a broken server cannot delete them by mistake. The dump is not encrypted by MyLife OS: keep the bucket private.

Without storage, download a backup regularly in Settings, or copy them: `docker compose cp django-api:/data/backups ./backups`.

## Saved files

The dump holds the list of your files, not the files. They are in the `uploads` volume. Copy them off the server yourself, for example every week:

```sh
docker compose exec -T django-api tar -C /data/uploads -cf - files > files-$(date +%F).tar
# on a new server, after the database is restored
docker compose exec -T django-api tar -C /data/uploads -xf - < files-2026-03-10.tar
```

## Restore

This **replaces the whole database**. The command first saves the current state as another backup.

```sh
# 1. Stop everything that writes
docker compose stop telegram-bot celery-worker celery-beat react-web
# 2. List the backups, then restore one
docker compose exec django-api python manage.py restore_backup
docker compose exec django-api python manage.py restore_backup mylifeos-20260310-120000-123456.dump
# 3. Start again
docker compose up -d
```

It runs in one transaction after the old tables are dropped, applies newer migrations and matches the backup list with the files. If it fails halfway, restore the safety backup that it printed.

| Case | Do |
|---|---|
| File is only in S3 | Add `--from-s3` |
| File is on your computer | `docker compose cp ./file.dump django-api:/data/backups/` first |
| Current database is broken, no safety backup possible | Add `--skip-safety-backup` |
| No questions, for scripts | Add `--yes` |

## A new server

1. Install Docker, clone the repository, and put your saved `.env` in place.
2. `docker compose up -d postgres redis django-api`
3. Copy the dump into the container or use `--from-s3`, then restore as above.
4. `docker compose up -d`, sign in and look at a few pages.

Try a restore on another computer once in a while. A backup nobody has restored is only a hope.
