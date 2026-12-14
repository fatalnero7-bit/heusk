"""HeuskFocusTest.exe: checks that Heusk never takes keyboard focus.
Opens a window standing in for the game, starts Heusk in demo mode (it cycles
through its states and brings itself to the front, as after a search) and
watches which window has focus for 30 seconds."""
import ctypes
import os
import subprocess
import time
import tkinter as tk
from pathlib import Path

SECONDS = 30
user32 = ctypes.windll.user32
user32.GetForegroundWindow.restype = ctypes.c_void_p


def find_core() -> Path | None:
    root = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Heusk"
    try:
        ver = (root / "current.txt").read_text().strip()
    except OSError:
        return None
    exe = root / "app" / ver / "HeuskCore.exe"
    return exe if exe.exists() else None


def main():
    win = tk.Tk()
    win.title("Heusk focus test (stand-in for the game)")
    win.geometry("560x260+200+200")
    msg = tk.StringVar(value="Starting… Do not click anything for 30 seconds.")
    tk.Label(win, textvariable=msg, font=("Segoe UI", 12), wraplength=520, justify="left").pack(expand=True, padx=20)
    win.update()
    win.focus_force()
    win.update()
    core = find_core()
    if not core:
        msg.set("Heusk is not installed. Install Heusk first, then run this test again.")
        win.mainloop()
        return
    win.update()
    me = user32.GetForegroundWindow() or 0  # whatever has focus now must keep it
    proc = subprocess.Popen([str(core), "--demo", str(SECONDS)])
    start, lost, samples = time.time(), 0, 0

    def poll():
        nonlocal lost, samples
        fg = user32.GetForegroundWindow() or 0
        samples += 1
        if fg != me:
            lost += 1
        left = SECONDS - (time.time() - start)
        if left > 0 and proc.poll() is None:
            msg.set(f"Testing… {int(left)} s left. Do not click anything.\nFocus checks: {samples}, focus lost: {lost}")
            win.after(50, poll)
            return
        ok = lost == 0 and samples > 100
        result = ("PASSED: Heusk never took keyboard focus" if ok else f"FAILED: focus lost in {lost} of {samples} checks")
        msg.set(result + f"\n({samples} checks over {SECONDS} s)\n\nYou can close this window.")
        log = Path(os.environ.get("LOCALAPPDATA", ".")) / "Heusk" / "logs" / "focus-test.txt"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(time.strftime("%Y-%m-%d %H:%M ") + result + f" ({samples} checks)\n", encoding="utf-8")

    win.after(1500, poll)
    win.mainloop()


if __name__ == "__main__":
    main()
