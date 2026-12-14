"""Keep Heusk off the game's 3D V-Cache cores (logical CPUs 0-15 on the
Ryzen 9 9950X3D). The whole process, and every thread its libraries create,
is limited to logical CPUs 16-31.
Stage 1 bug fixed here: GetCurrentProcess() returns a pseudo-handle (-1)
that must be passed as a pointer-sized value, not a 32-bit int."""
import ctypes
import logging
import os
import sys

log = logging.getLogger("heusk.cpu")
FIRST, LAST = 16, 31


def pin_process() -> bool:
    n = os.cpu_count() or 0
    if sys.platform != "win32" or n <= FIRST:
        return False
    k32 = ctypes.windll.kernel32
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    k32.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    mask = sum(1 << i for i in range(FIRST, min(LAST + 1, n)))
    ok = bool(k32.SetProcessAffinityMask(k32.GetCurrentProcess(), mask))
    got, sysmask = ctypes.c_size_t(), ctypes.c_size_t()
    k32.GetProcessAffinityMask(k32.GetCurrentProcess(), ctypes.byref(got), ctypes.byref(sysmask))
    log.info("CPU pinning %s (affinity mask %#x)", "ok" if ok and got.value == mask else "FAILED", got.value)
    return ok and got.value == mask


def threads() -> int:
    """Threads for one CPU model: a few, never the full machine."""
    return 2
