import base64
import json
import sys
import zipfile

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as s

from heusk.core import install_layout, logging_setup, update_check
from heusk.core.settings import DEFAULTS, Settings


# -- settings ---------------------------------------------------------------
def test_settings_defaults_and_roundtrip(tmp_path):
    st = Settings(tmp_path / "s.json")
    assert st.data == DEFAULTS
    assert st.get("general", "start_with_windows") is False
    assert st.get("general", "visibility") == "always"
    st.set("general", "window_width", 500)
    st.save()
    assert Settings(tmp_path / "s.json").get("general", "window_width") == 500


def test_settings_corrupt_and_wrong_types(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json")
    assert Settings(p).data == DEFAULTS
    assert (tmp_path / "s.corrupt.json").exists()
    p.write_text(json.dumps({"general": {"window_width": "huge", "unknown": 1}}))
    assert Settings(p).get("general", "window_width") == 420


def test_report_has_no_paths(tmp_path):
    rep = Settings(tmp_path / "s.json").reportable()
    assert "firefox_path" not in rep.get("search", {}) and "hotkey" not in rep.get("shortcut", {})


# -- logs ---------------------------------------------------------------------
def test_privacy_filter_drops_sensitive_lines():
    import logging
    f = logging_setup.PrivacyFilter()
    rec = logging.LogRecord("heusk", logging.INFO, "", 0, "transcript", (), None)
    rec.sensitive = True
    logging_setup._detailed = False
    assert not f.filter(rec)
    logging_setup._detailed = True
    assert f.filter(rec)
    logging_setup._detailed = False


# -- updates ------------------------------------------------------------------
def _release(tag, pre=False, assets=True):
    v = tag[1:]
    names = [f"Heusk-{v}-update.zip", f"Heusk-{v}-update.zip.sig"] if assets else []
    return {"tag_name": tag, "prerelease": pre, "draft": False,
            "assets": [{"name": n, "browser_download_url": "https://x/" + n} for n in names]}


def test_pick_latest():
    rels = [_release("v0.1.9"), _release("v0.3.0"), _release("v0.4.0", pre=True), _release("v0.5.0", assets=False),
            {"tag_name": "stage1-test", "assets": []}]
    assert update_check.pick_latest(rels, "0.2.0")["version"] == (0, 3, 0)
    assert update_check.pick_latest(rels, "0.3.0") is None


def test_signature():
    k = Ed25519PrivateKey.generate()
    pub = base64.b64encode(k.public_key().public_bytes(s.Encoding.Raw, s.PublicFormat.Raw)).decode()
    data = b"update"
    sig = base64.b64encode(k.sign(data)).decode()
    assert update_check.verify(data, sig, pub)
    assert not update_check.verify(data + b"x", sig, pub)  # tampered package
    assert not update_check.verify(data, "garbage", pub)
    assert not update_check.verify(data, sig)  # signed with another key than Heusk's


# -- versioned install, update and rollback -------------------------------------
def _fake_install(root, ver):
    d = root / "app" / ver
    d.mkdir(parents=True)
    (d / "HeuskCore.exe").write_text(ver)
    (root / "current.txt").write_text(ver)


def _zip(tmp_path, ver, with_exe=True):
    z = tmp_path / f"{ver}.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("HeuskCore.exe" if with_exe else "other.txt", ver)
    return z


def test_update_then_success(tmp_path):
    root = tmp_path / "root"
    _fake_install(root, "0.2.0")
    install_layout.install_update(root, _zip(tmp_path, "0.3.0"), "0.3.0")
    assert install_layout.choose_version(root) == "0.3.0"
    install_layout.mark_started_ok(root)
    assert not (root / "pending.json").exists()
    assert (root / "previous.txt").read_text() == "0.2.0"


def test_bad_package_keeps_current(tmp_path):
    root = tmp_path / "root"
    _fake_install(root, "0.2.0")
    with pytest.raises(RuntimeError):
        install_layout.install_update(root, _zip(tmp_path, "0.3.0", with_exe=False), "0.3.0")
    assert install_layout.choose_version(root) == "0.2.0"


def test_rollback_after_failed_starts(tmp_path):
    root = tmp_path / "root"
    _fake_install(root, "0.2.0")
    install_layout.install_update(root, _zip(tmp_path, "0.3.0"), "0.3.0")
    for _ in range(install_layout.MAX_ATTEMPTS):
        assert install_layout.choose_version(root) == "0.3.0"  # new version never reports success
    assert install_layout.choose_version(root) == "0.2.0"
    assert (root / "current.txt").read_text() == "0.2.0"


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_dpapi_roundtrip():
    from heusk.core import secure
    blob = secure.protect(b"secret")
    assert blob != b"secret" and secure.unprotect(blob) == b"secret"


def test_old_settings_window_stays_open(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"general": {"visibility": "activation"}}))  # file written by 0.2
    assert Settings(p).get("general", "visibility") == "always"
