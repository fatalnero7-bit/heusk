"""Where Heusk keeps its files. Everything lives inside the user's own profile,
which Windows already protects from other ordinary user accounts."""
import os
import sys
from pathlib import Path

APP = "Heusk"


def _env_dir(name: str, fallback: str) -> Path:
    return Path(os.environ.get(name) or (Path.home() / fallback))


def config_dir() -> Path:  # settings, encrypted user data
    p = _env_dir("APPDATA", "AppData/Roaming") / APP
    p.mkdir(parents=True, exist_ok=True)
    return p


def local_dir() -> Path:  # logs, downloaded updates, caches
    p = _env_dir("LOCALAPPDATA", "AppData/Local") / APP
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = local_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def updates_dir() -> Path:
    p = local_dir() / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def install_root() -> Path | None:
    """Folder holding Heusk.exe / HeuskUpdater.exe, when running installed.
    Layout: <root>/app/<version>/HeuskCore.exe"""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    root = exe.parent.parent.parent
    return root if (root / "Heusk.exe").exists() else None
