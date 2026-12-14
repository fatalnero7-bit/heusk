"""Streaming Silero VAD (the ONNX model shipped inside faster-whisper, MIT).
16 kHz audio, 512-sample windows (32 ms) with 64 samples of context."""
import os
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort

WIN, CTX = 512, 64


def model_path() -> str:
    base = getattr(sys, "_MEIPASS", None)
    if base and (Path(base) / "faster_whisper" / "assets" / "silero_vad_v6.onnx").exists():
        return str(Path(base) / "faster_whisper" / "assets" / "silero_vad_v6.onnx")
    import faster_whisper

    return os.path.join(os.path.dirname(faster_whisper.__file__), "assets", "silero_vad_v6.onnx")


class StreamingVAD:
    def __init__(self):
        o = ort.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1
        o.log_severity_level = 4
        self.s = ort.InferenceSession(model_path(), sess_options=o, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self):
        self.h = np.zeros((1, 1, 128), np.float32)
        self.c = np.zeros((1, 1, 128), np.float32)
        self.ctx = np.zeros(CTX, np.float32)
        self.buf = np.zeros(0, np.float32)

    def feed(self, audio16k: np.ndarray) -> list[float]:
        """Feed float32 audio; returns one speech probability per 32 ms window."""
        self.buf = np.concatenate([self.buf, audio16k.astype(np.float32)])
        probs = []
        while len(self.buf) >= WIN:
            win, self.buf = self.buf[:WIN], self.buf[WIN:]
            x = np.concatenate([self.ctx, win])[None, :]
            p, self.h, self.c = self.s.run(None, {"input": x, "h": self.h, "c": self.c})
            self.ctx = win[-CTX:]
            probs.append(float(np.ravel(p)[0]))
        return probs


class CommandEndpoint:
    """Decides when a command starts and ends.
    - no speech within `start_timeout` seconds -> 'timeout'
    - speech, then `silence` seconds without speech -> 'done'
    - `max_len` seconds of recording -> 'done'"""

    def __init__(self, start_timeout=3.0, silence=0.7, max_len=15.0, threshold=0.5):
        self.vad = StreamingVAD()
        self.start_timeout, self.silence, self.max_len, self.thr = start_timeout, silence, max_len, threshold
        self.t = 0.0
        self.speech_started = False
        self.last_speech = 0.0
        self.hits = 0
        self.speech_seconds = 0.0

    def feed(self, audio16k: np.ndarray) -> str | None:
        for p in self.vad.feed(audio16k):
            self.t += WIN / 16000
            if p >= self.thr:
                self.hits += 1
                self.speech_seconds += WIN / 16000
                if self.hits >= 2:  # 64 ms of speech, ignores clicks
                    self.speech_started = True
                self.last_speech = self.t
            else:
                self.hits = 0
            if not self.speech_started and self.t >= self.start_timeout:
                return "timeout"
            if self.speech_started and (self.t - self.last_speech >= self.silence or self.t >= self.max_len):
                return "done"
        return None
