from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class FieldExtractor:
    pattern: str
    compiled: re.Pattern = field(init=False)

    def __post_init__(self) -> None:
        self.compiled = re.compile(self.pattern, re.MULTILINE | re.DOTALL)


@dataclass
class Rule:
    name: str
    senders: list[str]
    extra_query: str
    extract_fields: list[FieldExtractor]
    repeat_interval_seconds: int
    max_repeats: int
    body_max_length: int  # 0 = unlimited (still bounded by notifier-specific cap)

    def gmail_query(self) -> str:
        sender_clauses = [f"from:{s}" for s in self.senders if s]
        sender_part = " OR ".join(sender_clauses)
        if sender_part and len(sender_clauses) > 1:
            sender_part = f"({sender_part})"
        parts = [p for p in (sender_part, self.extra_query, "is:unread") if p]
        return " ".join(parts)


@dataclass
class GmailConfig:
    credentials_file: str
    token_file: str
    poll_interval_seconds: int


@dataclass
class NotifierConfig:
    provider: str
    pushover: dict[str, Any]
    bark: dict[str, Any]
    telegram: dict[str, Any]
    console: dict[str, Any]


@dataclass
class Config:
    gmail: GmailConfig
    rules: list[Rule]
    notifier: NotifierConfig
    state_file: str
    log_level: str


def load_config(path: str | Path) -> Config:
    path = Path(path)
    with path.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    gmail_raw = raw.get("gmail") or {}
    gmail = GmailConfig(
        credentials_file=gmail_raw.get("credentials_file", "credentials.json"),
        token_file=gmail_raw.get("token_file", "token.json"),
        poll_interval_seconds=int(gmail_raw.get("poll_interval_seconds", 60)),
    )

    rules: list[Rule] = []
    for r in raw.get("rules") or []:
        extractors = [
            FieldExtractor(pattern=item["pattern"]) for item in (r.get("extract_fields") or [])
        ]
        rules.append(
            Rule(
                name=r.get("name", "rule"),
                senders=list(r.get("senders") or []),
                extra_query=str(r.get("extra_query") or ""),
                extract_fields=extractors,
                repeat_interval_seconds=int(r.get("repeat_interval_seconds", 300)),
                max_repeats=int(r.get("max_repeats", 0)),
                body_max_length=int(r.get("body_max_length", 300)),
            )
        )

    if not rules:
        raise ValueError("config.yaml 至少需要配置一条 rules")

    notif_raw = raw.get("notifier") or {}
    notifier = NotifierConfig(
        provider=str(notif_raw.get("provider", "console")).lower(),
        pushover=notif_raw.get("pushover") or {},
        bark=notif_raw.get("bark") or {},
        telegram=notif_raw.get("telegram") or {},
        console=notif_raw.get("console") or {},
    )

    return Config(
        gmail=gmail,
        rules=rules,
        notifier=notifier,
        state_file=str(raw.get("state_file", "state.json")),
        log_level=str(raw.get("log_level", "INFO")).upper(),
    )
