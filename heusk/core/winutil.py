"""Small Windows helpers: start with Windows (current user only), hidden
child processes, hardware summary for debug reports."""
import platform
import subprocess
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NO_WINDOW = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS


def set_start_with_windows(enabled: bool, exe_path: str) -> None:
    if sys.platform != "win32":
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, "Heusk", 0, winreg.REG_SZ, f'"{exe_path}"')
        else:
            try:
                winreg.DeleteValue(k, "Heusk")
            except FileNotFoundError:
                pass


def spawn_hidden(args: list[str]) -> None:
    subprocess.Popen(args, creationflags=NO_WINDOW if sys.platform == "win32" else 0, close_fds=True)


def _reg(path: str, name: str) -> str:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except Exception:
        return "unknown"


def hardware_summary() -> dict:
    info = {"windows": platform.platform(), "python": platform.python_version()}
    if sys.platform == "win32":
        import ctypes

        class MEM(ctypes.Structure):
            _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")
            ]

        m = MEM()
        m.len = ctypes.sizeof(MEM)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        info["ram_gb"] = round(m.total / 2**30, 1)
        info["cpu"] = _reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
        info["gpu"] = _reg(r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000", "DriverDesc")
        info["logical_cpus"] = __import__("os").cpu_count()
    return info


_job = None


def bind_to_heusk(proc) -> None:
    """Put a child process in a job object that Windows kills when Heusk exits
    (even after a crash), and pin it to logical CPUs 16-31."""
    global _job
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.windll.kernel32
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    if _job is None:
        class LIMIT(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                        ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                        ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

        class EXT(ctypes.Structure):
            _fields_ = [("basic", LIMIT), ("io", ctypes.c_uint64 * 6), ("p", ctypes.c_size_t * 4)]

        info = EXT()
        info.basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        _job = k32.CreateJobObjectW(None, None)
        k32.SetInformationJobObject(_job, 9, ctypes.byref(info), ctypes.sizeof(info))
    handle = wintypes.HANDLE(int(proc._handle))
    k32.AssignProcessToJobObject(_job, handle)
    n = __import__("os").cpu_count() or 0
    if n > 16:
        k32.SetProcessAffinityMask(handle, sum(1 << i for i in range(16, min(32, n))))
