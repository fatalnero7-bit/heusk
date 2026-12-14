"""Heusk - Stage 1 test 3: built-in LLM benchmark (CPU) + Whisper (GPU and CPU).

Fully automatic. Downloads llama.cpp (CPU build), two small Qwen vision models,
Whisper large-v3-turbo and the CUDA libraries into %LOCALAPPDATA%\\HeuskStage1Test3,
then deletes them at the end unless "Keep downloaded files" is ticked.
Runs on logical CPUs 16-31 (cores without 3D V-Cache). The screenshot of the
primary monitor is kept in RAM only. llama-server listens on 127.0.0.1 only.
"""
import base64
import ctypes
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import wave
import zipfile
from tkinter import ttk

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
import numpy as np
import psutil

from heusk_stage1_test import ACC, BG, FG, system_report

WORK = os.path.join(os.environ.get("LOCALAPPDATA", "."), "HeuskStage1Test3")
NOWIN = 0x08000000
THREADS = 8
PORT = 8765
MODELS = {
    "Qwen3-VL-4B": ["Qwen/Qwen3-VL-4B-Instruct-GGUF", "unsloth/Qwen3-VL-4B-Instruct-GGUF",
                    "ggml-org/Qwen3-VL-4B-Instruct-GGUF"],
    "Qwen3.5-4B": ["unsloth/Qwen3.5-4B-GGUF", "Qwen/Qwen3.5-4B-GGUF", "ggml-org/Qwen3.5-4B-GGUF",
                   "bartowski/Qwen_Qwen3.5-4B-GGUF"],
}
CUDA_WHEELS = [("nvidia-cublas-cu12", "12.9.2.10"), ("nvidia-cudnn-cu12", "9.29.0.40")]
PROMPT = "Describe this screenshot in 3 sentences, then list the main readable text you see."
UA = {"User-Agent": "HeuskStage1Test3"}


def res(name):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), name)


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


# ---------------------------------------------------------------- resolution (no download)
def resolve_llama():
    rel = get_json("https://api.github.com/repos/ggml-org/llama.cpp/releases/latest")
    names = [x["name"] for x in rel["assets"]]
    hits = [x for x in rel["assets"] if all(k in x["name"] for k in ("win", "cpu", "x64")) and x["name"].endswith(".zip")]
    if not hits:
        raise RuntimeError(f"no Windows CPU build in {rel['tag_name']}: {names}")
    a = hits[0]
    return rel["tag_name"], a["browser_download_url"]


def resolve_model(repos):
    for repo in repos:
        try:
            files = [s["rfilename"] for s in get_json(f"https://huggingface.co/api/models/{repo}")["siblings"]]
        except Exception:  # noqa: BLE001
            continue
        ggufs = [f for f in files if f.endswith(".gguf")]
        model = [f for f in ggufs if "mmproj" not in f.lower() and "q4_k_m" in f.lower()]
        proj = [f for f in ggufs if "mmproj" in f.lower()]
        proj.sort(key=lambda f: [k in f.upper() for k in ("F16", "BF16", "Q8_0")].index(True)
                  if any(k in f.upper() for k in ("F16", "BF16", "Q8_0")) else 9)
        if model and proj:
            base = f"https://huggingface.co/{repo}/resolve/main/"
            return repo, base + model[0], base + proj[0]
    raise RuntimeError(f"no GGUF with vision projector found in {repos}")


def resolve_wheel(name, version):
    d = get_json(f"https://pypi.org/pypi/{name}/{version}/json")
    return [u["url"] for u in d["urls"] if u["filename"].endswith("win_amd64.whl")][0]


def resolve_all():
    out = {"llama": resolve_llama(), "wheels": [resolve_wheel(n, v) for n, v in CUDA_WHEELS]}
    out["models"] = {k: resolve_model(v) for k, v in MODELS.items()}
    return out


# ---------------------------------------------------------------- helpers
def pin_to_non_vcache_cores():
    mask = 0
    for i in range(16, min(32, os.cpu_count() or 32)):
        mask |= 1 << i
    ok = ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.windll.kernel32.GetCurrentProcess(),
                                                       ctypes.c_size_t(mask))
    return bool(ok)


def vram_used_mb():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=NOWIN)
        return int(r.stdout.strip().splitlines()[0])
    except Exception:  # noqa: BLE001
        return -1


def screenshot_b64(max_width=None):
    from PIL import ImageGrab
    img = ImageGrab.grab()  # primary monitor only
    size = img.size
    if max_width and img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    del img, buf
    return data, size


def load_wav(path):
    with wave.open(path) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


# ---------------------------------------------------------------- app
class App:
    def __init__(self, root):
        self.root, self.lines = root, []
        root.title("Heusk - Stage 1 test 3 (LLM + Whisper)")
        root.configure(bg=BG)
        root.geometry("720x620")
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("TButton", background="#232733", foreground=FG, padding=8)
        st.configure("TProgressbar", background=ACC, troughcolor="#232733")
        tk.Label(root, bg=BG, fg=FG, font=("Segoe UI", 11), wraplength=680, justify="left",
                 text="Click Start and leave the PC alone (about 15-30 min, ~10 GB download). "
                      "Close the game first. The report includes the AI's description of your primary "
                      "monitor, so leave something harmless on it (e.g. the desktop or WoW).").pack(padx=16, pady=12)
        self.big = tk.Label(root, bg=BG, fg=FG, font=("Segoe UI Semibold", 14), text="")
        self.big.pack()
        self.bar = ttk.Progressbar(root, maximum=1000, length=680)
        self.bar.pack(pady=6)
        b = tk.Frame(root, bg=BG)
        b.pack()
        self.keep = tk.BooleanVar(value=False)
        self.btn_start = ttk.Button(b, text="Start", command=self.start)
        self.btn_start.pack(side="left", padx=4)
        tk.Checkbutton(b, text="Keep downloaded files", variable=self.keep, bg=BG, fg=FG,
                       selectcolor="#232733", activebackground=BG).pack(side="left", padx=8)
        self.btn_copy = ttk.Button(b, text="Copy report", command=self.copy)
        self.btn_copy.pack(side="left", padx=4)
        self.out = tk.Text(root, bg="#0e1015", fg=FG, font=("Consolas", 9), relief="flat")
        self.out.pack(fill="both", expand=True, padx=16, pady=12)

    def say(self, t, c=FG):
        self.root.after(0, lambda: self.big.config(text=t, fg=c))

    def log(self, line):
        self.lines.append(line)
        self.root.after(0, lambda: (self.out.insert("end", line + "\n"), self.out.see("end")))

    def prog(self, frac):
        self.root.after(0, lambda: self.bar.config(value=int(frac * 1000)))

    def copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(self.lines))
        self.btn_copy.config(text="Copied")

    def start(self):
        self.btn_start.config(state="disabled")
        threading.Thread(target=self.run, daemon=True).start()

    def download(self, url, dest):
        if os.path.exists(dest):
            return dest
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        name = os.path.basename(dest)
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, \
                open(dest + ".part", "wb") as f:
            total, done = int(r.headers.get("Content-Length") or 0), 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    self.prog(done / total)
                    self.say(f"Downloading {name}: {done >> 20} / {total >> 20} MB")
        os.replace(dest + ".part", dest)
        return dest

    # -------------------------------------------------- steps
    def run(self):
        try:
            self.lines = system_report()
            self.log(f"Pinned to logical CPUs 16-31: {pin_to_non_vcache_cores()}")
            self.say("Resolving downloads...")
            r = resolve_all()
            self.bench_llm(r)
            self.bench_whisper(r)
            self.say("Done - click Copy report and paste it to Claude", ACC)
        except Exception as e:  # noqa: BLE001
            self.log(f"ERROR: {type(e).__name__}: {e}")
            self.say("Error - click Copy report", "#ff7a7a")
        finally:
            if not self.keep.get():
                shutil.rmtree(WORK, ignore_errors=True)
                self.log("Downloaded files deleted.")
            else:
                self.log(f"Downloaded files kept in {WORK}")

    def bench_llm(self, r):
        tag, url = r["llama"]
        zp = self.download(url, os.path.join(WORK, "llama.zip"))
        ldir = os.path.join(WORK, "llama")
        if not os.path.isdir(ldir):
            zipfile.ZipFile(zp).extractall(ldir)
        exe = next(os.path.join(d, "llama-server.exe") for d, _, fs in os.walk(ldir) if "llama-server.exe" in fs)
        self.log(f"\n== LLM (llama.cpp {tag}, CPU only, {THREADS} threads on CPUs 16-31) ==")
        small, size = screenshot_b64(1280)
        full, _ = screenshot_b64()
        self.log(f"Primary monitor: {size[0]}x{size[1]}")
        for name, (repo, murl, purl) in r["models"].items():
            mp = self.download(murl, os.path.join(WORK, name, os.path.basename(murl)))
            pp = self.download(purl, os.path.join(WORK, name, os.path.basename(purl)))
            self.log(f"-- {name} ({repo}, {os.path.basename(murl)}, {os.path.getsize(mp) >> 20} MB "
                     f"+ {os.path.basename(purl)})")
            self.say(f"Starting {name}...")
            t0 = time.time()
            srv = subprocess.Popen([exe, "-m", mp, "--mmproj", pp, "-t", str(THREADS), "-c", "16384",
                                    "--host", "127.0.0.1", "--port", str(PORT), "-ngl", "0"],
                                   creationflags=NOWIN, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                while True:
                    try:
                        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
                        break
                    except Exception:  # noqa: BLE001
                        if srv.poll() is not None or time.time() - t0 > 300:
                            raise RuntimeError("llama-server did not start")
                        time.sleep(1)
                self.log(f"load time {time.time() - t0:.1f}s, RAM {psutil.Process(srv.pid).memory_info().rss >> 20} MB")
                for label, img in (("1280px cold", small), ("1280px warm", small), ("full res", full)):
                    self.say(f"{name}: analysing screenshot ({label})...")
                    self.log(f"{label}: " + self.ask(img, srv))
            finally:
                srv.kill()
                srv.wait()
            shutil.rmtree(os.path.join(WORK, name), ignore_errors=True)
        del small, full

    def ask(self, img, srv):
        body = {"messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}},
            {"type": "text", "text": PROMPT}]}],
            "max_tokens": 200, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=900) as resp:
            d = json.load(resp)
        wall = time.time() - t0
        t = d.get("timings", {})
        text = d["choices"][0]["message"]["content"].replace("\n", " ")[:300]
        peak = psutil.Process(srv.pid).memory_info().rss >> 20
        return (f"total {wall:.1f}s | image+prompt {t.get('prompt_n', '?')} tok in "
                f"{t.get('prompt_ms', 0) / 1000:.1f}s | gen {t.get('predicted_n', '?')} tok at "
                f"{t.get('predicted_per_second', 0):.1f} tok/s | RAM {peak} MB\n    \"{text}\"")

    def bench_whisper(self, r):
        self.log("\n== Whisper large-v3-turbo ==")
        cdir = os.path.join(WORK, "cuda")
        for url in r["wheels"]:
            wp = self.download(url, os.path.join(WORK, os.path.basename(url)))
            with zipfile.ZipFile(wp) as z:
                for n in z.namelist():
                    if n.lower().endswith(".dll"):
                        os.makedirs(cdir, exist_ok=True)
                        with z.open(n) as src, open(os.path.join(cdir, os.path.basename(n)), "wb") as dst:
                            shutil.copyfileobj(src, dst)
            os.remove(wp)
        os.add_dll_directory(cdir)
        os.environ["PATH"] = cdir + os.pathsep + os.environ["PATH"]
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model
        audio = load_wav(res("sample_en.wav"))
        self.say("Downloading Whisper model (about 1.6 GB, no progress bar)...")
        mdir = download_model("large-v3-turbo", cache_dir=os.path.join(WORK, "whisper"))
        for device, ctype in (("cuda", "int8_float16"), ("cpu", "int8")):
            try:
                v0 = vram_used_mb()
                t0 = time.time()
                m = WhisperModel(mdir, device=device, compute_type=ctype, cpu_threads=THREADS,
                                 )
                load = time.time() - t0
                v1 = vram_used_mb()
                for run in ("cold", "warm"):
                    self.say(f"Whisper on {device} ({run})...")
                    t0 = time.time()
                    segs, info = m.transcribe(audio, beam_size=1, condition_on_previous_text=False)
                    text = " ".join(s.text.strip() for s in segs)
                    dt = time.time() - t0
                    self.log(f"{device} {ctype} {run}: {dt:.2f}s for {len(audio) / 16000:.1f}s audio "
                             f"| lang {info.language} ({info.language_probability:.2f}) | \"{text}\"")
                extra = f", VRAM +{v1 - v0} MB (peak used {vram_used_mb()} MB)" if device == "cuda" else ""
                self.log(f"{device}: load {load:.1f}s{extra}")
                del m
            except Exception as e:  # noqa: BLE001
                self.log(f"{device}: ERROR {type(e).__name__}: {e}")


if __name__ == "__main__":
    if sys.stdout is None:  # windowed exe: give libraries somewhere harmless to write
        sys.stdout = sys.stderr = open(os.devnull, "w")
    if "--resolve" in sys.argv:  # CI check: print what would be downloaded
        print(json.dumps(resolve_all(), indent=1))
        sys.exit(0)
    root = tk.Tk()
    App(root)
    root.mainloop()
