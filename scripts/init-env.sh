#!/bin/sh
# Create .env from .env.example with random secrets. Usage: scripts/init-env.sh [dev|prod]
set -eu
cd "$(dirname "$0")/.."
mode="${1:-prod}"
case "$mode" in dev | prod) ;; *) echo "Usage: $0 [dev|prod]" >&2; exit 1 ;; esac
[ ! -e .env ] || { echo ".env already exists; it was not changed." >&2; exit 1; }

umask 077
tmp=$(mktemp .env.XXXXXX)
trap 'rm -f "$tmp"' EXIT
cp .env.example "$tmp"

set_value() { # the values below never contain a "|"
    sed "s|^$1=.*|$1=$2|" "$tmp" >"$tmp.new" && mv "$tmp.new" "$tmp"
}
password=$(openssl rand -hex 10)
set_value COMPOSE_FILE "docker-compose.yml:docker-compose.$mode.yml"
set_value DJANGO_SECRET_KEY "$(openssl rand -hex 40)"
set_value POSTGRES_PASSWORD "$(openssl rand -hex 24)"
set_value FIELD_ENCRYPTION_KEYS "$(openssl rand -base64 32 | tr '+/' '-_')"
set_value BOT_SERVICE_TOKEN "$(openssl rand -hex 32)"
set_value TELEGRAM_WEBHOOK_SECRET "$(openssl rand -hex 32)"
set_value OWNER_PASSWORD "$password"
[ "$mode" = prod ] || set_value PUBLIC_URL "http://localhost:5173"
mv "$tmp" .env
trap - EXIT
echo "Created .env for $mode. Now set OWNER_EMAIL in it. Your first password: $password"
