from __future__ import annotations

from typing import TYPE_CHECKING

from .config import Rule

if TYPE_CHECKING:
    from .gmail_client import Message


def extract_fields(rule: Rule, message: "Message") -> dict[str, str]:
    """Run each rule's extractors against subject + body. Return all named-group hits."""
    haystack = f"{message.subject}\n{message.body}"
    results: dict[str, str] = {}
    for extractor in rule.extract_fields:
        for match in extractor.compiled.finditer(haystack):
            for name, value in (match.groupdict() or {}).items():
                if value is not None and name not in results:
                    results[name] = value.strip()
    return results


def format_alert(rule: Rule, message: "Message", fields: dict[str, str]) -> tuple[str, str]:
    """Return (title, body) for the push notification."""
    title = f"[{rule.name}] {message.subject or '新邮件'}"
    lines: list[str] = []
    if fields:
        for k, v in fields.items():
            lines.append(f"{k}: {v}")
        lines.append("")
    snippet = (message.body or "").strip().replace("\r", "")
    if snippet:
        cap = rule.body_max_length
        if cap and len(snippet) > cap:
            snippet = snippet[:cap] + "…"
        lines.append(snippet)
    if not lines:
        lines.append("(邮件无正文)")
    lines.append("")
    lines.append(f"发件人: {message.sender}")
    return title, "\n".join(lines)
