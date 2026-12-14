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
                                       "https://www.icy-veins.com/wow/paladin-tank", "https://www.wowhead.com/guide/paladin"]
    assert [r["n"] for r in res] == [1, 2, 3, 4, 5, 6] and res[0]["title"].startswith("Un échantillon")
