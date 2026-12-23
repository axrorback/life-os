"""Any mailbox over IMAP with an app password. Reads headers only, in read-only mode."""

import contextlib
import email
import imaplib
import re
import ssl
from datetime import UTC, timedelta
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from itertools import batched

from django.utils import timezone

from apps.activity.models import Activity
from apps.activity.services import ingest

from ..errors import IntegrationError, ReauthRequired
from .base import Account, Provider, SyncStep, register

HISTORY = timedelta(days=30)
OVERLAP = timedelta(days=3)
FIELDS = "(BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID)])"
SENT_FOLDER = re.compile(rb'\((?P<flags>[^)]*\\Sent[^)]*)\) "?[^"]*"? (?P<name>.+)$')


@contextlib.contextmanager
def mailbox(connection):
    config = connection.config
    try:
        client = imaplib.IMAP4_SSL(config["host"], config["port"], ssl_context=ssl.create_default_context(), timeout=30)
    except (OSError, imaplib.IMAP4.error) as exc:
        raise IntegrationError(f"Could not connect to {config['host']}: {exc}") from exc
    try:
        try:
            client.login(config["username"], connection.access_token)
        except imaplib.IMAP4.error as exc:
            raise ReauthRequired("The mail server refused the username or app password.") from exc
        yield client
    except (OSError, imaplib.IMAP4.abort) as exc:
        raise IntegrationError(f"The mail server dropped the connection: {exc}") from exc
    finally:
        with contextlib.suppress(OSError, imaplib.IMAP4.error):
            client.logout()


def _text(value: str | None) -> str:
    try:
        return str(make_header(decode_header(value or ""))).strip()
    except (LookupError, ValueError):
        return value or ""


def _messages(client, folder: str, since, sent: bool):
    if client.select(folder, readonly=True)[0] != "OK":
        raise IntegrationError(f"The folder {folder} could not be opened.")
    _status, data = client.uid("SEARCH", None, "SINCE", imaplib.Time2Internaldate(since)[1:12].strip())
    for uids in batched(data[0].split(), 200):
        _status, parts = client.uid("FETCH", b",".join(uids), FIELDS)
        for part in parts:
            if not isinstance(part, tuple):
                continue
            message = email.message_from_bytes(part[1])
            try:
                moment = parsedate_to_datetime(message["Date"])
            except (TypeError, ValueError):
                continue  # without a date there is no place for it on the timeline
            moment = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
            subject = _text(message["Subject"]) or "(no subject)"
            peer = f"To {_text(message['To'])}" if sent else f"From {_text(message['From'])}"
            yield {
                "external_id": (message["Message-ID"] or f"{folder}:{moment.isoformat()}:{subject}").strip(),
                "title": subject,
                "description": peer[:500],
                "type": Activity.Type.EMAIL,
                "occurred_at": moment,
                "metadata": {"direction": "sent" if sent else "received"},
            }


def sync_mail(connection) -> int:
    since = timezone.now() - HISTORY
    if connection.last_synced_at:
        since = max(since, connection.last_synced_at - OVERLAP)
    created = 0
    with mailbox(connection) as client:
        folders = [("INBOX", False)]
        for line in client.list()[1] or []:
            match = SENT_FOLDER.match(line) if isinstance(line, bytes) else None
            if match:
                folders.append((match["name"].decode(), True))
                break
        for folder, sent in folders:
            created += ingest(
                connection.user, Activity.Source.EMAIL, _messages(client, folder, since, sent), connection=connection
            )
    return created


@register
class ImapProvider(Provider):
    key = "imap"
    name = "Email (IMAP)"
    description = "Message headers from any number of mailboxes, using app passwords."
    connect_method = "credentials"

    def fetch_account(self, connection):
        with mailbox(connection):
            return Account(
                f"{connection.config['username']}@{connection.config['host']}", connection.config["username"]
            )

    def steps(self, connection):
        return [SyncStep("messages", sync_mail)]
