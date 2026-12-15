"""Lightweight performance monitor (numbers only): every 5 minutes, Heusk's CPU
and RAM, the GPU's VRAM and load, and whether WoW is running. Shown in Settings
> Logs & diagnostics and in debug reports. No content, no screenshots."""
import ctypes
import logging
import os
import sys
import time
from ctypes import wintypes

log = logging.getLogger("heusk.perf")
INTERVAL = 300
WOW_CLASSES = ("GxWindowClass", "GxWindowClassD3d")  # Blizzard game windows


class _Times(ctypes.Structure):
    _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]


def _cpu_seconds() -> float:
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    c, e, kt, ut = _Times(), _Times(), _Times(), _Times()
    k.GetProcessTimes(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut))
    return ((kt.hi << 32 | kt.lo) + (ut.hi << 32 | ut.lo)) / 1e7


def _ram_mb() -> float:
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak_ws", "ws", "qpp", "qp", "qnpp", "qnp", "pf", "peak_pf")]

    p = PMC()
    p.cb = ctypes.sizeof(PMC)
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(k.GetCurrentProcess()), ctypes.byref(p), p.cb)
    return p.ws / 2**20


class _Nvml:
    """NVIDIA's management library (installed with the driver): VRAM and GPU load."""

    def __init__(self):
        self.lib = self.dev = None
        try:
            self.lib = ctypes.WinDLL("nvml.dll")
            if self.lib.nvmlInit_v2() != 0:
                self.lib = None
                return
            self.dev = ctypes.c_void_p()
            self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.dev))
        except OSError:
            self.lib = None

    def sample(self) -> dict:
        if not self.lib:
            return {}

        class Mem(ctypes.Structure):
            _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

        class Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        m, u = Mem(), Util()
        self.lib.nvmlDeviceGetMemoryInfo(self.dev, ctypes.byref(m))
        self.lib.nvmlDeviceGetUtilizationRates(self.dev, ctypes.byref(u))
        return {"vram_used_mb": round(m.used / 2**20), "vram_total_mb": round(m.total / 2**20), "gpu_load_pct": u.gpu}


def wow_running() -> bool:
    user32 = ctypes.windll.user32
    return any(user32.FindWindowW(c, None) for c in WOW_CLASSES)


def process_affinity(handle) -> int:
    k = ctypes.windll.kernel32
    k.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    a, s = ctypes.c_size_t(), ctypes.c_size_t()
    k.GetProcessAffinityMask(ctypes.c_void_p(int(handle)), ctypes.byref(a), ctypes.byref(s))
    return a.value


class PerfMonitor:
    def __init__(self, keep: int = 288):  # 24 h of 5-minute samples
        self.samples: list[dict] = []
        self.keep = keep
        self._last = None
        self.nvml = _Nvml() if sys.platform == "win32" else None

    def sample(self) -> dict | None:
        if sys.platform != "win32":
            return None
        now, cpu = time.monotonic(), _cpu_seconds()
        s = {"time": time.strftime("%H:%M"), "ram_mb": round(_ram_mb()), "wow": wow_running()}
        if self._last:
            dt = now - self._last[0]
            s["cpu_pct_one_core"] = round(100 * (cpu - self._last[1]) / dt, 1)
            s["cpu_pct_machine"] = round(s["cpu_pct_one_core"] / (os.cpu_count() or 1), 2)
        self._last = (now, cpu)
        s.update(self.nvml.sample() if self.nvml else {})
        if "cpu_pct_one_core" in s:
            self.samples = (self.samples + [s])[-self.keep:]
            log.info("perf %s", s)
        return s

    def summary(self) -> dict:
        ss = self.samples
        if not ss:
            return {"samples": 0}

        def avg(k, rows):
            v = [r[k] for r in rows if k in r]
            return round(sum(v) / len(v), 2) if v else None

        game = [r for r in ss if r.get("wow")]
        return {"samples": len(ss), "cpu_pct_machine_avg": avg("cpu_pct_machine", ss),
                "cpu_pct_machine_max": max(r.get("cpu_pct_machine", 0) for r in ss),
                "ram_mb_avg": avg("ram_mb", ss), "vram_used_mb_avg": avg("vram_used_mb", ss),
                "with_wow": {"samples": len(game), "cpu_pct_machine_avg": avg("cpu_pct_machine", game),
                             "gpu_load_pct_avg": avg("gpu_load_pct", game)}}
