# Architecture

## System

```mermaid
flowchart LR
  user([You]) --> tls[TLS proxy on the host]
  tls --> web["react-web (nginx)"]
  user --> tg[Telegram]
  tg -->|webhook| tls
  bot -->|polling| tg
  subgraph docker [Docker network]
    web -->|/api, /static| api[django-api]
    web -->|/telegram/webhook| bot[telegram-bot]
    bot -->|REST, service token| api
    api --> pg[(PostgreSQL)]
    api --> redis[(Redis)]
    beat[celery-beat] --> redis
    redis --> worker[celery-worker]
    worker --> pg
    bot -.->|conversation state| redis
  end
  worker --> ext[GitHub, Google, IMAP, WakaTime, Notion]
  worker -->|notifications| tg
  tg -->|files shared with /save| worker
  worker -.->|optional copy| s3[(S3 storage)]
```

The Django API is the single source of truth. The dashboard and the bot hold no business rules: a habit completed in Telegram and one completed on the web go through the same service function and give the same streak.

## Data

Every personal row belongs to a user, directly or through its parent. Primary keys are UUIDs.

```mermaid
erDiagram
  User ||--o| TelegramAccount : links
  User ||--o{ TelegramLinkCode : requests
  User ||--o{ Connection : authorises
  User ||--o{ OAuthState : starts
  Connection ||--o{ SyncRun : logs
  Connection }o--o{ Activity : reports
  Connection ||--o{ TaskLink : imports
  TaskLink |o--o| Task : "copied to"
  User ||--o{ ImportBatch : uploads
  User ||--o{ Activity : records
  Project |o--o{ Activity : groups
  User ||--o{ Project : owns
  Project ||--o{ ProjectRepository : links
  Project ||--o{ Milestone : has
  Project ||--o{ ProjectNote : has
  User ||--o{ Task : owns
  Project |o--o{ Task : groups
  RecurringTask |o--o{ Task : generates
  Connection ||--o| GitHubProfile : has
  Connection }o--o{ Repository : "can see"
  User ||--o{ Repository : syncs
  Repository ||--o{ Commit : contains
  User ||--o{ WorkItem : "issues and pull requests"
  Connection ||--o{ ContributionDay : counts
  User ||--o{ Star : stars
  User ||--o{ Habit : tracks
  Habit ||--o{ HabitEntry : "one per day"
  User ||--o{ Goal : sets
  User ||--o| PrayerSettings : configures
  User ||--o{ PrayerRecord : "one per prayer and day"
  PrayerRecord |o--o| QazoEntry : "missed adds"
  User ||--o{ QazoEntry : owes
  User ||--o{ Plan : "one per day or week"
  Plan ||--o{ PlanSection : has
  Plan ||--o{ PlanItem : has
  PlanSection |o--o{ PlanItem : groups
  Task |o--o{ PlanItem : "planned as"
  User ||--o{ PlanTemplate : saves
  User ||--o{ Folder : has
  User ||--o{ File : stores
  Folder |o--o{ File : groups
  User ||--o{ DailySnapshot : "one per day"
  User ||--o{ Report : requests
  User ||--o| ReportSchedule : configures
  User ||--o| NotificationPreference : configures
  User ||--o{ Notification : receives
  User |o--o{ AuditLog : causes
```

`Backup`, `ServiceRun` and `TaskRun` describe the server and belong to nobody. Rules that must never break are database constraints: one entry per habit and day, one record per prayer and day, unique external ids for synced data, one plan per period.

## Django apps

| App | Owns | API prefix |
|---|---|---|
| `core` | Base models, encrypted fields, date ranges, streak calculation, error format | |
| `accounts` | User, sign-in, sessions, Telegram link | `/api/v1/accounts/` |
| `integrations` | Connections, OAuth, sync runs, Takeout import. One file per service in `providers/` | `/api/v1/integrations/` |
| `activity` | The timeline | `/api/v1/activity/` |
| `projects` | Projects, repositories, milestones, notes | `/api/v1/projects/` |
| `github` | Synced GitHub data and its statistics | `/api/v1/github/` |
| `tasks` | Tasks and recurring rules | `/api/v1/tasks/` |
| `habits` | Habits, entries, goals | `/api/v1/habits/` |
| `prayers` | Prayer times, records, qazo | `/api/v1/prayers/` |
| `planning` | Plans, sections, items, templates, reviews | `/api/v1/planning/` |
| `analytics` | Dashboard numbers, trends, daily summaries | `/api/v1/analytics/` |
| `reports` | PDF reports and their schedule | `/api/v1/reports/` |
| `notifications` | Preferences, delivery, retries | `/api/v1/notifications/` |
| `backups` | Database backups | `/api/v1/backups/` |
| `files` | File manager, files saved with the bot | `/api/v1/files/` |
| `audit` | Log of important actions | `/api/v1/audit/` |
| `system` | Uptime, service heartbeats, background job log | `/api/v1/system/` |

Inside an app, `models.py` holds data and constraints, `services.py` holds rules, `views.py` and `serializers.py` translate HTTP, and `tasks.py` holds thin Celery wrappers around services. Apps use each other's services, not each other's views.

## Decisions

**Uptime is stored, not guessed.** Each start of a service is a `ServiceRun` row with its own id, version, start time and last heartbeat. Running time is now minus the start of the newest run, "on this server for" is now minus the oldest run, and a service without a heartbeat for 150 seconds is offline. The row of the first start is never deleted. PostgreSQL and Redis report their own start time.

**The bot authenticates as a service for a linked person.** It sends a service token plus the Telegram user id, and the API maps that to a linked account. The bot never stores passwords or JWTs. Account-level actions (password, connections, imports, backups) refuse the bot, so a leaked bot token cannot change them.

**Refresh tokens stay out of JavaScript.** The access token lives in memory for 15 minutes. The refresh token is an HttpOnly, SameSite=Strict cookie, single use, and needs a custom header. A script injection cannot steal a lasting session.

**OAuth state is bound to the user.** The state is random, stored as a hash, expires, works once, and is checked against the signed-in user. PKCE is used as well. Provider tokens are encrypted with Fernet; the first key in `FIELD_ENCRYPTION_KEYS` encrypts and all of them decrypt, so keys can be rotated.

**One connection is one account.** A provider can be connected any number of times. What several accounts can see (activities, repositories, commits, stars) is one row with many connections, so totals never count it twice. What GitHub reports per account (profile, contribution calendar) belongs to one connection and is added up when shown. Disconnecting keeps the row without its credentials, so the history still has an owner.

**Imported tasks are copies.** They flow one way and the newer change wins. When you delete one here, its `TaskLink` stays without a task, which is how the next sync knows not to bring it back.

**Webhook keys can only write activities.** They are stored as a hash, work at one address, and are never accepted in a URL.

**No public registration.** The owner is created from `.env`. The data model supports several users, so opening it later needs an invitation flow and nothing else.

**Dates belong to the user.** Instants are stored in UTC. "Today", streaks and reports use the user's timezone.

**Streaks never mix.** Habits, each of the five prayers and GitHub have separate streaks. The GitHub streak comes only from GitHub's contribution calendar. A day that is not over yet does not break a streak.

**Prayers are only what you confirm.** Nothing marks a prayer as completed. Marking one as missed adds one qazo; correcting the record removes it again.

**Prayer times are calculated on the server** from the sun's position, so no outside service learns your location. Defaults: Tashkent, 15° angles, Hanafi asr. Timetables from local authorities can differ by some minutes, so each time has a correction, and times can be entered by hand.

**Time spent is only what was recorded.** An activity without a measured duration shows none. Calendar events have a real start and end, and those count.

**Productivity is a plain average** of the completion rates that exist for a day: due tasks, habits and planned items. Prayers and GitHub are left out on purpose. Without data the value is empty, not 0%.

**Daily summaries are frozen copies.** Trends are always calculated from the original rows, so late corrections show up. The summary keeps what the day looked like when it closed.

**Files are never public.** They are on a volume that no web server serves. A page gets signed links that expire within two hours, because `<img>` and `<video>` cannot send a token. Only pictures, video, audio and PDF open in the browser; HTML and SVG are always downloads, because they could run scripts as the dashboard.

**A worker fetches files from Telegram, not the bot.** The bot passes on the file id. A long video therefore does not depend on one process staying up, a failure is visible and can be repeated, and the worker edits the bot's message with the result.

**Reports and syncs never run inside a request.** A Celery worker makes them, and state is in PostgreSQL, so a lost queue message is found and repeated.

**One request format for errors.** `{"error": {"code", "message", "details"}}` everywhere, which lets the bot and the web app show the same text.
