"""Google results inside the Heusk window (QtWebEngine, Chromium).
- Private, off-the-record profile: no cookies, history or cache kept.
- Receives only the plain-text query (str); never context, audio or screenshots.
- Google's cookie prompt is answered with "Reject all".
- Real web results get a visible number (1, 2, 3…); ads, videos, shopping and
  "People also ask" never do. Clicking a result opens it in Firefox.
- Chromium runs without the GPU (set in app.py) so the game keeps it."""
import json
import logging
import re
from urllib.parse import parse_qs, quote_plus, urlparse

from PySide6.QtCore import QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkCookie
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
  const stats = {titles: 0, nolink: 0, skipped: 0, google: 0, dup: 0, kinds: {}, params: {}};
  const REDIRECTS = ['/url', '/goto', '/aclk', '/imgres', '/interstitial'];
  const seen = new Set(), out = [];
  const isGoogle = h => /(^|\.)google\.[a-z.]+$|(^|\.)gstatic\.com$|(^|\.)googleusercontent\.com$/.test(h);
  // The real website address of a link, decoding Google's redirect links (/url, /aclk…).
  const target = a => {
    let u;
    try { u = new URL(a.href, location.href); } catch (e) { return null; }
    if (!/^https?:$/.test(u.protocol)) return null;
    if (!isGoogle(u.hostname)) return u.href;
    for (const [k, v] of u.searchParams) {  // the real address in any parameter
      if (v && /^https?:\/\//.test(v)) { try { const w = new URL(v); if (!isGoogle(w.hostname)) return w.href; } catch (e) {} }
    }
    for (const attr of ['data-href', 'data-url', 'data-target']) {
      const v = a.getAttribute(attr);
      if (v && /^https?:\/\//.test(v)) { try { const w = new URL(v); if (!isGoogle(w.hostname)) return w.href; } catch (e) {} }
    }
    const kind = u.hostname.replace(/^www\./, '') + u.pathname.split('/').slice(0, 2).join('/');
    stats.kinds[kind] = (stats.kinds[kind] || 0) + 1;  // e.g. "google.com/goto" (never the query)
    if (REDIRECTS.includes(u.pathname)) {  // hidden address: resolved by Heusk when opened
      stats.params[u.pathname] = [...new Set([...(stats.params[u.pathname] || []), ...u.searchParams.keys()])];
      return u.href;
    }
    return null;
  };
  // The result block around a title: the title's own link may point to Google,
  // the website link is then elsewhere in the same block.
  // Sections recognised by their title: nothing inside them is numbered.
  const SECTION = /^(vid[ée]os?( courtes)?|short videos|autres questions pos[ée]es|people also ask|images|actualit[ée]s|top stories|[àa] la une|news)$/i;
  const blocked = [];
  for (const t of root.querySelectorAll('h2, [role="heading"]:not([aria-level="3"])')) {
    if (!SECTION.test((t.innerText || '').trim())) continue;
    let s = t.parentElement;  // smallest block holding the section title and its items
    while (s && s !== root && !s.querySelector('h3, [role="heading"][aria-level="3"]')) s = s.parentElement;
    if (s && s !== root) blocked.push(s);
  }
  const block = h => h.closest('[data-hveid], [data-snc], .MjjYud, .g, [jscontroller][data-ved]') || h.parentElement;
  for (const h of root.querySelectorAll('h3, [role="heading"][aria-level="3"]')) {
    stats.titles++;
    const own = h.closest('a[href]') || h.querySelector('a[href]');
    if (!own) { stats.nolink++; continue; }  // headings without a link (AI overview…) are not results
    const links = [own, ...((block(h) && block(h).querySelectorAll('a[href]')) || [])];
    if (links[0].closest(skip) || h.closest(skip) || blocked.some(b => b.contains(h))) { stats.skipped++; continue; }
    let url = null;
    for (const a of links) { url = target(a); if (url) break; }
    if (!url) { stats.google++; continue; }
    if (seen.has(url)) { stats.dup++; continue; }
    seen.add(url);
    const n = out.length + 1;
    const badge = document.createElement('span');
    badge.className = 'heusk-num';
    badge.textContent = n;
    badge.style.cssText = 'display:inline-block;flex:none;float:none;box-sizing:border-box;width:22px;max-width:22px;'
      + 'min-width:22px;height:22px;line-height:22px;padding:0;margin-right:8px;vertical-align:middle;border-radius:11px;'
      + 'background:#E8A23A;color:#1A1206;font:600 13px Segoe UI,sans-serif;text-align:center;';
    h.prepend(badge);
    out.push({n, title: h.innerText.replace(/^\d+\s*/, '').trim(), url});
  }
  return JSON.stringify({results: out, stats});
})()
"""


# Only these Google cookies are kept between launches (encrypted): the "Reject all" choice
# and the proof of a solved captcha. Every other cookie (NID, AEC… tracking) is forgotten.
KEEP_COOKIES = {"SOCS", "CONSENT", "GOOGLE_ABUSE_EXEMPTION"}


def keep_cookie(name: str, domain: str) -> bool:
    return name in KEEP_COOKIES and bool(re.search(r"(^|\.)google\.[a-z.]+$", domain.lower().lstrip(".")))


def normal_user_agent(ua: str) -> str:
    """Announce the ordinary Chrome Heusk's browser is underneath (no 'QtWebEngine' token)."""
    return re.sub(r"\s*QtWebEngine/[\d.]+", "", ua)


def _cookie_file():
    from ..core import paths
    return paths.config_dir() / "google_cookies.bin"


def load_kept_cookies() -> dict:
    import sys
    f = _cookie_file()
    if sys.platform != "win32" or not f.exists():
        return {}
    from ..core import secure
    try:
        return json.loads(secure.unprotect(f.read_bytes()).decode("utf-8"))
    except Exception:
        return {}


def save_kept_cookies(cookies: dict) -> None:
    import sys
    if sys.platform != "win32":
        return
    from ..core import secure
    if cookies:
        _cookie_file().write_bytes(secure.protect(json.dumps(cookies).encode("utf-8")))
    else:
        _cookie_file().unlink(missing_ok=True)


def forget_kept_cookies() -> None:
    _cookie_file().unlink(missing_ok=True)


def search_url(query: str, lang: str = "fr") -> str:
    return f"https://www.google.com/search?q={quote_plus(query)}&hl={lang}&safe=off&pws=0"


REDIRECTS = ("/url", "/goto", "/aclk", "/imgres", "/interstitial")
SIGN_IN = ("/signin", "/ServiceLogin", "/accounts", "/v3/signin")


def _is_google(host: str) -> bool:
    host = host.lower().split(":")[0]
    return bool(re.search(r"(^|\.)google\.[a-z.]+$", host)) or host.endswith(("gstatic.com", "googleusercontent.com"))


def is_redirect(url: str) -> bool:
    p = urlparse(url)
    return _is_google(p.netloc) and p.path in REDIRECTS


def route(url: QUrl) -> tuple[str, str | None]:
    """Where a navigation goes: ('stay', None) inside Heusk (Google search pages, the
    cookie prompt), ('firefox', url) for websites and Google redirects, ('block', None)
    for anything else (sign-in, other Google services)."""
    s = url.toString()
    p = urlparse(s)
    if s in ("about:blank", "") or p.scheme in ("data", "about"):
        return "stay", None
    if p.scheme not in ("http", "https"):
        return "block", None
    host = p.netloc.lower()
    if "consent." in host and _is_google(host):
        return "stay", None
    if _is_google(host):
        if host.startswith(("accounts.", "myaccount.", "myactivity.")) or p.path.startswith(SIGN_IN):
            return "block", None  # never a Google account inside Heusk
        if p.path in REDIRECTS:
            for vals in parse_qs(p.query).values():  # real address in a parameter
                for v in vals:
                    if re.match(r"https?://", v) and not _is_google(urlparse(v).netloc):
                        return "firefox", v
            return "firefox", s  # resolved without cookies by Heusk before Firefox opens it
        return "stay", None  # Google's own pages (results, tabs, checks before the results) load here
    return "firefox", s


def outside_url(url: QUrl) -> str | None:
    kind, target = route(url)
    return target if kind == "firefox" else None


def resolve_redirect(url: str, timeout: float = 6.0) -> str | None:
    """Where a Google redirect link points, asked by Heusk itself: no cookies, no
    account, redirects not followed. Firefox then opens the real website directly."""
    import urllib.error
    import urllib.request

    class NoFollow(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoFollow)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "fr-FR,fr;q=0.9"})
    try:
        r = opener.open(req, timeout=timeout)
        body = r.read(200_000).decode("utf-8", "replace")
        loc = None
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location")
        body = ""
    except Exception:
        return None
    for cand in [loc] + re.findall(r"""(?:url=|href=["']|location(?:\.href)?\s*=\s*["'])(https?://[^"'<>\s]+)""", body):
        if cand and re.match(r"https?://", cand) and not _is_google(urlparse(cand).netloc):
            return cand.replace("&amp;", "&")
    return None


class _Page(QWebEnginePage):
    link = Signal(str)
    blocked = False  # set when Heusk itself stops a navigation (link sent to Firefox)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame:
            return True
        # Every navigation is checked (Google opens results from scripts, not only plain clicks)
        kind, target = route(url)
        if kind == "firefox":
            self.blocked = True
            self.link.emit(target)
            return False
        if kind == "block":
            self.blocked = True
        return kind == "stay"

    def createWindow(self, _type):  # target=_blank links: catch the URL, open nothing here
        catcher = _Page(self.profile(), self)
        catcher.urlChanged.connect(lambda u: (self.link.emit(outside_url(u)) if outside_url(u) else None,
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
        self.profile.setHttpUserAgent(normal_user_agent(self.profile.httpUserAgent()))
        # Restore the kept Google cookies (consent refusal, captcha exemption), then watch for new ones
        self._kept = load_kept_cookies()
        store = self.profile.cookieStore()
        for raw in self._kept.values():
            for c in QNetworkCookie.parseCookies(raw.encode("utf-8")):
                store.setCookie(c, QUrl("https://www.google.com"))
        store.cookieAdded.connect(self._cookie_added)
        store.cookieRemoved.connect(self._cookie_removed)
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

    def _cookie_added(self, c):
        name, domain = bytes(c.name()).decode("latin-1"), c.domain()
        if keep_cookie(name, domain):
            raw = bytes(c.toRawForm()).decode("latin-1")
            if self._kept.get(name) != raw:
                self._kept[name] = raw
                save_kept_cookies(self._kept)
                log.info("google cookie kept: %s", name)  # the name only, never the value

    def _cookie_removed(self, c):
        name = bytes(c.name()).decode("latin-1")
        if name in self._kept and keep_cookie(name, c.domain()):
            self._kept.pop(name)
            save_kept_cookies(self._kept)

    def forget_cookies(self):
        self._kept = {}
        forget_kept_cookies()
        self.profile.cookieStore().deleteAllCookies()

    def search(self, query: str, lang: str = "fr") -> None:
        """The only input: the plain-text query."""
        if not isinstance(query, str) or not query.strip():
            return
        self._consent_tries = 0
        self._count = -1
        self.page.blocked = False
        self.title.setText("GOOGLE — searching…")
        self.view.setUrl(QUrl(search_url(query.strip(), lang)))

    def _loaded(self, ok: bool):
        if not ok:
            if self.page.blocked:  # Heusk stopped it (link sent to Firefox): the results page stays as is
                self.page.blocked = False
                return
            self.title.setText("GOOGLE — page failed to load")
            if getattr(self, "_count", -1) < 0:  # never erase results already numbered
                self.results.emit([], False)
            return
        self.page.blocked = False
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
        elif attempt == 2 and stats.get("params"):  # redirect parameter names only, never values
            log.info("google redirect links: %s", json.dumps(stats["params"]))

    def close_results(self):
        self.view.setUrl(QUrl("about:blank"))
        self.closed.emit()
