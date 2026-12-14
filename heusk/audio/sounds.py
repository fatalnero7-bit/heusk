"""Two short, discreet tones (not speech): start and end of listening."""
import io
import sys
import wave

import numpy as np

from ..core import paths


def _tone(path, freqs, vol, ms=70):
    sr = 44100
    parts = []
    for f in freqs:
        t = np.arange(int(sr * ms / 1000)) / sr
        env = np.sin(np.pi * t / t[-1]) ** 2  # smooth rise and fall, no click
        parts.append(np.sin(2 * np.pi * f * t) * env * vol)
    x = (np.concatenate(parts) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(x.tobytes())


def _file(name, freqs, volume):
    d = paths.local_dir() / "sounds"
    d.mkdir(exist_ok=True)
    p = d / f"{name}-{volume}.wav"
    if not p.exists():
        for old in d.glob(f"{name}*.wav"):
            old.unlink(missing_ok=True)
        _tone(p, freqs, 0.25 * volume / 100)  # default 15 % = quiet
    return p


def play(kind: str, volume: int = 15) -> None:
    if sys.platform != "win32":
        return
    import winsound

    # low, soft tones (not piercing)
    p = _file("start", (440, 554), volume) if kind == "start" else _file("end", (554, 440), volume)
    winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
