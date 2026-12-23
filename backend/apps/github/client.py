"""Thin GitHub REST and GraphQL client that respects rate limits."""

import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
from django.utils import timezone

from apps.integrations.errors import IntegrationError, RateLimited, ReauthRequired

API = "https://api.github.com"
MIN_REMAINING = 50  # leave some quota for other tools that use the same account


class GitHubClient:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(
            base_url=API,
            timeout=httpx.Timeout(30, connect=10),
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "MyLifeOS",
            },
        )

    def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        for attempt in range(3):
            try:
                response = self.http.request(method, url, **kwargs)
            except httpx.HTTPError as exc:
                raise IntegrationError(f"GitHub could not be reached: {type(exc).__name__}.") from exc
            if response.status_code < 500:
                break
            time.sleep(2**attempt)
        if response.status_code == 401:
            raise ReauthRequired("GitHub no longer accepts this authorization. Please reconnect.")
        remaining = int(response.headers.get("X-RateLimit-Remaining", MIN_REMAINING))
        retry_after = response.headers.get("Retry-After")
        if response.status_code in (403, 429) and (remaining == 0 or retry_after):
            reset = timezone.now() + timedelta(seconds=int(retry_after or 60))
            if not retry_after and "X-RateLimit-Reset" in response.headers:
                reset = datetime.fromtimestamp(int(response.headers["X-RateLimit-Reset"]), tz=UTC)
            raise RateLimited(f"GitHub's rate limit is used up until {reset:%H:%M} UTC.", reset)
        return response

    def _checked(self, response: httpx.Response) -> httpx.Response:
        if response.is_error:
            try:
                message = response.json().get("message", "")
            except ValueError:
                message = response.reason_phrase
            raise IntegrationError(f"GitHub answered {response.status_code}: {message}")
        return response

    def get(self, path: str, **params):
        return self._checked(self._send("GET", path, params=params)).json()

    def pages(self, path: str, *, accept: str | None = None, empty_statuses: tuple = (), **params) -> Iterator[list]:
        """Yield each page of a list endpoint. ``empty_statuses`` are treated as "no items"."""
        url, query = path, {"per_page": 100, **params}
        headers = {"Accept": accept} if accept else {}
        while url:
            response = self._send("GET", url, params=query, headers=headers)
            if response.status_code in empty_statuses:
                return
            yield self._checked(response).json()
            url, query = response.links.get("next", {}).get("url"), None

    def graphql(self, query: str, **variables) -> dict:
        body = self._checked(self._send("POST", "/graphql", json={"query": query, "variables": variables})).json()
        if errors := body.get("errors"):
            if any(e.get("type") in ("RATE_LIMITED", "RATE_LIMIT") for e in errors):
                raise RateLimited("GitHub's GraphQL rate limit is used up.", timezone.now() + timedelta(hours=1))
            raise IntegrationError(f"GitHub GraphQL error: {errors[0].get('message', 'unknown')}")
        return body["data"]
