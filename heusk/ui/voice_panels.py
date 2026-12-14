"""Voice controls inside Settings: wizard, live test, counter, vocabulary."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout

from ..audio import wakeword
from ..speech import components


class LiveTest(QDialog):
    """Shows wake-word scores live. Detections are counted, no command is recorded."""

    def __init__(self, engine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle("Wake word live test")
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Say “Hey Jarvis” a few times, and also talk normally. Nothing is recorded.", wordWrap=True))
        self.base, self.filt = QProgressBar(maximum=100), QProgressBar(maximum=100)
        for name, bar in (("Pretrained model", self.base), ("Personal filter", self.filt)):
            v.addWidget(QLabel(name, objectName="Hint"))
            v.addWidget(bar)
        self.count = 0
        self.hits = QLabel("Detections: 0", objectName="StateLabel")
        v.addWidget(self.hits)
        if engine.detector is None:
            v.addWidget(QLabel("Run the setup wizard first.", objectName="Hint"))
        engine.wake_scores.connect(self._scores)
        engine.live_test = True
        if not engine.mic.running:
            engine.mic.start()
        self.finished.connect(self._close)

    def _scores(self, base, filt, hit):
        self.base.setValue(int(base * 100))
        self.filt.setValue(int(filt * 100))
        if hit:
            self.count += 1
            self.hits.setText(f"Detections: {self.count}")

    def _close(self):
        self.engine.live_test = False
        self.engine.wake_scores.disconnect(self._scores)


def build_extras(app) -> dict:
    eng, st = app.voice, app.settings

    def row(*buttons):
        h = QHBoxLayout()
        for b in buttons:
            h.addWidget(b)
        h.addStretch()
        return h

    def btn(text, fn):
        b = QPushButton(text)
        b.clicked.connect(fn)
        return b

    def wake(v, dlg):
        s = eng.stats
        counter = QLabel(objectName="Hint", wordWrap=True)

        def refresh():
            counter.setText(f"False activations: {s.false} out of {s.activations} wake-word activations, "
                            f"over {s.seconds / 3600:.1f} h of listening ({s.per_hour():.1f} per hour). "
                            "A false activation = wake word detected, then no command.")
        refresh()

        def reset_cal():
            w = st.data["wake_word"]
            w["base_gate"], w["filter_threshold"], w["ignore_seconds"] = 0.1, 0.5, 2.0
            st.save()
            eng.reload_detector()
            QMessageBox.information(dlg, "Heusk", "Calibration reset to defaults (0.1 / 0.5 / 2 s).")
            dlg.reject()

        def delete_rec():
            wakeword.delete_file(wakeword.RECORDINGS_FILE)
            QMessageBox.information(dlg, "Heusk", "Your wake-word recordings were deleted. "
                                    "The personal filter keeps working; retraining will ask for new recordings.")

        v.addLayout(row(btn("Run setup wizard", lambda: (dlg.reject(), app.show_wizard())),
                        btn("Live test", lambda: LiveTest(eng, dlg).exec())))
        v.addLayout(row(btn("Reset calibration", reset_cal), btn("Delete my recordings", delete_rec),
                        btn("Reset counter", lambda: (s.reset(), refresh()))))
        v.addWidget(counter)

    def speech(v, dlg):
        need = st.get("speech", "device") == "gpu"
        ok = components.installed(need)
        v.addWidget(QLabel("Speech components: " + ("installed." if ok else "<b>not installed</b>."),
                           objectName="Hint"))
        if not ok:
            v.addLayout(row(btn("Download now", lambda: (dlg.reject(), app.show_wizard()))))
        v.addLayout(row(btn("Edit my vocabulary", lambda: os.startfile(eng.vocab.user_path)),
                        btn("Reload vocabulary", eng.vocab.reload_user)))
        v.addWidget(QLabel(f"{len(eng.vocab.terms)} vocabulary terms ({len(eng.vocab.user_terms)} of yours).",
                           objectName="Hint"))

    return {"Wake word": wake, "Speech & vocabulary": speech}
