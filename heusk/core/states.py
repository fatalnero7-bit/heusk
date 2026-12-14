"""The interface states of section 9 and a small state holder."""
from enum import Enum

from PySide6.QtCore import QObject, Signal


class State(Enum):
    STANDBY = ("Standby", "#8A8F98")
    WAKE_DETECTION = ("Wake word detected", "#E8A23A")
    WAKE_TRAINING = ("Wake-word training", "#B58CFF")
    VOICE_CALIBRATION = ("Voice calibration", "#B58CFF")
    ACTIVATED = ("Activated", "#E8A23A")
    LISTENING = ("Listening", "#F2C14E")
    PROCESSING = ("Processing", "#7AA2F7")
    SEARCHING = ("Searching Google", "#7AA2F7")
    READING_SCREEN = ("Reading screen", "#7AA2F7")
    COMPLETED = ("Completed", "#5FD08A")
    ERROR = ("Error", "#F2645A")
    MUTED = ("Microphone muted", "#F2645A")

    @property
    def label(self) -> str:
        return self.value[0]

    @property
    def color(self) -> str:
        return self.value[1]


BUSY = {State.ACTIVATED, State.LISTENING, State.PROCESSING, State.SEARCHING, State.READING_SCREEN}


class StateHolder(QObject):
    changed = Signal(object, str)  # State, detail text

    def __init__(self):
        super().__init__()
        self.state = State.STANDBY
        self.muted = False

    def set(self, state: State, detail: str = "") -> None:
        self.state = state
        self.changed.emit(state, detail)

    def is_idle(self) -> bool:
        return self.state not in BUSY
