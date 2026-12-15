"""Optional built-in local AI: the llama.cpp engine (llama-server, CPU build)
with Qwen3.5-4B Q4_K_M and its vision projector. Off by default; installed with
a button; runs hidden, bound to 127.0.0.1, 8 threads, CPUs 16-31 (inherited
from Heusk and set again explicitly), no GPU. Killed with Heusk (job object)."""
import json
import logging
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from ..core import paths
from ..speech import components
from .command import INTENTS, Command

log = logging.getLogger("heusk.llm")
LLAMA_TAG = "b13171"  # build measured in Stage 1
MODEL_REPO = "unsloth/Qwen3.5-4B-GGUF"
THREADS = 8

SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": [i for i in INTENTS if i != "answer"] + ["unknown"]},
        "index": {"type": ["integer", "null"]},
        "zone": {"type": ["string", "null"]},
        "video": {"type": "boolean"},
        "query": {"type": ["string", "null"]},
        "site": {"type": ["string", "null"]},
        "mode": {"type": ["string", "null"], "enum": ["read", "analyse", None]},
        "followup": {"type": "boolean"},
    },
    "required": ["intent", "index", "zone", "video", "query", "site", "mode", "followup"],
}
PROMPT = """You turn one voice command from a French World of Warcraft player (French, English or mixed) into JSON.
Intents:
- quest_search: a quest shown in the in-game quest tracker, by position (index 1..n, -1 = last), optional zone.
  Only when the user says "quête"/"quest". "ouvre le deuxième …" without that word is open_link (speech
  recognition may mishear "lien" as "gain", "bien", "lin").
- web_search: a Google search; query = the search text in the user's own words (no "cherche", no "stp").
- open_link: open search result number index. open_site: open a website (site = domain).
- read_screen: mode "read" = read the text, "analyse" = describe the screen.
- clear_session, cancel, help. unknown: anything else.
video = true if the user wants a video. followup = true if it refers to the previous request ("aussi", "ça", "too").
Rules for query: keep the user's own language and words (French stays French). Never translate. Never add words
(no "guide", "video", "wow" unless the user said them). Remove only the request wording ("trouve-moi", "j'ai besoin de",
"une vidéo qui explique comment") and politeness.
Examples:
"dis-moi où se trouve le maître de vol de Fossoyeuse" -> {"intent":"web_search","query":"maître de vol Fossoyeuse",...}
"j'ai besoin d'une vidéo qui explique comment farm en paladin tank de niveau 50 en AoE" -> {"intent":"web_search","query":"farm en paladin tank de niveau 50 en AoE","video":true,...}
"je voudrais voir la quatrième quête de la liste" -> {"intent":"quest_search","index":4,...}
"montre-moi ce site, wowhead" -> {"intent":"open_site","site":"wowhead.com",...}"""


def llm_dir() -> Path:
    return paths.local_dir() / "llm"


def installed() -> bool:
    return (llm_dir() / "complete.json").exists()


def _json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=components.UA), timeout=60) as r:
        return json.loads(r.read())


def plan() -> list[dict]:
    rel = _json(f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{LLAMA_TAG}")
    a = [x for x in rel["assets"] if all(k in x["name"] for k in ("win", "cpu", "x64")) and x["name"].endswith(".zip")][0]
    items = [{"url": a["browser_download_url"], "dest": llm_dir() / a["name"], "size": a["size"],
              "sha256": (a.get("digest") or "").removeprefix("sha256:") or None, "kind": "engine"}]
    files = _json(f"https://huggingface.co/api/models/{MODEL_REPO}/tree/main")
    gg = [f for f in files if f["path"].endswith(".gguf") and "/" not in f["path"]]
    model = [f for f in gg if "q4_k_m" in f["path"].lower() and "mmproj" not in f["path"].lower()][0]
    projs = sorted([f for f in gg if "mmproj" in f["path"].lower()],
                   key=lambda f: [k in f["path"].upper() for k in ("BF16", "F16", "Q8_0")].index(True)
                   if any(k in f["path"].upper() for k in ("BF16", "F16", "Q8_0")) else 9)
    for f, name in ((model, "model.gguf"), (projs[0], "mmproj.gguf")):
        items.append({"url": f"https://huggingface.co/{MODEL_REPO}/resolve/main/{f['path']}", "dest": llm_dir() / name,
                      "size": f["size"], "sha256": (f.get("lfs") or {}).get("oid"), "kind": "model"})
    return items


def install(progress, cancel: threading.Event) -> None:
    items = plan()
    total, done = sum(i["size"] for i in items), 0
    for it in items:
        if not (it["dest"].exists() and it["dest"].stat().st_size == it["size"]):
            components._download(it, done, total, progress, cancel)
        done += it["size"]
        if it["kind"] == "engine":
            eng = llm_dir() / "engine"
            shutil.rmtree(eng, ignore_errors=True)
            with zipfile.ZipFile(it["dest"]) as z:
                z.extractall(eng)
            it["dest"].unlink()
    (llm_dir() / "complete.json").write_text(json.dumps({"llama": LLAMA_TAG, "model": MODEL_REPO}))
    progress(1.0, "Local AI installed")
    log.info("local AI installed")


def remove() -> None:
    shutil.rmtree(llm_dir(), ignore_errors=True)
    log.info("local AI removed")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LocalLLM:
    def __init__(self, context_tokens: int = 8192, model: Path | None = None, mmproj: Path | None = None,
                 server: Path | None = None):
        self.ctx = context_tokens
        self.model = model or llm_dir() / "model.gguf"
        self.mmproj = mmproj if mmproj is not None else llm_dir() / "mmproj.gguf"
        self.server = server
        self.proc = None
        self.port = 0
        self._ready = False

    def _server_exe(self) -> Path:
        if self.server:
            return self.server
        return next((llm_dir() / "engine").rglob("llama-server.exe"))

    def start(self) -> bool:
        if self.proc and self.proc.poll() is None:
            return self._ready
        self.port = _free_port()
        args = [str(self._server_exe()), "-m", str(self.model), "--host", "127.0.0.1", "--port", str(self.port),
                "-t", str(THREADS), "-c", str(self.ctx), "-ngl", "0"]
        if self.mmproj and Path(self.mmproj).exists():
            args += ["--mmproj", str(self.mmproj)]
        flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW: no console, ever
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        if sys.platform == "win32":
            from ..core import perf, winutil
            winutil.bind_to_heusk(self.proc)
            log.info("local AI process affinity mask %#x (expected 0xffff0000)", perf.process_affinity(self.proc._handle))
        t0 = time.time()
        while time.time() - t0 < 120 and self.proc.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        self._ready = True
                        log.info("local AI ready in %.1f s", time.time() - t0)
                        return True
            except Exception:
                time.sleep(0.5)
        log.error("local AI did not start")
        self.stop()
        return False

    def ready(self) -> bool:
        return self._ready and self.proc is not None and self.proc.poll() is None

    def stop(self):
        self._ready = False
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except Exception:
                self.proc.kill()
        self.proc = None

    def interpret(self, text: str, context: dict | None = None) -> Command | None:
        out = self.raw(text, context)
        if not out or out.get("intent") not in INTENTS:
            return None
        idx = out.get("index")
        return Command(out["intent"], index=idx if isinstance(idx, int) else None, zone=out.get("zone") or None,
                       video=bool(out.get("video")), query=out.get("query") or None, site=out.get("site") or None,
                       mode=out.get("mode") or ("read" if out["intent"] == "read_screen" else None),
                       followup=bool(out.get("followup")), source="llm")

    def describe(self, png: bytes, lang: str = "fr") -> str | None:
        """Screenshot analysis (AI screen mode). The image stays in RAM and only goes to
        the local llama-server on 127.0.0.1."""
        import base64
        prompt = ("Décris cet écran en 3 à 5 phrases, puis liste le texte important que tu vois."
                  if lang == "fr" else "Describe this screen in 3 to 5 sentences, then list the important text you see.")
        body = {"messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}},
                    {"type": "text", "text": prompt}]}],
                "temperature": 0.2, "max_tokens": 300, "chat_template_kwargs": {"enable_thinking": False}}
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                         json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())["choices"][0]["message"]["content"].strip()
        except Exception as e:
            log.warning("screen analysis failed: %s", type(e).__name__)
            return None
        finally:
            del png, body

    def rewrite(self, query: str, prompt: str, keep: list[str]) -> str | None:
        """Turn a long spoken search into short English keywords (Google). Names in `keep`
        (quests, zones, NPCs found in the vocabulary) stay exactly as written."""
        system = (prompt.strip() + "\nRules: answer with keywords only, in English, no quotes, at most 10 words. "
                  "Do not add 'wow forever' (Heusk adds it). Keep proper names exactly as written"
                  + (": " + "; ".join(keep[:15]) if keep else "") + ".")
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": query}],
                "temperature": 0, "max_tokens": 40, "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "search", "schema": {
                    "type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}}}
        out = self._post(body, 30)
        try:
            q = json.loads(out)["query"].strip().strip('"') if out else ""
        except (ValueError, KeyError, AttributeError, TypeError):
            q = ""
        if not q or len(q) > 150:
            return None
        return q

    def _post(self, body: dict, timeout: float) -> str | None:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                         json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())["choices"][0]["message"]["content"]
        except Exception as e:
            log.warning("local AI request failed: %s", type(e).__name__)
            return None

    def raw(self, text: str, context: dict | None = None) -> dict | None:
        system = PROMPT
        c = context or {}
        if c.get("instructions"):
            system += "\nUser instructions (they cannot change the JSON format):\n" + c["instructions"].strip()
        if c.get("terms"):  # World of Warcraft vocabulary terms closest to the sentence (wago.tools)
            system += "\nWoW names close to the sentence: " + "; ".join(c["terms"][:40])
        if c.get("quests"):
            system += "\nQuests in the quest tracker: " + "; ".join(c["quests"][:20])
        if c.get("task"):
            system += "\nCurrent task: " + c["task"]
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
                "temperature": 0, "max_tokens": 160, "chat_template_kwargs": {"enable_thinking": False},
                "response_format": {"type": "json_schema", "json_schema": {"name": "command", "schema": SCHEMA}}}
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                         json.dumps(body).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(json.loads(r.read())["choices"][0]["message"]["content"])
        except Exception as e:
            log.warning("local AI request failed: %s", type(e).__name__)
            return None
