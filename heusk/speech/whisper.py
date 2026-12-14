"""Speech recognition with faster-whisper large-v3-turbo (MIT).
GPU (int8_float16, ~0.9 GB VRAM) by default, CPU (int8) as fallback.
Language is detected per command, restricted to French and English."""
import gc
import logging
import os
import time

import numpy as np

from . import components

log = logging.getLogger("heusk.whisper")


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
        lang = "fr" if p.get("fr", 0) >= p.get("en", 0) else "en"
        segs, _ = self.model.transcribe(x, language=lang, beam_size=5, hotwords=" ".join(hotwords) or None,
                                        condition_on_previous_text=False, without_timestamps=True, vad_filter=False)
        text = " ".join(s.text.strip() for s in segs).strip()
        return text, lang
