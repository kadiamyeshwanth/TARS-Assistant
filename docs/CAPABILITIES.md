# TARS capabilities: what works, what needs setup, what isn't possible

The rule for this list is the same as for TARS itself: nothing is listed as
working unless it does, and every "no" explains why. Checked December 2026, on
Windows 11 in India.

Status key: **Works**: works out of the box. **Setup**: works once you add
the details listed. **Draft**: TARS prepares it and you finish it. **No**:
not possible from a laptop, with the reason.

## Permission levels

Every tool TARS can run has one of four levels. Each run is written to the
activity history (`~/.tars/logs/activity.jsonl`, or say "what have you done
today?"), with its level, whether you confirmed it, and the outcome. Secrets
are masked first.

| Level | Meaning | Examples |
| --- | --- | --- |
| read | Looks only | reading the screen, listing devices, searching the web, reading files |
| low | Small, reversible actions | opening apps, a WhatsApp chat with a typed message, a light on/off |
| confirm | Always asks first, with the exact recipient, number or text | calls, sending email, unlocking a door, overwriting files, cancelling reminders |
| restricted | Refused | destructive commands (`format`, recursive deletes of system folders) |

**Integration switches.** Each integration below has an on/off switch in
Settings → Integrations and privacy. You can also say "enable whatsapp",
"turn off the camera", "revoke all permissions" or "what integrations do you
have?". A switched-off integration's tools are neither offered to the model
nor run if it asks anyway, so switching off takes effect immediately. Only
you can flip a switch: spoken switch commands are handled before any model
sees the text, and no tool can enable an integration. A web page or file
TARS reads can't grant it new powers.

**Interrupting.** Saying the wake word while TARS talks stops it
(barge-in). Esc, or clicking TARS while it talks, cancels the current turn,
including a rate-limit wait. Any yes/no question is cancelled by "no" or by saying
something else.

**Defaults.** Screen reading (local OCR) is on. Everything that sends data
anywhere or reaches another person is off until you switch it on.

## Voice and conversation

| Capability | Status | Notes |
| --- | --- | --- |
| Wake word "TARS" / "hey TARS" | Works | Offline (Vosk). Sound-alikes such as "stars" and "cars" are rejected. |
| Speech recognition | Works | Whisper base.en, local. |
| Neural voice-activity detection | Works | Silero VAD v6, bundled with faster-whisper: no download, under 1 ms per frame. Measured on synthetic speech plus noise: fan, keyboard and tone noise never started a capture (energy-only started on 2 of 3). Speech over a fan ended about 0.6 s after the voice instead of about 3 s. Switch: `vad_enabled` in config.json. |
| Barge-in, continuous conversation, follow-ups | Works | |
| TARS voice | Works | Kokoro neural voice (local), fixed blend, mechanical processing dial. |
| Humor, honesty and other dials | Works | "set humor to 60 percent", or the Controls drawer. |

## A. Phone calls

| Capability | Status | Notes |
| --- | --- | --- |
| "Call Ravi" | Setup | Needs Phone Link paired with your Android phone or iPhone, with Bluetooth on both. TARS asks "Call Ravi Kumar (+91…) through Phone Link?" and on yes hands Windows a `tel:` link, so the call is made by your own phone and carrier. If Windows asks which app to use, pick Phone Link once. Switch: Phone calls. |
| Calls from TARS's own number (Twilio and similar) | No | Twilio's India guidelines say calls to Indian numbers must come from non-Indian numbers, and Indian numbers can't be bought for this. A foreign number calling your contacts isn't useful. [Twilio India voice guidelines](https://www.twilio.com/en-us/guidelines/in/voice) |
| Answering calls, call summaries, taking messages | No | Phone Link has no programmable interface, so other apps can't answer, record or transcribe its calls. Recording calls also needs everyone's consent. |

## B. Messaging

| Capability | Status | Notes |
| --- | --- | --- |
| WhatsApp message | Draft | Opens WhatsApp Desktop (installed) on the right chat with your message typed in; you press Send. Falls back to WhatsApp Web. Switch: WhatsApp. |
| Fully automatic WhatsApp sending | No | Needs the WhatsApp Business Platform: a verified business, a separate number, and per-message fees (about ₹0.86 per marketing message and ₹0.115 per utility message in India, 2026, plus provider fees and GST). Automating the personal app breaks WhatsApp's terms and risks a ban. [Meta pricing](https://developers.facebook.com/docs/whatsapp/pricing) |
| SMS | Draft | "Open Phone Link" opens it; you type and send there. Phone Link offers no way to send SMS from another app. |
| Email draft | Works | Opens a draft in your default mail app (`mailto:`). Switch: Email. |
| Send email | Setup | SMTP. Set `TARS_SMTP_HOST`, `TARS_SMTP_PORT` (default 587, or 465), `TARS_SMTP_USER`, `TARS_SMTP_PASSWORD` (an app password; Gmail and Outlook require one) and optionally `TARS_SMTP_FROM`. Always asks first, showing recipient, subject and text. |
| Read inbox | Setup | IMAP, read-only: messages stay unread. `TARS_IMAP_HOST` (e.g. imap.gmail.com) plus `TARS_IMAP_USER` and `TARS_IMAP_PASSWORD` (default to the SMTP ones). |
| Telegram notifications to yourself | Setup | Create a bot with @BotFather (free), send it a message, then set `TARS_TELEGRAM_BOT_TOKEN` and `TARS_TELEGRAM_CHAT_ID`. "Send me that on Telegram". |
| Telegram chat with a contact | Works | Opens Telegram Desktop (installed) on their chat. Telegram bots can only message people who started them, so TARS doesn't send to others. |
| Contacts | Works | `~/.tars/contacts.json`. "Save Ravi's number as 98765 43210", import a `.vcf` export (Google Contacts → Export → vCard), or edit the file (Settings → Contacts file). Windows doesn't let other apps read Phone Link's contacts. 10-digit numbers get +91 (`default_country_code`). |

Messages to other people are never sent without your yes. Drafts are only
typed in, and you press Send.

## C. Desktop control

| Capability | Status | Notes |
| --- | --- | --- |
| Apps, windows, folders, websites, media, volume, lock, screenshots | Works | Existing command system; risky actions ask. |
| Files: find, read (txt, code, PDF, DOCX), write | Works | Overwrites and anything outside your folders ask first. |
| Terminal commands | Works | Read-only allowlist runs directly; anything else asks; destructive commands are refused. |
| Read the screen ("what does this error say?") | Works | Windows' built-in OCR, local: about 0.5 s on a 1080p screen, exact text. Switch: Screen reading. |
| Understand the screen (images, layout) | Setup | Groq's vision-capable model (`qwen/qwen3.8-27b`, already on your key). The screenshot is sent to Groq for that request only. Answers include the exact OCR text, because the vision model's counts and small text can be wrong. Switch: Screen and camera understanding. |
| Clicking and typing inside other apps | No | Not implemented: reliable, safe UI automation needs per-app accessibility handling. Use keyboard commands or app links instead. |

## D. Internet research

| Capability | Status | Notes |
| --- | --- | --- |
| Web and news search with sources | Works | DuckDuckGo, no key; reads pages; current-events questions always search first. |
| Weather, calendar (iCal URL) | Works | |

## E. Scheduling

| Capability | Status | Notes |
| --- | --- | --- |
| Reminders | Works | Saved to `~/.tars/reminders.json` and re-armed when TARS starts. One that fell due while TARS was closed is announced as missed (up to 24 h late). "What reminders do I have?", "cancel my reminders" (asks). |
| Timers, focus sessions | Works | In memory: short-lived by design. |
| To-do list | Works | `tasks.json`. |
| Writing to Google or Outlook calendars | No | Not implemented: needs OAuth app registration. Reading via a private iCal URL works. |

## F. Smart home

| Capability | Status | Notes |
| --- | --- | --- |
| Lights, switches, fans, climate, media, locks, covers | Setup | Through [Home Assistant](https://www.home-assistant.io/) (free, open source, local, thousands of device brands). Set `TARS_HA_URL` (e.g. `http://homeassistant.local:8123`) and `TARS_HA_TOKEN` (Profile → Long-lived access tokens). Locks, doors, garage, alarms and valves always ask first. Switch: Home Assistant. |

## G. Camera and vision

| Capability | Status | Notes |
| --- | --- | --- |
| "Look through the camera" | Setup | Off by default. When on, TARS takes one photo only when you ask, never streams, and releases the camera at once, so the camera light blinks once. The photo isn't saved. With Vision off it can only read text in the photo (local OCR). With Vision on it's described by Groq's model. Switches: Camera, and Screen and camera understanding. |
| Continuous presence or face detection | No | Deliberately not built: always-on camera use conflicts with the privacy requirement. |

## H. Memory

| Capability | Status | Notes |
| --- | --- | --- |
| Long-term memory | Works | "Remember that…", "what do you remember about me?", "forget …"/"forget everything". Secrets are refused. Switch: memory_enabled. |
| Activity history | Works | See Permission levels above. |

## I. Multi-step tasks

| Capability | Status | Notes |
| --- | --- | --- |
| Plan, act and check over several tools | Works | Up to 6 tool rounds per request. Each result is checked before the next step, and TARS stops at the first failure or confirmation. Only one action can wait for a yes at a time, and later actions in the same turn don't run. After a confirmed action, its real result is reported even if the model then goes offline. |
| Background agents that run for hours | No | Not built. |

## J. Extras

| Capability | Status | Notes |
| --- | --- | --- |
| Translation, study help, document summaries | Works | Through the language model and the file tools. |
| Shopping, booking, payments, trading | No | Deliberately not automated. TARS may research options but never buys, books or pays. |

## Free-tier note

Groq's free tier allows 8,000 tokens a minute per model. Each request
re-sends the persona, the rules and the tool list, so TARS offers only the
tools relevant to the conversation: small talk sends about 2,100 characters
of tool definitions instead of about 11,500 with everything switched on. When
all three Groq models are rate-limited, TARS waits up to 12 s rather than
going offline.
