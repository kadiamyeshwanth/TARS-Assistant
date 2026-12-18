"""Render the README's images from the real app: the 3D TARS stage in every
state, gesture GIFs, the main window mid-conversation and the Settings window.

    python scripts/capture_visuals.py            # stage, GIFs, settings
    python scripts/capture_visuals.py --chat     # also a live conversation (needs GROQ_API_KEY)

Runs in a throwaway TARS_HOME, so your settings, memory and logs are untouched.
Windows appear briefly on screen while they render. Output: docs/images/.
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["TARS_HOME"] = tempfile.mkdtemp(prefix="tars-visuals-")
OUT = ROOT / "docs" / "images"

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def pump(seconds: float) -> None:
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def save(image, name: str) -> Path:
    path = OUT / name
    image.save(str(path))
    print(f"  {path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB")
    return path


def qimage_to_pil(qimg):
    from PIL import Image

    qimg = qimg.convertToFormat(qimg.Format.Format_RGBA8888)
    ptr = qimg.constBits()
    return Image.frombuffer("RGBA", (qimg.width(), qimg.height()), bytes(ptr), "raw", "RGBA", 0, 1).convert("RGB")


def _state_strip(shots) -> None:
    """One labelled image of every state, cropped to the robot and its reflection."""
    from PIL import Image, ImageDraw, ImageFont

    w, h, label_h = 240, 360, 44
    sheet = Image.new("RGB", (w * len(shots), h + label_h), (11, 13, 16))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("consola.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
    for i, (label, image) in enumerate(shots):
        side = image.width
        box = (int(side * 0.19), int(side * 0.07), int(side * 0.81), int(side * 0.99))   # robot + reflection
        sheet.paste(image.crop(box).resize((w, h), Image.LANCZOS), (i * w, 0))
        width = draw.textlength(label, font=font)
        draw.text((i * w + (w - width) / 2, h + 11), label, fill=(170, 190, 205), font=font)
    path = OUT / "stage-states.png"
    sheet.save(path, optimize=True)
    print(f"  {path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB")


def stage_shots(app) -> None:
    from tars.stage.gl_view import TarsView

    view = TarsView()
    view.resize(720, 720)
    view.auto_orbit = False
    view.setWindowTitle("TARS stage capture")
    view.show()
    pump(1.5)
    if not view.ready:
        raise SystemExit("OpenGL 3.3 stage unavailable; nothing captured.")

    view.set_readout(["TARS 1.0", "HUMOR 75%", "HONESTY 90%", "ALL SYSTEMS NOMINAL"])
    stills = [("idle", "IDLE", 2.0, None), ("listening", "LISTENING", 1.2, "mic"),
              ("thinking", "THINKING", 1.0, None), ("speaking", "SPEAKING", 1.4, "voice"),
              ("executing", "EXECUTING", 1.0, None), ("error", "FAULT", 0.5, None)]
    shots = []
    for state, name, wait, level in stills:
        view.set_state(state)
        start = time.perf_counter()
        while time.perf_counter() - start < wait:
            t = time.perf_counter()
            if level == "mic":
                view.set_mic_level(0.45 + 0.35 * math.sin(t * 9))
            elif level == "voice":
                view.set_mouth_open(0.5 + 0.45 * math.sin(t * 11) * math.sin(t * 3.1))
            if state == "speaking":
                view.set_caption("Absolutely. Humor setting is at 75 percent.")
            pump(0.03)
        shots.append((name, qimage_to_pil(view.grabFramebuffer())))
    _state_strip(shots)
    view.set_state("idle")
    view.set_mouth_open(0)
    view.set_mic_level(0)
    pump(1.0)

    def record(name: str, start, seconds: float, crop=(0.19, 0.07, 0.81, 0.99), width: int = 300,
               fps: int = 15) -> None:
        """A looping GIF of one move, cropped to where the robot is (crop = fractions of the frame)."""
        from PIL import Image

        start()
        frames = []
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            pump(1 / fps)
            image = qimage_to_pil(view.grabFramebuffer())
            box = tuple(int(f * image.width) for f in crop)
            image = image.crop(box)
            frames.append(image.resize((width, int(width * image.height / image.width)), Image.LANCZOS))
        palette = [f.quantize(colors=96, method=2) for f in frames]
        path = OUT / name
        palette[0].save(path, save_all=True, append_images=palette[1:], duration=int(1000 / fps), loop=0,
                        optimize=True)
        print(f"  {path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB, {len(frames)} frames")

    record("gesture-bow.gif", lambda: view.animator.gesture("bow"), 2.9)
    pump(0.6)
    record("gesture-laugh.gif", lambda: view.animator.gesture("laugh"), 1.6)
    pump(0.6)
    record("wheel-mode.gif", view.animator.roll_demo, 7.5, crop=(0.0, 0.03, 1.0, 0.95), width=420, fps=12)
    view.stop()
    view.close()


def settings_shot(app) -> None:
    from tars import integrations
    from tars.ui.settings_panel import SettingsPanel

    integrations.set_enabled("phone", True)
    integrations.set_enabled("whatsapp", True)
    panel = SettingsPanel()
    panel.resize(620, 1080)
    panel.show()
    pump(0.8)
    from PySide6.QtWidgets import QGroupBox

    box = next(g for g in panel.findChildren(QGroupBox) if g.title() == "Integrations and privacy")
    save(box.grab(), "settings-integrations.png")
    panel.close()


class _NoListener:
    user_muted = False

    def __getattr__(self, name):
        return lambda *a, **k: None


def chat_shot(app) -> None:
    from tars.brain.brain import Brain
    from tars.core.assistant import Assistant
    from tars.ui.main_window import MainWindow

    assistant = Assistant(dry_run=True)
    brain = Brain(assistant)
    window = MainWindow(assistant=assistant, listener=_NoListener(), brain=brain)
    window.resize(1280, 760)
    window.show()
    pump(2.0)
    for text in ("Hey TARS, what's your humor setting?", "Give me a quick status of this PC."):
        window._handle(text, voice=False)
        deadline = time.time() + 40
        while time.time() < deadline and window._state not in ("idle", "success"):
            pump(0.2)
        pump(2.5)
    save(window.grab(), "main-window.png")
    window.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chat", action="store_true", help="also capture a live conversation (uses Groq)")
    parser.add_argument("--chat-only", action="store_true", help="only the conversation")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not args.chat_only:
        print("Stage:")
        stage_shots(app)
        print("Settings:")
        settings_shot(app)
    args.chat = args.chat or args.chat_only
    if args.chat:
        print("Conversation:")
        chat_shot(app)


if __name__ == "__main__":
    main()
