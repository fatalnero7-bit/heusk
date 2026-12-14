"""HeuskUpdater.exe: windowless. Waits for Heusk to exit, installs the verified
update next to the current version, switches to it and restarts Heusk.
If anything fails, the current version is left untouched and restarted."""
import argparse
import ctypes
import logging
import os
import subprocess
import sys
from pathlib import Path

from heusk.core import install_layout


def wait_for_pid(pid: int, seconds: int = 60) -> None:
    h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if h:
        ctypes.windll.kernel32.WaitForSingleObject(h, seconds * 1000)
        ctypes.windll.kernel32.CloseHandle(h)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--zip", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--wait-pid", type=int, default=0)
    a = p.parse_args()
    logdir = Path(os.environ.get("LOCALAPPDATA", ".")) / "Heusk" / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=logdir / "updater.log", level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path(a.root)
    if a.wait_pid:
        wait_for_pid(a.wait_pid)
    try:
        install_layout.install_update(root, Path(a.zip), a.version)
        logging.info("installed %s", a.version)
    except Exception as e:
        logging.error("update to %s failed, keeping current version: %r", a.version, e)
    finally:
        Path(a.zip).unlink(missing_ok=True)
    subprocess.Popen([str(root / "Heusk.exe")], creationflags=0x00000008, close_fds=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
