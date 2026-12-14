"""Heusk - Stage 1 test tool (wake word + system check).

Records ~10 "Hey Jarvis" samples (as the user naturally says it), scores them with
openWakeWord's pretrained "hey jarvis" model and reports system facts needed for
Stage 1. Audio stays in RAM only and is discarded when the window closes.
Nothing is sent over the network.
"""
import ctypes
import locale
import platform
import subprocess
import threading
import tkinter as tk
from tkinter import ttk

import numpy as np
import sounddevice as sd

SR = 16000
N_CLIPS = 10
CLIP_SECONDS = 2.5
THRESHOLDS = (0.5, 0.3, 0.2)

BG, FG, ACC = "#14161c", "#e6e6eb", "#7aa2ff"


# ---------------------------------------------------------------- system info
def windows_ui_language():
    try:
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return f"{locale.windows_locale.get(lcid, '?')} (LCID {lcid})"
    except Exception as e:  # noqa: BLE001
        return f"unknown ({e})"


def ocr_languages():
    try:
        from winrt.windows.media.ocr import OcrEngine
        return ", ".join(l.language_tag for l in OcrEngine.available_recognizer_languages) or "none"
    except Exception as e:  # noqa: BLE001
        return f"unknown ({e})"


def l3_cache_groups():
    """Return [(cache MB, logical CPU list)] for each L3 cache (one per CCD)."""
    k32 = ctypes.windll.kernel32
    size = ctypes.c_ulong(0)
    k32.GetLogicalProcessorInformationEx(2, None, ctypes.byref(size))  # 2 = RelationCache
    buf = ctypes.create_string_buffer(size.value)
    if not k32.GetLogicalProcessorInformationEx(2, buf, ctypes.byref(size)):
        return []
    raw, off, out = buf.raw, 0, []
    while off < size.value:
        rel_size = int.from_bytes(raw[off + 4:off + 8], "little")
        level = raw[off + 8]
        if level == 3:
            cache = int.from_bytes(raw[off + 12:off + 16], "little")
            mask = int.from_bytes(raw[off + 40:off + 48], "little")
            cpus = [i for i in range(64) if mask >> i & 1]
            out.append((cache // (1024 * 1024), cpus))
        off += rel_size
    return out


def gpu_info():
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10, creationflags=0x08000000)  # CREATE_NO_WINDOW
        return r.stdout.strip() or r.stderr.strip()
    except Exception as e:  # noqa: BLE001
        return f"unknown ({e})"


def system_report():
    lines = ["== System ==",
             f"Windows: {platform.platform()}",
             f"UI language: {windows_ui_language()}",
             f"OCR languages: {ocr_languages()}",
             f"GPU: {gpu_info()}"]
    try:
        for mb, cpus in l3_cache_groups():
            rng = f"{cpus[0]}-{cpus[-1]}" if cpus else "?"
            lines.append(f"L3 {mb} MB -> logical CPUs {rng}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"L3 topology: unknown ({e})")
    try:
        dev = sd.query_devices(kind="input")
        lines.append(f"Microphone (default): {dev['name']}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"Microphone: unknown ({e})")
    return lines


# ---------------------------------------------------------------- wake word
def load_model():
    import openwakeword
    from openwakeword.model import Model
    path = [p for p in openwakeword.get_pretrained_model_paths("onnx") if "hey_jarvis" in p][0]
    return Model(wakeword_models=[path], inference_framework="onnx")


def score_clip(model, clip):
    model.reset()
    preds = model.predict_clip(clip, padding=1)
    return max(max(p.values()) for p in preds)


def clip_quality(clip):
    peak = np.abs(clip).max() / 32768
    if peak < 0.03:
        return "too quiet"
    if peak > 0.99:
        return "too loud (clipping)"
    return None


# ---------------------------------------------------------------- UI
class App:
    def __init__(self, root):
        self.root = root
        root.title("Heusk - Stage 1 test")
        root.configure(bg=BG)
        root.geometry("640x560")
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("TButton", background="#232733", foreground=FG, padding=8)
        st.configure("TProgressbar", background=ACC, troughcolor="#232733")

        self.info = tk.Label(root, bg=BG, fg=FG, font=("Segoe UI", 12), wraplength=600, justify="left",
                             text="1. Make sure your headset is the default microphone.\n"
                                  "2. Click Start. For each of the 10 recordings, say \"Hey Jarvis\" "
                                  "exactly as you naturally say it, when the text turns blue.\n"
                                  "Recordings stay in memory only and are deleted when you close this window.")
        self.info.pack(padx=16, pady=(16, 8), anchor="w")
        self.big = tk.Label(root, bg=BG, fg=FG, font=("Segoe UI Semibold", 20), text="")
        self.big.pack(pady=6)
        self.bar = ttk.Progressbar(root, maximum=N_CLIPS, length=600)
        self.bar.pack(pady=6)
        btns = tk.Frame(root, bg=BG)
        btns.pack(pady=6)
        self.start_btn = ttk.Button(btns, text="Start", command=self.start)
        self.start_btn.pack(side="left", padx=6)
        self.copy_btn = ttk.Button(btns, text="Copy report", command=self.copy, state="disabled")
        self.copy_btn.pack(side="left", padx=6)
        self.out = tk.Text(root, bg="#0e1015", fg=FG, font=("Consolas", 10), height=16, relief="flat")
        self.out.pack(fill="both", expand=True, padx=16, pady=(6, 16))
        self.report = ""

    def ui(self, fn, *a):
        self.root.after(0, fn, *a)

    def say(self, text, color=FG):
        self.ui(lambda: self.big.config(text=text, fg=color))

    def start(self):
        self.start_btn.config(state="disabled")
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.say("Loading...")
            model = load_model()
            clips = []
            while len(clips) < N_CLIPS:
                n = len(clips) + 1
                for c in ("3", "2", "1"):
                    self.say(f"Recording {n}/{N_CLIPS} in {c}...")
                    sd.sleep(600)
                self.say("Say \"Hey Jarvis\" now", ACC)
                clip = sd.rec(int(CLIP_SECONDS * SR), samplerate=SR, channels=1, dtype="int16")
                sd.wait()
                clip = clip[:, 0].copy()
                bad = clip_quality(clip)
                if bad:
                    self.say(f"Recording {n}: {bad}. Again.", "#ff7a7a")
                    sd.sleep(1500)
                    continue
                clips.append(clip)
                self.ui(self.bar.config, {"value": len(clips)})
            self.say("Analysing...")
            scores = [score_clip(model, c) for c in clips]
            del clips
            lines = system_report() + ["", "== Wake word (pretrained hey_jarvis, no noise suppression) =="]
            lines += [f"clip {i + 1:2d}: score {s:.3f}" for i, s in enumerate(scores)]
            for t in THRESHOLDS:
                lines.append(f"detected at threshold {t}: {sum(s >= t for s in scores)}/{N_CLIPS}")
            self.report = "\n".join(lines)
            self.ui(self.show)
            self.say("Done - click Copy report and paste it to Claude", ACC)
        except Exception as e:  # noqa: BLE001
            self.report = "\n".join(system_report() + ["", f"ERROR: {type(e).__name__}: {e}"])
            self.ui(self.show)
            self.say("Error - click Copy report", "#ff7a7a")

    def show(self):
        self.out.delete("1.0", "end")
        self.out.insert("1.0", self.report)
        self.copy_btn.config(state="normal")

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.report)
        self.copy_btn.config(text="Copied")


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
