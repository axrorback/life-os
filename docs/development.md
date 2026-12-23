# Development

`make env-dev && make up` starts everything with your source mounted. The API and the web app reload by themselves. After changing a task or the bot, run `docker compose restart celery-worker telegram-bot`. The bot needs its own test token and `docker compose --profile bot up -d`.

`make help` lists the short commands.

## Tests

| Command | Covers |
|---|---|
| `make test` | Backend on real PostgreSQL and Redis, bot units, web units |
| `make lint` | Ruff and TypeScript |

The bot also has an end-to-end test that plays conversations against a real API. It writes data, so it needs an **empty database**, never your own. CI runs it; to run it yourself, start the API on a new database and set `E2E_API_URL`, `E2E_EMAIL`, `E2E_PASSWORD` and `BOT_SERVICE_TOKEN`, then `python -m pytest` in `bot/`.

CI additionally checks for missing migrations, an outdated `docs/openapi.yml`, outdated TypeScript types, and starts the whole production stack, makes a backup and restores it.

## Adding a feature

1. **Model** in the app it belongs to, or a new app in `backend/apps/` that you add to `INSTALLED_APPS` and `config/urls.py`. Use `OwnedModel` for personal data. Then `docker compose exec django-api python manage.py makemigrations` and read the result.
2. **Rule** in `services.py`, with a test.
3. **Endpoint** with `OwnedModelViewSet`, which limits every query to the signed-in user.
4. `make schema` updates `docs/openapi.yml` and the TypeScript types.
5. **Web page** in `frontend/src/pages/`, a route in `app.tsx`, a link in `shell.tsx`.
6. **Bot** handler in `bot/app/handlers/` that calls the same endpoint.

A new notification needs one call to `notify()` with a `dedupe_key`. A new periodic job is a Celery task plus a line in `config/celery.py`; make it safe to run twice.

## Conventions

- No rules in views, tasks, the bot or React.
- A missing value is `null`, not 0. Never fill a gap with an estimate.
- Errors the user can act on are `DomainError` with a plain sentence.
- Secrets come from the environment. Add each new variable to `.env.example`.
