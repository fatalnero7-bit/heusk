"""Voice engine: microphone -> wake word / shortcut -> listening (VAD) ->
Whisper -> vocabulary correction -> recognised command text.
Command audio lives in RAM only and is replaced by the next command."""
import json
import logging
import re
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, Signal

from ..core import paths
from ..core.states import State
from ..speech import components
from ..speech.vocabulary import Vocabulary
from ..speech.whisper import Transcriber
from . import sounds, wakeword
from .capture import MicStream
from .vad import CommandEndpoint

log = logging.getLogger("heusk.voice")
WAKE_PREFIX = re.compile(r"^\W*(h?ey|hé|et|é|ok|okay|oké|okey|o\.\s?k\.?)?\W*jarvis\W*", re.I)


class Stats:
    """False-activation counter (stored locally, no audio, no text)."""

    def __init__(self):
        self.path = paths.local_dir() / "wake_stats.json"
        try:
            d = json.loads(self.path.read_text())
        except Exception:
            d = {}
        self.activations, self.false, self.seconds = d.get("activations", 0), d.get("false", 0), d.get("seconds", 0.0)

    def per_hour(self) -> float:
        return self.false / (self.seconds / 3600) if self.seconds > 60 else 0.0

    def save(self):
        self.path.write_text(json.dumps({"activations": self.activations, "false": self.false, "seconds": self.seconds}))

    def reset(self):
        self.activations = self.false = 0
        self.seconds = 0.0
        self.save()


class VoiceEngine(QObject):
    state = Signal(object, str)          # State, detail
    command = Signal(str, str)           # corrected text, language
    wake_scores = Signal(float, float, bool)  # live test: base, filter, detected
    mic_status = Signal(str, str)
    _wake = Signal()
    _endpoint = Signal(str)
    _transcribed = Signal(object, str, str)  # (text|None), lang, error

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.mic = MicStream(self._on_chunk, lambda s, d: self.mic_status.emit(s, d), settings)
        self.vocab = Vocabulary()
        self.whisper = Transcriber()
        self.stats = Stats()
        self.detector = None
        self.live_test = False
        self.paused = False       # wizard open: no activation
        self.capture_sink = None  # wizard recordings
        self.recording = None     # list of chunks while listening
        self.endpoint = None
        self.source = None
        self.busy = False
        self.last_audio = None
        self._lock = threading.Lock()
        self._wake.connect(lambda: self.activate("wake"))
        self._endpoint.connect(self._on_endpoint)
        self._transcribed.connect(self._on_transcribed)
        self._last_save = time.monotonic()
        self._attempt = None

    # -- lifecycle ------------------------------------------------------------
    def start(self):
        self.reload_detector()
        if self.settings.get("speech", "keep_loaded") and components.installed(self._need_cuda()):
            threading.Thread(target=self._load_whisper, daemon=True).start()
        self.mic.start()

    def shutdown(self):
        self.mic.stop()
        self.stats.save()

    def set_muted(self, muted: bool):
        """Muted = microphone stream closed: no wake word, no recording."""
        if muted:
            self.cancel(silent=True)
            self.mic.stop()
        else:
            self.mic.start()

    def restart_audio(self):
        if self.mic.running:
            self.mic.restart()

    def _need_cuda(self) -> bool:
        return self.settings.get("speech", "device") == "gpu"

    def _load_whisper(self):
        try:
            self.whisper.load(self.settings.get("speech", "device"))
        except Exception as e:
            log.error("whisper load failed: %s", type(e).__name__)

    def reload_detector(self):
        w = self.settings.data["wake_word"]
        clf = None
        try:
            clf = wakeword.load_encrypted(wakeword.FILTER_FILE)
        except Exception:
            log.warning("personal voice filter unreadable")
        if clf is None:
            self.detector = None
            log.info("no personal voice filter yet: wake word off until the setup wizard is done")
            return
        model = wakeword.load_base_model()
        with self._lock:
            self.detector = wakeword.Detector(model, clf, w["base_gate"], w["filter_threshold"], w["ignore_seconds"])
        log.info("wake word ready (Mode B)")

    # -- audio thread -------------------------------------------------------------
    def _on_chunk(self, chunk: np.ndarray):
        sink = self.capture_sink
        if sink:
            sink(chunk)
            return
        if self.paused:
            return
        with self._lock:
            det = self.detector
        # The detector always gets the audio, even while a command is recorded, so its
        # memory never holds an old "Hey Jarvis" (that caused phantom re-activations).
        base, filt, hit = det.process(chunk) if det else (0.0, 0.0, False)
        if det:
            self._log_attempt(det, base, filt, hit)
        if self.recording is not None:
            self.recording.append(chunk)
            r = self.endpoint.feed(chunk.astype(np.float32) / 32768)
            if r:
                self._endpoint.emit(r)
            return
        if det is None:
            return
        if self.live_test:
            self.wake_scores.emit(base, filt, hit)
            return
        self.stats.seconds += 0.08
        if time.monotonic() - self._last_save > 60:
            self._last_save = time.monotonic()
            self.stats.save()
        if hit and not self.busy:
            self._wake.emit()

    def _log_attempt(self, det, base, filt, hit):
        """Log each wake attempt's peak scores (numbers only, no audio, no text)."""
        a = self._attempt
        if base >= det.base_gate:
            if a is None:
                a = self._attempt = {"base": 0.0, "filt": 0.0, "hit": False, "quiet": 0}
            a["base"], a["filt"] = max(a["base"], base), max(a["filt"], filt)
            a["hit"] |= hit
            a["quiet"] = 0
        elif a is not None:
            a["quiet"] += 1
            if a["quiet"] >= 12:  # ~1 s below the gate: attempt over
                log.info("wake attempt: base max %.2f (gate %.2f), filter max %.2f (threshold %.2f), %s%s",
                         a["base"], det.base_gate, a["filt"], det.filter_threshold,
                         "DETECTED" if a["hit"] else "not detected", " while busy" if self.busy else "")
                self._attempt = None

    def _quiet_period(self):
        """After a real command, the ignore period starts when it ends. Not after a
        cancelled or empty activation, so the user can retry at once."""
        det = self.detector
        if det:
            det.last = time.monotonic()

    # -- main thread ------------------------------------------------------------------
    def listen_followup(self, seconds: float = 5.0):
        """After a question: listen once more without the wake word."""
        self.activate("followup", seconds)

    def activate(self, source: str, timeout: float | None = None):
        if self.busy:
            if source == "hotkey":  # pressing the shortcut again cancels
                self.cancel()
            return
        if not self.mic.running:
            self.state.emit(State.MUTED, "Microphone muted: unmute to give a command.")
            return
        self.busy, self.source = True, source
        if source == "wake":
            self.stats.activations += 1
        if self.settings.get("shortcut", "sounds"):
            sounds.play("start", self.settings.get("shortcut", "sound_volume"))
        self.endpoint = CommandEndpoint(start_timeout=timeout or self.settings.get("shortcut", "start_timeout_s"),
                                        silence=self.settings.get("shortcut", "end_silence_s"))
        self.recording = []  # the command starts after the wake word, never before
        self.state.emit(State.LISTENING, "Listening…")

    def cancel(self, silent: bool = False):
        if not self.busy:
            return
        was_listening = self.recording is not None
        self.recording, self.endpoint = None, None
        self.busy = False
        if was_listening and self.source == "wake":
            self.stats.false += 1
        if not silent:
            self.state.emit(State.STANDBY, "Cancelled.")

    def _on_endpoint(self, result: str):
        if self.recording is None:
            return
        audio = np.concatenate(self.recording) if self.recording else np.zeros(0, np.int16)
        speech_s, trim = self.endpoint.speech_seconds, self.endpoint.trim
        audio = audio[trim:]  # drop the end of the wake word
        self.recording, self.endpoint = None, None
        if result == "done" and speech_s < 0.3:  # a click or a breath, not a command
            result = "timeout"
        if self.settings.get("shortcut", "sounds"):
            sounds.play("end", self.settings.get("shortcut", "sound_volume"))
        if result == "timeout":
            self.busy = False
            if self.source == "wake":
                self.stats.false += 1
            self.state.emit(State.STANDBY, "No speech heard.")
            return
        self.last_audio = audio  # RAM only, replaced by the next command
        self._transcribe(audio)

    def _transcribe(self, audio: np.ndarray):
        if not components.installed(self._need_cuda()):
            self.busy = False
            self.state.emit(State.ERROR, "Speech components are not installed: open Settings > Speech.")
            return
        self.state.emit(State.PROCESSING, "Recognising…")
        hot = self.vocab.hotwords()

        def work():
            try:
                if self.whisper.model is None:
                    self.whisper.load(self.settings.get("speech", "device"))
                t0 = time.monotonic()
                text, lang = self.whisper.transcribe(audio, hot)
                log.info("transcription %.2f s for %.1f s of audio (%s)", time.monotonic() - t0, len(audio) / 16000,
                         self.whisper.device)
                if not self.settings.get("speech", "keep_loaded"):
                    self.whisper.unload()
                self._transcribed.emit(text, lang, "")
            except Exception as e:
                log.error("transcription failed: %s", type(e).__name__)
                self._transcribed.emit(None, "", type(e).__name__)

        threading.Thread(target=work, name="heusk-whisper", daemon=True).start()

    def _on_transcribed(self, text, lang: str, error: str):
        self.busy = False
        self._quiet_period()
        if text is None:
            self.state.emit(State.ERROR, f"Speech recognition failed ({error}).")
            return
        text = WAKE_PREFIX.sub("", text).strip()
        if not text:
            if self.source == "wake":
                self.stats.false += 1
            self.state.emit(State.STANDBY, "Nothing recognised (no clear speech).")
            return
        corrected = self.vocab.correct(text)
        log.info("command recognised (%s, %d chars)", lang, len(corrected))
        log.debug("command text: %s", corrected, extra={"sensitive": True})
        self.command.emit(corrected, lang)

    def transcribe_with_hints(self, hints: list[str]) -> str | None:
        """Second pass for quest commands: the same command audio (RAM), with the quest
        tracker's names as Whisper hints. Called from a worker thread."""
        if self.last_audio is None or self.whisper.model is None:
            return None
        text, _ = self.whisper.transcribe(self.last_audio, (hints + self.vocab.hotwords())[:50])
        return self.vocab.correct(WAKE_PREFIX.sub("", text).strip(), hints)

    def retranscribe_last(self) -> bool:
        if self.last_audio is None or self.busy:
            return False
        self.busy, self.source = True, "replay"
        self._transcribe(self.last_audio)
        return True
