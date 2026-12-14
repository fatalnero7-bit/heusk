"""Speech recognition with faster-whisper large-v3-turbo (MIT).
GPU (int8_float16, ~0.9 GB VRAM) by default, CPU (int8) as fallback.
Language is detected per command, restricted to French and English."""
import gc
import logging
import os
import re
import time

import numpy as np

from . import components

log = logging.getLogger("heusk.whisper")
# Phrases Whisper is known to invent on silence or noise (from its subtitle training data).
HALLUCINATIONS = re.compile(
    r"sous-?titr|soci[ée]t[ée] radio-canada|amara\.org|merci d'avoir regard|abonnez-vous|"
    r"thanks? for watching|subscribe to|transcribed by|^\W*(merci|thank you)\W*$", re.I)


FR_WORDS = set("le la les un une des de du et est je tu il moi pour sur dans mon ma mes quête cherche trouve ouvre "
               "lis qui que avec pas au aux ce cette niveau".split())
EN_WORDS = set("the a an of and is i you it me for on in my find search open read with to what how level "
               "quest guide video".split())


def text_language(text: str, fallback: str) -> str:
    """Label shown to the user: from the words actually recognised (Whisper is told
    'French unless clearly English', so its own language can be wrong for English text)."""
    ws = [w.strip(".,!?;:'\"").lower() for w in text.split()]
    fr, en = sum(w in FR_WORDS for w in ws), sum(w in EN_WORDS for w in ws)
    if en > fr:
        return "en"
    if fr > en:
        return "fr"
    return fallback


class Transcriber:
    def __init__(self):
        self.model = None
        self.device = None

    def load(self, device: str) -> str:
        """Returns the device actually used ('cuda' or 'cpu')."""
        if self.model is not None and self.device == device:
            return self.device
        self.unload()
        cdir = str(components.cuda_dir())
        if device == "gpu" and os.path.isdir(cdir) and cdir not in os.environ.get("PATH", ""):
            os.add_dll_directory(cdir)  # CUDA DLLs must be findable before ctranslate2 loads them
            os.environ["PATH"] = cdir + os.pathsep + os.environ.get("PATH", "")
        from faster_whisper import WhisperModel

        if device == "gpu":
            try:
                t = time.time()
                self.model = WhisperModel(str(components.model_dir()), device="cuda", compute_type="int8_float16")
                self.device = "gpu"
                log.info("whisper loaded on GPU in %.1f s", time.time() - t)
                return "gpu"
            except Exception as e:
                log.error("whisper GPU load failed (%s), using CPU", type(e).__name__)
        t = time.time()
        self.model = WhisperModel(str(components.model_dir()), device="cpu", compute_type="int8", cpu_threads=8)
        self.device = "cpu"
        log.info("whisper loaded on CPU in %.1f s", time.time() - t)
        return "cpu"

    def unload(self):
        self.model = None
        self.device = None
        gc.collect()

    def transcribe(self, audio: np.ndarray, hotwords: list[str]) -> tuple[str, str]:
        """audio: 16 kHz int16 (RAM only). Returns (text, 'fr' | 'en')."""
        x = audio.astype(np.float32) / 32768.0
        _, _, probs = self.model.detect_language(audio=x)
        p = dict(probs)
        lang = "en" if p.get("en", 0) > 2 * p.get("fr", 0) else "fr"  # French unless clearly English
        segs, _ = self.model.transcribe(x, language=lang, beam_size=5, hotwords=" ".join(hotwords) or None,
                                        condition_on_previous_text=False, without_timestamps=True, vad_filter=False)
        kept = []
        for s in segs:
            if s.no_speech_prob > 0.6 or s.avg_logprob < -1.0:  # Whisper itself is not confident
                continue
            if HALLUCINATIONS.search(s.text):
                continue
            kept.append(s.text.strip())
        text = " ".join(kept).strip()
        return text, text_language(text, lang)
