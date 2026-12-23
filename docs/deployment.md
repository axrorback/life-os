# Deployment

A server with 2 GB of memory, Docker with Compose, and a domain that points to it.

```sh
git clone https://github.com/axrorback/life-os.git && cd life-os
make env-prod
nano .env
make up
docker compose ps
```

In `.env` set:

| Variable | Value |
|---|---|
| `OWNER_EMAIL` | Your sign-in. The generated `OWNER_PASSWORD` is used on the first start; change it in Settings afterwards |
| `PUBLIC_URL` | `https://life.example.com` |
| `DJANGO_ALLOWED_HOSTS` | `life.example.com,localhost,127.0.0.1,django-api` |
| `NUM_PROXIES` | `2` with the proxy below, `3` with Cloudflare in front of it |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` | From [@BotFather](https://t.me/BotFather) |

`NUM_PROXIES` decides which address counts for rate limits and the log. If it is too low, everybody shares one limit; if it is too high, callers can fake their address.

## HTTPS

nginx in the stack listens on `127.0.0.1:8080` only. Put a TLS proxy on the host. With [Caddy](https://caddyserver.com/docs/install), certificates included, `/etc/caddy/Caddyfile` is:

```
life.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

With your own nginx, set `client_max_body_size 500m;` for files and imports (`FILES_MAX_MB`, `IMPORT_MAX_UPLOAD_MB`), and pass `Host`, `X-Forwarded-For` and `X-Forwarded-Proto`.

After HTTPS works you can set `BOT_MODE=webhook`. The dashboard button in the bot appears by itself.

## Update

```sh
make backup && make deploy
```

`make deploy` pulls, builds, and restarts what changed. Migrations run on start. The Git version becomes `APP_VERSION`, so Settings → System shows since when the current version runs. To go back: check out the earlier commit and `make up`; if the update changed the database, restore the backup as well.

## Checklist

- [ ] The site opens with `https://`, and port 8080 and 9999 do not answer from outside.
- [ ] The first password is changed.
- [ ] `.env` is saved in a password manager, above all `FIELD_ENCRYPTION_KEYS`.
- [ ] Off-server backups are on, and one restore was tried ([backups.md](backups.md)).
- [ ] `docker compose ps` shows every service as healthy.
- [ ] SSH uses keys only, and system updates are automatic.

## Problems

| Symptom | Look at |
|---|---|
| `telegram-bot` restarts all the time | `docker compose logs telegram-bot`: usually a missing or wrong token |
| Sign-in works but you are signed out on reload | `PUBLIC_URL` is `https://` while you use `http://` |
| `400 Bad Request` everywhere | The domain is missing in `DJANGO_ALLOWED_HOSTS` |
| No messages in Telegram | Settings → Notifications → Send a test, then Settings → Log |
| Large uploads fail with "The file is too large" | The proxy on the host has a lower limit. Cloudflare allows 100 MB on its free plan |
| New password in `.env` for PostgreSQL has no effect | PostgreSQL reads it only when the volume is created: use `ALTER USER` |
