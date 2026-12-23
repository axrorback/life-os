FROM python:3.13-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# Pango and fonts are for the PDF reports. postgresql-client must not be older than the server (17).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --uid 10001 --create-home app \
    && install -d -o app -g app /data /data/uploads /data/reports /data/backups /app /app/staticfiles
ENV DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

FROM base AS dev
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY --chown=app:app . .
USER app
ENTRYPOINT ["./entrypoint.sh"]
CMD ["dev"]

FROM base AS prod
COPY . .
# Static files need settings to load, not real secrets. These values exist in this one step only.
RUN DJANGO_SETTINGS_MODULE=config.settings.prod DJANGO_SECRET_KEY=build POSTGRES_PASSWORD=build FIELD_ENCRYPTION_KEYS=build \
    python manage.py collectstatic --noinput
ENV DJANGO_SETTINGS_MODULE=config.settings.prod
USER app
EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
CMD ["api"]
