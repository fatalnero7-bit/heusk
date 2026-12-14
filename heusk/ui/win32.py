"""Win32 calls that keep Heusk from ever taking keyboard focus.
WS_EX_NOACTIVATE: clicking or showing the window never activates it.
Bringing it to the front uses SetWindowPos with SWP_NOACTIVATE only."""
import ctypes
import sys

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080  # no taskbar button, not in Alt+Tab
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x1, 0x2, 0x10, 0x40

if sys.platform == "win32":
    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
    user32.GetForegroundWindow.restype = ctypes.c_void_p
else:
    user32 = None


def make_no_activate(hwnd: int) -> None:
    if user32:
        style = user32.GetWindowLongPtrW(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)


def show_front_no_focus(hwnd: int) -> None:
    """Show above other windows (e.g. Firefox) without taking keyboard focus."""
    if not user32:
        return
    user32.ShowWindow(ctypes.c_void_p(hwnd), SW_SHOWNOACTIVATE)
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0 if user32 else 0
