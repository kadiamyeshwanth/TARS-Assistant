from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta
from pathlib import Path

from tars.actions.results import ExecutionResult
from tars.config.paths import tars_home
from tars.memory.storage import read_json, write_json

logger = logging.getLogger(__name__)


class ProductivityAction:
    """Timers, reminders, and a simple to-do list.

    Reminders are saved to ``reminders.json`` and re-armed by ``restore``
    when TARS starts again, so a restart or reboot doesn't lose them. One
    that fell due while TARS was closed is announced as missed. Timers and
    focus sessions are short-lived and stay in memory only.
    """

    MISSED_GRACE = timedelta(hours=24)   # older missed reminders are dropped, not announced

    def __init__(self, tasks_file: Path | None = None, reminders_file: Path | None = None) -> None:
        self._tasks_file = tasks_file or tars_home() / "tasks.json"
        self._reminders_file = reminders_file or self._tasks_file.with_name("reminders.json")
        self._active_timers: list[threading.Timer] = []
        self._lock = threading.Lock()
        raw = read_json(self._tasks_file, {})
        self._tasks: list[str] = raw.get("tasks", [])

    # ------------------------------------------------------------------ #
    # Timer                                                                #
    # ------------------------------------------------------------------ #

    def set_timer(self, duration_str: str, callback=None) -> ExecutionResult:
        """Set a timer. duration_str e.g. '10 minute', '30 second', '1 hour'."""
        seconds = self._parse_duration(duration_str)
        if seconds is None:
            return ExecutionResult(False, f"I couldn't understand that duration: '{duration_str}'.")
        label = self._human_duration(seconds)

        def _fire():
            msg = f"Time's up! Your {label} timer is done."
            logger.info(msg)
            if callback:
                callback(msg)

        t = threading.Timer(seconds, _fire)
        t.daemon = True
        t.start()
        self._active_timers.append(t)
        return ExecutionResult(True, f"Timer set for {label}.")

    # ------------------------------------------------------------------ #
    # Reminders                                                            #
    # ------------------------------------------------------------------ #

    def set_reminder(self, message: str, when: str, callback=None) -> ExecutionResult:
        """Set a reminder for a duration ("10 minutes") or a clock time ("8 PM")."""
        seconds = self._parse_duration(when)
        absolute = seconds is None
        if absolute:
            seconds = self._seconds_until(when)
        if seconds is None:
            return ExecutionResult(False, f"I couldn't understand the time '{when}'. Try 'in 10 minutes' or 'at 8 pm'.")
        label = f"at {when.strip()}" if absolute else f"in {self._human_duration(seconds)}"
        due = datetime.now() + timedelta(seconds=seconds)
        entry = {"id": f"{due.timestamp():.3f}-{len(self._load_reminders())}", "message": message,
                 "due": due.isoformat(timespec="seconds")}
        with self._lock:
            saved = self._load_reminders()
            saved.append(entry)
            self._save_reminders(saved)
        self._arm(entry, seconds, callback)
        what = "" if message in {"that", "this", "it"} else f" to {message}"
        return ExecutionResult(True, f"I'll remind you{what} {label}.")

    def list_reminders(self) -> list[dict]:
        """Saved reminders that haven't fired yet, soonest first."""
        return sorted(self._load_reminders(), key=lambda r: r.get("due", ""))

    def cancel_reminders(self) -> int:
        """Drop every pending reminder (saved and armed). Returns how many were saved."""
        with self._lock:
            count = len(self._load_reminders())
            self._save_reminders([])
        for t in self._active_timers:
            t.cancel()
        self._active_timers.clear()
        return count

    def restore(self, callback=None, now: datetime | None = None) -> list[str]:
        """Re-arm saved reminders after a restart. Returns the missed ones' messages (already announced)."""
        now = now or datetime.now()
        missed: list[str] = []
        keep: list[dict] = []
        with self._lock:
            for entry in self._load_reminders():
                try:
                    due = datetime.fromisoformat(entry["due"])
                except (KeyError, TypeError, ValueError):
                    continue
                if due > now:
                    keep.append(entry)
                elif now - due <= self.MISSED_GRACE:
                    missed.append(f"Missed reminder (it was due at {due:%I:%M %p}): {entry.get('message', '')}")
            self._save_reminders(keep)
        for entry in keep:
            self._arm(entry, max(1, int((datetime.fromisoformat(entry["due"]) - now).total_seconds())), callback)
        if callback:
            for msg in missed:
                callback(msg)
        return missed

    def _arm(self, entry: dict, seconds: int, callback) -> None:
        def _fire():
            msg = f"Reminder: {entry['message']}"
            logger.info(msg)
            with self._lock:
                self._save_reminders([r for r in self._load_reminders() if r.get("id") != entry["id"]])
            if callback:
                callback(msg)

        t = threading.Timer(seconds, _fire)
        t.daemon = True
        t.start()
        self._active_timers.append(t)

    def _load_reminders(self) -> list[dict]:
        data = read_json(self._reminders_file, {})
        items = data.get("reminders", []) if isinstance(data, dict) else []
        return [r for r in items if isinstance(r, dict)]

    def _save_reminders(self, items: list[dict]) -> None:
        write_json(self._reminders_file, {"reminders": items})

    # ------------------------------------------------------------------ #
    # Focus / Pomodoro                                                     #
    # ------------------------------------------------------------------ #

    def start_focus_session(self, minutes_str: str | None = None, callback=None) -> ExecutionResult:
        mins = int(minutes_str) if minutes_str and minutes_str.isdigit() else 25
        result = self.set_timer(f"{mins} minute", callback=callback)
        return ExecutionResult(result.success, f"Focus session started for {mins} minutes. You've got this!")

    # ------------------------------------------------------------------ #
    # To-do                                                                #
    # ------------------------------------------------------------------ #

    def add_task(self, task: str) -> ExecutionResult:
        self._tasks.append(task)
        self._save_tasks()
        return ExecutionResult(True, f"Added to your task list: '{task}'.")

    def list_tasks(self) -> ExecutionResult:
        if not self._tasks:
            return ExecutionResult(True, "Your task list is empty. Either you're very efficient or very neglectful.")
        items = " | ".join(f"{i+1}. {t}" for i, t in enumerate(self._tasks))
        return ExecutionResult(True, f"Your tasks: {items}")

    def clear_tasks(self) -> ExecutionResult:
        count = len(self._tasks)
        self._tasks.clear()
        self._save_tasks()
        return ExecutionResult(True, f"Cleared {count} task{'s' if count != 1 else ''} from your list.")

    # ------------------------------------------------------------------ #
    # Internal                                                             #
    # ------------------------------------------------------------------ #

    def _save_tasks(self) -> None:
        write_json(self._tasks_file, {"tasks": self._tasks, "updated": datetime.now().isoformat()})

    @staticmethod
    def _parse_duration(text: str) -> int | None:
        """Convert '10 minute', '30 second', '1 hour' → seconds."""
        import re
        m = re.search(r"(\d+)\s*(second|sec|minute|min|hour|hr)", text.lower())
        if not m:
            return None
        n, unit = int(m.group(1)), m.group(2)
        if unit.startswith("sec"):
            return n
        if unit.startswith("min"):
            return n * 60
        return n * 3600

    @staticmethod
    def _seconds_until(text: str) -> int | None:
        """Seconds from now until the next occurrence of a clock time like '8 pm', '8:30', '20:00', 'noon'."""
        import re
        lowered = text.strip().lower().replace(".", "")
        if lowered == "noon":
            hour, minute = 12, 0
        elif lowered == "midnight":
            hour, minute = 0, 0
        else:
            m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", lowered)
            if not m:
                return None
            hour, minute = int(m.group(1)), int(m.group(2) or 0)
            meridiem = m.group(3)
            if meridiem == "pm" and hour < 12:
                hour += 12
            elif meridiem == "am" and hour == 12:
                hour = 0
            elif meridiem is None and hour <= 7:
                hour += 12  # "at 6" almost always means this evening, not dawn
        if not (0 <= hour < 24 and 0 <= minute < 60):
            return None
        now = datetime.now()
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return max(1, int((target - now).total_seconds()))

    @staticmethod
    def _human_duration(seconds: int) -> str:
        if seconds < 60:
            return f"{seconds} second{'s' if seconds != 1 else ''}"
        if seconds < 3600:
            m = seconds // 60
            return f"{m} minute{'s' if m != 1 else ''}"
        h = seconds // 3600
        return f"{h} hour{'s' if h != 1 else ''}"
