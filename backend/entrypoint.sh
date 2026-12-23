#!/bin/sh
# One image, one role per container: api, worker, beat or dev. Anything else runs as a command,
# for example: docker compose run --rm django-api python manage.py shell
set -eu

prepare() {
    # Every gunicorn process must report as the same start of the service.
    SERVICE_INSTANCE_ID=$(cat /proc/sys/kernel/random/uuid)
    export SERVICE_INSTANCE_ID
    python manage.py migrate --noinput
    python manage.py ensure_owner
    python manage.py register_api_start
}

case "${1:-api}" in
api)
    prepare
    exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 \
        --workers "${GUNICORN_WORKERS:-2}" --threads "${GUNICORN_THREADS:-4}" \
        --timeout 120 --worker-tmp-dir /dev/shm --access-logfile - --max-requests 2000 --max-requests-jitter 200
    ;;
dev)
    prepare
    exec python manage.py runserver 0.0.0.0:8000
    ;;
worker)
    exec celery -A config worker --loglevel "${CELERY_LOG_LEVEL:-info}" --concurrency "${CELERY_CONCURRENCY:-2}"
    ;;
beat)
    exec celery -A config beat --loglevel "${CELERY_LOG_LEVEL:-info}" --pidfile= --schedule /tmp/celerybeat-schedule
    ;;
*)
    exec "$@"
    ;;
esac
