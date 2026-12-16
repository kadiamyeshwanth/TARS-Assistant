"""Calls and messages through apps and services the user already has.

What is and isn't possible from a Windows laptop (checked December 2026):

* Calls: a PC can't place cellular calls by itself. Windows Phone Link can,
  through a paired phone over Bluetooth. TARS hands it a ``tel:`` link;
  the call is made by the user's own phone and carrier. Internet telephony
  (Twilio and similar) can't present an Indian caller ID for calls inside
  India, so it isn't used.
* WhatsApp: the Business API is paid, per message, and needs a verified
  business, so it doesn't fit a personal assistant. TARS opens WhatsApp
  Desktop on the right chat with the message typed in; the user presses Send.
* SMS: Phone Link has no programmable interface; TARS can only open it.
* Email: a draft in the default mail app (``mailto:``) always works.
  Sending over SMTP and reading over IMAP work when the user has put their
  server details and an app password in environment variables.
* Telegram: the Bot API (free) can message only people who started the
  bot, so TARS uses it to notify the user themself.
"""
from __future__ import annotations

import email.header
import email.utils
import imaplib
import os
import smtplib
import ssl
import urllib.parse
import webbrowser
from email.message import EmailMessage


class CommsError(RuntimeError):
    pass


def launch(uri: str) -> None:
    """Open a URI with whatever app Windows has registered for it."""
    try:
        os.startfile(uri)  # noqa: S606 - URIs built here from validated parts
    except OSError as exc:
        raise CommsError(f"No app on this PC handles {uri.split(':', 1)[0]}: links ({exc.strerror or exc}).") from exc


def call_uri(number: str) -> str:
    return "tel:" + number


def whatsapp_uri(number: str, text: str) -> str:
    query = urllib.parse.urlencode({"phone": number.lstrip("+"), "text": text}, quote_via=urllib.parse.quote)
    return "whatsapp://send?" + query


def whatsapp_web_url(number: str, text: str) -> str:
    return f"https://wa.me/{number.lstrip('+')}?" + urllib.parse.urlencode({"text": text}, quote_via=urllib.parse.quote)


def open_whatsapp(number: str, text: str) -> str:
    """Open the chat with the text filled in. Returns which app was used."""
    try:
        launch(whatsapp_uri(number, text))
        return "WhatsApp Desktop"
    except CommsError:
        webbrowser.open(whatsapp_web_url(number, text))
        return "WhatsApp in the browser"


def mailto_uri(to: str, subject: str, body: str) -> str:
    query = urllib.parse.urlencode({"subject": subject, "body": body}, quote_via=urllib.parse.quote)
    return f"mailto:{urllib.parse.quote(to, safe='@,')}?{query}"


# ---- SMTP / IMAP ------------------------------------------------------------

def _env(name: str, fallback: str = "") -> str:
    return os.environ.get(name, "").strip() or fallback


def smtp_configured() -> bool:
    return all(_env(n) for n in ("TARS_SMTP_HOST", "TARS_SMTP_USER", "TARS_SMTP_PASSWORD"))


def imap_configured() -> bool:
    return bool(_env("TARS_IMAP_HOST") and _env("TARS_IMAP_USER", _env("TARS_SMTP_USER"))
                and _env("TARS_IMAP_PASSWORD", _env("TARS_SMTP_PASSWORD")))


def send_email(to: str, subject: str, body: str, timeout: float = 30.0) -> str:
    if not smtp_configured():
        raise CommsError("Email sending isn't set up (TARS_SMTP_HOST, TARS_SMTP_USER, TARS_SMTP_PASSWORD).")
    host, user = _env("TARS_SMTP_HOST"), _env("TARS_SMTP_USER")
    port = int(_env("TARS_SMTP_PORT", "587"))
    msg = EmailMessage()
    msg["From"] = _env("TARS_SMTP_FROM", user)
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg["Message-ID"] = email.utils.make_msgid()
    msg.set_content(body)
    context = ssl.create_default_context()
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=timeout, context=context) as server:
                server.login(user, _env("TARS_SMTP_PASSWORD"))
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as server:
                server.starttls(context=context)
                server.login(user, _env("TARS_SMTP_PASSWORD"))
                server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise CommsError("The mail server rejected the login. Gmail and Outlook need an app password.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise CommsError(f"Sending failed: {type(exc).__name__}: {exc}") from exc
    return msg["Message-ID"]


def _decode(value: str | None) -> str:
    if not value:
        return ""
    return str(email.header.make_header(email.header.decode_header(value)))


def recent_emails(limit: int = 10, unread_only: bool = True, timeout: float = 30.0) -> list[dict]:
    """Newest messages' sender, subject and date. Read-only: nothing is marked as read."""
    if not imap_configured():
        raise CommsError("Inbox reading isn't set up (TARS_IMAP_HOST plus a user and app password).")
    host = _env("TARS_IMAP_HOST")
    try:
        with imaplib.IMAP4_SSL(host, int(_env("TARS_IMAP_PORT", "993")), timeout=timeout) as box:
            box.login(_env("TARS_IMAP_USER", _env("TARS_SMTP_USER")), _env("TARS_IMAP_PASSWORD", _env("TARS_SMTP_PASSWORD")))
            box.select("INBOX", readonly=True)
            status, data = box.search(None, "UNSEEN" if unread_only else "ALL")
            if status != "OK":
                raise CommsError("The mail server refused the search.")
            ids = data[0].split()[-max(1, min(limit, 50)):]
            out = []
            for msg_id in reversed(ids):
                status, parts = box.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if status != "OK" or not parts or not isinstance(parts[0], tuple):
                    continue
                headers = email.message_from_bytes(parts[0][1])
                out.append({"from": _decode(headers.get("From")), "subject": _decode(headers.get("Subject")),
                            "date": headers.get("Date", "")})
            return out
    except imaplib.IMAP4.error as exc:
        raise CommsError(f"The mail server rejected the login or request: {exc}") from exc
    except OSError as exc:
        raise CommsError(f"Couldn't reach the mail server: {exc}") from exc


# ---- Telegram ----------------------------------------------------------------

def telegram_configured() -> bool:
    return bool(_env("TARS_TELEGRAM_BOT_TOKEN") and _env("TARS_TELEGRAM_CHAT_ID"))


def telegram_notify(text: str, timeout: float = 20.0) -> None:
    """Message the user's own chat through their bot."""
    import requests

    if not telegram_configured():
        raise CommsError("Telegram isn't set up (TARS_TELEGRAM_BOT_TOKEN and TARS_TELEGRAM_CHAT_ID).")
    url = f"https://api.telegram.org/bot{_env('TARS_TELEGRAM_BOT_TOKEN')}/sendMessage"
    try:
        resp = requests.post(url, json={"chat_id": _env("TARS_TELEGRAM_CHAT_ID"), "text": text[:4000]}, timeout=timeout)
    except requests.RequestException as exc:
        raise CommsError(f"Couldn't reach Telegram: {type(exc).__name__}") from exc
    if resp.status_code != 200 or not resp.json().get("ok"):
        raise CommsError(f"Telegram refused the message (HTTP {resp.status_code}).")


def telegram_chat_uri(username: str) -> str:
    return "tg://resolve?domain=" + urllib.parse.quote(username.lstrip("@"))
