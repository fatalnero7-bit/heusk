"""The Heusk window: left side of the second monitor, never takes keyboard focus."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPushButton, QVBoxLayout, QWidget)

from ..core.states import State
from . import win32


class Orb(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 18)
        self.color = QColor(State.STANDBY.color)

    def set_color(self, c: str) -> None:
        self.color = QColor(c)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        glow = QColor(self.color)
        glow.setAlpha(60)
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(0, 0, 18, 18)
        p.setBrush(self.color)
        p.drawEllipse(4, 4, 10, 10)


def _card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(objectName="Card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(6)
    return f, lay


class ReplayDialog(QDialog):
    """Opened only when the user clicks 'Edit': a normal window that may take
    focus, because the user is typing in it."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Replay last command")
        lay = QVBoxLayout(self)
        self.edit = QLineEdit(text)
        lay.addWidget(QLabel("Correct the command, then run it again:"))
        lay.addWidget(self.edit)
        lay.addWidget(QLabel("Optional: add a corrected word to your vocabulary (never done automatically):"))
        self.word = QLineEdit()
        lay.addWidget(self.word)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Run again")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class MainWindow(QWidget):
    mute_toggled = Signal(bool)
    clear_session = Signal()
    open_settings = Signal()
    replay = Signal(str)
    add_word = Signal(str)
    cancel = Signal()

    def __init__(self, width: int = 420):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Heusk")
        self.setFixedWidth(width)
        self._no_activate_applied = False
        self.last_command = ""

        root = QFrame(objectName="Root")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        head = QHBoxLayout()
        head.addWidget(QLabel("HEUSK", objectName="Wordmark"))
        head.addStretch()
        self.mute_btn = QPushButton("🎙", objectName="Icon", checkable=True, toolTip="Mute microphone")
        self.mute_btn.toggled.connect(self._on_mute)
        gear = QPushButton("⚙", objectName="Icon", toolTip="Settings")
        gear.clicked.connect(self.open_settings)
        close = QPushButton("✕", objectName="Icon", toolTip="Hide (Heusk keeps running in the tray)")
        close.clicked.connect(self.hide)
        for b in (self.mute_btn, gear, close):
            b.setFocusPolicy(Qt.NoFocus)
            head.addWidget(b)
        lay.addLayout(head)

        card, c = _card()
        row = QHBoxLayout()
        self.orb = Orb()
        row.addWidget(self.orb)
        self.state_label = QLabel(State.STANDBY.label, objectName="StateLabel")
        row.addWidget(self.state_label)
        row.addStretch()
        self.cancel_btn = QPushButton("Cancel", focusPolicy=Qt.NoFocus, visible=False)
        self.cancel_btn.clicked.connect(self.cancel)
        row.addWidget(self.cancel_btn)
        c.addLayout(row)
        self.detail = QLabel("Say “Hey Jarvis” or press Ctrl+Alt+T", objectName="Sub", wordWrap=True)
        c.addWidget(self.detail)
        lay.addWidget(card)

        card, c = _card()
        c.addWidget(QLabel("LAST COMMAND", objectName="SectionTitle"))
        self.command_label = QLabel("—", wordWrap=True)
        c.addWidget(self.command_label)
        btns = QHBoxLayout()
        self.replay_btn = QPushButton("Edit && run again", enabled=False)
        self.replay_btn.clicked.connect(self._on_replay)
        btns.addWidget(self.replay_btn)
        btns.addStretch()
        c.addLayout(btns)
        lay.addWidget(card)

        card, c = _card()
        c.addWidget(QLabel("RESULTS", objectName="SectionTitle"))
        self.results = QListWidget(focusPolicy=Qt.NoFocus, wordWrap=True)
        self.results.setMinimumHeight(180)
        c.addWidget(self.results)
        lay.addWidget(card, 1)

        foot = QHBoxLayout()
        self.context_label = QLabel("Session context: empty", objectName="Hint")
        foot.addWidget(self.context_label)
        foot.addStretch()
        clear = QPushButton("Clear session", focusPolicy=Qt.NoFocus)
        clear.clicked.connect(self.clear_session)
        foot.addWidget(clear)
        lay.addLayout(foot)

    # -- placement and focus-free display ------------------------------------
    def place(self, monitor: str) -> None:
        screens = QGuiApplication.screens()
        primary = QGuiApplication.primaryScreen()
        target = primary
        if monitor == "second":
            target = next((s for s in screens if s is not primary), primary)
        geo = target.availableGeometry()
        self.setFixedHeight(min(geo.height() - 32, 680))
        self.move(geo.left() + 16, geo.top() + 16)

    def present(self) -> None:
        """Show / bring to front without ever taking keyboard focus."""
        if not self.isVisible():
            self.show()  # WA_ShowWithoutActivating -> SW_SHOWNOACTIVATE
        hwnd = int(self.winId())
        if not self._no_activate_applied:
            win32.make_no_activate(hwnd)
            self._no_activate_applied = True
        win32.show_front_no_focus(hwnd)

    # -- content -------------------------------------------------------------
    def show_state(self, state: State, detail: str = "") -> None:
        self.orb.set_color(state.color)
        self.state_label.setText(state.label)
        if detail:
            self.detail.setText(detail)
        self.cancel_btn.setVisible(state in (State.LISTENING, State.PROCESSING))
        self.mute_btn.blockSignals(True)
        self.mute_btn.setChecked(state is State.MUTED)
        self.mute_btn.blockSignals(False)

    def set_last_command(self, text: str) -> None:
        self.last_command = text
        self.command_label.setText(text or "—")
        self.replay_btn.setEnabled(bool(text))

    def add_result(self, text: str) -> None:
        self.results.insertItem(0, text)

    def clear(self) -> None:
        self.results.clear()
        self.context_label.setText("Session context: empty")

    def _on_mute(self, on: bool) -> None:
        self.mute_toggled.emit(on)

    def _on_replay(self) -> None:
        d = ReplayDialog(self.last_command)
        if d.exec() == QDialog.Accepted:
            if d.word.text().strip():
                self.add_word.emit(d.word.text().strip())
            if d.edit.text().strip():
                self.replay.emit(d.edit.text().strip())
