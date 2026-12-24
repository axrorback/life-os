# API

Base address: `/api/v1/`. Interactive documentation: `/api/docs/` (Swagger) and `/api/redoc/`. The complete schema with every field is [openapi.yml](openapi.yml), generated from the code; CI fails when it is out of date.

## Authentication

| Client | How |
|---|---|
| Web | `POST accounts/auth/login/` returns an access token for `Authorization: Bearer …` and sets the refresh cookie. `POST accounts/auth/refresh/` renews both and needs `X-Requested-With: mylifeos` |
| Telegram Mini App | `POST accounts/auth/telegram-webapp/` with Telegram's signed `init_data` |
| Bot | `X-Bot-Token` and `X-Telegram-User-Id` |
| Webhook and browser extension | `Authorization: Bearer mlo_…`, only at `integrations/incoming/` |

## Conventions

- Lists return `count`, `next`, `previous`, `results`. Use `page` and `page_size` (up to 200), `search` and `ordering`. History has no age limit.
- Periods: `period=today|yesterday|week|month|year`, or `start` and `end` as `YYYY-MM-DD`, both included.
- Errors: `{"error": {"code": "validation_error", "message": "…", "details": {"title": ["…"]}}}`.
- Limits per minute: 60 without sign-in, 600 per user, 10 sign-ins, 12 manual syncs or backups, 120 to the webhook address. All are in `.env`.

## Endpoints

`CRUD` means `GET` list, `POST`, and `GET`/`PATCH`/`DELETE` on `{id}/`.

| Path | Methods | Purpose |
|---|---|---|
| `accounts/me/` | GET, PATCH | Profile and timezone |
| `accounts/change-password/` | POST | Signs out other devices |
| `accounts/telegram/link-code/` | POST, DELETE | Create a one-time code; unlink |
| `accounts/telegram/link/` | POST | Bot only: redeem the code |
| `activity/` | CRUD | Timeline. Filters: source, type, project, category, tag, is_automatic, account |
| `projects/` | CRUD | Projects with progress |
| `projects/work/` | GET | What was worked on in a period |
| `projects/{id}/repositories/`, `…/{link_id}/` | POST, DELETE | Linked repositories |
| `projects/{id}/commits/` | GET | Latest commits of linked repositories |
| `projects/milestones/`, `projects/notes/` | CRUD | |
| `tasks/`, `tasks/recurring/` | CRUD | `bucket=today\|overdue\|upcoming\|someday`, `account` |
| `github/overview/` | GET | Totals, streak, best day, active repositories, and each account. All `github/` paths take `account` |
| `github/contributions/` | GET | Calendar |
| `github/commits/`, `repositories/`, `work-items/`, `stars/` | GET | Synced lists |
| `habits/`, `habits/goals/` | CRUD | Habits include streaks and rates |
| `habits/day/` | GET | Checklist of one day |
| `habits/{id}/log/`, `habits/{id}/entries/` | POST, GET | Record a day; history |
| `prayers/day/` | GET | Times and records of one day |
| `prayers/records/` | POST, DELETE | Confirm, mark missed, clear |
| `prayers/statistics/`, `prayers/streaks/` | GET | |
| `prayers/settings/` | GET, PATCH | Location, angles, corrections, manual times |
| `prayers/qazo/`, `prayers/qazo/balance/` | GET, POST, DELETE | |
| `planning/plans/` | GET, POST, DELETE | POST returns the plan of a date and creates it when needed |
| `planning/plans/{id}/…` | POST | `review`, `reorder-items`, `reorder-sections`, `apply-template`, `save-as-template` |
| `planning/items/`, `sections/`, `templates/` | CRUD | Items also have `status/` and `move/` |
| `analytics/dashboard/`, `timeseries/`, `distribution/`, `streaks/`, `daily-summaries/` | GET | |
| `reports/` | GET, POST, DELETE | Also `{id}/download/`, `{id}/retry/`, `schedule/` |
| `integrations/providers/` | GET | Services, permissions, connected accounts |
| `integrations/{provider}/authorize/`, `callback/` | POST | OAuth |
| `integrations/imap/connect/`, `{provider}/connect/` | POST | Add a mailbox; add an account with a token |
| `integrations/{provider}/keys/` | POST | Create a webhook or extension key, shown once |
| `integrations/incoming/` | POST | Webhook: add one activity or a list |
| `integrations/connections/` | GET, PATCH, DELETE | `{id}/sync/` and `sync-all/` start syncs; `{id}/renew-key/`; `{id}/task-lists/` (GET, PATCH); `?delete_data=true` also deletes what was collected |
| `integrations/sync-runs/`, `integrations/imports/` | GET, POST imports | |
| `notifications/preferences/` | GET, PATCH | |
| `notifications/messages/`, `messages/unread/`, `messages/mark-read/`, `test/` | GET, POST | |
| `files/` | CRUD | POST is a multipart upload. Filters: kind, status, source, folder, folder__isnull |
| `files/folders/` | CRUD | Deleting a folder keeps its files |
| `files/{id}/download/`, `files/{id}/retry/` | GET, POST | |
| `files/bulk-move/`, `files/bulk-delete/`, `files/summary/` | POST, POST, GET | |
| `files/telegram/` | POST | Save a file by its Telegram id; a worker fetches it |
| `files/content/{token}/` | GET | The file behind a signed link. No sign-in, supports `Range` |
| `backups/`, `backups/run/`, `backups/{id}/download/`, `backups/configuration/` | GET, POST | Owner only, not for the bot |
| `audit/logs/` | GET | |
| `system/status/` | GET | Running time of every service |
| `system/task-runs/` | GET | Background jobs and their errors |
| `system/heartbeat/` | POST | Bot only |

`GET /api/health/` answers without sign-in and checks the database.
