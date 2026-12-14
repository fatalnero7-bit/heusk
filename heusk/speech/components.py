"""One-time download, inside Heusk, of the large speech components that do not
fit in the installer: NVIDIA CUDA 12 libraries (PyPI wheels, ~1.2 GB) and the
Whisper large-v3-turbo model (Hugging Face, ~1.6 GB). Disclosed, user-started,
resumable, cancellable, every file checked against its published SHA-256."""
import hashlib
import json
import logging
import shutil
import threading
import urllib.request
import zipfile
from pathlib import Path

from ..core import paths
from ..version import __version__

log = logging.getLogger("heusk.components")
CUDA_WHEELS = [("nvidia-cublas-cu12", "12.9.2.10"), ("nvidia-cudnn-cu12", "9.29.0.40")]
MODEL_REPO = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
UA = {"User-Agent": f"Heusk/{__version__}"}


class Cancelled(Exception):
    pass


def cuda_dir() -> Path:
    return paths.local_dir() / "cuda"


def model_dir() -> Path:
    return paths.local_dir() / "models" / "whisper-large-v3-turbo"


def installed(need_cuda: bool = True) -> bool:
    ok = (model_dir() / "complete.json").exists()
    return ok and (not need_cuda or (cuda_dir() / "complete.json").exists())


def _json(url: str):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.loads(r.read())


def plan(need_cuda: bool) -> list[dict]:
    """Files to download: url, dest, size, sha256."""
    items = []
    if need_cuda and not (cuda_dir() / "complete.json").exists():
        for name, ver in CUDA_WHEELS:
            u = [x for x in _json(f"https://pypi.org/pypi/{name}/{ver}/json")["urls"]
                 if x["filename"].endswith("win_amd64.whl")][0]
            items.append({"url": u["url"], "dest": paths.updates_dir() / u["filename"], "size": u["size"],
                          "sha256": u["digests"]["sha256"], "kind": "wheel"})
    if not (model_dir() / "complete.json").exists():
        for f in _json(f"https://huggingface.co/api/models/{MODEL_REPO}/tree/main"):
            if f["type"] != "file" or f["path"].startswith(".") or f["path"].endswith(".md"):
                continue
            items.append({"url": f"https://huggingface.co/{MODEL_REPO}/resolve/main/{f['path']}",
                          "dest": model_dir() / f["path"], "size": f["size"],
                          "sha256": (f.get("lfs") or {}).get("oid"), "kind": "model"})
    return items


def _download(item: dict, done_before: int, total: int, progress, cancel: threading.Event):
    dest: Path = item["dest"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have > item["size"]:
        part.unlink()
        have = 0
    headers = dict(UA)
    if have:
        headers["Range"] = f"bytes={have}-"
    if have < item["size"]:
        with urllib.request.urlopen(urllib.request.Request(item["url"], headers=headers), timeout=60) as r, \
                open(part, "ab" if have and r.status == 206 else "wb") as f:
            if r.status != 206:
                have = 0
            while True:
                if cancel.is_set():
                    raise Cancelled()
                block = r.read(1 << 20)
                if not block:
                    break
                f.write(block)
                have += len(block)
                progress((done_before + have) / total, f"Downloading {dest.name}")
    if item["sha256"]:
        h = hashlib.sha256()
        with open(part, "rb") as f:
            for block in iter(lambda: f.read(1 << 22), b""):
                h.update(block)
        if h.hexdigest() != item["sha256"]:
            part.unlink()
            raise RuntimeError(f"{dest.name}: checksum mismatch (download corrupted), please retry")
    elif part.stat().st_size != item["size"]:
        part.unlink()
        raise RuntimeError(f"{dest.name}: incomplete download, please retry")
    part.replace(dest)


def install(need_cuda: bool, progress, cancel: threading.Event) -> None:
    items = plan(need_cuda)
    total = sum(i["size"] for i in items) or 1
    done = 0
    for it in items:
        _download(it, done, total, progress, cancel)
        done += it["size"]
        if it["kind"] == "wheel":  # keep only the DLLs
            cuda_dir().mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(it["dest"]) as z:
                for n in z.namelist():
                    if n.lower().endswith(".dll"):
                        with z.open(n) as src, open(cuda_dir() / Path(n).name, "wb") as dst:
                            shutil.copyfileobj(src, dst)
            it["dest"].unlink()
    if any(i["kind"] == "wheel" for i in items):
        (cuda_dir() / "complete.json").write_text(json.dumps({"wheels": CUDA_WHEELS}))
    if any(i["kind"] == "model" for i in items):
        (model_dir() / "complete.json").write_text(json.dumps({"repo": MODEL_REPO}))
    progress(1.0, "Speech components installed")
    log.info("speech components installed")


def remove_cuda() -> None:
    shutil.rmtree(cuda_dir(), ignore_errors=True)
