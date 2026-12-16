"""Screen and camera: capture, local OCR, and (opt-in) vision descriptions.

* ``grab_screen`` takes one screenshot of every monitor (Pillow).
* ``ocr_image`` reads text with Windows' built-in OCR engine
  (Windows.Media.Ocr, through PowerShell's WinRT bridge). Nothing is
  downloaded and nothing leaves the PC.
* ``capture_camera`` takes a single frame from the webcam (OpenCV) and
  releases the device at once; nothing is recorded or kept on disk.
* ``describe_image`` sends one image to Groq's vision-capable model. It's
  only reachable when the user has switched the "vision" integration on.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $task.Wait(); $task.Result }
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:TARS_OCR_IMAGE)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { throw 'No OCR language installed (Settings > Time & language > Language).' }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$stream.Dispose()
$lines = @($result.Lines | ForEach-Object { $_.Text })
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json -Compress -InputObject @{ lines = $lines }
"""

# Windows OCR refuses bitmaps larger than this on either side.
_OCR_MAX_SIDE = 4096


class VisionError(RuntimeError):
    pass


def grab_screen():
    """One screenshot covering every monitor, as a PIL image."""
    from PIL import ImageGrab

    try:
        return ImageGrab.grab(all_screens=True)
    except OSError as exc:
        raise VisionError(f"Couldn't capture the screen: {exc}") from exc


def ocr_image(image) -> list[str]:
    """Text lines in a PIL image, read by the Windows OCR engine."""
    img = image.convert("RGB")
    scale = min(1.0, _OCR_MAX_SIDE / max(img.size))
    if scale < 1.0:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    fd, tmp = tempfile.mkstemp(suffix=".png", prefix="tars-ocr-")
    os.close(fd)
    try:
        img.save(tmp, "PNG")
        proc = subprocess.run(
            # -Command ignores trailing arguments, so the path travels in the environment.
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _OCR_SCRIPT],
            env={**os.environ, "TARS_OCR_IMAGE": tmp}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise VisionError(f"Windows OCR didn't run: {exc}") from exc
    finally:
        Path(tmp).unlink(missing_ok=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise VisionError("Windows OCR failed: " + (detail[0] if detail else f"exit {proc.returncode}"))
    try:
        lines = json.loads(proc.stdout.strip() or "{}").get("lines") or []
    except json.JSONDecodeError as exc:
        raise VisionError("Windows OCR returned something unreadable.") from exc
    if isinstance(lines, str):
        lines = [lines]
    return [str(line) for line in lines if str(line).strip()]


def capture_camera(index: int = 0):
    """A single webcam frame as a PIL image. The camera is released before returning."""
    import cv2
    from PIL import Image

    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    try:
        if not cap.isOpened():
            raise VisionError("No camera found, or another app is using it.")
        frame = None
        for _ in range(8):             # the first frames are dark while exposure settles
            ok, grabbed = cap.read()
            if ok:
                frame = grabbed
        if frame is None:
            raise VisionError("The camera didn't return a picture.")
    finally:
        cap.release()
    return Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))


def _groq_key() -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key or os.name != "nt":
        return key
    try:   # set as a User variable after this process started
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as handle:
            return str(winreg.QueryValueEx(handle, "GROQ_API_KEY")[0]).strip()
    except OSError:
        return ""


def describe_image(image, question: str, model: str = "qwen/qwen3.8-27b", timeout: float = 60.0) -> str:
    """Ask Groq's vision model about one image. Raises VisionError when unavailable."""
    import requests

    key = _groq_key()
    if not key:
        raise VisionError("Vision needs a Groq API key (GROQ_API_KEY).")
    img = image.convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    data = base64.b64encode(buf.getvalue()).decode("ascii")
    body = {"model": model, "max_tokens": 600, "temperature": 0.2, "reasoning_effort": "none",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": question + " Describe only what is actually visible; if something is "
                                                    "too small or unclear to read, say so instead of guessing."},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}}]}]}
    try:
        resp = requests.post("https://api.groq.com/openai/v1/chat/completions", json=body, timeout=timeout,
                             headers={"Authorization": f"Bearer {key}"})
    except requests.RequestException as exc:
        raise VisionError(f"Couldn't reach Groq: {type(exc).__name__}") from exc
    if resp.status_code == 429:
        raise VisionError("Groq's vision model is rate-limited right now; try again in a minute.")
    if resp.status_code != 200:
        raise VisionError(f"Groq vision request failed (HTTP {resp.status_code}).")
    try:
        return resp.json()["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, ValueError) as exc:
        raise VisionError("Groq returned an unexpected response.") from exc
