"""Win32 calls so that Heusk never takes keyboard focus by itself: showing and
bringing the window to the front use SW_SHOWNOACTIVATE / SWP_NOACTIVATE only.
The user can still click the window or its taskbar button to focus it."""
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


def dark_title_bar(hwnd: int) -> None:
    if user32:
        on = ctypes.c_int(1)  # DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 20, ctypes.byref(on), ctypes.sizeof(on))


def show_front_no_focus(hwnd: int, restore: bool = True) -> None:
    """Show above other windows (e.g. Firefox) without taking keyboard focus.
    restore=False: never change the window's state (used for Firefox)."""
    if not user32:
        return
    if restore:
        user32.ShowWindow(ctypes.c_void_p(hwnd), SW_SHOWNOACTIVATE)
    flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
    user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0 if user32 else 0
