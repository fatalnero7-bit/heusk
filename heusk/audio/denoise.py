"""Noise suppression on 48 kHz mono float32 frames of 480 samples (10 ms).
RNNoise: rnnoise.dll shipped by the pyrnnoise wheel (BSD/Apache).
DeepFilterNet: df.dll, the official libDF C API built in CI (MIT/Apache),
with the DeepFilterNet3 model. Strength 0-100 % blends clean and original
audio (RNNoise) or sets the attenuation limit (DeepFilterNet)."""
import ctypes
import importlib.util
import logging
import os
import sys
from pathlib import Path

import numpy as np

log = logging.getLogger("heusk.denoise")
FRAME = 480


def _bundle(*parts) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent.parent))
    return base.joinpath(*parts)


class Passthrough:
    name = "off"

    def process(self, frame: np.ndarray) -> np.ndarray:
        return frame

    def close(self):
        pass


class RNNoise:
    name = "rnnoise"

    def __init__(self, strength: int = 70):
        dll = _bundle("native", "rnnoise.dll")
        if not dll.exists():
            spec = importlib.util.find_spec("pyrnnoise")
            dll = Path(spec.submodule_search_locations[0]) / "rnnoise.dll"
        lib = ctypes.CDLL(str(dll))
        lib.rnnoise_create.restype = ctypes.c_void_p
        lib.rnnoise_create.argtypes = [ctypes.c_void_p]
        lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
        lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]
        lib.rnnoise_process_frame.restype = ctypes.c_float
        self.lib, self.st = lib, lib.rnnoise_create(None)
        self.mix = max(0, min(100, strength)) / 100
        self.out = np.zeros(FRAME, np.float32)

    def process(self, frame: np.ndarray) -> np.ndarray:
        x = np.ascontiguousarray(frame * 32768.0, dtype=np.float32)  # RNNoise works in int16 scale
        p = ctypes.POINTER(ctypes.c_float)
        self.lib.rnnoise_process_frame(self.st, self.out.ctypes.data_as(p), x.ctypes.data_as(p))
        clean = self.out / 32768.0
        return (clean * self.mix + frame * (1 - self.mix)).astype(np.float32)

    def close(self):
        if self.st:
            self.lib.rnnoise_destroy(self.st)
            self.st = None


class DeepFilter:
    name = "deepfilternet"

    def __init__(self, strength: int = 70):
        lib = ctypes.CDLL(str(_bundle("native", "df.dll")))
        lib.df_create.restype = ctypes.c_void_p
        lib.df_create.argtypes = [ctypes.c_char_p, ctypes.c_float, ctypes.c_char_p]
        lib.df_get_frame_length.argtypes = [ctypes.c_void_p]
        lib.df_get_frame_length.restype = ctypes.c_size_t
        lib.df_process_frame.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_float)]
        lib.df_process_frame.restype = ctypes.c_float
        lib.df_free.argtypes = [ctypes.c_void_p]
        model = str(_bundle("native", "DeepFilterNet3_onnx.tar.gz")).encode()
        atten_db = 6 + 54 * max(0, min(100, strength)) / 100  # 6..60 dB
        self.lib, self.st = lib, lib.df_create(model, ctypes.c_float(atten_db), None)
        if not self.st or lib.df_get_frame_length(self.st) != FRAME:
            raise RuntimeError("DeepFilterNet could not start")
        self.out = np.zeros(FRAME, np.float32)

    def process(self, frame: np.ndarray) -> np.ndarray:
        x = np.ascontiguousarray(frame, dtype=np.float32)
        p = ctypes.POINTER(ctypes.c_float)
        self.lib.df_process_frame(self.st, x.ctypes.data_as(p), self.out.ctypes.data_as(p))
        return self.out.copy()

    def close(self):
        if self.st:
            self.lib.df_free(self.st)
            self.st = None


def create(enabled: bool, engine: str, strength: int):
    if not enabled:
        return Passthrough()
    try:
        return (DeepFilter if engine == "deepfilternet" else RNNoise)(strength)
    except Exception as e:
        log.error("noise suppression %s unavailable (%s), trying RNNoise", engine, type(e).__name__)
        if engine != "rnnoise":
            try:
                return RNNoise(strength)
            except Exception:
                pass
        log.error("noise suppression disabled: no engine could start")
        return Passthrough()
