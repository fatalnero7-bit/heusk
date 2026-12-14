"""Heusk - Stage 1 test 2: Mode B prototype (pretrained model + personal voice filter).

1. Record 10 "Hey Jarvis" + 20 s of normal speech -> train the personal filter (RAM only).
2. Hit test: say "Hey Jarvis" 10 times -> how many are detected.
3. False-activation test: play / talk normally without saying it -> false activations per hour.
Nothing is written to disk or sent over the network.
"""
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import numpy as np
import sounddevice as sd
from openwakeword.custom_verifier_model import get_reference_clip_features, train_verifier_model

from heusk_stage1_test import ACC, BG, FG, N_CLIPS, SR, clip_quality, load_model, system_report

NAME = "hey_jarvis_v0.1"
GATE = 0.1          # base score that wakes the personal filter
FILTER_T = 0.5      # personal filter threshold
SPEECH_SECONDS = 20
REFRACTORY = 2.0    # seconds ignored after a detection


class App:
    def __init__(self, root):
        self.root, self.model, self.filter = root, None, None
        self.lines, self.running = [], False
        root.title("Heusk - Stage 1 test 2 (Mode B)")
        root.configure(bg=BG)
        root.geometry("680x600")
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("TButton", background="#232733", foreground=FG, padding=8)
        self.big = tk.Label(root, bg=BG, fg=FG, font=("Segoe UI Semibold", 18), wraplength=640,
                            text="Step 1: click Train. You will record 10 \"Hey Jarvis\" "
                                 "and then talk normally for 20 seconds (anything, not the wake phrase).")
        self.big.pack(padx=16, pady=16)
        b = tk.Frame(root, bg=BG)
        b.pack()
        self.btn_train = ttk.Button(b, text="1. Train", command=lambda: self.go(self.train))
        self.btn_hit = ttk.Button(b, text="2. Hit test", command=lambda: self.go(self.hit_test), state="disabled")
        self.btn_fa = ttk.Button(b, text="3. False-activation test", command=lambda: self.go(self.fa_test),
                                 state="disabled")
        self.btn_stop = ttk.Button(b, text="Stop", command=self.stop, state="disabled")
        self.btn_copy = ttk.Button(b, text="Copy report", command=self.copy)
        for w in (self.btn_train, self.btn_hit, self.btn_fa, self.btn_stop, self.btn_copy):
            w.pack(side="left", padx=4)
        self.out = tk.Text(root, bg="#0e1015", fg=FG, font=("Consolas", 10), relief="flat")
        self.out.pack(fill="both", expand=True, padx=16, pady=16)

    # -------------------------------------------------- helpers
    def say(self, text, color=FG):
        self.root.after(0, lambda: self.big.config(text=text, fg=color))

    def log(self, line):
        self.lines.append(line)
        self.root.after(0, lambda: (self.out.insert("end", line + "\n"), self.out.see("end")))

    def buttons(self, **states):
        self.root.after(0, lambda: [getattr(self, f"btn_{k}").config(state=v) for k, v in states.items()])

    def go(self, fn):
        self.buttons(train="disabled", hit="disabled", fa="disabled")
        threading.Thread(target=fn, daemon=True).start()

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(self.lines))
        self.btn_copy.config(text="Copied")

    def rec(self, seconds, prompt):
        for c in ("3", "2", "1"):
            self.say(f"{prompt} in {c}...")
            sd.sleep(600)
        self.say(prompt + " NOW", ACC)
        a = sd.rec(int(seconds * SR), samplerate=SR, channels=1, dtype="int16")
        sd.wait()
        return a[:, 0].copy()

    # -------------------------------------------------- step 1
    def train(self):
        try:
            self.say("Loading...")
            self.model = load_model()
            pos = []
            while len(pos) < N_CLIPS:
                c = self.rec(2.5, f"Recording {len(pos) + 1}/{N_CLIPS}: say \"Hey Jarvis\"")
                bad = clip_quality(c)
                if bad:
                    self.say(f"{bad}. Again.", "#ff7a7a")
                    sd.sleep(1500)
                    continue
                pos.append(c)
            speech = self.rec(SPEECH_SECONDS, f"Talk normally for {SPEECH_SECONDS} s (not the wake phrase)")
            neg = [speech[i:i + 3 * SR] for i in range(0, len(speech) - 3 * SR + 1, 2 * SR)]
            self.say("Training personal filter...")
            m = self.model
            pf = np.vstack([get_reference_clip_features(c, m, NAME, threshold=GATE, N=5) for c in pos])
            nf = np.vstack([get_reference_clip_features(c, m, NAME, threshold=0.0, N=1) for c in neg])
            del pos, neg, speech
            if pf.shape[0] == 0:
                raise RuntimeError("the base model never reacted to your recordings, Mode B cannot work")
            self.filter = train_verifier_model(np.vstack((pf, nf)), np.array([1] * len(pf) + [0] * len(nf)))
            self.lines = system_report() + ["", f"== Mode B training: {len(pf)} positive / {len(nf)} negative "
                                                f"feature windows (gate {GATE}, filter {FILTER_T}) =="]
            txt = "\n".join(self.lines) + "\n"
            self.root.after(0, lambda: (self.out.delete("1.0", "end"), self.out.insert("end", txt)))
            self.say("Step 2: click Hit test, then say \"Hey Jarvis\" 10 times, "
                     "a few seconds apart. Click Stop when done.")
            self.buttons(train="normal", hit="normal", fa="normal")
        except Exception as e:  # noqa: BLE001
            self.log(f"ERROR during training: {type(e).__name__}: {e}")
            self.say("Error - click Copy report", "#ff7a7a")
            self.buttons(train="normal")

    # -------------------------------------------------- live tests
    def listen(self, title):
        """Stream the mic until Stop; returns counts of detections per method and duration."""
        q = queue.Queue()
        m, counts = self.model, {"base>=0.5": 0, "base>=0.3": 0, "Mode B": 0}
        last = {k: -99.0 for k in counts}
        m.reset()
        self.running = True
        self.buttons(stop="normal")
        t0 = time.time()
        with sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=1280,
                            callback=lambda d, *_: q.put(d[:, 0].copy())):
            while self.running:
                try:
                    chunk = q.get(timeout=0.5)
                except queue.Empty:
                    continue
                base = m.predict(chunk)[NAME]
                filt = 0.0
                if base >= GATE:
                    feats = m.preprocessor.get_features(m.model_inputs[NAME])
                    filt = self.filter.predict_proba(feats)[0][-1]
                now = time.time() - t0
                for k, hit in (("base>=0.5", base >= 0.5), ("base>=0.3", base >= 0.3), ("Mode B", filt >= FILTER_T)):
                    if hit and now - last[k] > REFRACTORY:
                        last[k] = now
                        counts[k] += 1
                        self.log(f"  {now:7.1f}s  {k:10s} base={base:.2f} filter={filt:.2f}")
                self.say(f"{title} - {int(now // 60)}:{int(now % 60):02d}   " +
                         "   ".join(f"{k}: {v}" for k, v in counts.items()), ACC)
        self.buttons(stop="disabled", train="normal", hit="normal", fa="normal")
        return counts, time.time() - t0

    def hit_test(self):
        self.log("== Hit test (said \"Hey Jarvis\" 10 times) ==")
        counts, dur = self.listen("Say \"Hey Jarvis\" 10 times")
        for k, v in counts.items():
            self.log(f"{k}: {v}/10 detected")
        self.say("Step 3: click False-activation test, then play WoW / talk / watch videos normally "
                 "WITHOUT saying the wake phrase, ideally 30-60 min. Click Stop when done.")

    def fa_test(self):
        self.log("== False-activation test (wake phrase never said) ==")
        counts, dur = self.listen("Do NOT say the wake phrase")
        self.log(f"duration: {dur / 60:.1f} min")
        for k, v in counts.items():
            self.log(f"{k}: {v} false activations ({v / max(dur, 1) * 3600:.1f} per hour)")
        self.say("Done - click Copy report and paste it to Claude", ACC)

    def stop(self):
        self.running = False


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
