"""The contract every integration implements.

To add a provider: subclass Provider (or OAuthProvider), decorate it with @register and import
the module in providers/__init__.py. The API, scheduler, sync history and web UI are generic.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar

import httpx
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..errors import ReauthRequired
from ..models import Connection

TIMEOUT = httpx.Timeout(30, connect=10)
USER_AGENT = "MyLifeOS/1.0"


@dataclass(frozen=True)
class Permission:
    key: str
    label: str
    description: str
    scopes: tuple[str, ...]
    required: bool = False


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    url: str = ""


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str = ""
    expires_at: datetime | None = None
    scopes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SyncStep:
    """An independent part of a sync. One failing step does not discard the others."""

    name: str
    run: Callable[[Connection], int]


class Provider:
    key: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str]
    connect_method: ClassVar[str]
    permissions: ClassVar[tuple[Permission, ...]] = ()
    activity_sources: ClassVar[tuple[str, ...]] = ()

    @property
    def is_configured(self) -> bool:
        return True

    def fetch_account(self, connection: Connection) -> Account:
        """Also the health check: must raise ReauthRequired when access is gone."""
        raise NotImplementedError

    def steps(self, connection: Connection) -> list[SyncStep]:
        raise NotImplementedError

    def revoke(self, connection: Connection) -> None:
        """Withdraw access at the provider, where it offers that."""

    def delete_data(self, user) -> None:
        """Remove provider tables beyond the shared activity timeline."""

    def granted_permissions(self, connection: Connection) -> list[str]:
        granted = set(connection.scopes)
        return [p.key for p in self.permissions if set(p.scopes) <= granted]


class OAuthProvider(Provider):
    connect_method = "oauth"
    client_id_setting: ClassVar[str]
    client_secret_setting: ClassVar[str]

    @property
    def client_id(self) -> str:
        return getattr(settings, self.client_id_setting)

    @property
    def client_secret(self) -> str:
        return getattr(settings, self.client_secret_setting)

    @property
    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def redirect_uri(self) -> str:
        return f"{settings.PUBLIC_URL}/integrations/callback/{self.key}"

    def scopes_for(self, permissions: list[str]) -> list[str]:
        chosen = [p for p in self.permissions if p.required or p.key in permissions]
        return sorted({scope for permission in chosen for scope in permission.scopes})

    def authorize_url(self, state: str, challenge: str, permissions: list[str]) -> str:
        raise NotImplementedError

    def exchange_code(self, code: str, verifier: str) -> Tokens:
        raise NotImplementedError

    def refresh(self, connection: Connection) -> Tokens:
        raise ReauthRequired("Access expired. Please reconnect the account.")

    def access_token(self, connection: Connection) -> str:
        """A currently valid token, refreshed under a row lock so workers do not race."""
        fresh_until = timezone.now() + timedelta(minutes=2)
        if connection.token_expires_at is None or connection.token_expires_at > fresh_until:
            return connection.access_token
        with transaction.atomic():
            locked = Connection.objects.select_for_update().get(pk=connection.pk)
            if locked.token_expires_at <= fresh_until:
                tokens = self.refresh(locked)
                locked.access_token = tokens.access_token
                locked.refresh_token = tokens.refresh_token or locked.refresh_token
                locked.token_expires_at = tokens.expires_at
                locked.save(update_fields=["access_token", "refresh_token", "token_expires_at", "updated_at"])
        connection.access_token, connection.token_expires_at = locked.access_token, locked.token_expires_at
        return connection.access_token


_registry: dict[str, Provider] = {}


def register(cls: type[Provider]) -> type[Provider]:
    _registry[cls.key] = cls()
    return cls


def all_providers() -> list[Provider]:
    return list(_registry.values())


def get_provider(key: str) -> Provider | None:
    return _registry.get(key)
