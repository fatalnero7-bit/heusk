"""Carries out understood commands (Stage 5): quest tracker -> Google window,
Google window, Firefox, screen reading. Slow work (OCR, local AI) runs off the
UI thread; captures and widgets stay on it. Screenshots live in RAM only and
are released after use."""
import gc
import logging
import re
import threading

from PySide6.QtCore import QObject, Signal

from ..brain.interpreter import interpret
from ..core.states import State
from . import capture, firefox, ocr, tracker

log = logging.getLogger("heusk.actions")


def with_wow_forever(query: str) -> str:
    """Heusk is for World of Warcraft Forever: every search ends with "wow forever"
    (user decision), unless the user already said it."""
    q = query.strip()
    return q if re.search(r"\bwow\s*forever\b", q, re.I) else f"{q} wow forever"


class ActionRunner(QObject):
    _done = Signal(object)  # callable to run on the UI thread

    def __init__(self, app):
        super().__init__()
        self.app = app
        self._done.connect(lambda fn: fn())
        self.last_quests: list[str] = []  # last quest tracker reading (names only, RAM), context for the local AI

    # -- helpers --------------------------------------------------------------------
    def _ui(self, fn):
        self._done.emit(fn)

    def _bg(self, work, then):
        def run():
            try:
                result = work()
            except Exception as e:
                log.error("action failed: %s", type(e).__name__)
                result = e
            self._ui(lambda: then(result))
        threading.Thread(target=run, daemon=True).start()

    def _state(self, st, detail):
        self.app.states.set(st, detail)

    def _say(self, text, st=State.COMPLETED):
        self.app.window.add_result(text)
        self._state(st, text)

    def _tracker_rect(self):
        raw = self.app.settings.get("search", "tracker_rect")
        try:
            r = tuple(float(v) for v in raw.split(","))
            return r if len(r) == 4 else None
        except ValueError:
            return None

    # -- entry ------------------------------------------------------------------------
    def run(self, outcome, lang: str):
        a, task = outcome.action, getattr(outcome, "task", None)
        if not a:
            return
        kind = a[0]
        if kind == "quest":
            self.quest(a[1], a[2], a[3], task, lang)
        elif kind == "google":
            _, query, video, quest_index = a
            if query:
                self.search_text(query, video, task, lang)
            elif quest_index is not None and task is not None:
                self.quest(quest_index, task.zone, True, task, lang)
            else:
                self._say("Nothing to search for yet: please say the full request.", State.ERROR)
        elif kind == "firefox_link":
            self.open_result(a[1], task)
        elif kind == "firefox_url":
            msg = firefox.open_url(a[1], self.app.settings.get("search", "firefox_path"))
            self._say(msg or f"Opened {a[1]} in Firefox.", State.ERROR if msg else State.COMPLETED)
        elif kind == "screen":
            self.screen(a[1], lang)

    # -- quest tracker -------------------------------------------------------------------
    def read_tracker(self, then):
        rect = self._tracker_rect()
        if not rect:
            self._say("Select the quest tracker area first: Settings > Search & Firefox.", State.ERROR)
            return
        self._state(State.READING_SCREEN, "Reading quest tracker")
        img = capture.grab(rect)
        terms = self.app.voice.vocab.terms

        def work():
            nonlocal img
            try:
                readings = []
                for enhance in (True, False):  # both filters: green/red text can vanish with one of them
                    data, w, h = capture.to_bgra(img, 2.0, enhance)
                    lines = ocr.recognize(data, w, h, "fr-FR")
                    del data
                    readings.append(tracker.parse(lines, terms, terms))
                zones = tracker.best_reading(readings)
                self.last_quests = [q.title for _, q in tracker.all_quests(zones)]
                return zones
            finally:
                img = None
                gc.collect()

        self._bg(work, then)

    def quest(self, index, zone, video, task, lang, retried=False):
        def found(zones):
            if isinstance(zones, Exception):
                self._say("The quest tracker could not be read (Windows OCR).", State.ERROR)
                return
            q, msg = tracker.pick(zones, index, zone)
            if q is None and zone and msg.startswith("Zone") and not retried and self.app.voice.last_audio is not None:
                return self._second_pass(zones, index, zone, video, task, lang)
            if q is None:
                if task is not None:
                    self.app.brain.context.drop(task)  # a failed quest search does not become the current task
                    self.app.window.context_label.setText(self.app.brain.context.summary())
                self._say(msg, State.ERROR)
                return
            query = tracker.query_for(q, video)
            if task is not None:
                with self.app.brain.context._lock:
                    task.subject, task.query = q.title + (f" ({zone})" if zone else ""), q.title
            self.app.window.add_result(f"Quest: {q.title}" + (" (title cut on screen)" if q.cut else ""))
            self.google(query, task, lang)

        self.read_tracker(found)

    def _second_pass(self, zones, index, zone_said, video, task, lang):
        """The spoken zone matches no header: re-transcribe the same audio (RAM) with
        the tracker's names as hints (about 0.3 s), then try once more."""
        hints = [z.name for z in zones] + [q.title for _, q in tracker.all_quests(zones)]
        self._state(State.PROCESSING, "Checking the zone name…")

        def work():
            return self.app.voice.transcribe_with_hints(hints)

        def then(text):
            cmd = interpret(text) if isinstance(text, str) and text else None
            zone = cmd.zone if cmd and cmd.intent == "quest_search" else None
            if zone:
                q, msg = tracker.pick(zones, cmd.index or index, zone)
                if q:
                    self.app.window.add_result(f"Zone heard as: {zone}")
                    if task is not None:
                        task.subject, task.query = q.title + f" ({zone})", q.title
                    self.app.window.add_result(f"Quest: {q.title}")
                    self.google(tracker.query_for(q, video), task, lang)
                    return
            self._say(f"Zone “{zone or zone_said}” is not visible in the quest tracker.", State.ERROR)

        self._bg(work, then)

    def search_text(self, query: str, video: bool, task, lang: str):
        """Long spoken searches are rewritten into English keywords by the local AI (if on)."""
        la = self.app.settings.data["local_ai"]
        llm = self.app.llm
        if not (la["rewrite_searches"] and llm and llm.ready() and len(query.split()) >= la["rewrite_min_words"]):
            self.google(with_wow_forever(query) + (" video" if video else ""), task, lang)
            return
        self._state(State.PROCESSING, "Rewriting the search…")
        keep = self.app.voice.vocab.names_in(query)

        def then(kw):
            q = kw if isinstance(kw, str) and kw else query
            if q != query:
                self.app.window.add_result(f"Rewritten: {q}")
            self.google(with_wow_forever(q) + (" video" if video else ""), task, "en" if q != query else lang)

        self._bg(lambda: llm.rewrite(query, la["rewrite_prompt"], keep), then)

    # -- Google ---------------------------------------------------------------------------------
    def google(self, query: str, task, lang: str):
        pane = self.app.window.google()
        self._pending_task = task
        self._state(State.SEARCHING, f"Searching Google: {query}")
        log.debug("google query: %s", query, extra={"sensitive": True})
        pane.search(query, "en" if lang == "en" else "fr")

    def on_results(self, results: list, update: bool = False):
        task = getattr(self, "_pending_task", None)
        if task is not None:
            with self.app.brain.context._lock:
                task.results = results
        if update:  # more results numbered a moment later: just update them
            self.app.window.add_result(f"Google: now {len(results)} numbered results.")
            return
        self.app.window.add_result(f"Google: {len(results)} numbered results. Say “ouvre le lien 1”…" if results
                                   else "Google: no numbered results on this page.")
        self._state(State.COMPLETED, "Search results ready")
        self.app.window.present()  # to the front, never the keyboard focus

    # -- Firefox ----------------------------------------------------------------------------------
    def open_result(self, n: int, task):
        results = task.results if task is not None else []
        if not results:
            self._say("No numbered search results to open yet.", State.ERROR)
            return
        if n == -1:
            n = len(results)
        if not 1 <= n <= len(results):
            self._say(f"There is no link {n}: {len(results)} numbered results.", State.ERROR)
            return
        self.open_url(results[n - 1]["url"], f"link {n}: {results[n - 1]['title']}")

    def open_url(self, url: str, label: str = "", user_click: bool = False):
        from ..ui.google_pane import is_redirect, resolve_redirect
        if is_redirect(url):  # Google hides the address: ask Google (no cookies) where it points
            def opened(real):
                if isinstance(real, str) and real:
                    self.open_url(real, label, user_click)
                else:
                    self._say("Could not find where this Google link leads.", State.ERROR)
            self._bg(lambda: resolve_redirect(url), opened)
            return
        msg = firefox.open_url(url, self.app.settings.get("search", "firefox_path"), user_click)
        self._say(msg or f"Opened in Firefox: {label or url}", State.ERROR if msg else State.COMPLETED)

    # -- screen -------------------------------------------------------------------------------------
    def screen(self, mode: str, lang: str):
        llm = self.app.llm
        use_ai = (mode == "analyse" or self.app.settings.get("search", "screen_mode") == "ai") and llm and llm.ready()
        note = "" if use_ai or mode != "analyse" else "The local AI is off, so the screen is read with OCR. "
        self._state(State.READING_SCREEN, "Analysing the screen (about 15 s)…" if use_ai else "Reading the screen")
        img = capture.grab()

        def work():
            nonlocal img
            try:
                if use_ai:
                    return llm.describe(capture.to_png(img, 1280), lang) or "The local AI gave no answer."
                data, w, h = capture.to_bgra(img)
                lines = ocr.recognize(data, w, h, "fr-FR")
                del data
                return "\n".join(l["text"] for l in lines) or "No text found on the screen."
            finally:
                img = None
                gc.collect()

        def then(text):
            if isinstance(text, Exception):
                self._say("The screen could not be read.", State.ERROR)
            else:
                self._say(note + ("Screen (AI): " if use_ai else "Screen text:\n") + text)

        self._bg(work, then)
