"""The structured result of command understanding. The rule-based interpreter
and the optional LLM both produce exactly this."""
from dataclasses import dataclass, field

INTENTS = ("quest_search", "web_search", "open_link", "open_site", "read_screen", "page_question",
           "clear_session", "cancel", "help", "remember", "yes", "no", "answer")


@dataclass
class Command:
    intent: str
    index: int | None = None        # quest / link number (1-based); -1 = last
    zone: str | None = None         # quest zone header ("Fossoyeuse")
    video: bool = False             # the user wants a video
    query: str | None = None        # search text (original wording)
    site: str | None = None         # site to open
    mode: str | None = None         # read_screen: "read" (OCR) | "analyse" (AI)
    text: str | None = None         # remember: the preference; page_question: the question
    followup: bool = False          # refers to the current task ("aussi", "ça", "le premier lien")
    source: str = "rules"           # rules | llm
    extra: dict = field(default_factory=dict)

    def describe(self) -> str:
        n = "the last" if self.index == -1 else (f"#{self.index}" if self.index else "")
        v = " (video)" if self.video else ""
        return {
            "quest_search": f"Quest search{v}: quest {n}" + (f" of {self.zone}" if self.zone else " on screen"),
            "web_search": f"Google search{v}: “{self.query}”" if self.query else f"Google search{v}",
            "open_link": f"Open link {n} in Firefox",
            "open_site": f"Open {self.site} in Firefox",
            "read_screen": "Read the screen (OCR)" if self.mode == "read" else "Analyse the screen (AI)",
            "page_question": "Question about a page",
            "clear_session": "Clear the session",
            "cancel": "Cancel",
            "help": "Help",
            "remember": f"Remember: “{self.text}”",
            "yes": "Yes", "no": "No",
        }.get(self.intent, self.intent)
