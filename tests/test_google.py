"""Google pane: numbering script on a page with the same structure as Google's results,
link routing, and isolation (the pane only takes a query string)."""
import inspect
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
from PySide6.QtCore import QEventLoop, QTimer, QUrl  # noqa: E402

from heusk.ui import google_pane as G  # noqa: E402


def test_search_url_and_link_routing():
    assert G.search_url("Un échantillon de Limon wow forever").startswith(
        "https://www.google.com/search?q=Un+%C3%A9chantillon+de+Limon+wow+forever")
    assert G.outside_url(QUrl("https://www.wowhead.com/x")) == "https://www.wowhead.com/x"
    assert G.outside_url(QUrl("https://www.google.com/url?q=https://a.fr/b&sa=U")) == "https://a.fr/b"
    assert G.outside_url(QUrl("https://www.google.com/search?q=x")) is None
    assert G.outside_url(QUrl("javascript:alert(1)")) is None
    # every way out of the search page is routed: websites and redirects -> Firefox, Google pages stay, the rest is blocked
    assert G.route(QUrl("https://www.google.com/goto?sig=x")) == ("firefox", "https://www.google.com/goto?sig=x")
    assert G.route(QUrl("https://www.google.com/goto?x=1&target=https://a.fr/b")) == ("firefox", "https://a.fr/b")
    assert G.route(QUrl("https://www.google.com/search?q=x&tbm=isch")) == ("stay", None)
    assert G.route(QUrl("https://consent.google.com/save")) == ("stay", None)
    assert G.route(QUrl("https://accounts.google.com/signin")) == ("block", None)
    assert G.route(QUrl("https://www.google.com/sorry/index?continue=x")) == ("stay", None)
    assert G.route(QUrl("https://www.google.com/httpservice/retry/enablejs?sei=x")) == ("stay", None)
    assert G.route(QUrl("https://www.wowhead.com/x")) == ("firefox", "https://www.wowhead.com/x")
    assert G.is_redirect("https://www.google.fr/url?sa=t") and not G.is_redirect("https://www.wowhead.com/url")


def test_only_consent_and_captcha_cookies_are_kept():
    assert G.keep_cookie("SOCS", ".google.com") and G.keep_cookie("GOOGLE_ABUSE_EXEMPTION", ".google.fr")
    assert not G.keep_cookie("NID", ".google.com") and not G.keep_cookie("AEC", ".google.com")
    assert not G.keep_cookie("SOCS", ".evil.com")
    ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) QtWebEngine/6.10.3 Chrome/130.0.6723.192 Safari/537.36"
    assert "QtWebEngine" not in G.normal_user_agent(ua) and "Chrome/130" in G.normal_user_agent(ua)


def test_pane_accepts_only_a_query_string():
    params = list(inspect.signature(G.GooglePane.search).parameters)
    assert params == ["self", "query", "lang"]


def test_numbering_skips_ads_videos_and_questions():
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    view = QWebEngineView()
    loop, out = QEventLoop(), {}
    view.loadFinished.connect(lambda ok: view.page().runJavaScript(G.NUMBER_JS, 0, lambda r: (out.setdefault("r", r), loop.quit())))
    view.setHtml(Path(__file__).with_name("fixtures").joinpath("serp.html").read_text("utf-8"), QUrl("https://www.google.com/"))
    QTimer.singleShot(20000, loop.quit)
    loop.exec()
    res = json.loads(out["r"])["results"]
    assert [r["url"] for r in res] == ["https://www.wowhead.com/quest=123", "https://wowforever.judgehype.com/guide",
                                       "https://www.judgehype.com/guide", "https://www.youtube.com/watch?v=2",
                                       "https://www.icy-veins.com/wow/paladin-tank",
                                       "https://www.google.com/goto?sig=AbC123&ved=2ahUK", "https://www.wowhead.com/guide/paladin"]
    assert [r["n"] for r in res] == [1, 2, 3, 4, 5, 6, 7] and res[0]["title"].startswith("Un échantillon")


def test_resolve_redirect_without_following_it():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/goto"):
                self.send_response(302)
                self.send_header("Location", "https://www.wowhead.com/quest=1")
                self.end_headers()
            else:  # a page that redirects with a script / meta tag
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'<meta http-equiv="refresh" content="0;url=https://www.judgehype.com/g">')
            assert "Cookie" not in self.headers  # Heusk never sends cookies

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    assert G.resolve_redirect(base + "/goto?sig=1") == "https://www.wowhead.com/quest=1"
    assert G.resolve_redirect(base + "/other") == "https://www.judgehype.com/g"
    srv.shutdown()
