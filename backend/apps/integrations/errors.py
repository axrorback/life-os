"""What can go wrong while talking to a provider."""

from datetime import datetime


class IntegrationError(Exception):
    """The provider failed. Shown to the user and stored on the sync run."""


class ReauthRequired(IntegrationError):
    """The stored credentials no longer work. Retrying cannot help."""


class ProviderResponseError(IntegrationError):
    def __init__(self, provider: str, status: int, message: str):
        super().__init__(f"{provider} answered {status}: {message}")
        self.status = status


class RateLimited(IntegrationError):
    def __init__(self, message: str, retry_at: datetime):
        super().__init__(message)
        self.retry_at = retry_at
