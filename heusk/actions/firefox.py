"""Open links in the user's existing Firefox: new tab, nothing else touched
(no tabs read, no history, cookies or passwords). Heusk locks foreground
changes first so Firefox does not take keyboard focus from the game, then
brings the Firefox window to the front without activating it. Firefox's
window is never moved or resized."""
import ctypes
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger("heusk.firefox")
LSFW_LOCK, LSFW_UNLOCK = 1, 2


def find_firefox(configured: str = "") -> str | None:
    if configured and Path(configured).is_file():
        return configured
    if sys.platform == "win32":
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe") as k:
                    p = winreg.QueryValueEx(k, "")[0]
                    if Path(p).is_file():
                        return p
            except OSError:
                pass
    for base in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""),
                 os.environ.get("LOCALAPPDATA", "") + r"\Mozilla Firefox"):
        p = Path(base) / "Mozilla Firefox" / "firefox.exe" if "Mozilla" not in base else Path(base) / "firefox.exe"
        if base and p.is_file():
            return str(p)
    return None


def safe_url(url: str) -> str | None:
    """Only plain web addresses are handed to Firefox."""
    url = url.strip()
    if "://" not in url:
        if re.match(r"^[a-zA-Z][\w+.-]*:(?!\d)", url):  # javascript:, file:, data:… never
            return None
        url = "https://" + url
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc or any(c in url for c in ' "\n\r\t'):
        return None
    return url


def command(firefox: str, url: str) -> list[str]:
    return [firefox, "-new-tab", url]


def _firefox_windows() -> list[int]:
    user32 = ctypes.windll.user32
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(ctypes.c_void_p(hwnd), buf, 64)
        if buf.value == "MozillaWindowClass" and user32.IsWindowVisible(ctypes.c_void_p(hwnd)) \
                and not user32.GetWindow(ctypes.c_void_p(hwnd), 4):  # top-level, unowned
            found.append(hwnd)
        return True

    user32.EnumWindows(proto(cb), 0)
    return found  # z-order: topmost first


def open_url(url: str, configured_path: str = "", user_click: bool = False) -> str:
    """Returns '' on success, or a message for the user.
    Voice command (the game has focus): Firefox comes to the front WITHOUT keyboard focus.
    user_click (the user clicked a result in Heusk with the mouse): Firefox is focused at once."""
    url = safe_url(url)
    if not url:
        return "That address cannot be opened."
    ff = find_firefox(configured_path)
    if not ff:
        return "Firefox was not found. Set its path in Settings > Search & Firefox."
    user32 = ctypes.windll.user32 if sys.platform == "win32" else None
    if user32:
        if user_click:
            user32.AllowSetForegroundWindow(-1)  # ASFW_ANY: Heusk has the focus, Firefox may take it
        else:
            ok = user32.LockSetForegroundWindow(LSFW_LOCK)
            log.info("foreground lock %s", "on" if ok else "refused by Windows")
    subprocess.Popen(command(ff, url), close_fds=True)
    log.info("link opened in Firefox (%s)", "click" if user_click else "voice")

    def bring_up():  # Firefox to the front as soon as its window answers (checked every 0.1 s)
        from ..ui import win32
        try:
            for i in range(25):
                time.sleep(0.1)
                wins = _firefox_windows()
                if wins:
                    if user_click:
                        user32.SetForegroundWindow(ctypes.c_void_p(wins[0]))
                    else:
                        win32.show_front_no_focus(wins[0], restore=False)
                    if i >= 3:  # a few more times: the new tab can arrive a moment later
                        break
        finally:
            if not user_click:
                time.sleep(1.5)
                user32.LockSetForegroundWindow(LSFW_UNLOCK)

    if user32:
        threading.Thread(target=bring_up, daemon=True).start()
    return ""
