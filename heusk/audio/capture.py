"""Microphone capture: 48 kHz mono -> noise suppression -> 16 kHz int16
chunks of 80 ms, handed to one consumer callback on the audio thread.
Muting closes the stream: Windows then shows no app using the microphone.
A lost or changed device is retried every 2 seconds."""
import logging
import queue
import threading
import time

import numpy as np
import sounddevice as sd
import soxr

from . import denoise

log = logging.getLogger("heusk.audio")
SR_IN, SR_OUT, FRAME, CHUNK = 48000, 16000, 480, 1280


def input_devices() -> list[str]:
    try:
        apis = sd.query_hostapis()
        wasapi = next((i for i, a in enumerate(apis) if "WASAPI" in a["name"]), None)
        return [d["name"] for d in sd.query_devices()
                if d["max_input_channels"] > 0 and (wasapi is None or d["hostapi"] == wasapi)]
    except Exception:
        return []


class MicStream:
    def __init__(self, on_chunk, on_status, settings):
        self.on_chunk, self.on_status, self.settings = on_chunk, on_status, settings
        self._q: queue.Queue = queue.Queue(maxsize=200)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.running = False

    # -- public -----------------------------------------------------------
    def start(self):
        if self.running:
            return
        self._stop.clear()
        self.running = True
        self._thread = threading.Thread(target=self._run, name="heusk-audio", daemon=True)
        self._thread.start()

    def stop(self):
        """Closes the microphone (used for mute and exit)."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._thread = None
        self.running = False

    def restart(self):
        self.stop()
        self.start()

    # -- audio thread --------------------------------------------------------
    def _device(self):
        name = self.settings.get("microphone", "device")
        if name and name != "default":
            for i, d in enumerate(sd.query_devices()):
                if d["name"] == name and d["max_input_channels"] > 0:
                    return i
        return None  # Windows default input

    def _run(self):
        m = self.settings.data["microphone"]
        ns = denoise.create(m["noise_suppression"], m["engine"], m["strength"])
        rs = soxr.ResampleStream(SR_IN, SR_OUT, 1, dtype="float32", quality="HQ")
        out = np.zeros(0, np.float32)
        while not self._stop.is_set():
            try:
                with sd.InputStream(samplerate=SR_IN, channels=1, dtype="float32", blocksize=FRAME,
                                    device=self._device(), callback=self._callback):
                    self.on_status("ok", "")
                    log.info("microphone open (noise suppression: %s)", ns.name)
                    last = time.monotonic()
                    while not self._stop.is_set():
                        try:
                            frame = self._q.get(timeout=0.5)
                        except queue.Empty:
                            if time.monotonic() - last > 2:  # no audio for 2 s: device gone
                                raise sd.PortAudioError("no audio from device")
                            continue
                        last = time.monotonic()
                        out = np.concatenate([out, rs.resample_chunk(ns.process(frame))])
                        while len(out) >= CHUNK:
                            chunk, out = out[:CHUNK], out[CHUNK:]
                            self.on_chunk(np.clip(chunk * 32768, -32768, 32767).astype(np.int16))
            except Exception as e:
                if self._stop.is_set():
                    break
                log.warning("microphone unavailable (%s), retrying", type(e).__name__)
                self.on_status("lost", "Microphone not available: retrying…")
                self._q = queue.Queue(maxsize=200)
                time.sleep(2)
                try:  # refresh the device list (unplugged / new default device)
                    sd._terminate()
                    sd._initialize()
                except Exception:
                    pass
        ns.close()
        log.info("microphone closed")

    def _callback(self, indata, frames, t, status):
        try:
            self._q.put_nowait(indata[:, 0].copy())
        except queue.Full:  # consumer too slow: drop audio rather than grow memory
            pass
