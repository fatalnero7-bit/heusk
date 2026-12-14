"""Global keyboard shortcut via the Windows RegisterHotKey API: no keyboard
hook, no input injection, works while a game has focus."""
import ctypes
import logging
import sys
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

log = logging.getLogger("heusk.hotkey")
MODS = {"ctrl": 0x2, "control": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT, WM_HOTKEY, WM_QUIT = 0x4000, 0x0312, 0x0012
NAMED_KEYS = {**{f"f{i}": 0x6F + i for i in range(1, 25)}, "space": 0x20, "pause": 0x13, "insert": 0x2D,
              "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22}


def parse(text: str) -> tuple[int, int] | None:
    parts = [p.strip().lower() for p in text.replace(" ", "").split("+") if p.strip()]
    if len(parts) < 2:
        return None
    mods = 0
    for p in parts[:-1]:
        if p not in MODS:
            return None
        mods |= MODS[p]
    key = parts[-1]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key in NAMED_KEYS:
        vk = NAMED_KEYS[key]
    else:
        return None
    return mods, vk


class GlobalHotkey(QObject):
    pressed = Signal()
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._thread = None
        self._tid = 0

    def start(self, text: str) -> None:
        self.stop()
        parsed = parse(text)
        if not parsed:
            self.failed.emit(f"“{text}” is not a valid shortcut (example: Ctrl+Alt+T).")
            return
        if sys.platform != "win32":
            return
        self._thread = threading.Thread(target=self._loop, args=(parsed, text), name="heusk-hotkey", daemon=True)
        self._thread.start()

    def _loop(self, parsed, text):
        user32 = ctypes.windll.user32
        self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, parsed[0] | MOD_NOREPEAT, parsed[1]):
            log.warning("shortcut %s unavailable", text)
            self.failed.emit(f"{text} is already used by another program. Choose another in Settings > Shortcut.")
            return
        log.info("shortcut %s registered", text)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self.pressed.emit()
        user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if self._thread and self._tid:
            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            self._thread.join(timeout=2)
        self._thread, self._tid = None, 0
