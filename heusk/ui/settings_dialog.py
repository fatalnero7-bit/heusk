"""Settings, split into tabs. Options for features that arrive in later
stages are already stored, and marked as such."""
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..core import logging_setup, paths
from ..version import __version__

# (section, key, label, kind, extra)
TABS = [
    ("General", None, [
        ("general", "start_with_windows", "Start Heusk with Windows", "bool", None),
        ("general", "visibility", "Window visibility", "choice",
         [("activation", "Only when activated"), ("always", "Always visible"), ("background", "Background only")]),
        ("general", "monitor", "Interface monitor", "choice", [("second", "Second monitor (left side)"), ("primary", "Primary monitor")]),
        ("general", "hide_after_seconds", "Hide after a command (s)", "int", (2, 120)),
    ]),
    ("Microphone & noise", "Noise suppression is applied before the wake word and speech recognition.", [
        ("microphone", "device", "Microphone", "choice", "devices"),
        ("microphone", "noise_suppression", "Noise suppression", "bool", None),
        ("microphone", "engine", "Engine", "choice", [("rnnoise", "RNNoise (lighter)"), ("deepfilternet", "DeepFilterNet (stronger)")]),
        ("microphone", "strength", "Strength (%)", "int", (0, 100)),
    ]),
    ("Wake word", "Mode B is voice calibration of the pretrained model (not custom training). The values below are set by the setup wizard.", [
        ("wake_word", "mode", "Mode", "choice", [("B", "B: pretrained model + personal voice filter"), ("C", "C: full local training (not yet available)")]),
        ("wake_word", "base_gate", "Base model gate", "float", (0.01, 0.99)),
        ("wake_word", "filter_threshold", "Personal filter threshold", "float", (0.05, 0.99)),
        ("wake_word", "ignore_seconds", "Ignore period after detection (s)", "float", (0.5, 10.0)),
    ]),
    ("Local AI", "Optional. Runs on the CPU (cores 16-31) and system RAM only, never the GPU. Used only when the rules do not understand a command, and (Stage 5) for AI screen analysis.", [
        ("local_ai", "enabled", "Use the built-in local AI", "bool", None),
        ("local_ai", "context_tokens", "Context size (tokens)", "int", (2048, 32768)),
        ("local_ai", "instructions", "Your instructions (added to its rules)", "text", None),
        ("local_ai", "rewrite_searches", "Rewrite long searches into English keywords", "bool", None),
        ("local_ai", "rewrite_min_words", "…only from this many words", "int", (2, 30)),
        ("local_ai", "rewrite_prompt", "Rewriting instructions", "text", None),
    ]),
    ("Shortcut", "Example: Ctrl+Alt+T. Allowed: Ctrl, Alt, Shift, Win + a letter, digit or F1-F24.", [
        ("shortcut", "hotkey", "Global shortcut", "str", None),
        ("shortcut", "start_timeout_s", "Wait for speech (s)", "float", (1.0, 10.0)),
        ("shortcut", "end_silence_s", "Pause that ends a command (s)", "float", (0.5, 3.0)),
        ("shortcut", "sounds", "Discreet sound on activation / end", "bool", None),
        ("shortcut", "sound_volume", "Sound volume (%)", "int", (1, 100)),
    ]),
    ("Speech & vocabulary", None, [
        ("speech", "device", "Speech recognition runs on", "choice", [("gpu", "GPU (fast, ~0.9 GB VRAM)"), ("cpu", "CPU (about 5 s per command)")]),
        ("speech", "keep_loaded", "Keep the speech model loaded (instant replies)", "bool", None),
    ]),
    ("Search & Firefox", "Google opens inside the Heusk window (private: nothing kept). Results open in your Firefox. The quest tracker area is read only after a quest command.", [
        ("search", "firefox_path", "Firefox path (empty = detect)", "str", None),
        ("search", "screen_mode", "“Read my screen” uses", "choice", [("ocr", "Text recognition (OCR, instant)"), ("ai", "Local AI description (about 15 s, needs Local AI)")]),
    ]),
    ("Privacy & context", "Session context lives in RAM only and is cleared when Heusk closes. Preferences are kept only when you ask (“retiens que…”) and confirm.", [
        ("privacy", "session_context", "Session context (RAM only)", "bool", None),
        ("privacy", "inactivity_minutes", "Clear context after inactivity (min)", "int", (1, 600)),
        ("privacy", "preferences_enabled", "Persistent preference profile", "bool", None),
    ]),
    ("Updates", None, [
        ("updates", "check_at_startup", "Check for updates at startup", "bool", None),
        ("updates", "check_daily", "Also check once a day", "bool", None),
    ]),
    ("Logs & diagnostics", None, [
        ("logs", "max_files", "Log files kept", "int", (1, 20)),
    ]),
]


class SettingsDialog(QDialog):
    check_updates = Signal()
    export_report = Signal()

    def __init__(self, settings, parent=None, extras=None, choices=None):
        super().__init__(parent)
        self.settings = settings
        self.choices = choices or {}
        self.setWindowTitle(f"Heusk settings — version {__version__}")
        self.resize(640, 460)
        self._getters = []
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)
        for title, note, fields in TABS:
            page = QWidget()
            v = QVBoxLayout(page)
            if note:
                v.addWidget(QLabel(note, objectName="Hint"))
            form = QFormLayout()
            for section, key, label, kind, extra in fields:
                form.addRow(label, self._widget(section, key, kind, extra))
            v.addLayout(form)
            if extras and title in extras:
                extras[title](v, self)
            if title == "Updates":
                self.update_status = QLabel("Update checks only ask GitHub for the latest version number. No data is sent.",
                                            objectName="Hint", wordWrap=True)
                b = QPushButton("Check now")
                b.clicked.connect(self.check_updates)
                v.addWidget(b, 0, Qt.AlignLeft)
                v.addWidget(self.update_status)
            if title == "Logs & diagnostics":
                dbg = QCheckBox("Detailed debug (may include transcripts; switches off when Heusk restarts)")
                dbg.setChecked(logging_setup.detailed_debug())
                dbg.toggled.connect(logging_setup.set_detailed_debug)
                v.addWidget(dbg)
                b = QPushButton("Export debug report")
                b.clicked.connect(self.export_report)
                o = QPushButton("Open logs folder")
                o.clicked.connect(lambda: os.startfile(paths.logs_dir()) if hasattr(os, "startfile") else None)
                v.addWidget(b, 0, Qt.AlignLeft)
                v.addWidget(o, 0, Qt.AlignLeft)
                self.report_status = QLabel("The report stays on your PC. Heusk never sends it anywhere.",
                                            objectName="Hint", wordWrap=True)
                v.addWidget(self.report_status)
            v.addStretch()
            tabs.addTab(page, title)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _widget(self, section, key, kind, extra):
        val = self.settings.get(section, key)
        if kind == "bool":
            w = QCheckBox()
            w.setChecked(val)
            get = w.isChecked
        elif kind == "choice":
            w = QComboBox()
            if isinstance(extra, str):
                extra = self.choices.get(extra, [])
                if val not in [d for d, _ in extra]:
                    extra = extra + [(val, val)]
            for data, text in extra:
                w.addItem(text, data)
            w.setCurrentIndex(max(0, w.findData(val)))
            get = w.currentData
        elif kind == "int":
            w = QSpinBox()
            w.setRange(*extra)
            w.setValue(val)
            get = w.value
        elif kind == "float":
            w = QDoubleSpinBox()
            w.setRange(*extra)
            w.setSingleStep(0.05 if extra[1] < 1.01 else 0.5)
            w.setValue(val)
            get = w.value
        elif kind == "text":
            w = QPlainTextEdit(val)
            w.setFixedHeight(84)
            get = w.toPlainText
        else:
            w = QLineEdit(val)
            get = w.text
        self._getters.append((section, key, get))
        return w

    def _save(self):
        for section, key, get in self._getters:
            self.settings.set(section, key, get())
        self.settings.save()
        self.accept()
