"""Stage 6: network isolation and data boundaries (spec sections 11, 13, 14, 16)."""
import ast
import json
import logging
import socket
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent / "heusk"
NETWORK = {"socket", "urllib", "http", "requests", "httpx", "ssl", "ftplib", "smtplib", "aiohttp", "websocket"}
# The only modules allowed to use the network, and why (spec section 14)
ALLOWED = {
    "core/update_check.py": "update check and download (GitHub)",
    "speech/components.py": "one-time speech components download (PyPI, Hugging Face)",
    "brain/llm.py": "local AI install (GitHub, Hugging Face) + llama-server on 127.0.0.1",
    "ui/google_pane.py": "Google search page + resolving a Google redirect without cookies",
    "core/netwatch.py": "connection audit: reads Windows' connection table + reverse DNS names (no data sent)",
}


def _network_imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
            [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        for n in names:
            if n == "urllib.parse":  # text parsing only, no connection
                continue
            if n.split(".")[0] in NETWORK or "QtNetwork" in n or "QtWebEngine" in n:
                found.add(n)
    return found


def test_only_allowed_modules_use_the_network():
    offenders = {}
    for f in ROOT.rglob("*.py"):
        rel = f.relative_to(ROOT).as_posix()
        imports = _network_imports(f)
        if rel == "app.py":  # QLocalServer = a local named pipe (single instance), not the network
            imports = {i for i in imports if i not in ("PySide6.QtNetwork",) and "QtWebEngine" not in i}
        if imports and rel not in ALLOWED:
            offenders[rel] = sorted(imports)
    assert not offenders, f"network code outside the allowed modules: {offenders}"


@pytest.fixture
def no_network(monkeypatch):
    """Any connection attempt (except to this machine) is recorded and refused."""
    attempts = []
    real_connect = socket.socket.connect

    def guard(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "::1", "localhost"):
            attempts.append(host)
            raise OSError("network blocked by test")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guard)
    return attempts


def test_understanding_and_context_never_touch_the_network(no_network, tmp_path):
    from heusk.brain.brain import Brain
    from heusk.brain.preferences import PreferenceStore
    from heusk.core.settings import Settings
    from heusk.speech.vocabulary import Vocabulary
    u = tmp_path / "v.txt"
    u.write_text("")
    v = Vocabulary(ROOT / "data/vocab_wow.json", u)
    b = Brain(Settings(tmp_path / "s.json"), prefs=PreferenceStore(tmp_path / "p", lambda x: x, lambda x: x))
    for t in ("cherche la 2e quête de fosse oyeuse", "cherche guide paladin et ouvre le lien 2", "lis mon écran",
              "trouve-moi une vidéo aussi", "efface la session"):
        b.handle_all(v.correct(t))
    v.relevant("un guide pour farm vers Fossoyeuse")
    assert no_network == []


def test_tracker_parsing_never_touches_the_network(no_network):
    from heusk.actions import tracker
    lines = [{"text": t, "x": x, "y": i * 20, "w": 100, "h": 10}
             for i, (t, x) in enumerate([("Fossoyeuse -", 0), ("? [50] Laide à l'archidruide", 6)])]
    tracker.parse(lines, ["Fossoyeuse"], [])
    assert no_network == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows audio/OCR libraries")
def test_audio_wake_word_and_ocr_never_touch_the_network(no_network):
    from heusk.audio import denoise, wakeword
    from heusk.audio.vad import CommandEndpoint
    ns = denoise.create(True, "rnnoise", 70)
    ns.process(np.zeros(480, np.float32))
    ns.close()
    det = wakeword.Detector(wakeword.load_base_model(), None, 0.1, 0.5)
    for _ in range(5):
        det.process(np.zeros(1280, np.int16))
    CommandEndpoint().feed(np.zeros(16000, np.float32))
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtGui import QColor, QImage
    from heusk.actions import capture, ocr
    img = QImage(200, 50, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    data, w, h = capture.to_bgra(img)
    ocr.recognize(data, w, h, "en-US" if "en-US" in ocr.languages() else ocr.languages()[0])
    assert no_network == []


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows text-to-speech")
def test_a_full_voice_command_leaves_nothing_on_disk(no_network, tmp_path, monkeypatch):
    """Audio, transcripts and screenshots stay in RAM: after VAD + Whisper + correction,
    no file in Heusk's folders contains them, and the default log has no words."""
    from faster_whisper.utils import download_model
    monkeypatch.undo()  # the tiny model download itself is allowed (test setup)
    mdir = Path(download_model("tiny"))
    for var in ("APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(var, str(tmp_path / var))
    from heusk.core import logging_setup, paths
    from heusk.speech import components
    from heusk.speech.whisper import Transcriber
    from tests.test_voice import tts
    logging_setup._detailed = False
    logging_setup.setup()
    monkeypatch.setattr(components, "model_dir", lambda: mdir)
    t = Transcriber()
    t.load("cpu")
    audio = tts("Search the second quest on my screen.")
    text, _ = t.transcribe(audio, [])
    log = logging.getLogger("heusk.voice")
    log.info("command recognised (en, %d chars)", len(text))
    log.debug("command text: %s", text, extra={"sensitive": True})
    for h in logging.getLogger("heusk").handlers:
        h.flush()
    files = [f for f in (tmp_path).rglob("*") if f.is_file()]
    assert not [f for f in files if f.suffix.lower() in (".wav", ".png", ".jpg", ".bmp", ".raw", ".pcm")]
    for f in files:
        assert "second quest" not in f.read_text("utf-8", "ignore").lower(), f
    assert any(f.name == "heusk.log" for f in files) and paths.logs_dir().is_relative_to(tmp_path)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI")
def test_deleting_voice_data_and_preferences(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from heusk.audio import wakeword
    from heusk.brain.preferences import PreferenceStore
    wakeword.save_encrypted(wakeword.RECORDINGS_FILE, {"clips": [np.zeros(10, np.int16)]})
    raw = (wakeword.voice_dir() / wakeword.RECORDINGS_FILE).read_bytes()
    assert b"clips" not in raw  # encrypted on disk
    wakeword.delete_file(wakeword.RECORDINGS_FILE)
    assert not (wakeword.voice_dir() / wakeword.RECORDINGS_FILE).exists()
    p = PreferenceStore(tmp_path / "prefs.bin")
    p.add("réponses courtes")
    assert "courtes" not in (tmp_path / "prefs.bin").read_bytes().decode("latin-1")
    p.delete_all()
    assert not (tmp_path / "prefs.bin").exists() and p.load() == []


def test_session_context_is_ram_only(tmp_path):
    from heusk.brain.context import ContextManager
    from heusk.brain.interpreter import interpret
    cm = ContextManager()
    cm.resolve(interpret("cherche guide paladin tank"))
    assert not list(tmp_path.iterdir())  # nothing written anywhere by the context manager
    import heusk.brain.context as ctx
    src = Path(ctx.__file__).read_text("utf-8")
    assert "open(" not in src and "write" not in src  # the module has no file access at all


def test_perf_monitor_records_numbers_only():
    from heusk.core.perf import PerfMonitor
    m = PerfMonitor()
    m.samples = [{"time": "10:00", "ram_mb": 900, "wow": True, "cpu_pct_one_core": 4.0, "cpu_pct_machine": 0.12,
                  "vram_used_mb": 3000, "gpu_load_pct": 60}]
    s = m.summary()
    assert s["samples"] == 1 and s["with_wow"]["gpu_load_pct_avg"] == 60
    assert all(isinstance(v, (int, float, bool, str, dict, type(None))) for v in s.values())
    json.dumps(s)



def test_connection_audit_classification():
    from heusk.core.netwatch import classify
    assert classify("lb-140-82-112-3-iad.github.com").startswith("GitHub")
    assert classify("par21s23-in-f4.1e100.net").startswith("Google")
    assert classify("cdn-lfs.huggingface.co").startswith("Hugging Face")
    assert classify("tracker.example.com") == "unrecognised"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows connection table")
def test_connection_audit_sees_this_process():
    import os
    import threading
    import time
    from heusk.core.netwatch import NetWatch, connections, process_tree
    assert os.getpid() in process_tree(os.getpid())
    s = socket.create_connection(("github.com", 443), timeout=10)
    try:
        found = connections({os.getpid()})
        assert any(port == 443 for _, _, port in found), found
        w = NetWatch()
        w.snapshot()
        time.sleep(3)
        summ = w.summary()
        assert summ["connections"], summ
    finally:
        s.close()
