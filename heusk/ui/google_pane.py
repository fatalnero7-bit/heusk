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

from PySide6.QtCore import QTimer, QUrl, Signal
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
  // Only clearly identified blocks are skipped: ads, video carousels, "People also ask".
  const skip = '#tads, #tadsb, #bottomads, [data-text-ad], [aria-label*="Sponsoris"], [aria-label*="Annonce"], '
    + '[aria-label="Ads"], [aria-label*="Sponsored"], video-voyager, g-scrolling-carousel, inline-video, '
    + '.related-question-pair, [data-attrid="PeopleAlsoAsk"], [jsname="N760b"], .pla-unit, .commercial-unit-desktop-top, '
    + '[aria-label*="Aperçu IA"], [aria-label*="AI Overview"]';
  document.querySelectorAll('.heusk-num').forEach(e => e.remove());
  const root = document.querySelector('#rso') || document.querySelector('#search') || document.body;
  const stats = {titles: 0, nolink: 0, skipped: 0, google: 0, dup: 0, kinds: {}};
  const seen = new Set(), out = [];
  const isGoogle = h => /(^|\.)google\.[a-z.]+$|(^|\.)gstatic\.com$|(^|\.)googleusercontent\.com$/.test(h);
  // The real website address of a link, decoding Google's redirect links (/url, /aclk…).
  const target = a => {
    let u;
    try { u = new URL(a.href, location.href); } catch (e) { return null; }
    if (!/^https?:$/.test(u.protocol)) return null;
    if (!isGoogle(u.hostname)) return u.href;
    for (const k of ['q', 'url', 'u', 'adurl', 'imgrefurl']) {
      const v = u.searchParams.get(k);
      if (v && /^https?:\/\//.test(v)) { try { const w = new URL(v); if (!isGoogle(w.hostname)) return w.href; } catch (e) {} }
    }
    const kind = u.hostname.replace(/^www\./, '') + u.pathname.split('/').slice(0, 2).join('/');
    stats.kinds[kind] = (stats.kinds[kind] || 0) + 1;  // e.g. "google.com/search" (never the query)
    return null;
  };
  // The result block around a title: the title's own link may point to Google,
  // the website link is then elsewhere in the same block.
  const block = h => h.closest('[data-hveid], [data-snc], .MjjYud, .g, [jscontroller][data-ved]') || h.parentElement;
  for (const h of root.querySelectorAll('h3, [role="heading"][aria-level="3"]')) {
    stats.titles++;
    const own = h.closest('a[href]') || h.querySelector('a[href]');
    if (!own) { stats.nolink++; continue; }  // headings without a link (AI overview…) are not results
    const links = [own, ...((block(h) && block(h).querySelectorAll('a[href]')) || [])];
    if (links[0].closest(skip) || h.closest(skip)) { stats.skipped++; continue; }
    let url = null;
    for (const a of links) { url = target(a); if (url) break; }
    if (!url) { stats.google++; continue; }
    if (seen.has(url)) { stats.dup++; continue; }
    seen.add(url);
    const n = out.length + 1;
    const badge = document.createElement('span');
    badge.className = 'heusk-num';
    badge.textContent = n;
    badge.style.cssText = 'display:inline-block;min-width:22px;height:22px;line-height:22px;margin-right:8px;'
      + 'border-radius:11px;background:#E8A23A;color:#1A1206;font:600 13px Segoe UI,sans-serif;text-align:center;';
    h.prepend(badge);
    out.push({n, title: h.innerText.replace(/^\d+\s*/, '').trim(), url});
  }
  return JSON.stringify({results: out, stats});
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
    results = Signal(list, bool)  # [{'n', 'title', 'url'}], is_update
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
        self._count = -1
        self._gen = getattr(self, "_gen", 0) + 1
        gen = self._gen
        # Google adds some results after loading: number again after 1 s and 3 s
        for i, delay in enumerate((0, 1000, 3000)):
            QTimer.singleShot(delay, self, lambda i=i: gen == self._gen and
                              self.page.runJavaScript(NUMBER_JS, 0, lambda d, i=i: self._numbered(d, i)))

    def _numbered(self, data, attempt: int):
        try:
            d = json.loads(data) if isinstance(data, str) else {}
        except ValueError:
            d = {}
        res, stats = d.get("results", []), d.get("stats", {})
        if attempt == 0 or len(res) > self._count:
            first = self._count < 0
            self._count = len(res)
            self.title.setText(f"GOOGLE — {len(res)} numbered results" if res else "GOOGLE")
            log.info("google results numbered: %d", len(res))
            self.results.emit(res, not first)
        if attempt == 2 and not res:  # numbers only, to adjust the script if Google changes its page
            log.warning("google numbering found nothing: %s", json.dumps(stats))

    def close_results(self):
        self.view.setUrl(QUrl("about:blank"))
        self.closed.emit()
