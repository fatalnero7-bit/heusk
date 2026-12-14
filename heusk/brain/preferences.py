"""Optional preference profile: off by default; only preferences the user
explicitly asks to keep, after confirmation. DPAPI-encrypted on disk. Never
sent to Google or anywhere else."""
import json
import logging

from ..core import paths, secure

log = logging.getLogger("heusk.prefs")


class PreferenceStore:
    def __init__(self, path=None, protect=secure.protect, unprotect=secure.unprotect):
        self.path = path or (paths.config_dir() / "preferences.bin")
        self._protect, self._unprotect = protect, unprotect

    def load(self) -> list[str]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self._unprotect(self.path.read_bytes()).decode("utf-8"))
        except Exception:
            log.warning("preference file unreadable")
            return []

    def save(self, items: list[str]) -> None:
        items = [i.strip() for i in items if i.strip()]
        if not items:
            self.path.unlink(missing_ok=True)
            return
        self.path.write_bytes(self._protect(json.dumps(items, ensure_ascii=False).encode("utf-8")))

    def add(self, item: str) -> None:
        items = self.load()
        if item.strip() and item.strip() not in items:
            self.save(items + [item.strip()])

    def delete_all(self) -> None:
        self.path.unlink(missing_ok=True)
