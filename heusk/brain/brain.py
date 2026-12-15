"""Command understanding: rules first, optional LLM fallback, then session
context. Produces an Outcome for the interface. Stage 5 plugs the actions
(Google window, Firefox, screen reading) into `Outcome.action`."""
import logging
from dataclasses import dataclass

from .command import Command
from .context import ContextManager
from .interpreter import interpret, split_commands, strip_video_phrase
from .preferences import PreferenceStore

log = logging.getLogger("heusk.brain")

HELP = ("Examples: “cherche la 2e quête sur mon écran”, “trouve une vidéo de la dernière quête”, "
        "“cherche guide farm AoE paladin”, “ouvre le lien 1”, “ouvre wowhead”, “lis mon écran”, "
        "“efface la session”.")


@dataclass
class Outcome:
    message: str                      # shown in the results list
    command: Command | None = None
    action: tuple | None = None       # Stage 5: ("google", query) / ("firefox", n|url) / ("screen", mode)
    listen_again: bool = False        # a question was asked: listen 5 s without the wake word
    understood: bool = True
    task: object = None               # the session task this command belongs to


class Brain:
    def __init__(self, settings, llm=None, prefs: PreferenceStore | None = None):
        self.settings, self.llm = settings, llm
        self.prefs = prefs or PreferenceStore()
        p = settings.data["privacy"]
        self.context = ContextManager(p["session_context"], p["inactivity_minutes"])
        self.pending_pref: str | None = None
        self.context_provider = None  # set by the app: extra local data for the local AI

    def apply_settings(self):
        p = self.settings.data["privacy"]
        self.context.enabled, self.context.timeout = p["session_context"], p["inactivity_minutes"] * 60
        if not p["session_context"]:
            self.context.clear()

    def understand(self, text: str) -> Command | None:
        cmd = interpret(text)
        if cmd is None and self.context.pending:
            return Command("answer", text=text)
        if cmd is None and self.pending_pref:
            return None
        if cmd is None and self.llm and self.llm.ready():
            extra = self.context_provider(text) if self.context_provider else {}
            last = self.context.tasks[-1].subject if self.context.tasks else None
            cmd = self.llm.interpret(text, {**extra, "task": last})
            from .normalize import norm
            if cmd and cmd.intent == "quest_search" and not any(w in norm(text) for w in ("quete", "quest")):
                log.info("local AI answer ignored: quest search without the word quête/quest")
                cmd = None
            if cmd:
                log.info("command understood by the local AI (%s)", cmd.intent)
                if cmd.intent == "web_search" and cmd.query:
                    cmd.query = strip_video_phrase(cmd.query) or None
                    cmd.followup = cmd.followup or cmd.query is None
        return cmd

    def handle_all(self, text: str) -> list[Outcome]:
        """Several commands in one sentence are carried out in order."""
        parts = split_commands(text)
        return [self.handle(p) for p in parts] if len(parts) > 1 else [self.handle(text)]

    def handle(self, text: str) -> Outcome:
        cmd = self.understand(text)
        if self.pending_pref is not None:  # waiting for "oui" to save a preference
            pref, self.pending_pref = self.pending_pref, None
            if cmd and cmd.intent == "yes":
                self.prefs.add(pref)
                return Outcome(f"Preference saved: “{pref}”", cmd)
            if cmd and cmd.intent != "no" and cmd.intent != "answer":
                pass  # another command: carry on with it below
            else:
                return Outcome("Preference not saved.", cmd)
        if cmd is None:
            hint = "" if (self.llm and self.llm.ready()) else " (the local AI could help: Settings > Local AI)"
            return Outcome("Not understood" + hint + ". Say “aide” for examples.", None, understood=False)
        log.info("command: %s (%s)", cmd.intent, cmd.source)

        if cmd.intent == "help":
            return Outcome(HELP, cmd)
        if cmd.intent == "clear_session":
            self.context.clear()
            return Outcome("Session cleared.", cmd)
        if cmd.intent == "cancel":
            self.context.pending = None
            return Outcome("Cancelled.", cmd)
        if cmd.intent in ("yes", "no"):
            return Outcome("Nothing to confirm.", cmd)
        if cmd.intent == "remember":
            if not self.settings.get("privacy", "preferences_enabled"):
                return Outcome("The preference profile is off (Settings > Privacy & context).", cmd)
            self.pending_pref = cmd.text
            return Outcome(f"Save this preference: “{cmd.text}”? Say “oui” to confirm.", cmd, listen_again=True)
        if cmd.intent == "page_question":
            return Outcome("Questions about a page's content are not supported yet (possible later feature).", cmd)

        res = self.context.resolve(cmd)
        if res.question:
            return Outcome(res.question, cmd, listen_again=True)
        if res.command is None:
            return Outcome(res.message or "Not understood.", cmd, understood=False)
        c = res.command
        action = {"quest_search": ("quest", c.index, c.zone, c.video),
                  "web_search": ("google", c.query, c.video, c.extra.get("quest_index")),
                  "open_link": ("firefox_link", c.index),
                  "open_site": ("firefox_url", c.site),
                  "read_screen": ("screen", c.mode)}.get(c.intent)
        return Outcome("Understood: " + c.describe() + (" — via local AI" if c.source == "llm" else ""), c, action,
                       task=res.task)
