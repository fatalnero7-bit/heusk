"""Versioned install folders, shared by the app, the launcher and the updater
(standard library only, so the small launcher/updater exes stay tiny).

<root>/Heusk.exe            launcher (Start menu shortcut points here)
<root>/HeuskUpdater.exe     windowless updater
<root>/app/<version>/HeuskCore.exe
<root>/current.txt          version to start
<root>/previous.txt         version to fall back to
<root>/pending.json         set by the updater until the new version starts once
"""
import json
import os
import shutil
from pathlib import Path

CORE_EXE = "HeuskCore.exe"
MAX_ATTEMPTS = 3


def _read(p: Path) -> str | None:
    try:
        return p.read_text("utf-8").strip() or None
    except OSError:
        return None


def _write(p: Path, text: str) -> None:
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, "utf-8")
    os.replace(tmp, p)


def core_path(root: Path, version: str) -> Path:
    return root / "app" / version / CORE_EXE


def choose_version(root: Path) -> str | None:
    """Version the launcher should start. Rolls back to the previous version if a
    freshly installed update failed to start MAX_ATTEMPTS times or is missing."""
    current, previous = _read(root / "current.txt"), _read(root / "previous.txt")
    pending_file = root / "pending.json"
    if pending_file.exists():
        try:
            pending = json.loads(pending_file.read_text("utf-8"))
        except ValueError:
            pending = {"attempts": MAX_ATTEMPTS}
        pending["attempts"] = pending.get("attempts", 0) + 1
        if pending["attempts"] > MAX_ATTEMPTS and previous and core_path(root, previous).exists():
            _write(root / "current.txt", previous)
            pending_file.unlink(missing_ok=True)
            return previous
        _write(pending_file, json.dumps(pending))
    if current and core_path(root, current).exists():
        return current
    if previous and core_path(root, previous).exists():
        return previous
    return None


def mark_started_ok(root: Path) -> None:
    """Called by the app once it has started properly."""
    (root / "pending.json").unlink(missing_ok=True)


def install_update(root: Path, zip_path: Path, version: str) -> None:
    """Unpack into app/<version>, then switch current.txt atomically.
    The running version folder is kept as the fallback; older ones are removed."""
    target = root / "app" / version
    staging = root / "app" / (version + ".partial")
    shutil.rmtree(staging, ignore_errors=True)
    shutil.unpack_archive(str(zip_path), str(staging), "zip")
    if not (staging / CORE_EXE).exists():
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("update package has no " + CORE_EXE)
    shutil.rmtree(target, ignore_errors=True)
    os.replace(staging, target)
    old = _read(root / "current.txt")
    if old and old != version:
        _write(root / "previous.txt", old)
    _write(root / "pending.json", json.dumps({"version": version, "attempts": 0}))
    _write(root / "current.txt", version)
    keep = {version, old}
    for d in (root / "app").iterdir():
        if d.is_dir() and d.name not in keep:
            shutil.rmtree(d, ignore_errors=True)
