"""Custom World of Warcraft vocabulary.
- heusk/data/vocab_wow.json: shipped list (built once in CI from wago.tools,
  plus slang). 'hints' are the 30-50 terms given to Whisper.
- %APPDATA%\\Heusk\\vocabulary.txt: the user's own words, one per line.
After transcription, word sequences that are close to a vocabulary term
(fuzzy match, rapidfuzz) are replaced by the exact term."""
import json
import logging
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz, process, utils

from ..core import paths

log = logging.getLogger("heusk.vocab")

# Words of the command itself: never "corrected" into game terms.
PROTECTED = set("""
hey jarvis cherche recherche trouve regarde ouvre lien la le les de du des une un sur mon ma mes écran ecran
quête quete quêtes numéro numero dernière derniere première premiere deuxième troisième seconde suivi dans
à et en vidéo video search find open link the a of on my screen quest quests last first second third number
""".split())


def _edges_ok(span_words: list[str], term: str) -> bool:
    """A command word at the edge of the span may only be absorbed if the term
    itself starts/ends with that word ('un échantillon...' yes, 'quête ...' no)."""
    tw = term.lower().split()
    first, last = span_words[0].lower(), span_words[-1].lower()
    return (first not in PROTECTED or tw[0] == first) and (last not in PROTECTED or tw[-1] == last)


def _data_file() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent.parent))
    return base / "heusk" / "data" / "vocab_wow.json"


def user_file() -> Path:
    p = paths.config_dir() / "vocabulary.txt"
    if not p.exists():
        p.write_text("# Your own words for Heusk, one per line (names, abbreviations...).\n", "utf-8")
    return p


class Vocabulary:
    def __init__(self, data_file: Path | None = None, user: Path | None = None):
        data = json.loads((data_file or _data_file()).read_text("utf-8"))
        self.user_path = user or user_file()
        self.base_terms = data["terms"]
        self.hints = data["hints"][:50]
        self.reload_user()

    def reload_user(self):
        user = [l.strip() for l in self.user_path.read_text("utf-8").splitlines()
                if l.strip() and not l.lstrip().startswith("#")]
        seen, terms = set(), []
        for t in user + self.base_terms:
            k = t.lower()
            if k not in seen:
                seen.add(k)
                terms.append(t)
        self.terms = terms
        self.user_terms = user
        self.lower = {t.lower() for t in terms}
        self.fuzzy_terms = [t for t in terms if len(t) >= 5]
        log.info("vocabulary: %d terms (%d from the user)", len(terms), len(user))

    def add_user_term(self, term: str) -> None:
        term = term.strip()
        if term and term.lower() not in self.lower:
            with open(self.user_path, "a", encoding="utf-8") as f:
                f.write(term + "\n")
            self.reload_user()

    def relevant(self, text: str, n: int = 30, cutoff: int = 75) -> list[str]:
        """The vocabulary terms closest to a sentence (context for the local AI)."""
        if not text.strip():
            return []
        found = process.extract(text, self.fuzzy_terms, scorer=fuzz.partial_ratio, processor=utils.default_process,
                                score_cutoff=cutoff, limit=n * 3)
        out = []
        for term, _score, _ in sorted(found, key=lambda m: (-m[1], -len(m[0]))):
            if term not in out:
                out.append(term)
        return out[:n]

    def names_in(self, text: str) -> list[str]:
        """Game names said in the text (kept exactly when a search is rewritten)."""
        return [t for t in self.relevant(text, 15, 92) if " " in t or len(t) >= 7]

    def hotwords(self) -> list[str]:
        return (self.user_terms + self.hints)[:50]

    def correct(self, text: str, extra_terms: list[str] | None = None) -> str:
        """Replace near-miss spans with exact vocabulary terms. extra_terms (e.g.
        quest names read from the tracker, Stage 5) are matched first."""
        words = text.split()
        if not words:
            return text
        pools = ([t for t in (extra_terms or []) if len(t) >= 5], self.fuzzy_terms)
        used = [False] * len(words)
        out = list(words)
        for n in range(min(8, len(words)), 0, -1):
            for i in range(0, len(words) - n + 1):
                if any(used[i:i + n]):
                    continue
                span_words = [re.sub(r"[^\w'’-]", "", w) for w in words[i:i + n]]
                span = " ".join(span_words).strip()
                if len(span) < 5 or all(w.lower() in PROTECTED for w in span_words):
                    continue
                if span.lower() in self.lower:
                    for k in range(i, i + n):
                        used[k] = True
                    continue
                # a single word is only corrected into a long term, near-exactly ("guide" never becomes "guilde")
                cutoff = 92 if n == 1 else 86
                for pool in pools:
                    if n == 1:
                        pool = [t for t in pool if len(t) >= 8 and " " not in t]
                    if not pool:
                        continue
                    m = process.extractOne(span, pool, scorer=fuzz.ratio, processor=utils.default_process,
                                           score_cutoff=cutoff)
                    if m and not _edges_ok(span_words, m[0]):
                        m = None
                    if m and 0.75 <= len(m[0]) / len(span) <= 1.33:
                        out[i] = m[0] + words[i + n - 1][len(span_words[-1]):] if n == 1 else m[0]
                        for k in range(i + 1, i + n):
                            out[k] = None
                        for k in range(i, i + n):
                            used[k] = True
                        break
        return " ".join(w for w in out if w is not None)
