"""Application settings: one JSON file in %APPDATA%\\Heusk.
Unknown keys are ignored, missing keys get defaults, a corrupt file is set
aside and replaced by defaults (never a crash)."""
import json
import logging
import os
from copy import deepcopy
from pathlib import Path

from . import paths

log = logging.getLogger("heusk.settings")

LOCAL_AI_INSTRUCTIONS = (
    "Je joue à World of Warcraft Forever (client français), personnage niveau 50, Paladin Protection (tank).\n"
    "Je parle français, parfois avec des mots anglais du jeu (AoE, DPS, pull, farm).\n"
    "Garde les noms de quêtes, zones et sorts exactement comme je les dis, ne les traduis pas.\n"
    "Dans le doute, choisis une recherche Google plutôt qu'une autre action.")
REWRITE_PROMPT = (
    "Your job is to analyze and rebuild the received text into a Google search, in English keywords, "
    "around the context of World of Warcraft: Forever.\n"
    'Example: "j\'veux un guide pour farm les minerai au niveau 50 et metier 300" -> "best mining routes lvl 50 at 300"')

DEFAULTS: dict = {
    "general": {
        "start_with_windows": False,
        "visibility": "always",  # always | activation | background
        "geometry": "",
        "layout_version": 2,
        "wide_width": 1000,
        "monitor": "second",  # second | primary
        "window_width": 420,
        "hide_after_seconds": 8,
    },
    "microphone": {"device": "default", "noise_suppression": True, "engine": "rnnoise", "strength": 70},
    "wake_word": {"mode": "B", "base_gate": 0.1, "filter_threshold": 0.5, "ignore_seconds": 2.0, "calibrated": False},
    "local_ai": {"enabled": False, "context_tokens": 8192, "instructions": LOCAL_AI_INSTRUCTIONS,
                 "rewrite_searches": True, "rewrite_min_words": 7, "rewrite_prompt": REWRITE_PROMPT},
    "shortcut": {"hotkey": "Ctrl+Alt+T", "start_timeout_s": 3.0, "sounds": True, "sound_volume": 15,
                 "end_silence_s": 1.5},
    "speech": {"device": "gpu", "keep_loaded": True},
    "search": {"firefox_path": "", "tracker_rect": "", "screen_mode": "ocr"},
    "privacy": {"session_context": True, "inactivity_minutes": 30, "preferences_enabled": False},
    "updates": {"check_at_startup": True, "check_daily": True},
    "logs": {"max_files": 5},
}

# Settings that may appear in a debug report (no paths, no device names).
REPORTABLE = {
    "general": ["start_with_windows", "visibility", "monitor"],
    "microphone": ["noise_suppression", "engine", "strength"],
    "wake_word": ["mode", "base_gate", "filter_threshold", "ignore_seconds", "calibrated"],
    "local_ai": ["enabled", "context_tokens"],
    "shortcut": ["start_timeout_s", "sounds", "end_silence_s"],
    "speech": ["device", "keep_loaded"],
    "privacy": ["session_context", "inactivity_minutes", "preferences_enabled"],
    "updates": ["check_at_startup", "check_daily"],
    "search": ["tracker_rect", "screen_mode"],
}


def _merge(defaults: dict, loaded: dict) -> dict:
    out = deepcopy(defaults)
    for section, values in defaults.items():
        got = loaded.get(section)
        if not isinstance(got, dict):
            continue
        for key, default in values.items():
            if key in got and type(got[key]) is type(default) or (
                key in got and isinstance(default, float) and isinstance(got[key], int)
            ):
                out[section][key] = got[key]
    return out


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or (paths.config_dir() / "settings.json")
        self.data = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            return deepcopy(DEFAULTS)
        try:
            loaded = json.loads(self.path.read_text("utf-8"))
            data = _merge(DEFAULTS, loaded)
            if "layout_version" not in loaded.get("general", {}):  # files from 0.2: window now stays open
                data["general"]["visibility"] = "always"
            return data
        except (ValueError, OSError):
            bad = self.path.with_suffix(".corrupt.json")
            try:
                os.replace(self.path, bad)
            except OSError:
                pass
            log.warning("settings file unreadable, defaults restored")
            return deepcopy(DEFAULTS)

    def get(self, section: str, key: str):
        return self.data[section][key]

    def set(self, section: str, key: str, value) -> None:
        self.data[section][key] = value

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), "utf-8")
        os.replace(tmp, self.path)  # atomic: never a half-written file

    def reportable(self) -> dict:
        return {s: {k: self.data[s][k] for k in keys} for s, keys in REPORTABLE.items()}
