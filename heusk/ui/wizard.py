"""Setup wizard: speech components, microphone check, ~10 "Hey Jarvis"
recordings, optional 20 s of normal speech, personal filter training and
validation, permission to keep the recordings (encrypted)."""
import threading

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..audio import wakeword
from ..audio.vad import StreamingVAD
from ..speech import components

N_CLIPS, CLIP_S, SPEECH_S = 10, 2.5, 20


class _Bridge(QObject):
    progress = Signal(float, str)
    done = Signal(object, str)


def _page(title: str, text: str) -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    v = QVBoxLayout(w)
    v.addWidget(QLabel(title, objectName="StateLabel"))
    t = QLabel(text, wordWrap=True)
    t.setTextFormat(Qt.RichText)
    v.addWidget(t)
    return w, v


class SetupWizard(QDialog):
    def __init__(self, engine, settings, parent=None, only_ok: bool = False):
        super().__init__(parent)
        self.engine, self.settings = engine, settings
        self.setWindowTitle("Heusk setup")
        self.resize(560, 380)
        self.stack = QStackedWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(self.stack)
        self.bridge = _Bridge()
        self.cancel_dl = threading.Event()
        self.clips: list[np.ndarray] = []      # "Hey Jarvis"
        self.ok_clips: list[np.ndarray] = []   # "Ok Jarvis"
        self.phrase = "Hey Jarvis"
        self.only_ok = only_ok
        self.speech: list[np.ndarray] = []
        self._buf: list[np.ndarray] = []
        self._build()
        self.finished.connect(self._cleanup)
        engine.cancel(silent=True)
        engine.paused = True
        self.stack.setCurrentIndex(0 if not components.installed(engine._need_cuda()) else 1)
        if only_ok:  # add "Ok Jarvis" to an existing training: reuse the kept "Hey Jarvis" recordings
            kept = None
            try:
                kept = wakeword.load_encrypted(wakeword.RECORDINGS_FILE)
            except Exception:
                pass
            self.clips = list((kept or {}).get("clips", []))
            if not self.clips:
                QTimer.singleShot(0, self, lambda: (QMessageBox.information(
                    self, "Heusk", "Your “Hey Jarvis” recordings were not kept, so the full setup is needed."),
                    self.reject()))
                return
            self.stack.setCurrentIndex(2)
            if not engine.mic.running:
                engine.mic.start()
            QTimer.singleShot(300, self, lambda: self._prepare_clips("Ok Jarvis"))
        elif self.stack.currentIndex() == 1:
            self._start_meter()

    # -- pages -------------------------------------------------------------------
    def _build(self):
        # 0: download
        p, v = _page("Speech components", "Heusk needs two large components that are not in the installer: the "
                     "NVIDIA CUDA libraries (from PyPI) and the Whisper speech model (from Hugging Face), about "
                     "<b>2.8 GB</b> in total. They are downloaded once, checked, and stored on this PC. "
                     "Nothing about you is sent.")
        self.dl_bar = QProgressBar(maximum=1000)
        self.dl_label = QLabel("", objectName="Hint", wordWrap=True)
        v.addWidget(self.dl_bar)
        v.addWidget(self.dl_label)
        v.addStretch()
        row = QHBoxLayout()
        self.dl_btn = QPushButton("Download", objectName="Primary")
        self.dl_btn.clicked.connect(self._download)
        later = QPushButton("Later")
        later.clicked.connect(lambda: (self.cancel_dl.set(), self._go(1)))
        row.addWidget(later)
        row.addStretch()
        row.addWidget(self.dl_btn)
        v.addLayout(row)
        self.stack.addWidget(p)

        # 1: microphone check
        p, v = _page("Microphone check", "Say a few words. The bar should move clearly. If it doesn't, choose "
                     "another microphone in Settings > Microphone.")
        self.meter = QProgressBar(maximum=100, textVisible=False)
        v.addWidget(self.meter)
        v.addStretch()
        v.addLayout(self._nav(lambda: self._go(2, self._prepare_clips), "Next"))
        self.stack.addWidget(p)

        # 2: recordings
        p, v = _page("Say “Hey Jarvis”", "Say it the way you naturally do. Each recording starts by itself and "
                     "lasts 2.5 seconds. About 30 seconds in total.")
        self.rec_label = QLabel("", objectName="StateLabel", alignment=Qt.AlignCenter)
        self.rec_hint = QLabel("", objectName="Hint", wordWrap=True, alignment=Qt.AlignCenter)
        self.rec_bar = QProgressBar(maximum=N_CLIPS)
        self.rec_title = v.itemAt(0).widget()
        for w in (self.rec_label, self.rec_hint, self.rec_bar):
            v.addWidget(w)
        v.addStretch()
        self.skip_ok = QPushButton("Skip “Ok Jarvis”", visible=False)
        self.skip_ok.clicked.connect(self._skip_ok)
        v.addWidget(self.skip_ok, 0, Qt.AlignRight)
        self.stack.addWidget(p)

        # 3: optional normal speech
        p, v = _page("Optional: 20 seconds of normal speech", "Talk normally about anything (not the wake phrase) "
                     "for 20 seconds. This noticeably improves the personal voice filter. You can skip it.")
        self.sp_bar = QProgressBar(maximum=SPEECH_S * 10, textVisible=False)
        v.addWidget(self.sp_bar)
        v.addStretch()
        row = QHBoxLayout()
        skip = QPushButton("Skip")
        skip.clicked.connect(self._train)
        self.sp_btn = QPushButton("Record 20 s", objectName="Primary")
        self.sp_btn.clicked.connect(self._record_speech)
        row.addWidget(skip)
        row.addStretch()
        row.addWidget(self.sp_btn)
        v.addLayout(row)
        self.stack.addWidget(p)

        # 4: training / result
        p, v = _page("Personal voice filter", "")
        self.result = QLabel("Training… (a few seconds)", wordWrap=True)
        v.addWidget(self.result)
        v.addStretch()
        row = QHBoxLayout()
        self.retry_btn = QPushButton("Record again")
        self.retry_btn.clicked.connect(lambda: self._go(2, lambda: self._prepare_clips(
            "Ok Jarvis" if self.only_ok else "Hey Jarvis")))
        self.ok_btn = QPushButton("Continue", objectName="Primary", enabled=False)
        self.ok_btn.clicked.connect(self._ask_keep)
        row.addWidget(self.retry_btn)
        row.addStretch()
        row.addWidget(self.ok_btn)
        v.addLayout(row)
        self.stack.addWidget(p)

        # 5: done
        p, v = _page("Ready", "Say <b>“Hey Jarvis”</b> or press the shortcut (Ctrl+Alt+T by default), then your "
                     "command. Settings > Wake word has a live test, the false-activation counter and retraining.")
        v.addStretch()
        v.addLayout(self._nav(self.accept, "Finish"))
        self.stack.addWidget(p)

    def _nav(self, fn, text):
        row = QHBoxLayout()
        row.addStretch()
        b = QPushButton(text, objectName="Primary")
        b.clicked.connect(fn)
        row.addWidget(b)
        return row

    def _go(self, i, then=None):
        self._stop_capture()
        self.stack.setCurrentIndex(i)
        if i == 1:
            self._start_meter()
        if then:
            then()

    # -- capture helpers --------------------------------------------------------------
    def _stop_capture(self):
        self.engine.capture_sink = None

    def _start_meter(self):
        if not self.engine.mic.running:
            self.engine.mic.start()

        def sink(chunk):
            level = min(100, int(np.sqrt(np.mean((chunk / 32768.0) ** 2)) * 400))
            QTimer.singleShot(0, self, lambda: self.meter.setValue(level))

        self.engine.capture_sink = sink

    def _capture(self, seconds: float, on_done, on_tick=None):
        self._buf = []
        need = int(seconds * 16000)

        def sink(chunk):
            self._buf.append(chunk)
            got = sum(len(c) for c in self._buf)
            if on_tick:
                QTimer.singleShot(0, self, lambda g=got: on_tick(g / need))
            if got >= need:
                self.engine.capture_sink = None
                audio = np.concatenate(self._buf)[:need]
                QTimer.singleShot(0, self, lambda: on_done(audio))

        self.engine.capture_sink = sink

    # -- download --------------------------------------------------------------------------
    def _download(self):
        self.dl_btn.setEnabled(False)
        self.cancel_dl.clear()
        b = self.bridge
        b.progress.connect(lambda f, t: (self.dl_bar.setValue(int(f * 1000)), self.dl_label.setText(t)))
        b.done.connect(self._download_done)

        def work():
            try:
                components.install(self.engine._need_cuda(), b.progress.emit, self.cancel_dl)
                b.done.emit(True, "")
            except components.Cancelled:
                b.done.emit(False, "Download paused. It resumes where it stopped next time.")
            except Exception as e:
                b.done.emit(False, f"Download failed: {e}. Check the connection and try again.")

        threading.Thread(target=work, daemon=True).start()

    def _download_done(self, ok, msg):
        self.bridge.progress.disconnect()
        self.bridge.done.disconnect()
        if ok:
            threading.Thread(target=self.engine._load_whisper, daemon=True).start()
            self._go(1)
        else:
            self.dl_label.setText(msg)
            self.dl_btn.setEnabled(True)

    # -- recordings --------------------------------------------------------------------------
    def _prepare_clips(self, phrase: str = "Hey Jarvis"):
        self.phrase = phrase
        if phrase == "Hey Jarvis":
            self.clips = []
        self.ok_clips = []
        self.rec_title.setText(f"Say “{phrase}”")
        self.skip_ok.setVisible(phrase == "Ok Jarvis" and not self.only_ok)
        self.vad = StreamingVAD()
        self._next_clip()

    def _target(self) -> list:
        return self.clips if self.phrase == "Hey Jarvis" else self.ok_clips

    def _skip_ok(self):
        self._stop_capture()
        self.ok_clips = []
        self._go(3)

    def _next_clip(self, problem: str = ""):
        n = len(self._target())
        self.rec_bar.setValue(n)
        if n >= N_CLIPS:
            if self.phrase == "Hey Jarvis":
                return self._prepare_clips("Ok Jarvis")  # second wake phrase (skippable)
            self._go(3)
            return
        self.rec_label.setText(f"Get ready… ({n + 1}/{N_CLIPS})")
        self.rec_hint.setText(problem)
        QTimer.singleShot(900, self, self._record_clip)

    def _record_clip(self):
        self.rec_label.setText(f"Say “{self.phrase}” now ({len(self._target()) + 1}/{N_CLIPS})")
        self._capture(CLIP_S, self._clip_done)

    def _clip_done(self, clip):
        self.vad.reset()
        speech = sum(p >= 0.5 for p in self.vad.feed(clip.astype(np.float32) / 32768)) * 0.032
        problem = wakeword.clip_problem(clip, speech)
        if self.stack.currentIndex() != 2:  # skipped meanwhile
            return
        if not problem:
            self._target().append(clip)
        self._next_clip(problem or "")

    def _record_speech(self):
        self.sp_btn.setEnabled(False)
        self._capture(SPEECH_S, self._speech_done, lambda f: self.sp_bar.setValue(int(f * SPEECH_S * 10)))

    def _speech_done(self, audio):
        self.speech = [audio[i:i + 48000] for i in range(0, len(audio) - 48000 + 1, 32000)]
        self._train()

    # -- training ------------------------------------------------------------------------------
    def _train(self):
        self._go(4)
        self.ok_btn.setEnabled(False)
        self.result.setText("Training… (a few seconds)")
        b = self.bridge
        b.done.connect(self._trained)

        def work():
            try:
                labels = ["Hey Jarvis"] * len(self.clips) + ["Ok Jarvis"] * len(self.ok_clips)
                b.done.emit(wakeword.train(wakeword.load_base_model(), self.clips + self.ok_clips, self.speech,
                                           labels), "")
            except Exception as e:
                b.done.emit(None, str(e))

        threading.Thread(target=work, daemon=True).start()

    def _trained(self, res, err):
        self.bridge.done.disconnect()
        if not res:
            self.result.setText(f"Training failed: {err}\nPlease record again, close to the microphone.")
            return
        self.res = res
        pp = res["per_phrase"]
        hd, hn = pp.get("Hey Jarvis", (0, 0))
        good = hd >= max(1, hn - 2)
        neg = f"{res['false']} false detections on your normal speech." if self.speech else \
            "Normal speech was skipped: false activations will be measured during normal use."
        per = ", ".join(f"{k}: <b>{d}/{n}</b>" for k, (d, n) in pp.items())
        ok_note = ""
        if "Ok Jarvis" in pp and pp["Ok Jarvis"][0] < pp["Ok Jarvis"][1] - 2:
            ok_note = ("<br>“Ok Jarvis” is not reliably recognised: the pretrained model barely reacts to it. "
                       "“Hey Jarvis” still works. Only Mode C (full training, postponed) could fix this.")
        self.result.setText(
            f"Recognised: {per}. {neg}{ok_note}<br><br>"
            f"Thresholds set from your voice: base gate {res['base_gate']}, filter {res['filter_threshold']}.<br>"
            + ("Validation passed." if good else "<b>Too few recordings were recognised.</b> Record again, "
               "saying it as you normally would."))
        self.result.setTextFormat(Qt.RichText)
        self.ok_btn.setEnabled(good)

    def _ask_keep(self):
        r = self.res
        keep = QMessageBox.question(
            self, "Keep your recordings?",
            "Heusk can keep your wake-phrase recordings on this PC, encrypted for your Windows account "
            "(a few hundred KB), so retraining never asks you to record again. You can delete them at any time "
            "in Settings > Wake word.\n\nKeep them?") == QMessageBox.Yes
        wakeword.save_encrypted(wakeword.FILTER_FILE, r["filter"])
        if keep:
            wakeword.save_encrypted(wakeword.RECORDINGS_FILE, {"clips": self.clips, "ok_clips": self.ok_clips})
        else:
            wakeword.delete_file(wakeword.RECORDINGS_FILE)
        w = self.settings.data["wake_word"]
        w["base_gate"], w["filter_threshold"], w["calibrated"] = r["base_gate"], r["filter_threshold"], True
        self.settings.save()
        self.clips, self.ok_clips, self.speech = [], [], []  # drop audio from RAM
        self.engine.reload_detector()
        self._go(5)

    def _cleanup(self):
        self.cancel_dl.set()
        self._stop_capture()
        self.engine.paused = False
        self.clips, self.ok_clips, self.speech, self._buf = [], [], [], []
