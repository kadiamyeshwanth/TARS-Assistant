"""Spoken permission commands, handled before any model sees the text.

"enable whatsapp", "turn off the camera", "what integrations do you have",
"revoke all permissions", "what have you done today". Because these run on
the user's own words only, no web page or file the model reads can switch an
integration on.
"""
from __future__ import annotations

import re
from datetime import datetime

from tars import integrations
from tars.core.activity import activity_log

_SWITCH = re.compile(
    r"^(?:please\s+)?(?:(enable|disable|allow|revoke|block)\s+(?:the\s+)?(.+?)|"
    r"turn\s+(on|off)\s+(?:the\s+)?(.+?)|turn\s+(?:the\s+)?(.+?)\s+(on|off)|"
    r"(?:give\s+(?:you|tars)\s+)?(?:access\s+to|permission\s+(?:for|to\s+use))\s+(?:the\s+)?(.+?))"
    r"(?:\s+(?:integration|access|permission))?\s*[.!]?$", re.I)
_REVOKE_ALL = re.compile(r"^(?:please\s+)?(?:revoke|disable|turn off)\s+(?:all|every)\s+"
                         r"(?:permissions?|integrations?|access)\s*[.!]?$", re.I)
_LIST = re.compile(r"\b(?:what|which|list|show)\b.*\b(?:integrations?|permissions?)\b", re.I)
_ACTIVITY = re.compile(r"\b(?:activity (?:log|history)|what (?:have|did) you (?:done|do)(?: today)?|"
                       r"show (?:me )?(?:your|the) (?:history|activity))\b", re.I)


def handle_integration_command(text: str) -> str | None:
    t = text.strip()
    if _REVOKE_ALL.match(t):
        for integ in integrations.INTEGRATIONS.values():
            integrations.set_enabled(integ.id, False)
        activity_log().record("permissions", "low", t, "all integrations switched off", True)
        return "Done. Every integration is off: screen, vision, camera, calls, WhatsApp, email, Telegram and smart home."
    if _ACTIVITY.search(t):
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        since = today if "today" in t.lower() else None
        return "Here's what I've done recently:\n" + activity_log().describe(12, since)
    if _LIST.search(t) and not _SWITCH.match(t):
        return "Integrations:\n" + "\n".join(integrations.status_lines())
    m = _SWITCH.match(t)
    if not m:
        return None
    verb = (m.group(1) or m.group(3) or m.group(6) or "on").lower()
    name = m.group(2) or m.group(4) or m.group(5) or m.group(7) or ""
    integ = integrations.find(name)
    if integ is None:
        return None        # "turn on the lights" etc. belongs to someone else
    on = verb in ("enable", "allow", "on") or m.group(7) is not None
    integrations.set_enabled(integ.id, on)
    activity_log().record("permissions", "low", t, f"{integ.name} {'on' if on else 'off'}", True,
                          integration=integ.id)
    if not on:
        return f"{integ.name} is off. I can't use it until you turn it back on."
    missing = integ.missing_env()
    setup = (f" It still needs {', '.join(missing)} set as environment variables before it can work."
             if missing else "")
    privacy = f" {integ.privacy}" if integ.privacy else ""
    return f"{integ.name} is on: I can {integ.what}.{privacy}{setup}"
