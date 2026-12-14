"""Local, size-limited logs. By default nothing the user said, searched or saw
is ever written. Calls that carry such content must pass extra={"sensitive": True};
those lines are dropped unless detailed debug is switched on (RAM-only flag,
off again after every restart)."""
import logging
from logging.handlers import RotatingFileHandler

from . import paths

_detailed = False


def set_detailed_debug(on: bool) -> None:
    global _detailed
    _detailed = on
    logging.getLogger("heusk").info("detailed debug %s", "ON" if on else "off")


def detailed_debug() -> bool:
    return _detailed


class PrivacyFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return _detailed or not getattr(record, "sensitive", False)


def setup(max_files: int = 5, max_bytes: int = 2_000_000) -> None:
    root = logging.getLogger("heusk")
    root.setLevel(logging.DEBUG)
    handler = RotatingFileHandler(
        paths.logs_dir() / "heusk.log", maxBytes=max_bytes, backupCount=max(1, max_files - 1), encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    handler.addFilter(PrivacyFilter())
    root.addHandler(handler)
