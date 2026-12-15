"""Connection audit: which servers Heusk AND its separate programs (local AI
engine, Chromium of the Google pane) are connected to. Every 30 s Windows' TCP
table is read (no traffic); destinations are named by a reverse DNS lookup
(names only, cached). Logged every 5 minutes and shown in the debug report.
Connections to this PC (127.0.0.1) are not listed."""
import ctypes
import ipaddress
import logging
import os
import re
import socket
import sys
import threading
from ctypes import wintypes

log = logging.getLogger("heusk.net")

# Expected destinations and why (spec section 14). Anything else is "unrecognised".
EXPECTED = [
    (r"(^|\.)google\.[a-z.]+$|(^|\.)1e100\.net$|gstatic\.com$|googleusercontent\.com$|googleapis\.com$|ggpht\.com$",
     "Google (search you asked for)"),
    (r"(^|\.)github\.com$|githubusercontent\.com$|githubassets\.com$", "GitHub (updates, local AI engine download)"),
    (r"(^|\.)pypi\.org$|pythonhosted\.org$|fastly", "PyPI (speech components download)"),
    (r"(^|\.)huggingface\.co$|(^|\.)hf\.co$|cloudfront\.net$|xethub|amazonaws\.com$", "Hugging Face (model downloads)"),
]


def classify(host: str) -> str:
    for pattern, why in EXPECTED:
        if re.search(pattern, host.lower()):
            return why
    return "unrecognised"


class _Row4(ctypes.Structure):
    _fields_ = [("state", wintypes.DWORD), ("laddr", wintypes.DWORD), ("lport", wintypes.DWORD),
                ("raddr", wintypes.DWORD), ("rport", wintypes.DWORD), ("pid", wintypes.DWORD)]


class _Row6(ctypes.Structure):
    _fields_ = [("laddr", ctypes.c_ubyte * 16), ("lscope", wintypes.DWORD), ("lport", wintypes.DWORD),
                ("raddr", ctypes.c_ubyte * 16), ("rscope", wintypes.DWORD), ("rport", wintypes.DWORD),
                ("state", wintypes.DWORD), ("pid", wintypes.DWORD)]


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("ppid", wintypes.DWORD), ("prio", ctypes.c_long), ("flags", wintypes.DWORD),
                ("exe", ctypes.c_wchar * 260)]


def process_tree(root: int) -> dict[int, str]:
    """Heusk and every program it started (local AI engine, QtWebEngineProcess…)."""
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = k.CreateToolhelp32Snapshot(2, 0)
    procs, e = {}, _Entry()
    e.size = ctypes.sizeof(_Entry)
    ok = k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
    while ok:
        procs[e.pid] = (e.ppid, e.exe)
        ok = k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
    k.CloseHandle(ctypes.c_void_p(snap))
    tree, changed = {root: procs.get(root, (0, "Heusk"))[1]}, True
    while changed:
        changed = False
        for pid, (ppid, exe) in procs.items():
            if ppid in tree and pid not in tree and pid != ppid:
                tree[pid] = exe
                changed = True
    return tree


def _table(family: int, row):
    ip = ctypes.windll.iphlpapi
    size = wintypes.DWORD(0)
    ip.GetExtendedTcpTable(None, ctypes.byref(size), False, family, 5, 0)  # 5 = owner PID, all states
    buf = ctypes.create_string_buffer(size.value + 4096)
    if ip.GetExtendedTcpTable(buf, ctypes.byref(size), False, family, 5, 0) != 0:
        return []
    n = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0]
    return ctypes.cast(ctypes.addressof(buf) + ctypes.sizeof(wintypes.DWORD), ctypes.POINTER(row * n)).contents


def connections(pids: set[int]) -> list[tuple[int, str, int]]:
    """(pid, remote ip, remote port) of connections to other computers (state SYN_SENT..ESTABLISHED)."""
    out = []
    for r in _table(2, _Row4):
        if r.pid in pids and r.state in (3, 4, 5):
            addr = ipaddress.IPv4Address(socket.ntohl(r.raddr))
            if not (addr.is_loopback or addr.is_unspecified):
                out.append((r.pid, str(addr), socket.ntohs(r.rport & 0xFFFF)))
    for r in _table(23, _Row6):
        if r.pid in pids and r.state in (3, 4, 5):
            addr = ipaddress.IPv6Address(bytes(r.raddr))
            if addr.ipv4_mapped:
                addr = addr.ipv4_mapped
            if not (addr.is_loopback or addr.is_unspecified):
                out.append((r.pid, str(addr), socket.ntohs(r.rport & 0xFFFF)))
    return out


class NetWatch:
    def __init__(self):
        self.seen: dict[tuple[str, str], int] = {}  # (program, destination) -> times seen
        self.names: dict[str, str] = {}
        self._lock = threading.Lock()

    def _name(self, ip: str) -> str:
        if ip not in self.names:
            self.names[ip] = ip  # until the reverse lookup answers

            def lookup():
                try:
                    self.names[ip] = socket.gethostbyaddr(ip)[0]
                except OSError:
                    pass
            threading.Thread(target=lookup, daemon=True).start()
        return self.names[ip]

    def snapshot(self) -> None:
        if sys.platform != "win32":
            return
        try:
            tree = process_tree(os.getpid())
            for pid, ip, port in connections(set(tree)):
                key = (tree.get(pid, "?"), ip)
                with self._lock:
                    self.seen[key] = self.seen.get(key, 0) + 1
                self._name(ip)
        except Exception as e:
            log.warning("connection audit failed: %s", type(e).__name__)

    def summary(self) -> dict:
        with self._lock:
            items = list(self.seen.items())
        out: dict[str, dict] = {}
        for (program, ip), n in items:
            host = self.names.get(ip, ip)
            out.setdefault(program, {})[host] = {"seen": n, "why": classify(host) if host != ip else "name pending"}
        unrec = sorted({h for p in out.values() for h, d in p.items() if d["why"] == "unrecognised"})
        return {"connections": out, "unrecognised": unrec,
                "local_ai_engine_outside_connections": sum(len(v) for k, v in out.items() if "llama" in k.lower())}

    def log_summary(self) -> None:
        s = self.summary()
        if s["connections"]:
            log.info("connections since start: %s", s)
