"""Heusk.exe: starts the installed version (or the previous one if an update
failed to start). Windowless."""
import ctypes
import subprocess
import sys
from pathlib import Path

from heusk.core import install_layout


def main() -> int:
    root = Path(sys.executable).resolve().parent
    ver = install_layout.choose_version(root)
    if not ver:
        ctypes.windll.user32.MessageBoxW(None, "Heusk is damaged. Please reinstall it.", "Heusk", 0x10)
        return 1
    subprocess.Popen([str(install_layout.core_path(root, ver))] + sys.argv[1:], close_fds=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
