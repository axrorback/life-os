# Background jobs

Redis database 0 is the queue, 1 the Django cache, 2 the bot's conversations. Results live in PostgreSQL, not in Celery.

| Task | When (Asia/Tashkent) | What it does |
|---|---|---|
| `system.heartbeat` | Every minute | Proves that beat and a worker are alive |
| `notifications.dispatch_due` | Every minute | Morning, evening, review, habit and prayer messages |
| `notifications.retry_failed` | Every 5 minutes | Repeats failed deliveries, up to 5 attempts |
| `integrations.sync_due` | Every 5 minutes | Starts syncs whose interval has passed |
| `integrations.health_check` | Every 6 hours | Checks that stored access still works |
| `tasks.generate_recurring` | Every hour, :05 | Creates tasks from recurring rules |
| `analytics.snapshot_days` | Every hour, :15 | Saves the summary of finished days |
| `reports.generate_scheduled` | Every hour, :30 | Creates automatic reports that are due |
| `reports.recover_stuck` | Every 10 minutes | Queues reports whose worker died |
| `backups.run` | 12:00 | Database backup |
| `files.recover_stuck` | Every 10 minutes | Queues files whose worker died |
| `system.housekeeping` | 03:40 | Deletes old job logs and expired tokens |
| `integrations.run_sync`, `integrations.process_import`, `reports.generate`, `notifications.deliver`, `files.fetch`, `files.announce` | On demand | |

The schedule is in `backend/config/celery.py`. `DEFAULT_TIMEZONE` sets its timezone.

## Rules the jobs follow

- **Safe to repeat.** Messages are acknowledged after the work, so a crash means a second run. Synced rows have unique external ids, automatic reports are unique per period, and notifications have a key that allows each one once.
- **Hourly jobs check what is missing** and do not trust that yesterday's run happened. A server that was off catches up.
- **Errors are kept.** A failed sync writes its message to the sync run and the connection. A failed task has a row in Settings → Log. Three states are different on purpose: `succeeded`, `partial` (some data types failed) and `failed`.
- **Quotas.** A connection has one running sync at a time. Rate limits of a provider are respected and the sync continues later. Manual syncs are throttled.
