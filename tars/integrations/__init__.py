"""Integrations TARS can use, each with an on/off switch the user controls.

Every tool that reaches beyond "answer a question" belongs to an integration.
A switched-off integration's tools are not offered to the model at all, and
are refused if called anyway, so turning one off revokes it immediately.

Switches are changed only by the user: in Settings, or by saying "enable
whatsapp" / "disable the camera", which is handled before any model sees the
text (see ``commands.py``). No tool can turn an integration on, so text read
from a web page or a file can't grant TARS new powers.

Secrets (tokens, passwords) are read from environment variables only, never
stored in config.json and never shown.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from tars.config.settings import get_settings


@dataclass(frozen=True)
class Integration:
    id: str
    name: str
    what: str                       # one line: what it lets TARS do
    default: bool                   # on for a fresh install?
    env: tuple[str, ...] = ()       # environment variables it needs (secrets live here only)
    aliases: tuple[str, ...] = field(default=())
    privacy: str = ""               # what leaves the PC, if anything

    def missing_env(self) -> list[str]:
        return [name for name in self.env if not os.environ.get(name, "").strip()]


INTEGRATIONS: dict[str, Integration] = {i.id: i for i in (
    Integration("screen", "Screen reading",
                "read the text on your screen with Windows' built-in OCR, on request only", True,
                aliases=("screen reading", "ocr", "screen ocr"), privacy="Stays on this PC."),
    Integration("vision", "Screen and camera understanding",
                "describe what's on your screen or in front of the camera using Groq's vision model", False,
                env=("GROQ_API_KEY",), aliases=("vision", "image understanding"),
                privacy="The screenshot or photo is sent to Groq for that one request."),
    Integration("camera", "Camera",
                "take a single photo from the webcam when you ask, never continuously", False,
                aliases=("camera", "webcam"), privacy="The photo stays on this PC unless vision is also on."),
    Integration("phone", "Phone calls (Phone Link)",
                "start calls to your contacts through Windows Phone Link and your paired phone", False,
                aliases=("calls", "phone calls", "calling", "phone link"),
                privacy="Calls go through your own phone and carrier."),
    Integration("whatsapp", "WhatsApp (desktop app)",
                "open a WhatsApp chat with a message typed in for you; you press Send", False,
                aliases=("whatsapp", "whats app"), privacy="Uses your WhatsApp Desktop app."),
    Integration("email", "Email",
                "draft emails in your mail app; send over SMTP and read your inbox over IMAP if configured", False,
                aliases=("email", "e-mail", "email access"),
                privacy="Sending/reading uses your mail server with credentials from environment variables."),
    Integration("telegram", "Telegram",
                "send you notifications through your own Telegram bot, and open chats in Telegram Desktop", False,
                aliases=("telegram",), privacy="Messages go through Telegram's Bot API."),
    Integration("home", "Home Assistant",
                "read and control your smart-home devices through your Home Assistant server", False,
                env=("TARS_HA_URL", "TARS_HA_TOKEN"), aliases=("home assistant", "smart home"),
                privacy="Talks only to your own Home Assistant server."),
)}


def is_enabled(integration_id: str) -> bool:
    if integration_id not in INTEGRATIONS:
        return True    # core tools (files, web, memory) have no switch of their own
    stored = get_settings().get("integrations") or {}
    value = stored.get(integration_id) if isinstance(stored, dict) else None
    return INTEGRATIONS[integration_id].default if value is None else bool(value)


def set_enabled(integration_id: str, on: bool) -> None:
    settings = get_settings()
    stored = dict(settings.get("integrations") or {})
    stored[integration_id] = bool(on)
    settings.set("integrations", stored)


def find(name: str) -> Integration | None:
    n = " ".join(name.lower().replace("-", " ").split())
    n = n.removeprefix("the ").removesuffix(" integration").removesuffix(" access").strip()
    for integ in INTEGRATIONS.values():
        # Aliases only, not ids: "turn off the screen" means the monitor, not screen reading.
        if n in integ.aliases or n == integ.name.lower():
            return integ
    return None


def status_lines() -> list[str]:
    lines = []
    for integ in INTEGRATIONS.values():
        state = "on" if is_enabled(integ.id) else "off"
        missing = integ.missing_env()
        setup = f" (needs {', '.join(missing)})" if missing else ""
        lines.append(f"{integ.name}: {state}{setup}. {integ.what[0].upper()}{integ.what[1:]}.")
    return lines
