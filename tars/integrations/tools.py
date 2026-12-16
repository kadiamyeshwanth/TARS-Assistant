"""Brain tools for the integrations: screen, camera, contacts, calls, messages,
email, Telegram, Home Assistant, reminders and the activity history.

Risk levels follow ``tars.brain.tools``: anything that reaches another person
(a call, a sent email) or could let someone into the house is ``confirm``:
it returns a question and runs only after the user says yes. Opening a chat
with a typed-in message is ``low`` because the user still presses Send.
"""
from __future__ import annotations

import os
from pathlib import Path

from tars.brain.tools import Tool, ToolResult, _obj, _str
from tars.core.activity import activity_log
from tars.integrations import comms, vision
from tars.integrations.contacts import Contact, ContactBook, normalize_phone
from tars.integrations.home_assistant import HomeAssistant, HomeError

_PHONE_LINK = r"shell:AppsFolder\Microsoft.YourPhone_8wekyb3d8bbwe!App"

# Topics: a tool is offered to the model only when the recent conversation touches its topic.
SCREEN = r"\b(screen|see|look|showing|shown|display|window|error|read (this|that|it)|on my (monitor|pc)|tab|page)\b"
CAMERA = r"\b(camera|webcam|look at|see me|in front|photo|picture|holding|wearing)\b"
PEOPLE = (r"\b(call|ring|dial|phone|message|text|whatsapp|sms|e-?mail|mail|inbox|telegram|contact|number|send|"
          r"tell (him|her|them)|notify|let \w+ know)\b")
HOME = (r"\b(lights?|lamp|fan|ac|air ?con|heater|temperature|thermostat|lock|door|garage|curtains?|blinds?|plug|"
        r"switch|tv|home|bedroom|kitchen|living room|alarm)\b")
REMIND = r"\b(remind|reminders?|alarm)\b"
HISTORY = r"\b(activity|history|log|what (have|did) you|you (did|done))\b"


def _ask(question: str, run) -> ToolResult:
    return ToolResult(True, f"NOT DONE YET. Needs the user's confirmation: \"{question}\" Ask exactly this and stop.",
                      f"awaiting confirmation: {question}", needs_confirmation=question, pending=run)


class IntegrationTools:
    def __init__(self, registry) -> None:
        self.registry = registry
        self.contacts = ContactBook()
        self.home = HomeAssistant()

    # ---- helpers -------------------------------------------------------------

    def _person(self, who: str, need: str) -> tuple[Contact | None, ToolResult | None]:
        """Resolve a name or raw number/address to a contact with the field *need*."""
        who = (who or "").strip()
        if need == "phone" and normalize_phone(who):
            return Contact(name=normalize_phone(who), phone=normalize_phone(who)), None
        if need == "email" and "@" in who and " " not in who:
            return Contact(name=who, email=who), None
        matches = self.contacts.find(who)
        if not matches:
            return None, ToolResult(False, f"No contact called '{who}'. Ask the user for the number or address, "
                                           "and offer to save it with save_contact.", f"no contact {who}")
        with_field = [c for c in matches if getattr(c, need)]
        if not with_field:
            return None, ToolResult(False, f"{matches[0].name} has no {need} saved. Ask the user for it.",
                                    f"{matches[0].name}: no {need}")
        if len(with_field) > 1:
            names = "; ".join(c.label() for c in with_field)
            return None, ToolResult(False, f"Several contacts match '{who}': {names}. Ask which one.",
                                    "ambiguous contact")
        return with_field[0], None

    # ---- screen and camera ------------------------------------------------------

    def read_screen(self) -> ToolResult:
        try:
            lines = vision.ocr_image(vision.grab_screen())
        except vision.VisionError as exc:
            return ToolResult(False, str(exc), "screen OCR failed")
        if not lines:
            return ToolResult(True, "The OCR found no readable text on screen.", "no text on screen")
        return ToolResult(True, "Text on the user's screen right now (Windows OCR, reading order is approximate):\n"
                          + "\n".join(lines), f"read {len(lines)} lines from the screen")

    def look_at_screen(self, question: str = "What is on this screen?") -> ToolResult:
        try:
            image = vision.grab_screen()
            text = vision.ocr_image(image)
            answer = vision.describe_image(image, question)
        except vision.VisionError as exc:
            return ToolResult(False, str(exc), "screen vision failed")
        exact = ("\n\nExact text from OCR (trust this over the description for names and numbers):\n"
                 + "\n".join(text[:120])) if text else ""
        return ToolResult(True, f"Vision model's description of the screen: {answer}{exact}", "looked at the screen")

    def look_through_camera(self, question: str = "What do you see?") -> ToolResult:
        try:
            image = vision.capture_camera()
        except vision.VisionError as exc:
            return ToolResult(False, str(exc), "camera failed")
        from tars import integrations

        if integrations.is_enabled("vision"):
            try:
                return ToolResult(True, "Vision model's description of one camera photo (not kept): "
                                  + vision.describe_image(image, question), "took one camera photo")
            except vision.VisionError as exc:
                return ToolResult(False, str(exc), "camera vision failed")
        try:
            lines = vision.ocr_image(image)
        except vision.VisionError as exc:
            return ToolResult(False, str(exc), "camera OCR failed")
        note = ("Vision is switched off, so only text could be read from the photo (OCR). Tell the user that "
                "describing scenes needs the vision integration on.")
        return ToolResult(True, note + ("\nText found:\n" + "\n".join(lines) if lines else "\nNo text found."),
                          "took one camera photo")

    # ---- contacts ------------------------------------------------------------------

    def find_contact(self, name: str) -> ToolResult:
        matches = self.contacts.find(name)
        if not matches:
            return ToolResult(True, f"No contact matches '{name}'.", "no match")
        return ToolResult(True, "\n".join(c.label() for c in matches), f"{len(matches)} contact(s)")

    def save_contact(self, name: str, phone: str = "", email: str = "", telegram: str = "",
                     nickname: str = "") -> ToolResult:
        try:
            contact, created = self.contacts.save(name, phone, email, telegram, nickname)
        except ValueError as exc:
            return ToolResult(False, str(exc), "contact not saved")
        verb = "Saved" if created else "Updated"
        return ToolResult(True, f"{verb} contact: {contact.label()}.", f"{verb.lower()} {contact.name}")

    def import_contacts(self, path: str) -> ToolResult:
        p = Path(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))
        if p.suffix.lower() != ".vcf" or not p.is_file():
            return ToolResult(False, f"{p} isn't a .vcf file.", "not a vcf")
        count = self.contacts.import_vcf(p)
        return ToolResult(True, f"Imported {count} contacts from {p.name}.", f"imported {count} contacts")

    # ---- calls and messages --------------------------------------------------------

    def call_contact(self, who: str) -> ToolResult:
        person, problem = self._person(who, "phone")
        if problem:
            return problem

        def run() -> ToolResult:
            try:
                comms.launch(comms.call_uri(person.phone))
            except comms.CommsError as exc:
                return ToolResult(False, f"{exc} Set up Phone Link with a paired phone and Bluetooth.", "call failed")
            return ToolResult(True, f"Handed the call to {who_line} to Phone Link; it rings from the "
                                    "user's phone. If Windows asks which app to use, pick Phone Link.",
                              f"call -> {person.name}")

        source = "the number the user gave" if person.name == person.phone else "saved in the user's contacts"
        who_line = person.name if person.name == person.phone else f"{person.name} ({person.phone})"
        result = _ask(f"Call {who_line} through Phone Link?", run)
        result.content += f" (The number is {source}.)"
        return result

    def whatsapp_message(self, who: str, text: str) -> ToolResult:
        person, problem = self._person(who, "phone")
        if problem:
            return problem
        try:
            app = comms.open_whatsapp(person.phone, text)
        except comms.CommsError as exc:
            return ToolResult(False, str(exc), "WhatsApp failed")
        return ToolResult(True, f"Opened {app} on the chat with {person.name} ({person.phone}, from the user's "
                                "contacts) with the message typed in. It is NOT sent: the user reviews it and presses "
                                "Send. Say exactly that.", f"WhatsApp draft -> {person.name}")

    def open_phone_link(self) -> ToolResult:
        try:
            comms.launch(_PHONE_LINK)
        except comms.CommsError as exc:
            return ToolResult(False, str(exc), "Phone Link failed")
        return ToolResult(True, "Opened Phone Link. Text messages have to be typed and sent there by the user; "
                                "Phone Link offers no way for TARS to send them.", "opened Phone Link")

    def email_draft(self, to: str, subject: str, body: str) -> ToolResult:
        person, problem = self._person(to, "email")
        if problem:
            return problem
        try:
            comms.launch(comms.mailto_uri(person.email, subject, body))
        except comms.CommsError as exc:
            return ToolResult(False, str(exc), "draft failed")
        return ToolResult(True, f"Opened a draft to {person.email} in the user's mail app. Not sent.",
                          f"email draft -> {person.email}")

    def email_send(self, to: str, subject: str, body: str) -> ToolResult:
        if not comms.smtp_configured():
            return ToolResult(False, "Sending isn't set up (TARS_SMTP_HOST, TARS_SMTP_USER, TARS_SMTP_PASSWORD "
                                     "environment variables). Offer email_draft instead.", "SMTP not set up")
        person, problem = self._person(to, "email")
        if problem:
            return problem

        def run() -> ToolResult:
            try:
                comms.send_email(person.email, subject, body)
            except comms.CommsError as exc:
                return ToolResult(False, str(exc), "email not sent")
            return ToolResult(True, f"Sent the email to {person.email}.", f"emailed {person.email}")

        preview = body if len(body) <= 160 else body[:157] + "..."
        return _ask(f"Send this email to {person.email}, subject \"{subject}\": \"{preview}\"?", run)

    def email_inbox(self, count: int = 10, unread_only: bool = True) -> ToolResult:
        try:
            mails = comms.recent_emails(int(count), bool(unread_only))
        except comms.CommsError as exc:
            return ToolResult(False, str(exc), "inbox failed")
        if not mails:
            return ToolResult(True, "No unread email." if unread_only else "The inbox is empty.", "no email")
        rows = [f"- {m['from']} | {m['subject']} | {m['date']}" for m in mails]
        return ToolResult(True, "Newest first (left unread):\n" + "\n".join(rows), f"{len(mails)} emails")

    def telegram_notify_me(self, text: str) -> ToolResult:
        try:
            comms.telegram_notify(text)
        except comms.CommsError as exc:
            return ToolResult(False, str(exc), "Telegram failed")
        return ToolResult(True, "Sent to the user's own Telegram chat.", "Telegram note sent")

    def open_telegram_chat(self, who: str) -> ToolResult:
        handle = who.strip()
        if not handle.startswith("@"):
            matches = [c for c in self.contacts.find(who) if c.telegram]
            if len(matches) != 1:
                return ToolResult(False, f"No single contact with a Telegram username matches '{who}'.",
                                  "no Telegram contact")
            handle = matches[0].telegram
        try:
            comms.launch(comms.telegram_chat_uri(handle))
        except comms.CommsError as exc:
            return ToolResult(False, str(exc), "Telegram failed")
        return ToolResult(True, f"Opened the Telegram chat with @{handle.lstrip('@')}.", "opened Telegram chat")

    # ---- smart home ----------------------------------------------------------------

    def home_devices(self, search: str = "") -> ToolResult:
        try:
            items = self.home.states(search)
        except HomeError as exc:
            return ToolResult(False, str(exc), "Home Assistant failed")
        if not items:
            return ToolResult(True, f"No devices match '{search}'.", "no devices")
        rows = [f"- {i['entity_id']} ({i['name']}): {i['state']}{' ' + i['unit'] if i['unit'] else ''}"
                for i in items[:60]]
        return ToolResult(True, "\n".join(rows), f"{len(items)} devices")

    def home_control(self, entity_id: str, action: str, value: float | None = None) -> ToolResult:
        data = {}
        if value is not None:
            data = {"set_temperature": {"temperature": value}, "volume_set": {"volume_level": value}}.get(
                action, {"brightness_pct": value} if action == "turn_on" else {"value": value})

        def run() -> ToolResult:
            try:
                self.home.call(entity_id, action, data)
            except HomeError as exc:
                return ToolResult(False, str(exc), "Home Assistant failed")
            return ToolResult(True, f"Home Assistant ran {action} on {entity_id}.", f"{action} {entity_id}")

        if HomeAssistant.sensitive(entity_id, action):
            return _ask(f"{action.replace('_', ' ').capitalize()} {entity_id}?", run)
        return run()

    # ---- reminders and history -----------------------------------------------------

    def _productivity(self):
        return getattr(getattr(self.registry, "assistant", None), "_productivity", None)

    def list_reminders(self) -> ToolResult:
        prod = self._productivity()
        if prod is None:
            return ToolResult(False, "Reminders aren't available.", "no reminders")
        items = prod.list_reminders()
        if not items:
            return ToolResult(True, "No reminders pending.", "no reminders")
        return ToolResult(True, "\n".join(f"- {r['due'].replace('T', ' ')[:16]}: {r['message']}" for r in items),
                          f"{len(items)} reminders")

    def cancel_reminders(self) -> ToolResult:
        prod = self._productivity()
        if prod is None:
            return ToolResult(False, "Reminders aren't available.", "no reminders")
        count = len(prod.list_reminders())
        if not count:
            return ToolResult(True, "No reminders to cancel.", "no reminders")
        return _ask(f"Cancel all {count} pending reminder{'s' if count != 1 else ''}?",
                    lambda: ToolResult(True, f"Cancelled {prod.cancel_reminders()} reminders.", "reminders cancelled"))

    def activity_history(self, count: int = 12) -> ToolResult:
        return ToolResult(True, activity_log().describe(max(1, min(int(count), 50))), "activity history")


def register_integration_tools(registry) -> None:
    t = IntegrationTools(registry)
    topics = {"read_screen": SCREEN, "look_at_screen": SCREEN, "look_through_camera": CAMERA,
              "home_devices": HOME, "home_control": HOME, "list_reminders": REMIND, "cancel_reminders": REMIND,
              "activity_history": HISTORY}

    def add(tool: Tool) -> None:
        tool.when = topics.get(tool.name, PEOPLE)
        registry.add(tool)
    add(Tool("read_screen", "Read the text currently on the user's screen (local OCR). Use for 'what does this "
             "error say', 'read this to me', questions about what's on screen.", _obj({}), t.read_screen,
             risk="read", integration="screen"))
    add(Tool("look_at_screen", "Describe what's on the user's screen (images, layout, charts) with a vision model, "
             "plus the exact OCR text.", _obj({"question": _str("What to look for or answer.")}), t.look_at_screen,
             risk="read", integration="vision"))
    add(Tool("look_through_camera", "Take ONE photo with the webcam (only when the user asks you to look) and "
             "describe it.", _obj({"question": _str("What to look for.")}), t.look_through_camera,
             risk="low", integration="camera"))
    add(Tool("find_contact", "Look up a saved contact's phone, email or Telegram username.",
             _obj({"name": _str("Name or nickname.")}, ["name"]), t.find_contact))
    add(Tool("save_contact", "Save or update a contact (name plus phone, email and/or Telegram username).",
             _obj({"name": _str("Full name."), "phone": _str("Phone number."), "email": _str("Email address."),
                   "telegram": _str("Telegram @username."), "nickname": _str("What the user calls them, e.g. 'mom'.")},
                  ["name"]), t.save_contact, risk="low"))
    add(Tool("import_contacts", "Import contacts from a .vcf (vCard) file.",
             _obj({"path": _str("Path to the .vcf file.")}, ["path"]), t.import_contacts, risk="low"))
    add(Tool("call_contact", "Phone a contact or number through Phone Link (asks the user first).",
             _obj({"who": _str("Contact name or phone number.")}, ["who"]), t.call_contact,
             risk="confirm", integration="phone"))
    add(Tool("open_phone_link", "Open Phone Link (for SMS, which the user sends there).", _obj({}),
             t.open_phone_link, risk="low", integration="phone"))
    add(Tool("whatsapp_message", "Open WhatsApp on a chat with a message typed in for the user to review and send.",
             _obj({"who": _str("Contact name or phone number."), "text": _str("The message.")}, ["who", "text"]),
             t.whatsapp_message, risk="low", integration="whatsapp"))
    add(Tool("email_draft", "Open a new email draft in the user's mail app (not sent).",
             _obj({"to": _str("Contact name or address."), "subject": _str("Subject."), "body": _str("Body.")},
                  ["to", "subject", "body"]), t.email_draft, risk="low", integration="email"))
    add(Tool("email_send", "Send an email (asks the user first; needs SMTP set up).",
             _obj({"to": _str("Contact name or address."), "subject": _str("Subject."), "body": _str("Body.")},
                  ["to", "subject", "body"]), t.email_send, risk="confirm", integration="email"))
    add(Tool("email_inbox", "List the newest emails (sender, subject, date) without marking them read.",
             _obj({"count": {"type": "integer", "description": "How many (max 50)."},
                   "unread_only": {"type": "boolean", "description": "Only unread (default true)."}}),
             t.email_inbox, risk="read", integration="email"))
    add(Tool("telegram_notify_me", "Send the user themself a note on Telegram (their own bot chat).",
             _obj({"text": _str("The note.")}, ["text"]), t.telegram_notify_me, risk="low", integration="telegram"))
    add(Tool("open_telegram_chat", "Open a Telegram Desktop chat with a contact or @username.",
             _obj({"who": _str("Contact name or @username.")}, ["who"]), t.open_telegram_chat,
             risk="low", integration="telegram"))
    add(Tool("home_devices", "List smart-home devices and their states from Home Assistant, optionally filtered.",
             _obj({"search": _str("Words to filter by, e.g. 'bedroom light'.")}), t.home_devices,
             risk="read", integration="home"))
    add(Tool("home_control", "Control a Home Assistant device: turn_on/turn_off/toggle, lock/unlock, open_cover/"
             "close_cover, set_temperature, media_play/media_pause, volume_set. Locks, doors and alarms ask first.",
             _obj({"entity_id": _str("Entity id from home_devices, e.g. light.bedroom."),
                   "action": _str("The action.", sorted(["turn_on", "turn_off", "toggle", "lock", "unlock",
                                                         "open_cover", "close_cover", "set_temperature",
                                                         "media_play", "media_pause", "volume_set"])),
                   "value": {"type": "number", "description": "Brightness %, temperature or volume 0-1."}},
                  ["entity_id", "action"]), t.home_control, risk="low", integration="home"))
    add(Tool("list_reminders", "List pending reminders (they survive restarts).", _obj({}), t.list_reminders))
    add(Tool("cancel_reminders", "Cancel all pending reminders (asks first).", _obj({}), t.cancel_reminders,
             risk="confirm"))
    add(Tool("activity_history", "What TARS has done recently: tools run, risk level, confirmed or not, outcome.",
             _obj({"count": {"type": "integer", "description": "How many events (max 50)."}}), t.activity_history))
