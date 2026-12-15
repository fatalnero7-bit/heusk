"""'Export debug report': one zip the user can review and share by hand.
Heusk never sends it anywhere."""
import json
import time
import zipfile
from pathlib import Path

from . import logging_setup, paths, winutil
from ..version import __version__


def export(settings, screens: list[str], dest_dir: Path, extra: dict | None = None) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / time.strftime("Heusk-debug-report-%Y%m%d-%H%M%S.zip")
    summary = {
        "heusk_version": __version__,
        "detailed_debug": logging_setup.detailed_debug(),
        "hardware": winutil.hardware_summary(),
        "screens": screens,
        "settings": settings.reportable(),
        **(extra or {}),
    }
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("summary.json", json.dumps(summary, indent=2))
        for f in sorted(paths.logs_dir().glob("heusk.log*")):
            z.write(f, "logs/" + f.name)
    return out
