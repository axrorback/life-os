# Docker Compose

`docker-compose.yml` holds what both setups share. `COMPOSE_FILE` in `.env` adds one of the others, so plain `docker compose` commands always use the right pair.

| | Development (`docker-compose.dev.yml`) | Production (`docker-compose.prod.yml`) |
|---|---|---|
| Code | Mounted from your folder, API and web reload | Built into images |
| Settings | `config.settings.dev` | `config.settings.prod`, refuses to start without secrets |
| Web | Vite on `127.0.0.1:5173` | nginx on `127.0.0.1:8080` |
| Bot | Only with `docker compose --profile bot up` | Always |
| Restart, log rotation | No | `unless-stopped`, 5 files of 10 MB |

## Services

| Service | Image | Healthy when |
|---|---|---|
| `postgres` | `postgres:17-alpine` | `pg_isready` |
| `redis` | `redis:8-alpine`, append-only file | `PING` |
| `django-api` | `backend/Dockerfile`, role `api` | `/api/health/` reaches the database |
| `celery-worker` | the same image, role `worker` | it answers a Celery ping |
| `celery-beat` | the same image, role `beat` | its schedule file is fresh |
| `telegram-bot` | `bot/Dockerfile` | `/health` answers |
| `react-web` | `frontend/Dockerfile` | nginx answers `/healthz` |

`django-api` applies migrations and creates the owner, then starts gunicorn. The worker, beat, bot and web wait until it is healthy. Docker restarts a container that exits. It does not restart one that is only unhealthy: `docker compose ps` and Settings → System show that state.

Run exactly one `celery-beat`. `celery-worker` can be scaled.

## Network and ports

All containers talk over one private bridge network by name (`postgres:5432`, `redis:6379`, `django-api:8000`). Only two ports are published, both on the loopback address:

- `127.0.0.1:9999` → PostgreSQL `5432`. From your computer: `ssh -L 9999:127.0.0.1:9999 your-server`, then `psql -h 127.0.0.1 -p 9999 -U mylifeos`.
- `127.0.0.1:8080` → nginx.

Do not change these to `0.0.0.0`: Docker writes its own firewall rules, which go around ufw.

## Volumes

| Volume | Contents |
|---|---|
| `postgres-data` | The database |
| `redis-data` | Queue and bot conversations |
| `uploads` | Saved files, and Takeout files while they are imported |
| `reports` | PDF reports |
| `backups` | Database dumps |

`docker compose down` keeps them. `docker compose down -v` deletes all of them, backups included.

Containers run without root, except the official PostgreSQL, Redis and nginx images, which drop to their own users.
