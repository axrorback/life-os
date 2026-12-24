# MyLife OS

A self-hosted personal operating system: tasks, projects, planning, habits, prayers, files, GitHub, calendar, email, coding and browser activity in one place, with a web dashboard and a Telegram bot on the same API.

| Part | Technology |
|---|---|
| `backend/` | Django 6, Django REST Framework, Celery, PostgreSQL 17, Redis 8 |
| `frontend/` | React 19, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Recharts |
| `bot/` | Python 3.13, aiogram 3 |

## Start on your computer

You need Docker with Compose, and `openssl`.

```sh
make env-dev          # creates .env with random secrets and prints your first password
# set OWNER_EMAIL in .env
make up
```

Open http://localhost:5173 and sign in with `OWNER_EMAIL` and that password. The API documentation is at http://localhost:5173/api/docs/, and PostgreSQL is at `127.0.0.1:9999`.

## Put it on a server

```sh
make env-prod         # then set OWNER_EMAIL, PUBLIC_URL, DJANGO_ALLOWED_HOSTS and the bot token in .env
make up
```

[docs/deployment.md](docs/deployment.md) covers HTTPS, the bot, updates and a checklist. Read it before you open the site to the internet.

## Running time

**Settings → System** on the web and **/settings → Uptime details** in the bot show how long the bot has been running since its last start, how long ago it was first put on this server, and the same for every other service.

## Documentation

| Document | Contents |
|---|---|
| [architecture.md](docs/architecture.md) | System, ER diagram, Django apps, decisions and their reasons |
| [api.md](docs/api.md) | Endpoints, authentication, errors. Full schema: [openapi.yml](docs/openapi.yml) |
| [docker.md](docs/docker.md) | Services, networks, volumes, health checks |
| [celery.md](docs/celery.md) | Background jobs, schedule, retries |
| [integrations.md](docs/integrations.md) | Several accounts of GitHub, Google and email, WakaTime, Notion, webhook, browser extension and Takeout: setup and real limits |
| [frontend.md](docs/frontend.md) | Pages and structure |
| [telegram-flows.md](docs/telegram-flows.md) | Bot conversations and notifications |
| [backups.md](docs/backups.md) | Backups, copies off the server, restoring |
| [deployment.md](docs/deployment.md) | Server setup, HTTPS, security checklist |
| [development.md](docs/development.md) | Local work, tests, adding a feature |
