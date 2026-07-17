"""Gmail integration for JobPilot send/poll flows.

One-time setup outside the running app: run Google's standard OAuth
installed-app flow locally with these scopes, then paste the resulting
serialized google.oauth2.credentials.Credentials JSON into
GMAIL_OAUTH_TOKEN_JSON. The backend only reads that token at runtime; it
does not launch an interactive consent flow.
"""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import datetime, timezone
from email.message import EmailMessage
from functools import lru_cache

from config.config import get_settings

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
]


@lru_cache(maxsize=1)
def _get_gmail_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    token_json = get_settings().GMAIL_OAUTH_TOKEN_JSON
    if not token_json:
        raise RuntimeError("GMAIL_OAUTH_TOKEN_JSON is not configured")

    token_info = json.loads(token_json)
    credentials = Credentials.from_authorized_user_info(token_info, scopes=GMAIL_SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())

    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


async def send_email(
    to: str,
    subject: str,
    body_text: str,
    attachment_bytes: bytes,
    attachment_filename: str,
) -> str:
    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body_text)
    message.add_attachment(
        attachment_bytes,
        maintype="application",
        subtype="pdf",
        filename=attachment_filename,
    )

    encoded = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    service = _get_gmail_service()
    response = await asyncio.to_thread(
        service.users().messages().send(userId="me", body={"raw": encoded}).execute
    )
    return str(response["id"])


async def list_new_messages(since_iso: str) -> list[dict]:
    after = _unix_timestamp(since_iso)
    service = _get_gmail_service()
    response = await asyncio.to_thread(
        service.users()
        .messages()
        .list(userId="me", q=f"after:{after}", maxResults=50)
        .execute
    )
    message_refs = response.get("messages") or []
    messages: list[dict] = []

    for ref in message_refs:
        message_id = ref.get("id")
        if not message_id:
            continue
        detail = await asyncio.to_thread(
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="metadata", metadataHeaders=["From", "Subject"])
            .execute
        )
        headers = {
            header.get("name", "").lower(): header.get("value", "")
            for header in detail.get("payload", {}).get("headers", [])
        }
        messages.append(
            {
                "id": str(detail.get("id") or message_id),
                "from": headers.get("from", ""),
                "subject": headers.get("subject", ""),
                "snippet": detail.get("snippet", ""),
                "internal_date": _internal_date_to_iso(detail.get("internalDate")),
            }
        )

    return messages


def _unix_timestamp(value: str) -> int:
    normalized = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _internal_date_to_iso(value: str | int | None) -> str:
    try:
        timestamp = int(value or 0) / 1000
    except (TypeError, ValueError):
        timestamp = 0
    if timestamp <= 0:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
