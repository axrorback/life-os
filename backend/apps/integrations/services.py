import base64
import hashlib
import logging
import secrets
from datetime import timedelta

import httpx
from django.db import transaction
from django.utils import timezone

from apps.activity.models import Activity
from apps.core.exceptions import DomainError

from .errors import IntegrationError, RateLimited, ReauthRequired
from .models import Connection, OAuthState, SyncRun
from .providers import get_provider
from .providers.base import OAuthProvider, Provider, Tokens

logger = logging.getLogger(__name__)

STATE_TTL = timedelta(minutes=10)
STALE_RUN = timedelta(minutes=30)


def provider_or_error(key: str) -> Provider:
    provider = get_provider(key)
    if provider is None:
        raise DomainError("Unknown integration.", "unknown_provider", 404)
    if not provider.is_configured:
        raise DomainError(
            f"{provider.name} is not configured on the server. Add its client id and secret to .env.",
            "not_configured",
        )
    return provider


def _oauth_provider(key: str) -> OAuthProvider:
    provider = provider_or_error(key)
    if not isinstance(provider, OAuthProvider):
        raise DomainError("This integration does not use OAuth.", "not_oauth")
    return provider


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def start_oauth(user, key: str, permissions: list[str]) -> str:
    provider = _oauth_provider(key)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    OAuthState.objects.filter(expires_at__lt=timezone.now()).delete()
    OAuthState.objects.create(
        user=user,
        provider=key,
        state_hash=_hash(state),
        code_verifier=verifier,
        permissions=permissions,
        expires_at=timezone.now() + STATE_TTL,
    )
    return provider.authorize_url(state, challenge, permissions)


def finish_oauth(user, key: str, code: str, state: str) -> Connection:
    provider = _oauth_provider(key)
    pending = OAuthState.objects.filter(user=user, provider=key, state_hash=_hash(state)).first()
    # Deleting is what claims the state: of two concurrent callbacks only one sees a row go.
    if pending is None or not OAuthState.objects.filter(pk=pending.pk).delete()[0]:
        raise DomainError("This authorization was not started here or was already used.", "invalid_state")
    if pending.expires_at < timezone.now():
        raise DomainError("The authorization took too long. Please try again.", "expired_state")
    try:
        return _save_connection(user, provider, provider.exchange_code(code, pending.code_verifier))
    except IntegrationError as exc:
        raise DomainError(str(exc), "provider_error", 502) from exc


def connect_with_credentials(user, key: str, config: dict, secret: str) -> Connection:
    provider = provider_or_error(key)
    if provider.connect_method != "credentials":
        raise DomainError("This integration does not accept a password.", "not_credentials")
    try:
        return _save_connection(user, provider, Tokens(secret), config)
    except IntegrationError as exc:
        raise DomainError(str(exc), "provider_error") from exc


def _save_connection(user, provider: Provider, tokens: Tokens, config: dict | None = None) -> Connection:
    """Check the credentials by loading the account, then store them."""
    connection = Connection.objects.filter(user=user, provider=provider.key).first()
    connection = connection or Connection(user=user, provider=provider.key)
    connection.access_token = tokens.access_token
    connection.refresh_token = tokens.refresh_token
    connection.token_expires_at = tokens.expires_at
    connection.scopes = tokens.scopes
    connection.config = config or {}
    account = provider.fetch_account(connection)
    if connection.account_id and connection.account_id != account.id:
        raise DomainError(
            f"Disconnect {connection.account_name} before connecting another account.", "different_account"
        )
    connection.account_id, connection.account_name = account.id, account.name
    connection.account_url = account.url
    connection.status, connection.last_error = Connection.Status.CONNECTED, ""
    connection.save()
    return connection


def disconnect(connection: Connection, *, delete_data: bool = False) -> bool:
    """Forget the credentials. Returns False if the provider could not confirm the revocation."""
    provider = get_provider(connection.provider)
    revoked = True
    try:
        provider.revoke(connection)
    except (IntegrationError, httpx.HTTPError) as exc:
        logger.warning("Revoking %s failed: %s", connection.provider, exc)
        revoked = False
    with transaction.atomic():
        if delete_data:
            Activity.objects.filter(user=connection.user, source__in=provider.activity_sources).delete()
            provider.delete_data(connection.user)
        connection.delete()
    return revoked


def begin_run(connection: Connection, trigger: str) -> SyncRun | None:
    """Claim the connection for one sync, or return None if one is already running."""
    with transaction.atomic():
        Connection.objects.select_for_update().get(pk=connection.pk)
        running = connection.runs.filter(status=SyncRun.Status.RUNNING)
        running.filter(created_at__lt=timezone.now() - STALE_RUN).update(
            status=SyncRun.Status.FAILED, finished_at=timezone.now(), error="The worker stopped during this sync."
        )
        if running.exists():
            return None
        Connection.objects.filter(pk=connection.pk).update(last_attempt_at=timezone.now())
        return SyncRun.objects.create(user=connection.user, connection=connection, trigger=trigger)


def run_sync(run: SyncRun) -> SyncRun:
    """Run every step and record what happened to each one. Never raises for provider errors."""
    connection = run.connection
    provider = get_provider(connection.provider)
    errors: list[str] = []
    status = Connection.Status.CONNECTED
    try:
        steps = provider.steps(connection)
    except IntegrationError as exc:
        steps, errors = [], [str(exc)]
        status = Connection.Status.NEEDS_REAUTH if isinstance(exc, ReauthRequired) else Connection.Status.ERROR
    for step in steps:
        try:
            run.result[step.name] = step.run(connection)
        except (ReauthRequired, RateLimited) as exc:
            errors.append(f"{step.name}: {exc}")
            stop = isinstance(exc, ReauthRequired)
            status = Connection.Status.NEEDS_REAUTH if stop else Connection.Status.ERROR
            break  # the remaining steps would hit the same wall
        except IntegrationError as exc:
            errors.append(f"{step.name}: {exc}")
            status = Connection.Status.ERROR
        except Exception as exc:  # a bug in one step must be reported, not hidden
            logger.exception("Sync step %s.%s crashed", connection.provider, step.name)
            errors.append(f"{step.name}: unexpected {type(exc).__name__}")
            status = Connection.Status.ERROR

    run.error = "\n".join(errors)
    run.finished_at = timezone.now()
    if not errors:
        run.status = SyncRun.Status.SUCCEEDED
    else:
        run.status = SyncRun.Status.PARTIAL if run.result else SyncRun.Status.FAILED
    run.save()
    values = {"status": status, "last_error": run.error, "updated_at": timezone.now()}
    if not errors:
        values["last_synced_at"] = run.created_at
    Connection.objects.filter(pk=connection.pk).update(**values)
    return run


def due_connections():
    now = timezone.now()
    candidates = Connection.objects.filter(auto_sync=True).exclude(status=Connection.Status.NEEDS_REAUTH)
    return [
        c
        for c in candidates.select_related("user")
        if c.last_attempt_at is None or c.last_attempt_at + timedelta(minutes=c.sync_interval_minutes) <= now
    ]


def check_health(connection: Connection) -> bool:
    """Verify that the stored credentials still work, and record it when they do not."""
    try:
        get_provider(connection.provider).fetch_account(connection)
    except ReauthRequired as exc:
        Connection.objects.filter(pk=connection.pk).update(status=Connection.Status.NEEDS_REAUTH, last_error=str(exc))
        return False
    except IntegrationError as exc:
        logger.warning("Health check of %s failed: %s", connection.provider, exc)
        return False
    return True
