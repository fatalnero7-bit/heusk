"""Two short, discreet tones (not speech): start and end of listening."""
import io
import sys
import wave

import numpy as np

from ..core import paths


def _tone(path, freqs, ms=90, vol=0.18):
    sr = 44100
    parts = []
    for f in freqs:
        t = np.arange(int(sr * ms / 1000)) / sr
        env = np.minimum(1, np.minimum(t, t[::-1]) / 0.012)
        parts.append(np.sin(2 * np.pi * f * t) * env * vol)
    x = (np.concatenate(parts) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


def _file(name, freqs):
    d = paths.local_dir() / "sounds"
    d.mkdir(exist_ok=True)
    p = d / name
    if not p.exists():
        _tone(p, freqs)
    return p


def play(kind: str) -> None:
    if sys.platform != "win32":
        return
    import winsound

    p = _file("start.wav", (660, 990)) if kind == "start" else _file("end.wav", (880, 587))
    winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
