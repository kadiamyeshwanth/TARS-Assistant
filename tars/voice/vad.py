"""Streaming Silero VAD: is this 30 ms frame human speech?

Uses the Silero VAD v6 model that ships inside faster-whisper (MIT
licensed, ~2 MB, already installed with Whisper), run with onnxruntime on
one CPU thread: well under a millisecond per frame. Nothing is downloaded.

The energy endpointer decides *when* sound starts and stops; this decides
whether the sound is a voice, so a fan, a keyboard or a door doesn't open a
capture or keep one alive.
"""
from __future__ import annotations

import logging
from collections import deque
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)

_CHUNK = 512      # samples per model step at 16 kHz (32 ms)
_CONTEXT = 64


def _model_path() -> Path | None:
    try:
        import faster_whisper
    except ImportError:
        return None
    assets = Path(faster_whisper.__file__).parent / "assets"
    found = sorted(assets.glob("silero_vad*.onnx"))
    return found[-1] if found else None


class SileroStream:
    """Feed int16 frames of any length; read the latest speech probability."""

    def __init__(self, path: Path | None = None) -> None:
        import onnxruntime

        path = path or _model_path()
        if path is None:
            raise RuntimeError("Silero VAD model not found (it ships with faster-whisper).")
        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self._session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"],
                                                     sess_options=opts)
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros(_CONTEXT, dtype=np.float32)
        self._buffer = np.zeros(0, dtype=np.float32)
        self.probability = 0.0
        self.recent: deque[float] = deque(maxlen=6)

    def feed(self, frame: np.ndarray) -> float:
        samples = frame.astype(np.float32) / 32768.0
        self._buffer = np.concatenate([self._buffer, samples])
        while self._buffer.shape[0] >= _CHUNK:
            chunk, self._buffer = self._buffer[:_CHUNK], self._buffer[_CHUNK:]
            batch = np.concatenate([self._context, chunk])[None, :]
            out, self._h, self._c = self._session.run(None, {"input": batch, "h": self._h, "c": self._c})
            self._context = chunk[-_CONTEXT:]
            self.probability = float(np.asarray(out).reshape(-1)[0])
            self.recent.append(self.probability)
        return self.probability

    def peak(self, n: int = 6) -> float:
        return max(list(self.recent)[-n:], default=0.0)


_shared: SileroStream | None = None
_failed = False


def shared_vad() -> SileroStream | None:
    """One model for the process; None (energy-only endpointing) if it can't load."""
    global _shared, _failed
    if _shared is None and not _failed:
        try:
            _shared = SileroStream()
        except Exception as exc:   # missing onnxruntime / model: fall back quietly, but say so in the log
            _failed = True
            logger.warning("Silero VAD unavailable, using energy-only endpointing: %s", exc)
    return _shared
