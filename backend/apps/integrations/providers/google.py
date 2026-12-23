"""Google Calendar and Gmail through one consent.

Google Search history has no usable API for this deployment: the Data Portability API that covers it
is offered only to accounts in the EEA, the UK and Switzerland. Search and Chrome history therefore
arrive through a Google Takeout upload, see importers.py.
"""

import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from apps.activity.models import Activity
from apps.activity.services import ingest, remove_event
from apps.core.dates import day_start

from ..errors import IntegrationError, RateLimited, ReauthRequired
from .base import TIMEOUT, Account, OAuthProvider, Permission, SyncStep, Tokens, register

CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
EMAIL_SCOPE = "https://www.googleapis.com/auth/userinfo.email"

CALENDAR_HISTORY = timedelta(days=365)
CALENDAR_OVERLAP = timedelta(days=30)
GMAIL_HISTORY = timedelta(days=30)
GMAIL_MAX_NEW = 2000


class GoogleClient:
    def __init__(self, token: str):
        self.http = httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)

    def get(self, url: str, **params) -> dict:
        for attempt in range(4):
            try:
                response = self.http.get(url, params=params)
            except httpx.HTTPError as exc:
                raise IntegrationError(f"Google could not be reached: {type(exc).__name__}.") from exc
            if response.status_code == 401:
                raise ReauthRequired("Google no longer accepts this authorization. Please reconnect.")
            limited = response.status_code == 429 or (
                response.status_code == 403 and "ateLimitExceeded" in response.text
            )
            if limited or response.status_code >= 500:
                time.sleep(2**attempt)
                continue
            if response.is_error:
                message = response.json().get("error", {}).get("message", response.reason_phrase)
                raise IntegrationError(f"Google answered {response.status_code}: {message}")
            return response.json()
        if limited:
            raise RateLimited("Google's rate limit was reached.", timezone.now() + timedelta(minutes=15))
        raise IntegrationError(f"Google answered {response.status_code} repeatedly.")

    def pages(self, url: str, key: str, **params):
        while True:
            page = self.get(url, **params)
            yield page.get(key, [])
            if "nextPageToken" not in page:
                return
            params["pageToken"] = page["nextPageToken"]


def _event_time(user, value: dict) -> datetime | None:
    if "dateTime" in value:
        return parse_datetime(value["dateTime"])
    return day_start(user, parse_date(value["date"])) if "date" in value else None


def sync_calendar(connection, client: GoogleClient) -> int:
    """Events that have started. Edits and cancellations are picked up for 30 days back."""
    now = timezone.now()
    known = Activity.objects.filter(user=connection.user, source=Activity.Source.CALENDAR).exists()
    since = now - (CALENDAR_OVERLAP if known else CALENDAR_HISTORY)
    pages = client.pages(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        "items",
        singleEvents="true",
        showDeleted="true",
        maxResults=250,
        orderBy="startTime",
        timeMin=since.isoformat(),
        timeMax=now.isoformat(),
    )
    created = 0
    for events in pages:
        items = []
        for event in events:
            me = next((a for a in event.get("attendees", []) if a.get("self")), {})
            if event.get("status") == "cancelled" or me.get("responseStatus") == "declined":
                remove_event(connection.user, Activity.Source.CALENDAR, event["id"])
                continue
            start = _event_time(connection.user, event["start"])
            end = _event_time(connection.user, event.get("end", {}))
            if start is None or start > now:
                continue
            timed = "dateTime" in event["start"]
            items.append(
                {
                    "external_id": event["id"],
                    "title": event.get("summary", "(no title)"),
                    "description": event.get("description", "")[:5000],
                    "type": Activity.Type.MEETING,
                    "occurred_at": start,
                    # The calendar states both ends of a timed event, so this is recorded, not inferred.
                    "duration": end - start if timed and end and end > start else None,
                    "metadata": {
                        "url": event.get("htmlLink", ""),
                        "location": event.get("location", ""),
                        "all_day": not timed,
                        "duration_basis": "scheduled",
                    },
                }
            )
        created += ingest(connection.user, Activity.Source.CALENDAR, items, refresh=True)
    return created


def sync_gmail(connection, client: GoogleClient) -> int:
    """Headers of recent messages, never bodies: the granted scope cannot read them.

    The metadata scope also forbids search queries, so walk newest first and stop at the first page
    that holds nothing new.
    """
    base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    cutoff = timezone.now() - GMAIL_HISTORY
    created = 0
    for page in client.pages(base, "messages", maxResults=100):
        ids = [message["id"] for message in page]
        known = set(
            Activity.objects.filter(
                user=connection.user, source=Activity.Source.GMAIL, external_id__in=ids
            ).values_list("external_id", flat=True)
        )
        items, reached_cutoff = [], False
        for message_id in ids:
            if message_id in known:
                continue
            message = client.get(f"{base}/{message_id}", format="metadata", metadataHeaders=["From", "To", "Subject"])
            sent_at = datetime.fromtimestamp(int(message["internalDate"]) / 1000, tz=UTC)
            if sent_at < cutoff:
                reached_cutoff = True
                break
            labels = message.get("labelIds", [])
            if {"SPAM", "TRASH", "DRAFT"} & set(labels):
                continue
            headers = {h["name"].lower(): h["value"] for h in message.get("payload", {}).get("headers", [])}
            sent = "SENT" in labels
            items.append(
                {
                    "external_id": message_id,
                    "title": headers.get("subject") or "(no subject)",
                    "description": f"To {headers.get('to', '')}" if sent else f"From {headers.get('from', '')}",
                    "type": Activity.Type.EMAIL,
                    "occurred_at": sent_at,
                    "metadata": {"direction": "sent" if sent else "received", "thread_id": message["threadId"]},
                }
            )
        created += ingest(connection.user, Activity.Source.GMAIL, items)
        if reached_cutoff or (ids and len(known) == len(ids)) or created >= GMAIL_MAX_NEW:
            break
    return created


@register
class GoogleProvider(OAuthProvider):
    key = "google"
    name = "Google"
    description = "Google Calendar events and Gmail message headers."
    client_id_setting = "GOOGLE_CLIENT_ID"
    client_secret_setting = "GOOGLE_CLIENT_SECRET"  # noqa: S105 - setting name
    activity_sources = (Activity.Source.CALENDAR, Activity.Source.GMAIL)
    permissions = (
        Permission(
            "account", "Account email", "Shows which account is connected.", ("openid", EMAIL_SCOPE), required=True
        ),
        Permission("calendar", "Google Calendar", "Read events from your main calendar.", (CALENDAR_SCOPE,)),
        Permission(
            "gmail", "Gmail metadata", "Sender, recipient, subject and time. Never message text.", (GMAIL_SCOPE,)
        ),
    )

    def authorize_url(self, state, challenge, permissions):
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            {
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "response_type": "code",
                "scope": " ".join(self.scopes_for(permissions)),
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "access_type": "offline",
                "prompt": "consent",
            }
        )

    def _token_request(self, **data) -> dict:
        try:
            response = httpx.post(
                "https://oauth2.googleapis.com/token",
                data={"client_id": self.client_id, "client_secret": self.client_secret, **data},
                timeout=TIMEOUT,
            )
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise IntegrationError("Google could not be reached.") from exc
        if body.get("error") == "invalid_grant":
            raise ReauthRequired("Google access expired or was revoked. Please reconnect.")
        if response.is_error:
            raise IntegrationError(body.get("error_description", "Google refused the authorization."))
        return body

    @staticmethod
    def _tokens(body: dict) -> Tokens:
        return Tokens(
            body["access_token"],
            body.get("refresh_token", ""),
            timezone.now() + timedelta(seconds=body["expires_in"]),
            body.get("scope", "").split(),
        )

    def exchange_code(self, code, verifier):
        return self._tokens(
            self._token_request(
                grant_type="authorization_code", code=code, code_verifier=verifier, redirect_uri=self.redirect_uri
            )
        )

    def refresh(self, connection):
        return self._tokens(self._token_request(grant_type="refresh_token", refresh_token=connection.refresh_token))

    def client(self, connection) -> GoogleClient:
        return GoogleClient(self.access_token(connection))

    def fetch_account(self, connection):
        info = self.client(connection).get("https://openidconnect.googleapis.com/v1/userinfo")
        return Account(info["sub"], info.get("email", ""))

    def steps(self, connection):
        client, granted = self.client(connection), self.granted_permissions(connection)
        steps = {
            "calendar": SyncStep("calendar", lambda c: sync_calendar(c, client)),
            "gmail": SyncStep("gmail", lambda c: sync_gmail(c, client)),
        }
        return [step for key, step in steps.items() if key in granted]

    def revoke(self, connection):
        response = httpx.post(
            "https://oauth2.googleapis.com/revoke",
            data={"token": connection.refresh_token or connection.access_token},
            timeout=TIMEOUT,
        )
        if response.status_code not in (200, 400):  # 400: already invalid
            raise IntegrationError(f"Google answered {response.status_code}.")
