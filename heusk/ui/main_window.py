"""The Heusk window: left side of the second monitor, never takes keyboard focus."""
from PySide6.QtCore import QByteArray, Qt, Signal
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

    geometry_changed = Signal(str)
    wide_width_changed = Signal(int)

    def __init__(self, icon=None):
        # Normal window: taskbar button, title bar, movable, resizable. The user may
        # click it to give it focus; Heusk itself never activates it (present()).
        super().__init__(None)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Heusk")
        if icon:
            self.setWindowIcon(icon)
        self.setMinimumSize(340, 420)
        self.resize(420, 680)
        self._dark_applied = False
        self.last_command = ""

        root = QFrame(objectName="Root")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        self.root = root
        self.pane = None           # Google results, created on the first search
        self.pane_factory = None   # set by the app (connects the pane's signals)
        self.wide_width = 1000
        self._narrow = None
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
        for b in (self.mute_btn, gear):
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
        self.context_label = QLabel("Session context: empty", objectName="Hint", wordWrap=True)
        foot.addWidget(self.context_label)
        foot.addStretch()
        clear = QPushButton("Clear session", focusPolicy=Qt.NoFocus)
        clear.clicked.connect(self.clear_session)
        foot.addWidget(clear)
        lay.addLayout(foot)

    # -- placement and focus-free display ------------------------------------
    def place(self, monitor: str, saved: str = "") -> None:
        if saved and self.restoreGeometry(QByteArray.fromBase64(saved.encode())):
            if any(s.availableGeometry().intersects(self.frameGeometry()) for s in QGuiApplication.screens()):
                return  # remembered position is still on a connected screen
        screens = QGuiApplication.screens()
        primary = QGuiApplication.primaryScreen()
        target = primary
        if monitor == "second":
            target = next((s for s in screens if s is not primary), primary)
        geo = target.availableGeometry()
        self.resize(self.width(), min(geo.height() - 48, 680))
        self.move(geo.left() + 16, geo.top() + 16)

    # -- Google results inside the window ------------------------------------------
    def google(self):
        if self.pane is None:
            self.pane = self.pane_factory(self)
            self.layout().addWidget(self.pane, 1)
            self.pane.closed.connect(self.hide_google)
        if not self.pane.isVisible():
            self._narrow = self.width()
            self.root.setFixedWidth(self._narrow)
            self.pane.show()
            self.resize(max(self.wide_width, self._narrow + 480), self.height())
        return self.pane

    def hide_google(self):
        if self.pane is None or not self.pane.isVisible():
            return
        self.wide_width = self.width()
        self.wide_width_changed.emit(self.wide_width)
        self.pane.hide()
        self.root.setMinimumWidth(0)
        self.root.setMaximumWidth(16777215)
        self.resize(self._narrow or 420, self.height())

    def save_geometry(self) -> None:
        if self.pane is not None and self.pane.isVisible():
            self.hide_google()  # remembered position/size are always the narrow ones
        self.geometry_changed.emit(bytes(self.saveGeometry().toBase64()).decode())

    def closeEvent(self, e):  # title-bar X: hide to the tray, Heusk keeps running
        self.save_geometry()
        e.ignore()
        self.hide()

    def present(self) -> None:
        """Show / bring to front without ever taking keyboard focus."""
        if not self.isVisible():
            self.show()  # WA_ShowWithoutActivating -> SW_SHOWNOACTIVATE
        hwnd = int(self.winId())
        if not self._dark_applied:
            win32.dark_title_bar(hwnd)
            self._dark_applied = True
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
