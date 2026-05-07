from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class AlertState:
    """Tracks how many times we've alerted on a single Gmail messageId."""

    message_id: str
    rule_name: str
    first_alerted_at: float
    last_alerted_at: float
    repeat_count: int


@dataclass
class State:
    alerts: dict[str, AlertState] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "alerts": {
                k: {
                    "message_id": v.message_id,
                    "rule_name": v.rule_name,
                    "first_alerted_at": v.first_alerted_at,
                    "last_alerted_at": v.last_alerted_at,
                    "repeat_count": v.repeat_count,
                }
                for k, v in self.alerts.items()
            }
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "State":
        alerts = {
            k: AlertState(
                message_id=v["message_id"],
                rule_name=v["rule_name"],
                first_alerted_at=float(v["first_alerted_at"]),
                last_alerted_at=float(v["last_alerted_at"]),
                repeat_count=int(v["repeat_count"]),
            )
            for k, v in (raw.get("alerts") or {}).items()
        }
        return cls(alerts=alerts)


def load_state(path: str | Path) -> State:
    p = Path(path)
    if not p.exists():
        return State()
    with p.open("r", encoding="utf-8") as f:
        return State.from_dict(json.load(f))


def save_state(state: State, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state.to_dict(), f, ensure_ascii=False, indent=2)
    tmp.replace(p)


def now() -> float:
    return time.time()
