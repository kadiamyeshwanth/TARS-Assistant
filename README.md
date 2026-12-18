<div align="center">

# TARS

**A voice-first Windows desktop assistant with a real-time 3D robot, a tool-using AI brain, and permissions you control.**

Inspired by TARS from *Interstellar*: four articulated brushed-aluminium slabs that listen, think, gesture while they speak, walk, and fold into a wheel.

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D4)
![Python](https://img.shields.io/badge/python-3.12%2B-3776AB)
![Status](https://img.shields.io/badge/status-beta%201.0.0b1-orange)
![Tests](https://img.shields.io/badge/tests-268%20passing-2ea44f)
![LLM](https://img.shields.io/badge/brain-Groq%20%2B%20local%20Ollama-6E56CF)
![License](https://img.shields.io/badge/license-MIT-blue)

[Features](#features) · [See it](#see-it-in-action) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Safety](#safety-and-privacy) · [Capabilities](docs/CAPABILITIES.md) · [Changelog](CHANGELOG.md)

![TARS answering in the main window](docs/images/main-window.png)

<sub>A real session: the reply and the <code>system_status</code> tool call came from Groq's model reading this PC's live sensors.</sub>

</div>

---

## Features

| | |
| --- | --- |
| **Talks like TARS** | Wake word "TARS", local Whisper speech recognition, neural voice-activity detection, and a deep, steady Kokoro neural voice. Interrupt any time. Adjustable humor, sarcasm, honesty and professionalism. |
| **Thinks with tools** | A streaming LLM brain (Groq, with a local Ollama fallback) that runs real tools: apps, files, terminal, web search with sources, system status, and memory. It never claims something happened unless a tool result says so. |
| **Sees your screen** | Reads on-screen text with Windows' built-in OCR, locally, in about half a second. Optional vision descriptions of the screen or a single camera photo. |
| **Reaches people, with your OK** | Calls through Phone Link, WhatsApp and email drafts, SMTP sending, read-only inbox, Telegram notes to yourself. Every call and sent message waits for your yes. |
| **Runs your home** | Home Assistant control. Locks, doors and alarms always ask first. |
| **Remembers** | Lasting facts about you, a rolling conversation summary, and reminders that survive restarts. |
| **Stays in your control** | Per-integration switches that only you can flip, four permission levels, and an activity history of everything it ran. |

Everything listed works today. What needs setup, and what isn't possible from a laptop (and why), is documented in **[docs/CAPABILITIES.md](docs/CAPABILITIES.md)**.

## See it in action

The robot is the interface. It is drawn live with OpenGL 3.3 (brushed-metal shading, studio reflections, soft shadows, a reflective deck) and moved by a mechanical rig: four slabs on one hip axle, each able to swing, slide along its length and telescope. Its posture and its four screens always show what it is doing.

![TARS in each state](docs/images/stage-states.png)

| State | What you see |
| --- | --- |
| Idle | Small servo adjustments and the occasional fidget. Turns to face you as you orbit. Screens show status, time and personality dials. |
| Listening | Straightens and leans in. The screens become a live microphone meter. |
| Thinking | A stepped, ticking ripple across the slabs while the screens scan. |
| Executing | The inner slabs clunk back and forth. Progress bars. |
| Speaking | Gestures with the loudness of its voice. A waveform and the reply scroll across the screens. |
| Fault | A jolt and a red readout. |

**Body language.** Like physical TARS builds, it expresses itself mostly by sliding the centre slabs against the outer pair. It bows when thanked, laughs at a joke you asked for, nods at a greeting, tilts when it asks you something, and shrugs when it doesn't know. These fire on about 60% of fitting replies, so they never become a tic. Ask directly with "take a bow", "dance", "nod", "shrug" or "tilt your head".

<div align="center">

| Bow | Laugh | Wheel mode |
| :---: | :---: | :---: |
| ![TARS bowing](docs/images/gesture-bow.gif) | ![TARS laughing](docs/images/gesture-laugh.gif) | ![TARS folding into a wheel and rolling](docs/images/wheel-mode.gif) |
| "Thanks, TARS." | "Tell me a joke." | "Wheel mode." |

</div>

Say "come here", "step back" or "turn around" to make it walk with a compass gait. Drag to orbit, scroll to zoom, double-click to reset the camera. Click TARS (or press <kbd>Ctrl</kbd>+<kbd>Space</kbd>) to talk, and press <kbd>Esc</kbd> to interrupt. Machines without OpenGL 3.3 get the same robot from a software renderer automatically.

## Quick start

**Requirements:** Windows 10 or 11, Python 3.12+, a microphone. The first run downloads the Vosk wake-word and Whisper models; the robot and the voice need nothing else.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

### Give it a brain (free)

1. Create a free API key at [console.groq.com](https://console.groq.com/keys).
2. Store it for your Windows user, then restart TARS:

   ```powershell
   [Environment]::SetEnvironmentVariable("GROQ_API_KEY", "paste-your-key-here", "User")
   ```

3. Check everything:

   ```powershell
   python main.py --selftest    # devices, models, OCR, voice detection, brain
   python main.py --brain       # each provider, with a timed live reply
   ```

Optional offline fallback: install [Ollama](https://ollama.com), then `ollama pull qwen2.5:7b` (about 4.7 GB).

### Try saying

```text
Hey TARS, what's on my screen?             Call Ravi
Find my resume and read the summary        Send Priya a WhatsApp saying I'm running late
What's in the news about AI today?         Turn off the bedroom light
Remind me at 6 to call mom                 What have you done today?
Run the tests in my project                Set humor to 60 percent
Remember that my city is Hyderabad         Wheel mode
```

## How it works

Every message, whether spoken, typed or sent to the local API, goes to one brain:

```mermaid
flowchart TD
    subgraph IN["Input"]
        MIC["Microphone"] --> WAKE["Wake word<br/>(Vosk, offline)"] --> VAD["Voice detection<br/>(Silero VAD)"] --> STT["Speech to text<br/>(Whisper, local)"]
        TYPED["Typed text or<br/>local HTTP API"]
    end
    STT --> BRAIN{"Brain"}
    TYPED --> BRAIN
    BRAIN -->|"permission or<br/>personality command"| INSTANT["Handled instantly<br/>(no model involved)"]
    BRAIN -->|"clear command<br/>e.g. open VS Code"| CMD["Command system"]
    BRAIN -->|"everything else"| LLM["Language model, streaming<br/>Groq → local Ollama"]
    LLM <-->|"only switched-on,<br/>on-topic tools"| TOOLS["Tools<br/>apps · files · terminal<br/>web search · screen<br/>calls · messages<br/>smart home · memory"]
    INSTANT --> OUT["Reply on screen and in<br/>Kokoro's neural voice"]
    CMD --> OUT
    LLM --> OUT
    OUT --> STAGE["3D TARS shows<br/>what it is doing"]
```

- **Honest by construction.** Clear lookups (system status, file searches, current events) run before the model answers, so it explains real results instead of guessing. A reply that claims an action or lookup with no tool behind it gets a visible correction.
- **Built for free tiers.** Groq rotates across three models (`openai/gpt-oss-120b`, then `qwen/qwen3.8-27b`, then `openai/gpt-oss-20b`) and waits out short rate limits instead of going offline. Tools are offered only when the conversation is about them, which saves about 750 tokens per small-talk request.
- **Low latency.** Replies stream to the screen and are spoken sentence by sentence while the model is still writing. A 25-case live evaluation (`scripts/eval_brain.py`) passes 25/25, typically starting to answer in under a second.

### Personality

| Dial | Default | Effect |
| --- | --- | --- |
| Humor | 75% | How often a reply carries a dry joke. |
| Sarcasm | 40% | Understated, never cruel. |
| Honesty | 90% | How blunt answers are. It never permits invented facts. |
| Professionalism | 60% | Reins in the jokes and sarcasm. |
| Responses | balanced | Brief, balanced or detailed. |

Change them in the Controls drawer or by voice: "set humor to 60 percent", "turn your sarcasm down", "what's your honesty setting?".

### Voice

[Kokoro](https://github.com/thewh1teagle/kokoro-onnx) (82M parameters, local, CPU) speaks with a fixed blend of two deep voices plus an original mechanical processing chain: one consistent identity, not a clone of anyone. Markdown, code and links stay off the audio; units and technical terms are expanded. The listener uses the Silero VAD model bundled with faster-whisper. In tests with synthetic noise, fans, keyboards and music never started a capture, and speech over a fan ended about 0.6 s after the voice stopped instead of about 3 s.

| Control | Action |
| --- | --- |
| **TALK**, click TARS, <kbd>Ctrl</kbd>+<kbd>Space</kbd> | Listen (interrupts TARS if it is speaking) |
| <kbd>Esc</kbd>, "stop", or saying "TARS" while it talks | Interrupt |
| **MIC** <kbd>Ctrl</kbd>+<kbd>M</kbd> · **PAUSE** <kbd>Ctrl</kbd>+<kbd>P</kbd> · **REPEAT** <kbd>Ctrl</kbd>+<kbd>R</kbd> | Mute, pause or resume, repeat the last reply |
| **LOOP** | Continuous conversation without the wake word |

## Safety and privacy

TARS acts on your computer, so it is built to stay inside clear lines.

```mermaid
sequenceDiagram
    actor You
    participant T as TARS
    participant M as Model
    participant P as Phone Link
    You->>T: "Call Ravi"
    T->>M: request + tools (only switched-on integrations)
    M->>T: call_contact("Ravi")
    T->>T: look up contact · risk = confirm · log it
    T->>You: "Call Ravi Kumar (+91…) through Phone Link?"
    You->>T: "Yes"
    T->>P: tel: link (your phone places the call)
    T->>You: real result, logged as confirmed
```

<img align="right" width="420" src="docs/images/settings-integrations.png" alt="Integration switches in Settings">

- **Integration switches.** Screen reading, vision, camera, calls, WhatsApp, email, Telegram and Home Assistant each have a switch in Settings. You can also say "enable whatsapp", "turn off the camera" or "revoke all permissions". Only local screen reading is on by default.
- **Only you can grant access.** Spoken switch commands are handled before any model sees the text, and no tool can enable an integration. A web page or file TARS reads cannot give it new powers.
- **Four permission levels.** *read*, *low*, *confirm* and *restricted*. Calls, sent emails, unlocking a door, overwriting files and anything else that reaches another person show the exact recipient, number or text and wait for your yes. Only one action can wait at a time, and destructive commands are refused outright.

<br clear="right"/>

- **Activity history.** Every tool run is logged with its level, whether you confirmed it, and its outcome, with secrets masked. Ask "what have you done today?" or open it from Settings.
- **Secrets stay out of files.** API keys and integration credentials are read from environment variables only. They are never written to config, logs or the repository.
- **Private by default.** Wake word, speech recognition, voice, OCR and memory run locally. Data leaves the PC only for the language model and for integrations you switch on; each switch says what it sends where.
- **Guard rails.** Unknown app launches need approval, deletions go to the Recycle Bin, `--dry-run` plans without acting, and Safe Mode allows read-only actions only.

## Integrations

| Integration | Default | Needs |
| --- | --- | --- |
| Screen reading (Windows OCR) | on | nothing, local |
| Screen and camera understanding | off | `GROQ_API_KEY`; the image is sent to Groq for that request |
| Camera (one photo on request, never streamed) | off | a webcam |
| Phone calls | off | Phone Link paired with your phone over Bluetooth |
| WhatsApp drafts | off | WhatsApp Desktop |
| Email | off | drafts: nothing. Sending: `TARS_SMTP_HOST`, `TARS_SMTP_USER`, `TARS_SMTP_PASSWORD` (app password). Inbox: `TARS_IMAP_HOST` |
| Telegram notes to yourself | off | `TARS_TELEGRAM_BOT_TOKEN`, `TARS_TELEGRAM_CHAT_ID` |
| Home Assistant | off | `TARS_HA_URL`, `TARS_HA_TOKEN` |

Contacts live in `contacts.json`. Fill it by voice ("save Ravi's number as 98765 43210"), import a `.vcf` export, or edit the file from Settings. Some features were researched and left out on purpose: automatic WhatsApp sending, calls from a TARS phone number, and answering calls. The [capabilities guide](docs/CAPABILITIES.md) explains why.

## Commands and tools

```powershell
python main.py                                  # the app
python main.py --text "open calculator"         # one command, no UI
python main.py --dry-run --text "move report.docx to Documents"
python main.py --selftest                       # health check
python main.py --brain                          # providers and a live reply
python scripts/eval_brain.py --pace 20          # 25-case live evaluation
python scripts/capture_visuals.py --chat        # regenerate the images in this README
python main.py --startup                        # start with Windows
```

## Data and configuration

Runtime data lives in `%USERPROFILE%\.tars` (override with `TARS_HOME`):

```text
%USERPROFILE%\.tars\
├── config.json        settings, integration switches
├── memory.json        remembered facts
├── conversation.json  rolling summary and recent turns
├── tasks.json         to-do list
├── reminders.json     pending reminders (re-armed on start)
├── contacts.json      people TARS can call or message
├── skills\            your YAML workflows
├── plugins\           your Python plugins
├── models\            speech and voice models
└── logs\
    ├── tars.log
    ├── commands.jsonl  masked audit trail
    └── activity.jsonl  every tool run: level, confirmed or not, outcome
```

> **Renamed from AURA.** On first start TARS moves an existing `%USERPROFILE%\.aura` folder to `.tars`, so nothing is lost, and updates a saved wake word of "aura" to "tars". Environment variables are now `TARS_*`.

## Extend TARS

- **Workflows.** YAML files in `.tars\skills\` map a trigger phrase to normal TARS intents, which still pass the safety policy. See [skills/start_coding.yaml](skills/start_coding.yaml).
- **Plugins.** Python files in `.tars\plugins\` export `PLUGIN` with regex patterns and a handler. Use `risk="confirm"` for actions that need approval. See [examples/plugins/greeter.py](examples/plugins/greeter.py).
- **Local HTTP API.** Enable it in Settings. It listens on `127.0.0.1:8765` with a bearer token from `config.json`, and commands go through the same confirmations as voice.

  ```powershell
  $token = (Get-Content "$env:USERPROFILE\.tars\config.json" | ConvertFrom-Json).api_token
  Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8765/command" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"text":"open calculator","speak":true}'
  ```

  | Method | Endpoint | Auth | Purpose |
  | --- | --- | --- | --- |
  | GET | `/health` | none | availability |
  | GET | `/status` | bearer | version, state, safe mode, pending confirmation |
  | POST | `/command` | bearer | run a text command, optionally spoken |

## Testing

```powershell
python -m unittest discover -s tests
```

268 tests run against an isolated `TARS_HOME` with model backends stubbed. They never touch your data, the network, or your desktop (app launches are recorded, not opened). They cover the brain and its honesty guards, tools and permissions, integrations, voice pipeline and VAD endpointing, personality, the 3D rig and animator, safety policy, API, and more. CI runs the same suite on Windows ([ci.yml](.github/workflows/ci.yml)).

## Packaging

```powershell
python -m pip install pyinstaller
python -m PyInstaller tars.spec --noconfirm
.\dist\TARS\TARS.exe --selftest
```

Compile [installer/tars.iss](installer/tars.iss) with Inno Setup 6 for a per-user installer. Uninstalling keeps your TARS data.

## Project layout

```text
main.py               entry point, CLI, self-test
tars/brain/           providers, conversation loop, tools, web research, memory
tars/integrations/    switches, screen/camera, contacts, calls and messages, email, Telegram, Home Assistant
tars/voice/           audio, wake word, VAD, endpointing, speech-to-text, Kokoro TTS, voice effects
tars/stage/           3D TARS: rig, animator, shaders, OpenGL stage, software fallback, screens
tars/personality/     dials, persona, per-turn style directives
tars/ui/              main window and HUD, settings, tray, onboarding
tars/core/            orchestration, planning, context, audit and activity logs
tars/actions/         Windows, files, browser, media, productivity, git, projects
tars/security/        risk classification and policy
docs/                 capabilities guide, architecture notes, images
scripts/              live brain evaluation, README visuals
tests/                automated tests
```

Implementation guide: [docs/project-log/architecture.md](docs/project-log/architecture.md). Release history: [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE) © 2026 kadiamyeshwanth. Third-party models and libraries keep their own licenses (Kokoro, Vosk, Whisper and Silero VAD are Apache-2.0 or MIT).
