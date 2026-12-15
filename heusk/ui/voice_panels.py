"""Voice controls inside Settings: wizard, live test, counter, vocabulary."""
import os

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
                        btn("Add “Ok Jarvis”", lambda: (dlg.reject(), app.show_wizard(only_ok=True))),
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

    def local_ai(v, dlg):
        import threading
        from PySide6.QtCore import QObject, Signal
        from PySide6.QtWidgets import QProgressBar
        from ..brain import llm as llm_mod

        class B(QObject):
            prog = Signal(float, str)
            done = Signal(str)

        b, cancel = B(dlg), threading.Event()
        status = QLabel(objectName="Hint", wordWrap=True)
        bar = QProgressBar(maximum=1000, visible=False)

        def refresh():
            if llm_mod.installed():
                running = app.llm is not None and app.llm.ready()
                status.setText("Installed (llama.cpp + Qwen3.5-4B, about 3.5 GB). " +
                               ("Running: about 5.5 GB of RAM." if running else "Not running (enable it above, then Save)."))
            else:
                status.setText("Not installed. Download and install: about 3.5 GB, one time, from GitHub (engine) "
                               "and Hugging Face (model). Nothing about you is sent.")
            inst.setVisible(not llm_mod.installed())
            rem.setVisible(llm_mod.installed())

        def install():
            inst.setEnabled(False)
            bar.setVisible(True)
            cancel.clear()

            def work():
                try:
                    llm_mod.install(b.prog.emit, cancel)
                    b.done.emit("")
                except Exception as e:
                    b.done.emit("Paused. It resumes where it stopped next time." if cancel.is_set() else f"Failed: {e}")
            threading.Thread(target=work, daemon=True).start()

        def done(err):
            inst.setEnabled(True)
            bar.setVisible(False)
            refresh()
            if err:
                status.setText(err)

        def remove():
            if QMessageBox.question(dlg, "Heusk", "Remove the local AI (engine and model) from this PC?") == QMessageBox.Yes:
                app.stop_llm()
                llm_mod.remove()
                refresh()

        b.prog.connect(lambda f, t: (bar.setValue(int(f * 1000)), status.setText(t)))
        b.done.connect(done)
        dlg.finished.connect(lambda _: cancel.set())
        inst, rem = btn("Download and install", install), btn("Remove", remove)
        v.addLayout(row(inst, btn("Cancel download", cancel.set), rem))
        v.addWidget(bar)
        v.addWidget(status)
        refresh()

    def privacy(v, dlg):
        from PySide6.QtWidgets import QPlainTextEdit
        v.addWidget(QLabel("Saved preferences (one per line; edit or delete, then Save preferences):", objectName="Hint"))
        box = QPlainTextEdit("\n".join(app.brain.prefs.load()))
        box.setMaximumHeight(110)
        v.addWidget(box)

        def save():
            app.brain.prefs.save(box.toPlainText().splitlines())
            QMessageBox.information(dlg, "Heusk", "Preferences saved.")

        def delete():
            app.brain.prefs.delete_all()
            box.setPlainText("")

        v.addLayout(row(btn("Save preferences", save), btn("Delete all preferences", delete),
                        btn("Clear session now", app.clear_session)))

    def search(v, dlg):
        from ..actions import capture, firefox, ocr
        from .area_select import AreaSelector
        ff = firefox.find_firefox(st.get("search", "firefox_path"))
        v.addWidget(QLabel(f"Firefox: {ff or 'not found (set the path above)'}", objectName="Hint", wordWrap=True))
        info = QLabel(objectName="Hint", wordWrap=True)

        def show_rect():
            r = st.get("search", "tracker_rect")
            info.setText("Quest tracker area: " + ("set." if r else "<b>not set</b> (quest commands need it)."))
        show_rect()

        def select():
            img = capture.grab()
            cur = None
            try:
                cur = tuple(float(x) for x in st.get("search", "tracker_rect").split(","))
            except ValueError:
                pass
            sel = AreaSelector(img, cur)
            sel.selected.connect(lambda r: (st.set("search", "tracker_rect", ",".join(f"{x:.4f}" for x in r)),
                                            st.save(), show_rect()))
            dlg._selector = sel  # keep it alive
            sel.open_on_primary()

        def test():
            app.runner.read_tracker(lambda zones: QMessageBox.information(
                dlg, "Quest tracker", "Could not read the tracker." if isinstance(zones, Exception) else
                ("\n".join(f"{z.name}: " + ", ".join(q.title for q in z.quests) for z in zones) or "No quest found.")
                + f"\n\nOCR languages: {', '.join(ocr.languages()) or 'none'}"))

        v.addLayout(row(btn("Select quest tracker area", select), btn("Test reading", test)))

        def forget():
            from .google_pane import forget_kept_cookies
            if app.window.pane is not None:
                app.window.pane.forget_cookies()
            else:
                forget_kept_cookies()
            QMessageBox.information(dlg, "Heusk", "Google cookies forgotten (consent choice and captcha exemption).")

        v.addLayout(row(btn("Forget Google cookies", forget)))
        v.addWidget(QLabel("Kept between launches, encrypted: only your “Reject all” choice and the proof of a solved "
                           "captcha. All other Google cookies are forgotten when Heusk closes.", objectName="Hint",
                           wordWrap=True))
        v.addWidget(info)

    def diagnostics(v, dlg):
        s = app.perf.summary()
        if not s.get("samples"):
            text = "Performance: first figures in 5 minutes (one line of numbers every 5 minutes, nothing else)."
        else:
            g = s["with_wow"]
            text = (f"Performance over {s['samples']} samples (5 min each): Heusk CPU {s['cpu_pct_machine_avg']} % of the "
                    f"machine on average (max {s['cpu_pct_machine_max']} %), RAM {s['ram_mb_avg']} MB, GPU memory used "
                    f"{s['vram_used_mb_avg']} MB. With WoW running ({g['samples']} samples): Heusk CPU "
                    f"{g['cpu_pct_machine_avg']} %, GPU load {g['gpu_load_pct_avg']} %.")
        v.addWidget(QLabel(text, objectName="Hint", wordWrap=True))
        n = app.net.summary()
        lines = [f"{prog}: " + ", ".join(f"{h} ({d['why']})" for h, d in hosts.items())
                 for prog, hosts in n["connections"].items()]
        v.addWidget(QLabel("Connections since start (Heusk and its programs, checked every 30 s): "
                           + ("; ".join(lines) if lines else "none.")
                           + (f"  UNRECOGNISED: {', '.join(n['unrecognised'])}" if n["unrecognised"] else ""),
                           objectName="Hint", wordWrap=True))

    return {"Logs & diagnostics": diagnostics, "Search & Firefox": search, "Wake word": wake, "Speech & vocabulary": speech, "Local AI": local_ai, "Privacy & context": privacy}
