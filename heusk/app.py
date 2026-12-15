"""Heusk application controller (Stage 2: core app, no voice yet)."""
import argparse
import logging
import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .audio.capture import input_devices
from .audio.engine import VoiceEngine
from .core import cpu, debug_report, install_layout, logging_setup, paths, update_check, winutil
from .actions.runner import ActionRunner
from .brain import llm as llm_mod
from .brain.brain import Brain
from .core.hotkey import GlobalHotkey
from .core.settings import Settings
from .core.states import State, StateHolder
from .ui.main_window import MainWindow
from .ui.settings_dialog import SettingsDialog
from .ui.voice_panels import build_extras
from .ui.wizard import SetupWizard
from .ui.theme import QSS
from .version import __version__

log = logging.getLogger("heusk")
INSTANCE_NAME = "Heusk-" + (os.environ.get("USERNAME") or "user")


def resource(name: str) -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return str(base / "assets" / name)


class UpdateWorker(QObject):
    finished = Signal(object, str)  # zip path or None, message

    def run(self):
        try:
            upd = update_check.check()
            if not upd:
                self.finished.emit(None, f"Heusk {__version__} is up to date.")
                return
            ver = ".".join(map(str, upd["version"]))
            path = update_check.download(upd, paths.updates_dir())
            if path:
                self.finished.emit((path, ver), f"Version {ver} downloaded and verified.")
            else:
                self.finished.emit(None, f"Version {ver} was rejected (invalid signature).")
        except Exception as e:  # network failure etc.: never fatal
            log.warning("update check failed: %s", type(e).__name__)
            self.finished.emit(None, "Update check failed (no connection?).")


class HeuskApp(QObject):
    brain_done = Signal(object)

    def __init__(self, app: QApplication, args):
        super().__init__()
        self.app, self.args = app, args
        self.settings = Settings()
        self.states = StateHolder()
        self.window = MainWindow(QIcon(resource("heusk.ico")))
        self.window.place(self.settings.get("general", "monitor"), self.settings.get("general", "geometry"))
        self.window.geometry_changed.connect(self._save_geometry)
        self._monitor = self.settings.get("general", "monitor")
        self.pending_update = None
        self._update_thread = None
        self.settings_dialog = None

        self.hide_timer = QTimer(singleShot=True)
        self.hide_timer.timeout.connect(self._auto_hide)
        self.states.changed.connect(self._on_state)
        w = self.window
        w.mute_toggled.connect(self.set_muted)
        w.clear_session.connect(self.clear_session)
        w.open_settings.connect(self.show_settings)
        w.replay.connect(self.run_text_command)
        self._tray()

        self.voice = VoiceEngine(self.settings)
        self.voice.state.connect(self.states.set)
        self.voice.command.connect(self.on_command)
        self.voice.mic_status.connect(self._mic_status)
        w.cancel.connect(self.voice.cancel)
        w.add_word.connect(self.voice.vocab.add_user_term)
        self.hotkey = GlobalHotkey()
        self.hotkey.pressed.connect(lambda: self.voice.activate("hotkey"))
        self.hotkey.failed.connect(lambda msg: self.states.set(State.ERROR, msg))
        self.wizard = None
        self.llm = None
        self.brain = Brain(self.settings)
        import threading
        self._brain_lock = threading.Lock()
        self.brain_done.connect(self._show_outcome)
        self._lang = "fr"
        self.runner = ActionRunner(self)
        from .core.perf import INTERVAL, PerfMonitor
        self.perf = PerfMonitor()
        self.perf.sample()  # baseline; then one line of numbers every 5 minutes
        self.perf_timer = QTimer(interval=INTERVAL * 1000)
        self.perf_timer.timeout.connect(self.perf.sample)
        from .core.netwatch import NetWatch
        self.net = NetWatch()  # connection audit of Heusk and the programs it starts
        self.perf_timer.timeout.connect(self.net.log_summary)
        self.perf_timer.start()
        self.net_timer = QTimer(interval=30_000)
        self.net_timer.timeout.connect(self.net.snapshot)
        self.net_timer.start()
        self.brain.context_provider = self._llm_context
        self.window.pane_factory = self._make_google_pane
        self.window.wide_width = self.settings.get("general", "wide_width")
        self.window.wide_width_changed.connect(lambda w: (self.settings.set("general", "wide_width", w), self.settings.save()))
        if self.settings.get("local_ai", "enabled") and llm_mod.installed() and not args.demo:
            self.start_llm()
        self.window.context_label.setText(self.brain.context.summary())
        if not args.demo:
            self.voice.start()
            self.hotkey.start(self.settings.get("shortcut", "hotkey"))
            from .speech import components
            if not self.settings.get("wake_word", "calibrated") or not components.installed(self.voice._need_cuda()):
                QTimer.singleShot(1500, self.show_wizard)

        QGuiApplication.instance().screenRemoved.connect(
            lambda _: self.window.place(self.settings.get("general", "monitor"), self.settings.get("general", "geometry")))

        if self.settings.get("general", "visibility") == "always":
            self.window.present()
        if self.settings.get("updates", "check_at_startup") and not args.demo:
            QTimer.singleShot(20_000, self.check_updates)
        self.daily = QTimer(interval=24 * 3600 * 1000)
        self.daily.timeout.connect(lambda: self.settings.get("updates", "check_daily") and self.check_updates())
        self.daily.start()
        if args.demo:
            self._start_demo(args.demo)
        log.info("Heusk %s started", __version__)

    # -- tray -----------------------------------------------------------------
    def _tray(self):
        self.tray = QSystemTrayIcon(QIcon(resource("heusk.ico")))
        self.tray.setToolTip(f"Heusk {__version__}")
        m = QMenu()
        for text, fn in (("Show", self.window.present), ("Settings", self.show_settings), ("Exit", self.quit)):
            a = QAction(text, m)
            a.triggered.connect(fn)
            m.addAction(a)
        self.mute_action = QAction("Mute microphone", m, checkable=True)
        self.mute_action.toggled.connect(self.set_muted)
        m.insertAction(m.actions()[1], self.mute_action)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: r == QSystemTrayIcon.Trigger and self.window.present())
        self.tray.show()
        self._menu = m

    # -- state & visibility -----------------------------------------------------
    def _on_state(self, state: State, detail: str):
        self.window.show_state(state, detail)
        log.info("state -> %s", state.name)
        mode = self.settings.get("general", "visibility")
        if mode == "background":
            return
        if mode == "activation" and state is not State.STANDBY:
            self.window.present()
        if mode == "activation" and state in (State.COMPLETED, State.STANDBY, State.ERROR):
            self.hide_timer.start(self.settings.get("general", "hide_after_seconds") * 1000)
        else:
            self.hide_timer.stop()
        if self.states.is_idle() and self.pending_update:
            QTimer.singleShot(0, self._apply_update)

    def _save_geometry(self, geo: str):
        self.settings.set("general", "geometry", geo)
        self.settings.save()

    def _auto_hide(self):
        if self.settings.get("general", "visibility") == "activation" and self.states.is_idle():
            self.window.hide()

    def set_muted(self, on: bool):
        self.states.muted = on
        self.mute_action.blockSignals(True)
        self.mute_action.setChecked(on)
        self.mute_action.blockSignals(False)
        self.voice.set_muted(on)
        self.states.set(State.MUTED if on else State.STANDBY,
                        "Microphone closed: nothing is listening." if on else self._idle_hint())

    def _idle_hint(self) -> str:
        return f"Say “Hey Jarvis” or press {self.settings.get('shortcut', 'hotkey')}"

    def _mic_status(self, status: str, detail: str):
        if status == "lost":
            self.states.set(State.ERROR, detail)
        elif self.states.state is State.ERROR:
            self.states.set(State.STANDBY, self._idle_hint())

    def _llm_context(self, text: str) -> dict:
        """Local data given to the local AI with a command it must interpret: your instructions,
        the closest WoW names (wago.tools vocabulary) and the last quest tracker reading."""
        return {"instructions": self.settings.get("local_ai", "instructions"),
                "terms": self.voice.vocab.relevant(text, 30),
                "quests": self.runner.last_quests}

    def _make_google_pane(self, parent):
        from .ui.google_pane import GooglePane
        pane = GooglePane(parent)
        pane.results.connect(self.runner.on_results)
        pane.open_link.connect(lambda url: self.runner.open_url(url, user_click=True))  # a mouse click
        return pane

    def on_command(self, text: str, lang: str):
        self._lang = lang
        self.window.set_last_command(text)
        self.window.add_result(f"Heard ({lang.upper()}): {text}")
        self._think(text)

    def _think(self, text: str):
        """Rules are instant; the local AI fallback can take a few seconds: run off the UI thread."""
        import threading
        self.states.set(State.PROCESSING, "Understanding…")
        def work():
            with self._brain_lock:  # one command at a time
                for outcome in self.brain.handle_all(text):
                    self.brain_done.emit(outcome)
        threading.Thread(target=work, daemon=True).start()

    def _show_outcome(self, o):
        self.window.add_result(o.message)
        self.window.context_label.setText(self.brain.context.summary())
        if o.action:
            self.runner.run(o, self._lang)
        else:
            self.states.set(State.COMPLETED if o.understood else State.ERROR, o.message)
        if o.listen_again:
            QTimer.singleShot(300, lambda: self.voice.listen_followup(5.0))

    def start_llm(self):
        import threading
        self.llm = llm_mod.LocalLLM(self.settings.get("local_ai", "context_tokens"))
        self.brain.llm = self.llm
        threading.Thread(target=self.llm.start, daemon=True).start()

    def stop_llm(self):
        if self.llm:
            self.llm.stop()
        self.llm = self.brain.llm = None

    def show_wizard(self, only_ok: bool = False):
        if self.wizard:
            return
        self.wizard = SetupWizard(self.voice, self.settings, only_ok=only_ok)
        self.wizard.exec()
        self.wizard = None
        self.states.set(State.STANDBY, self._idle_hint())

    def clear_session(self):
        self.brain.context.clear()
        self.window.clear()
        self.window.context_label.setText(self.brain.context.summary())
        log.info("session cleared")

    def run_text_command(self, text: str):
        # Stage 4 connects this to the command interpreter.
        text = self.voice.vocab.correct(text)
        self.window.set_last_command(text)
        log.info("replay requested")
        log.debug("replay text: %s", text, extra={"sensitive": True})
        self._think(text)

    # -- settings / diagnostics -------------------------------------------------
    def show_settings(self):
        if self.settings_dialog and self.settings_dialog.isVisible():
            return
        before = {k: dict(self.settings.data[k]) for k in ("microphone", "shortcut", "speech", "wake_word", "local_ai")}
        devices = [("default", "Windows default microphone")] + [(n, n) for n in input_devices()]
        d = SettingsDialog(self.settings, extras=build_extras(self), choices={"devices": devices})
        d.check_updates.connect(lambda: (d.update_status.setText("Checking…"), self.check_updates()))
        d.export_report.connect(lambda: d.report_status.setText(f"Saved: {self.export_report()}"))
        self.settings_dialog = d
        if d.exec():
            self._apply_settings()
            self._apply_voice(before)
        self.settings_dialog = None

    def _apply_voice(self, before: dict):
        now = self.settings.data
        if now["microphone"] != before["microphone"]:
            self.voice.restart_audio()
        if now["shortcut"]["hotkey"] != before["shortcut"]["hotkey"]:
            self.hotkey.start(now["shortcut"]["hotkey"])
        if now["wake_word"] != before["wake_word"]:
            self.voice.reload_detector()
        self.brain.apply_settings()
        self.window.context_label.setText(self.brain.context.summary())
        ai = now["local_ai"]["enabled"] and llm_mod.installed()
        if ai and not self.llm:
            self.start_llm()
        elif not ai and self.llm:
            self.stop_llm()
        if now["speech"] != before["speech"]:
            self.voice.whisper.unload()
            if now["speech"]["keep_loaded"]:
                import threading
                threading.Thread(target=self.voice._load_whisper, daemon=True).start()

    def _apply_settings(self):
        g = self.settings.data["general"]
        if g["monitor"] != getattr(self, "_monitor", g["monitor"]):
            self.window.place(g["monitor"])  # monitor changed: default position on the new one
        self._monitor = g["monitor"]
        root = paths.install_root()
        if root:
            try:
                winutil.set_start_with_windows(g["start_with_windows"], str(root / "Heusk.exe"))
            except OSError:
                log.warning("could not change Windows startup entry")
        if g["visibility"] == "always":
            self.window.present()
        elif self.states.is_idle():
            self.window.hide()
        log.info("settings saved")

    def export_report(self) -> str:
        screens = [f"{s.name()} {s.geometry().width()}x{s.geometry().height()}"
                   + (" (primary)" if s is QGuiApplication.primaryScreen() else "") for s in QGuiApplication.screens()]
        dest = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
        out = debug_report.export(self.settings, screens, dest if dest.exists() else paths.local_dir(),
                                  {"performance": self.perf.summary(), "network": self.net.summary()})
        log.info("debug report exported")
        return str(out)

    # -- updates ------------------------------------------------------------------
    def check_updates(self):
        if self._update_thread and self._update_thread.isRunning():
            return
        log.info("update check (disclosed: request to api.github.com)")
        self._update_thread = QThread()
        self._worker = UpdateWorker()
        self._worker.moveToThread(self._update_thread)
        self._update_thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._update_done)
        self._worker.finished.connect(self._update_thread.quit)
        self._update_thread.start()

    def _update_done(self, result, message: str):
        log.info("update: %s", message)
        if self.settings_dialog:
            self.settings_dialog.update_status.setText(message)
        if result:
            self.pending_update = result
            if self.states.is_idle():
                self._apply_update()

    def _apply_update(self):
        root = paths.install_root()
        if not self.pending_update or not root or not self.states.is_idle():
            return
        zip_path, ver = self.pending_update
        self.pending_update = None
        self.window.present()
        self.window.show_state(State.COMPLETED, f"Updating to version {ver}: Heusk restarts in 5 seconds.")
        QTimer.singleShot(5000, lambda: self._launch_updater(root, zip_path, ver))

    def _launch_updater(self, root: Path, zip_path: Path, ver: str):
        if not self.states.is_idle():  # a command started meanwhile: wait for the next idle moment
            self.pending_update = (zip_path, ver)
            return
        winutil.spawn_hidden([str(root / "HeuskUpdater.exe"), "--root", str(root), "--zip", str(zip_path),
                              "--version", ver, "--wait-pid", str(os.getpid())])
        log.info("updater started for %s", ver)
        self.quit()

    # -- demo (used by the focus test) ------------------------------------------
    def _start_demo(self, seconds: int):
        seq = [State.ACTIVATED, State.LISTENING, State.PROCESSING, State.SEARCHING, State.COMPLETED, State.STANDBY]
        self._demo_i = 0

        def step():
            st = seq[self._demo_i % len(seq)]
            self.states.set(st, "Focus test running")
            if st is State.SEARCHING:
                self.window.present()  # same call a finished search will use
            self._demo_i += 1

        self.demo_timer = QTimer(interval=700)
        self.demo_timer.timeout.connect(step)
        self.demo_timer.start()
        QTimer.singleShot(seconds * 1000, self.quit)

    def quit(self):
        log.info("Heusk exiting")
        if self.window.isVisible():
            self.window.save_geometry()
        self.voice.shutdown()
        self.hotkey.stop()
        self.stop_llm()
        self.tray.hide()
        self.app.quit()


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--demo", type=int, default=0, help="cycle states for N seconds (focus test)")
    args = p.parse_args(argv)

    # Chromium (Google window) without the GPU: the game keeps it. Must be set before Qt starts.
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = ("--disable-gpu --disable-gpu-compositing --disable-background-networking "
                                               "--disable-component-update --disable-sync --no-pings --disable-quic")
    try:
        import PySide6.QtWebEngineWidgets  # noqa: F401  (must be imported before QApplication)
    except ImportError:
        pass
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(QSS)

    server = None
    if not args.demo:
        sock = QLocalSocket()
        sock.connectToServer(INSTANCE_NAME)
        if sock.waitForConnected(300):  # already running: ask it to show itself
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(300)
            return 0
        QLocalServer.removeServer(INSTANCE_NAME)
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.UserAccessOption)
        server.listen(INSTANCE_NAME)

    settings = Settings()
    logging_setup.setup(settings.get("logs", "max_files"))
    cpu.pin_process()
    root = paths.install_root()
    if root and not args.demo:
        install_layout.mark_started_ok(root)
    heusk = HeuskApp(app, args)
    if server:
        server.newConnection.connect(lambda: (server.nextPendingConnection(), heusk.window.present()))
    return app.exec()
