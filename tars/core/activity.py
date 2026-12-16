"""Activity history: every tool TARS runs, with its risk level and outcome.

One JSON line per event in ``<tars_home>/logs/activity.jsonl``. Arguments are
shortened and secrets masked before they are written. Ask "what have you
done today?" or open the file from Settings to review it.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

from tars.config.paths import tars_home

_SECRET = re.compile(r"(?i)\b(api[_ -]?key|password|passwd|token|secret|otp|pin)\b(\s*(?:is|=|:)?\s*)\S+")
_MAX_FILE = 2_000_000   # bytes; the oldest half is dropped beyond this


def mask(text: str) -> str:
    return _SECRET.sub(r"\1\2[redacted]", text)


class ActivityLog:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        # Resolved lazily: nothing may touch tars_home() at import time.
        return self._path or tars_home() / "logs" / "activity.jsonl"

    def record(self, tool: str, risk: str, args: str, outcome: str, ok: bool, *,
               confirmed: bool = False, integration: str = "") -> None:
        event = {"time": datetime.now().isoformat(timespec="seconds"), "tool": tool, "risk": risk,
                 "integration": integration, "args": mask(args)[:300], "ok": bool(ok),
                 "confirmed": confirmed, "outcome": mask(outcome)[:300]}
        try:
            path = self.path
            path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                if path.exists() and path.stat().st_size > _MAX_FILE:
                    lines = path.read_text(encoding="utf-8").splitlines()
                    path.write_text("\n".join(lines[len(lines) // 2:]) + "\n", encoding="utf-8")
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def recent(self, limit: int = 20, *, since: datetime | None = None) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        events = []
        for line in reversed(lines):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if since and event.get("time", "") < since.isoformat(timespec="seconds"):
                break
            events.append(event)
            if len(events) >= limit:
                break
        return events

    def describe(self, limit: int = 12, since: datetime | None = None) -> str:
        events = self.recent(limit, since=since)
        if not events:
            return "Nothing in the activity log yet."
        rows = []
        for e in events:
            mark = "ok" if e.get("ok") else "failed"
            how = ", you confirmed" if e.get("confirmed") else ""
            rows.append(f"{e.get('time', '')[11:16]} {e.get('tool')} [{e.get('risk')}{how}] {mark}: "
                        f"{e.get('outcome') or e.get('args')}")
        return "\n".join(rows)


_log: ActivityLog | None = None


def activity_log() -> ActivityLog:
    global _log
    if _log is None:
        _log = ActivityLog()
    return _log
