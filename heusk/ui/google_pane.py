"""Google results inside the Heusk window (QtWebEngine, Chromium).
- Private, off-the-record profile: no cookies, history or cache kept.
- Receives only the plain-text query (str); never context, audio or screenshots.
- Google's cookie prompt is answered with "Reject all".
- Real web results get a visible number (1, 2, 3…); ads, videos, shopping and
  "People also ask" never do. Clicking a result opens it in Firefox.
- Chromium runs without the GPU (set in app.py) so the game keeps it."""
import json
import logging
from urllib.parse import parse_qs, quote_plus, urlparse

from PySide6.QtCore import QUrl, Signal
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

log = logging.getLogger("heusk.google")

CONSENT_JS = r"""
(() => {
  const words = ['tout refuser', 'reject all', 'alle ablehnen', 'rechazar todo'];
  for (const b of document.querySelectorAll('button, input[type=submit], [role=button]')) {
    const t = (b.innerText || b.value || '').trim().toLowerCase();
    if (words.includes(t)) { b.click(); return true; }
  }
  return false;
})()
"""

NUMBER_JS = r"""
(() => {
  const skip = '#tads, #tadsb, #bottomads, [data-text-ad], [aria-label="Ads"], [aria-label="Annonces"], '
    + '[aria-label="Sponsored"], [aria-label="Sponsorisé"], .commercial-unit-desktop-top, .cu-container, '
    + 'g-scrolling-carousel, video-voyager, inline-video, [data-vid], .related-question-pair, '
    + '[jsname="yEVEwb"], [data-initq], g-section-with-header, [jscontroller="rTuANe"], .pla-unit, '
    + '[data-attrid="PeopleAlsoAsk"], block-component, .ULSxyf';
  document.querySelectorAll('.heusk-num').forEach(e => e.remove());
  const root = document.querySelector('#rso') || document.querySelector('#search') || document.body;
  const seen = new Set(), out = [];
  for (const h3 of root.querySelectorAll('a[href] h3')) {
    const a = h3.closest('a');
    if (!a || a.closest(skip)) continue;
    let url = a.href;
    try { const u = new URL(url); if (u.hostname.includes('google.') && u.pathname === '/url') url = u.searchParams.get('q') || u.searchParams.get('url') || url; } catch (e) { continue; }
    if (!/^https?:/.test(url) || /^https?:\/\/(www\.)?google\./.test(url) || seen.has(url)) continue;
    seen.add(url);
    const n = out.length + 1;
    const badge = document.createElement('span');
    badge.className = 'heusk-num';
    badge.textContent = n;
    badge.style.cssText = 'display:inline-block;min-width:22px;height:22px;line-height:22px;margin-right:8px;'
      + 'border-radius:11px;background:#E8A23A;color:#1A1206;font:600 13px Segoe UI,sans-serif;text-align:center;';
    h3.prepend(badge);
    out.push({n, title: h3.innerText.replace(/^\d+\s*/, '').trim(), url});
  }
  return JSON.stringify(out);
})()
"""


def search_url(query: str, lang: str = "fr") -> str:
    return f"https://www.google.com/search?q={quote_plus(query)}&hl={lang}&safe=off&pws=0"


def outside_url(url: QUrl) -> str | None:
    """A clicked link that should go to Firefox (anything that is not Google itself)."""
    s = url.toString()
    p = urlparse(s)
    if p.scheme not in ("http", "https"):
        return None
    host = p.netloc.lower()
    if "google." in host or host.endswith("gstatic.com"):
        if p.path == "/url":
            q = parse_qs(p.query)
            return (q.get("q") or q.get("url") or [None])[0]
        return None
    return s


class _Page(QWebEnginePage):
    link = Signal(str)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            target = outside_url(url)
            if target:
                self.link.emit(target)
                return False
        return True

    def createWindow(self, _type):  # target=_blank links: catch the URL, open nothing here
        catcher = _Page(self.profile(), self)
        catcher.urlChanged.connect(lambda u: (self.link.emit(u.toString()) if outside_url(u) else None,
                                              catcher.deleteLater()))
        return catcher


class GooglePane(QFrame):
    results = Signal(list)       # [{'n', 'title', 'url'}]
    open_link = Signal(str)      # clicked result -> Firefox
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, objectName="Card")
        self.profile = QWebEngineProfile(self)  # no storage name = off-the-record
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
        self.profile.setHttpAcceptLanguage("fr-FR,fr;q=0.9,en;q=0.8")
        self.profile.setSpellCheckEnabled(False)
        self.view = QWebEngineView(self)
        self.page = _Page(self.profile, self.view)
        s = self.page.settings()
        for attr in ("LocalStorageEnabled", "PluginsEnabled", "PdfViewerEnabled", "ScreenCaptureEnabled",
                     "AutoLoadIconsForPage"):
            if hasattr(QWebEngineSettings.WebAttribute, attr):
                s.setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), False)
        self.view.setPage(self.page)
        self.page.link.connect(self.open_link)
        self.page.loadFinished.connect(self._loaded)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        head = QHBoxLayout()
        self.title = QLabel("GOOGLE", objectName="SectionTitle")
        head.addWidget(self.title)
        head.addStretch()
        close = QPushButton("Close results")
        close.clicked.connect(self.close_results)
        head.addWidget(close)
        lay.addLayout(head)
        lay.addWidget(self.view, 1)
        self._consent_tries = 0

    def search(self, query: str, lang: str = "fr") -> None:
        """The only input: the plain-text query."""
        if not isinstance(query, str) or not query.strip():
            return
        self._consent_tries = 0
        self.title.setText("GOOGLE — searching…")
        self.view.setUrl(QUrl(search_url(query.strip(), lang)))

    def _loaded(self, ok: bool):
        if not ok:
            self.title.setText("GOOGLE — page failed to load")
            self.results.emit([])
            return
        host = self.page.url().host()
        if "consent." in host and self._consent_tries < 3:
            self._consent_tries += 1
            self.page.runJavaScript(CONSENT_JS)
            return
        self.page.runJavaScript(NUMBER_JS, 0, self._numbered)

    def _numbered(self, data):
        try:
            res = json.loads(data) if isinstance(data, str) else []
        except ValueError:
            res = []
        self.title.setText(f"GOOGLE — {len(res)} numbered results" if res else "GOOGLE")
        log.info("google results numbered: %d", len(res))
        self.results.emit(res)

    def close_results(self):
        self.view.setUrl(QUrl("about:blank"))
        self.closed.emit()
