"""Update check against the public GitHub Releases of the Heusk repository.
Only a plain request for the release list is sent: no user data, no token.
An update package is accepted only if its ed25519 signature matches the
public key below (the private key exists only as a GitHub Actions secret)."""
import base64
import hashlib
import json
import logging
import re
import urllib.request
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..version import __version__

log = logging.getLogger("heusk.update")

REPO = "fatalnero7-bit/heusk"
PUBLIC_KEY_B64 = "09lRsTNF2351WAlGgBUL2mfaL1WFBeng/s7FQ7xjCXA="
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def parse_version(text: str) -> tuple[int, int, int] | None:
    m = TAG_RE.match(text if text.startswith("v") else "v" + text)
    return tuple(int(x) for x in m.groups()) if m else None


def pick_latest(releases: list[dict], current: str = __version__) -> dict | None:
    """Newest non-draft, non-prerelease release tagged vX.Y.Z that is newer than
    `current` and has both the update zip and its signature."""
    cur = parse_version(current) or (0, 0, 0)
    best = None
    for r in releases:
        v = parse_version(r.get("tag_name", ""))
        if not v or r.get("draft") or r.get("prerelease") or v <= cur:
            continue
        names = {a["name"]: a["browser_download_url"] for a in r.get("assets", [])}
        zip_name = f"Heusk-{'.'.join(map(str, v))}-update.zip"
        if zip_name in names and zip_name + ".sig" in names:
            if best is None or v > best["version"]:
                best = {"version": v, "zip": names[zip_name], "sig": names[zip_name + ".sig"], "name": zip_name}
    return best


def verify(data: bytes, signature_b64: str, public_key_b64: str = PUBLIC_KEY_B64) -> bool:
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(signature_b64.strip()), data)
        return True
    except (InvalidSignature, ValueError):
        return False


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"Heusk/{__version__}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def check() -> dict | None:
    releases = json.loads(_get(f"https://api.github.com/repos/{REPO}/releases?per_page=20"))
    return pick_latest(releases)


def download(update: dict, dest_dir: Path) -> Path | None:
    """Download and verify. Returns the verified zip path, or None (file deleted)."""
    data = _get(update["zip"], timeout=300)
    sig = _get(update["sig"]).decode("ascii", "replace")
    if not verify(data, sig):
        log.error("update %s rejected: bad signature", update["name"])
        return None
    path = dest_dir / update["name"]
    path.write_bytes(data)
    log.info("update %s downloaded and verified (sha256 %s)", update["name"], hashlib.sha256(data).hexdigest()[:16])
    return path
