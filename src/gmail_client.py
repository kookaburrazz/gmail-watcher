from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

log = logging.getLogger(__name__)


@dataclass
class Message:
    id: str
    thread_id: str
    sender: str
    subject: str
    body: str
    is_unread: bool

    @property
    def web_url(self) -> str:
        return f"https://mail.google.com/mail/u/0/#inbox/{self.thread_id}"


class GmailClient:
    def __init__(self, credentials_file: str, token_file: str):
        self.credentials_file = credentials_file
        self.token_file = token_file
        self._service = None

    def _build_service(self):
        creds = None
        token_path = Path(self.token_file)
        if token_path.exists():
            creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not Path(self.credentials_file).exists():
                    raise FileNotFoundError(
                        f"找不到 OAuth 凭据文件: {self.credentials_file}。"
                        " 在 Google Cloud Console 创建 OAuth 客户端 (类型: 桌面)"
                        " 并把下载的 JSON 放到此路径。"
                    )
                flow = InstalledAppFlow.from_client_secrets_file(self.credentials_file, SCOPES)
                creds = flow.run_local_server(port=0)
            token_path.write_text(creds.to_json(), encoding="utf-8")
        self._service = build("gmail", "v1", credentials=creds, cache_discovery=False)

    @property
    def service(self):
        if self._service is None:
            self._build_service()
        return self._service

    def search(self, query: str, max_results: int = 50) -> list[str]:
        resp = (
            self.service.users()
            .messages()
            .list(userId="me", q=query, maxResults=max_results)
            .execute()
        )
        return [m["id"] for m in resp.get("messages", [])]

    def get_message(self, message_id: str) -> Message:
        msg = (
            self.service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
        headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
        sender = headers.get("from", "")
        subject = headers.get("subject", "")
        body = _extract_body(msg.get("payload", {}))
        labels = msg.get("labelIds", []) or []
        is_unread = "UNREAD" in labels
        return Message(
            id=msg["id"],
            thread_id=msg.get("threadId", msg["id"]),
            sender=sender,
            subject=subject,
            body=body,
            is_unread=is_unread,
        )

    def is_unread(self, message_id: str) -> bool:
        msg = (
            self.service.users()
            .messages()
            .get(userId="me", id=message_id, format="metadata", metadataHeaders=[])
            .execute()
        )
        return "UNREAD" in (msg.get("labelIds") or [])

    def get_messages(self, message_ids: Iterable[str]) -> list[Message]:
        return [self.get_message(mid) for mid in message_ids]


def _extract_body(payload: dict) -> str:
    """Walk the MIME tree and return the first text/plain body. Falls back to text/html stripped."""
    plain = _walk_for_mime(payload, "text/plain")
    if plain:
        return plain
    html = _walk_for_mime(payload, "text/html")
    if html:
        return _strip_html(html)
    return ""


def _walk_for_mime(part: dict, mime: str) -> str | None:
    if part.get("mimeType") == mime:
        data = part.get("body", {}).get("data")
        if data:
            return _decode_b64url(data)
    for sub in part.get("parts", []) or []:
        found = _walk_for_mime(sub, mime)
        if found:
            return found
    return None


def _decode_b64url(data: str) -> str:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + pad).encode("ascii")).decode("utf-8", errors="replace")


def _strip_html(html: str) -> str:
    import re

    text = re.sub(r"<style[\s\S]*?</style>", "", html, flags=re.IGNORECASE)
    text = re.sub(r"<script[\s\S]*?</script>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()
