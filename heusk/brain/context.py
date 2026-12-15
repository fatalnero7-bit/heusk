"""Session context: small structured task profiles kept in RAM only, never a
conversation history. Independent of the interpreter and of speech recognition.
Nothing here is ever given to the search module: it only receives query text."""
import itertools
import threading
import time
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .command import Command

_ids = itertools.count(1)


@dataclass
class Task:
    subject: str                     # e.g. "quest 2 (Fossoyeuse)" or the search text
    intent: str
    zone: str | None = None
    quest_index: int | None = None
    query: str | None = None         # last plain-text query of this task
    results: list = field(default_factory=list)  # search result titles/urls (filled in Stage 5)
    selected: int | None = None      # last opened result
    wants_video: bool = False
    id: int = field(default_factory=lambda: next(_ids))
    updated: float = field(default_factory=time.monotonic)

    def touch(self):
        self.updated = time.monotonic()


@dataclass
class Resolution:
    command: Command | None          # resolved command, ready to carry out
    task: Task | None = None
    question: str | None = None      # clarification to ask (Heusk then listens 5 s)
    message: str | None = None       # explanation when nothing can be done


class ContextManager:
    def __init__(self, enabled=True, timeout_minutes=30, max_tasks=3, ambiguity_seconds=120):
        self.enabled, self.timeout = enabled, timeout_minutes * 60
        self.max_tasks, self.ambiguity = max_tasks, ambiguity_seconds
        self.tasks: list[Task] = []      # most recent last
        self.pending: tuple[Command, list[Task]] | None = None
        self._lock = threading.Lock()

    # -- lifecycle -------------------------------------------------------------------
    def clear(self):
        with self._lock:
            self.tasks.clear()
            self.pending = None

    def _expire(self):
        now = time.monotonic()
        self.tasks = [t for t in self.tasks if now - t.updated < self.timeout][-self.max_tasks:]

    def drop(self, task) -> None:
        """A task whose action failed (e.g. quest not found) does not stay current."""
        with self._lock:
            if task in self.tasks:
                self.tasks.remove(task)

    def summary(self) -> str:
        with self._lock:
            self._expire()
            if not self.enabled:
                return "Session context: off"
            if not self.tasks:
                return "Session context: empty"
            return f"Session context: {self.tasks[-1].subject}" + (f" (+{len(self.tasks) - 1})" if len(self.tasks) > 1 else "")

    # -- resolution --------------------------------------------------------------------
    def resolve(self, cmd: Command) -> Resolution:
        with self._lock:
            self._expire()
            if self.pending and cmd.intent not in ("clear_session", "cancel"):
                return self._answer(cmd)
            if cmd.intent in ("clear_session", "cancel", "help", "remember", "yes", "no", "open_site", "read_screen"):
                return Resolution(cmd)
            if not self.enabled:
                if cmd.followup:
                    return Resolution(None, message="Session context is off: please say the full request.")
                return Resolution(cmd)
            if cmd.intent == "quest_search":
                return Resolution(cmd, self._new_task(cmd))
            if cmd.intent == "web_search" and not cmd.followup:
                return Resolution(cmd, self._new_task(cmd))
            return self._followup(cmd)

    def _new_task(self, cmd: Command) -> Task:
        if cmd.intent == "quest_search":
            n = "last quest" if cmd.index == -1 else f"quest {cmd.index}"
            subject = n + (f" of {cmd.zone}" if cmd.zone else " on screen")
        else:
            subject = cmd.query or "search"
        t = Task(subject=subject, intent=cmd.intent, zone=cmd.zone, quest_index=cmd.index, query=cmd.query,
                 wants_video=cmd.video)
        self.tasks.append(t)
        self.tasks = self.tasks[-self.max_tasks:]
        return t

    def _candidates(self) -> list[Task]:
        """Tasks a follow-up could refer to: the latest one, plus any other updated
        within `ambiguity` seconds of it."""
        if not self.tasks:
            return []
        last = self.tasks[-1]
        return [t for t in reversed(self.tasks) if last.updated - t.updated <= self.ambiguity]

    def _followup(self, cmd: Command) -> Resolution:
        if cmd.intent == "open_link":  # links belong to the latest task that has numbered results
            with_results = [t for t in reversed(self.tasks) if t.results]
            if with_results:
                return self._apply(cmd, with_results[0])
        cands = self._candidates()
        if not cands:
            what = "search results to open" if cmd.intent == "open_link" else "current task to refer to"
            return Resolution(None, message=f"There are no {what} yet: please say the full request." if cmd.intent == "open_link" else f"There is no {what} yet: please say the full request.")
        if len(cands) > 1 and not self._explicit_target(cmd):
            self.pending = (cmd, cands[:2])
            a, b = cands[0].subject, cands[1].subject
            return Resolution(None, question=f"Which one: “{a}” or “{b}”?")
        return self._apply(cmd, cands[0])

    @staticmethod
    def _explicit_target(cmd: Command) -> bool:
        return cmd.intent == "open_link"  # links always belong to the latest search shown

    def _apply(self, cmd: Command, task: Task) -> Resolution:
        task.touch()
        self.tasks.remove(task)
        self.tasks.append(task)
        if cmd.intent == "open_link":
            task.selected = cmd.index
        if cmd.intent == "web_search":  # "une vidéo aussi": same subject, video wanted
            cmd.query = task.query
            cmd.extra["quest_index"], cmd.extra["zone"] = task.quest_index, task.zone
            task.wants_video = task.wants_video or cmd.video
        return Resolution(cmd, task)

    def _answer(self, cmd: Command) -> Resolution:
        """The user's answer to 'Which one: A or B?'."""
        pending, options = self.pending
        self.pending = None
        choice = None
        if cmd.intent in ("quest_search", "open_link") and cmd.index in (1, 2):
            choice = options[cmd.index - 1]
        else:
            said = (cmd.query or cmd.text or cmd.zone or "").lower()
            from .normalize import norm, ordinal
            for w in norm(said).split():
                o = ordinal(w)
                if o in (1, 2):
                    choice = options[o - 1]
                    break
            if choice is None and said:
                scores = [fuzz.partial_ratio(said, o.subject.lower()) for o in options]
                if max(scores) >= 60:
                    choice = options[scores.index(max(scores))]
        if choice is None:
            return Resolution(None, message="Not sure which one you meant: please say the full request.")
        return self._apply(pending, choice)
