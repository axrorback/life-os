import base64
import hashlib
import logging
import secrets
from datetime import timedelta

import httpx
from django.db import transaction
from django.utils import timezone

from apps.activity.services import delete_collected as delete_activities
from apps.core.exceptions import DomainError

from . import remote_tasks
from .errors import IntegrationError, RateLimited, ReauthRequired
from .models import Connection, OAuthState, SyncRun
from .providers import all_providers, get_provider
from .providers.base import Account, OAuthProvider, Provider, Tokens

logger = logging.getLogger(__name__)

Status = Connection.Status
KEY_PREFIX = "mlo_"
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


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_oauth(
    user, key: str, permissions: list[str], *, label: str = "", connection: Connection | None = None
) -> str:
    """``connection`` renews that account. Without it a new one is added."""
    provider = _oauth_provider(key)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    OAuthState.objects.filter(expires_at__lt=timezone.now()).delete()
    OAuthState.objects.create(
        user=user,
        provider=key,
        state_hash=_token_hash(state),
        code_verifier=verifier,
        permissions=permissions,
        label=label,
        connection=connection,
        expires_at=timezone.now() + STATE_TTL,
    )
    return provider.authorize_url(state, challenge, permissions, connection.account_name if connection else "")


def finish_oauth(user, key: str, code: str, state: str) -> Connection:
    provider = _oauth_provider(key)
    pending = OAuthState.objects.filter(user=user, provider=key, state_hash=_token_hash(state)).first()
    # Deleting is what claims the state: of two concurrent callbacks only one sees a row go.
    if pending is None or not OAuthState.objects.filter(pk=pending.pk).delete()[0]:
        raise DomainError("This authorization was not started here or was already used.", "invalid_state")
    if pending.expires_at < timezone.now():
        raise DomainError("The authorization took too long. Please try again.", "expired_state")
    try:
        tokens = provider.exchange_code(code, pending.code_verifier)
        return _save_connection(user, provider, tokens, label=pending.label, renewing=pending.connection)
    except IntegrationError as exc:
        raise DomainError(str(exc), "provider_error", 502) from exc


def connect_with_credentials(
    user, key: str, config: dict, secret: str, *, label: str = "", method: str = "credentials"
) -> Connection:
    provider = provider_or_error(key)
    if provider.connect_method != method:
        raise DomainError("This integration is connected in another way.", "wrong_method")
    try:
        return _save_connection(user, provider, Tokens(secret), config, label=label)
    except IntegrationError as exc:
        raise DomainError(str(exc), "provider_error") from exc


def _find(user, provider: Provider, account: Account) -> Connection | None:
    """The stored row of this account. GitHub data from before accounts were stored knows only its
    login, and is recognised by it."""
    mine = Connection.objects.filter(user=user, provider=provider.key)
    return (
        mine.filter(account_id=account.id).first()
        or mine.filter(account_id="", account_name__iexact=account.name, status=Status.DISCONNECTED).first()
    )


def _save_connection(
    user,
    provider: Provider,
    tokens: Tokens,
    config: dict | None = None,
    *,
    label: str = "",
    renewing: Connection | None = None,
) -> Connection:
    """Check the credentials by loading the account, then store them on that account's connection."""
    credentials = {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "token_expires_at": tokens.expires_at,
        "scopes": tokens.scopes,
    }
    account = provider.fetch_account(Connection(user=user, provider=provider.key, config=config or {}, **credentials))
    connection = _find(user, provider, account)
    if renewing and renewing != connection:
        raise DomainError(
            f"You signed in as {account.name}, but this was for {renewing.account_name}. "
            "Choose that account, or use “Add account” for a new one.",
            "different_account",
        )
    connection = connection or Connection(user=user, provider=provider.key)
    for field, value in credentials.items():
        setattr(connection, field, value)
    connection.config = {**connection.config, **(config or {})}
    connection.label = label or connection.label
    connection.account_id, connection.account_name = account.id, account.name
    connection.account_url = account.url
    connection.status, connection.last_error = Status.CONNECTED, ""
    connection.save()
    return connection


def create_key(user, key: str, label: str) -> tuple[Connection, str]:
    """A source that sends data to us. The key itself is shown once and only its hash is stored."""
    provider = provider_or_error(key)
    if provider.connect_method != "generated":
        raise DomainError("This integration does not use keys from here.", "wrong_method")
    return _issue_key(Connection(user=user, provider=key, label=label, account_name=provider.name, auto_sync=False))


def renew_key(connection: Connection) -> tuple[Connection, str]:
    """Replace the key. The old one stops working at once."""
    if get_provider(connection.provider).connect_method != "generated":
        raise DomainError("This integration does not use keys from here.", "wrong_method")
    return _issue_key(connection)


def _issue_key(connection: Connection) -> tuple[Connection, str]:
    token = f"{KEY_PREFIX}{secrets.token_urlsafe(32)}"
    connection.account_id, connection.config = _token_hash(token), {"key_ending": token[-4:]}
    connection.status, connection.last_error = Status.CONNECTED, ""
    connection.save()
    return connection, token


def connection_for_key(token: str) -> Connection | None:
    if not token.startswith(KEY_PREFIX):
        return None
    keyed = [provider.key for provider in all_providers() if provider.connect_method == "generated"]
    return (
        Connection.objects.filter(provider__in=keyed, account_id=_token_hash(token), user__is_active=True)
        .exclude(status=Status.DISCONNECTED)
        .select_related("user")
        .first()
    )


def task_lists(connection: Connection) -> list[dict]:
    chosen = connection.config.get("task_lists", [])
    try:
        offered = get_provider(connection.provider).task_lists(connection)
    except IntegrationError as exc:
        raise DomainError(str(exc), "provider_error", 502) from exc
    return [{"id": item.id, "name": item.name, "selected": item.id in chosen} for item in offered]


def choose_task_lists(connection: Connection, ids: list[str]) -> None:
    connection.config = {**connection.config, "task_lists": ids}
    connection.save(update_fields=["config", "updated_at"])


def disconnect(connection: Connection, *, delete_data: bool = False) -> bool:
    """Forget the credentials. Returns False if the provider could not confirm the revocation."""
    provider = get_provider(connection.provider)
    revoked = True
    if connection.status != Status.DISCONNECTED:
        try:
            provider.revoke(connection)
        except (IntegrationError, httpx.HTTPError) as exc:
            logger.warning("Revoking %s failed: %s", connection.provider, exc)
            revoked = False
    with transaction.atomic():
        if delete_data:
            delete_activities(connection)
            remote_tasks.delete_collected(connection)
            provider.delete_data(connection)
            connection.delete()
        else:
            connection.status, connection.last_error = Status.DISCONNECTED, ""
            connection.access_token = connection.refresh_token = ""
            connection.token_expires_at, connection.scopes = None, []
            connection.save()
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
    status = Status.CONNECTED
    try:
        steps = provider.steps(connection)
    except IntegrationError as exc:
        steps, errors = [], [str(exc)]
        status = Status.NEEDS_REAUTH if isinstance(exc, ReauthRequired) else Status.ERROR
    for step in steps:
        try:
            run.result[step.name] = step.run(connection)
        except (ReauthRequired, RateLimited) as exc:
            errors.append(f"{step.name}: {exc}")
            stop = isinstance(exc, ReauthRequired)
            status = Status.NEEDS_REAUTH if stop else Status.ERROR
            break  # the remaining steps would hit the same wall
        except IntegrationError as exc:
            errors.append(f"{step.name}: {exc}")
            status = Status.ERROR
        except Exception as exc:  # a bug in one step must be reported, not hidden
            logger.exception("Sync step %s.%s crashed", connection.provider, step.name)
            errors.append(f"{step.name}: unexpected {type(exc).__name__}")
            status = Status.ERROR

    run.error = "\n".join(errors)
    run.finished_at = timezone.now()
    if not errors:
        run.status = SyncRun.Status.SUCCEEDED
    else:
        run.status = SyncRun.Status.PARTIAL if run.result else SyncRun.Status.FAILED
    # Updates, not saves: the account may have been disconnected or deleted while this ran.
    SyncRun.objects.filter(pk=run.pk).update(
        status=run.status, result=run.result, error=run.error, finished_at=run.finished_at
    )
    values = {"status": status, "last_error": run.error, "updated_at": timezone.now()}
    if not errors:
        values["last_synced_at"] = run.created_at
    _active().filter(pk=connection.pk).update(**values)
    return run


def _active():
    return Connection.objects.exclude(status=Status.DISCONNECTED)


def is_pulled(connection: Connection) -> bool:
    """Whether we fetch from it, as opposed to it sending data to us."""
    return get_provider(connection.provider).connect_method != "generated"


def checkable_connections():
    """Accounts whose stored access is supposed to work."""
    pushed = [provider.key for provider in all_providers() if provider.connect_method == "generated"]
    return _active().exclude(status=Status.NEEDS_REAUTH).exclude(provider__in=pushed).select_related("user")


def due_connections():
    now = timezone.now()
    candidates = checkable_connections().filter(auto_sync=True)
    return [
        c
        for c in candidates
        if c.last_attempt_at is None or c.last_attempt_at + timedelta(minutes=c.sync_interval_minutes) <= now
    ]


def check_health(connection: Connection) -> bool:
    """Verify that the stored credentials still work, and record it when they do not."""
    try:
        get_provider(connection.provider).fetch_account(connection)
    except ReauthRequired as exc:
        _active().filter(pk=connection.pk).update(status=Status.NEEDS_REAUTH, last_error=str(exc))
        return False
    except IntegrationError as exc:
        logger.warning("Health check of %s failed: %s", connection.provider, exc)
        return False
    return True
