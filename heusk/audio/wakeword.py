"""Wake word, Mode B: openWakeWord's pretrained "hey jarvis" model (Apache-2.0)
acts as a low gate; a personal voice filter trained on the user's ~10
recordings decides. This is voice calibration, not custom wake-word training
(that is Mode C, postponed). Audio: 16 kHz int16, 1280-sample chunks (80 ms)."""
import logging
import pickle
import time

import numpy as np

from ..core import paths, secure

log = logging.getLogger("heusk.wake")
NAME = "hey_jarvis_v0.1"
SR = 16000
CHUNK = 1280


def load_base_model():
    import openwakeword
    from openwakeword.model import Model

    path = [p for p in openwakeword.get_pretrained_model_paths("onnx") if "hey_jarvis" in p][0]
    return Model(wakeword_models=[path], inference_framework="onnx")


def voice_dir():
    d = paths.config_dir() / "voice"
    d.mkdir(exist_ok=True)
    return d


# -- encrypted storage (DPAPI: only this Windows account can read it) --------
def save_encrypted(name: str, obj) -> None:
    (voice_dir() / name).write_bytes(secure.protect(pickle.dumps(obj)))


def load_encrypted(name: str):
    p = voice_dir() / name
    if not p.exists():
        return None
    return pickle.loads(secure.unprotect(p.read_bytes()))


def delete_file(name: str) -> None:
    (voice_dir() / name).unlink(missing_ok=True)


FILTER_FILE = "filter_mode_b.bin"
RECORDINGS_FILE = "recordings.bin"


# -- quality check of a wizard recording ---------------------------------------
def clip_problem(clip: np.ndarray, speech_seconds: float) -> str | None:
    peak = np.abs(clip.astype(np.int32)).max() / 32768
    if peak < 0.03:
        return "Too quiet: move closer to the microphone or speak a little louder."
    if peak > 0.98:
        return "Too loud (the sound clipped): speak a little softer or move back."
    if speech_seconds < 0.35:
        return "Too short: no clear speech was heard."
    if speech_seconds > 2.2:
        return "Too long: say just “Hey Jarvis”, as you normally would."
    return None


# -- training, calibration, validation --------------------------------------------
def train(model, positives: list[np.ndarray], negatives: list[np.ndarray], labels: list[str] | None = None) -> dict:
    """Returns {'filter', 'base_gate', 'filter_threshold', 'detected', 'false', 'pos_windows', 'neg_windows'}."""
    from openwakeword.custom_verifier_model import get_reference_clip_features, train_verifier_model

    # base gate: low enough that the pretrained model reacts to the user's own way of saying it
    peaks = sorted(score_clip(model, c) for c in positives)
    gate = float(np.clip(0.5 * peaks[max(0, len(peaks) // 5 - 1)], 0.02, 0.1))
    pf = [get_reference_clip_features(c, model, NAME, threshold=gate, N=5) for c in positives]
    pf = np.vstack([f for f in pf if len(f)]) if any(len(f) for f in pf) else np.zeros((0, 1))
    if pf.shape[0] == 0:
        raise RuntimeError("The pretrained model never reacted to your recordings, so Mode B cannot work.")
    if negatives:
        nf = np.vstack([get_reference_clip_features(c, model, NAME, threshold=0.0, N=1) for c in negatives])
    else:  # built-in negatives: silence and noise only (the 20 s speech step is recommended)
        rng = np.random.default_rng(0)
        nf = np.vstack([get_reference_clip_features((rng.normal(0, a, SR * 3)).astype(np.int16), model, NAME,
                                                    threshold=0.0, N=1) for a in (30, 300, 1500)])
    clf = train_verifier_model(np.vstack((pf, nf)), np.array([1] * len(pf) + [0] * len(nf)))

    det = Detector(model, clf, gate, 0.5)
    pos_scores = [det.best_filter_score(c) for c in positives]
    thr = 0.5
    need = len(pos_scores) - max(1, len(pos_scores) // 10)  # 9/10 of the clips must pass
    if sum(s >= thr for s in pos_scores) < need:  # lower, but never under 0.3
        thr = max(0.3, float(sorted(pos_scores)[len(pos_scores) - need]) - 0.01)
    det.filter_threshold = thr
    false = sum(det.best_filter_score(c) >= thr for c in negatives)
    labels = labels or ["Hey Jarvis"] * len(positives)
    per = {}
    for lab, sc in zip(labels, pos_scores):
        d, n = per.get(lab, (0, 0))
        per[lab] = (d + (sc >= thr), n + 1)
    return {"filter": clf, "base_gate": round(gate, 3), "filter_threshold": round(thr, 3), "per_phrase": per,
            "detected": sum(s >= thr for s in pos_scores), "false": false,
            "pos_windows": int(pf.shape[0]), "neg_windows": int(nf.shape[0])}


def score_clip(model, clip: np.ndarray) -> float:
    model.reset()
    preds = model.predict_clip(clip, padding=1)
    model.reset()
    return max(max(p.values()) for p in preds) if preds else 0.0


class Detector:
    def __init__(self, model, clf, base_gate: float, filter_threshold: float, ignore_seconds: float = 2.0):
        self.model, self.clf = model, clf
        self.base_gate, self.filter_threshold, self.ignore = base_gate, filter_threshold, ignore_seconds
        self.last = 0.0

    def process(self, chunk: np.ndarray) -> tuple[float, float, bool]:
        """chunk: 1280 int16 samples. Returns (base score, filter score, detected)."""
        base = self.model.predict(chunk)[NAME]
        filt = 0.0
        if base >= self.base_gate and self.clf is not None:
            feats = self.model.preprocessor.get_features(self.model.model_inputs[NAME])
            filt = float(self.clf.predict_proba(feats)[0][-1])
        now = time.monotonic()
        hit = filt >= self.filter_threshold and now - self.last >= self.ignore
        if hit:
            self.last = now
        return float(base), filt, hit

    def best_filter_score(self, clip: np.ndarray) -> float:
        self.model.reset()
        pad = np.zeros(SR, np.int16)
        x = np.concatenate([pad, clip, pad])
        best = 0.0
        for i in range(0, len(x) - CHUNK + 1, CHUNK):
            base = self.model.predict(x[i:i + CHUNK])[NAME]
            if base >= self.base_gate:
                feats = self.model.preprocessor.get_features(self.model.model_inputs[NAME])
                best = max(best, float(self.clf.predict_proba(feats)[0][-1]))
        self.model.reset()
        return best

    def reset(self):
        self.model.reset()
