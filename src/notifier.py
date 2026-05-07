from __future__ import annotations

import logging
from typing import Protocol
from urllib.parse import quote

import requests

from .config import NotifierConfig

log = logging.getLogger(__name__)


class Notifier(Protocol):
    def send(self, title: str, body: str, url: str | None = None) -> None: ...


class ConsoleNotifier:
    def send(self, title: str, body: str, url: str | None = None) -> None:
        log.info("[CONSOLE PUSH] %s\n%s\nURL: %s", title, body, url or "")


class PushoverNotifier:
    """Pushover with priority=2 (emergency) repeats and rings until user acks in-app.

    This is the cleanest match for the "提醒一直到我点击看到" requirement:
    Pushover natively re-rings every `retry` seconds for up to `expire` seconds
    until the user taps Acknowledge in the Pushover app.
    """

    ENDPOINT = "https://api.pushover.net/1/messages.json"

    def __init__(self, cfg: dict):
        self.user = cfg["user_key"]
        self.token = cfg["api_token"]
        self.priority = int(cfg.get("priority", 2))
        self.retry = int(cfg.get("retry", 30))
        self.expire = int(cfg.get("expire", 3600))
        self.sound = cfg.get("sound", "siren")

    def send(self, title: str, body: str, url: str | None = None) -> None:
        payload = {
            "token": self.token,
            "user": self.user,
            "title": title,
            "message": body,
            "priority": self.priority,
            "sound": self.sound,
        }
        if self.priority == 2:
            payload["retry"] = self.retry
            payload["expire"] = self.expire
        if url:
            payload["url"] = url
            payload["url_title"] = "在 Gmail 中打开"
        resp = requests.post(self.ENDPOINT, data=payload, timeout=10)
        resp.raise_for_status()


class BarkNotifier:
    def __init__(self, cfg: dict):
        self.device_key = cfg["device_key"]
        self.server = cfg.get("server", "https://api.day.app").rstrip("/")
        self.level = cfg.get("level", "critical")
        self.sound = cfg.get("sound", "alarm")

    def send(self, title: str, body: str, url: str | None = None) -> None:
        endpoint = f"{self.server}/{self.device_key}/{quote(title)}/{quote(body)}"
        params = {"level": self.level, "sound": self.sound, "isArchive": "1"}
        if url:
            params["url"] = url
        resp = requests.get(endpoint, params=params, timeout=10)
        resp.raise_for_status()


class TelegramNotifier:
    """Telegram Bot API. Use sendMessage with HTML mode and disable_notification=False.

    Telegram has no native ack-and-stop-ringing concept, so the per-rule
    `repeat_interval_seconds` loop in main.py drives "keep poking until read".
    Hard cap: Telegram messages are 4096 chars; we cap body to leave room for
    headers and a trailing "open in Gmail" link.
    """

    HARD_LIMIT = 4000  # safety margin under Telegram's 4096 limit

    def __init__(self, cfg: dict):
        self.token = cfg["bot_token"]
        self.chat_id = cfg["chat_id"]
        self.disable_preview = bool(cfg.get("disable_web_page_preview", True))
        self.endpoint = f"https://api.telegram.org/bot{self.token}/sendMessage"

    def send(self, title: str, body: str, url: str | None = None) -> None:
        text = f"<b>{_html_escape(title)}</b>\n\n{_html_escape(body)}"
        if url:
            text += f'\n\n<a href="{_html_escape(url)}">在 Gmail 中打开</a>'
        if len(text) > self.HARD_LIMIT:
            keep = self.HARD_LIMIT - 200
            text = text[:keep] + "\n\n…(已截断,完整内容请在 Gmail 查看)"
            if url:
                text += f'\n<a href="{_html_escape(url)}">打开邮件</a>'
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": self.disable_preview,
        }
        resp = requests.post(self.endpoint, json=payload, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram sendMessage failed: {data}")


def _html_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def make_notifier(cfg: NotifierConfig) -> Notifier:
    provider = cfg.provider
    if provider == "pushover":
        return PushoverNotifier(cfg.pushover)
    if provider == "bark":
        return BarkNotifier(cfg.bark)
    if provider == "telegram":
        return TelegramNotifier(cfg.telegram)
    if provider == "console":
        return ConsoleNotifier()
    raise ValueError(f"未知的 notifier provider: {provider}")
