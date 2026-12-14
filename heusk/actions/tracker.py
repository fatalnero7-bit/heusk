"""World of Warcraft quest tracker (EllesmereUI) parser, from Windows OCR lines.
Rules: spec section 13. Zone headers are left-aligned (and end with " -"),
quest lines carry a level tag "[NN]" / "[NN+]" after a status icon, titles may
wrap, objective lines start with "-" and are ignored."""
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process, utils

# OCR reads the level tag "[52]" / "[50+]" as "[52)", "(50)", "(50+1"…
TAG = re.compile(r"[\[\(\{]\s*([0-9OolI|]{2,3})\s*\+?\s*[\]\)\}1lI|]?")
# status icons in front of quests, as OCR reads them: "?", "@", "O", "Q)", "G)", "©", "(...)"
ICON = re.compile(r"^\s*(\?|[@©®QOGCo0]\)?|\(?\.\.\.\)?|…)(?=\s)")
ICON_ONLY = re.compile(r"^\s*(\?|[@©®QOGCo0]\)?|\(?\.\.\.\)?|…)\s*$")
SUFFIX = re.compile(r"\s*\((?:[ÉE]lite|Elite|Donjon|Dungeon|Raid|Groupe|Group|H[ée]ro[iï]que|Heroic|PvP|JcJ)\)\s*", re.I)
DASH = re.compile(r"^[\-–—~•]\s*")
# an objective line whose "-" OCR missed: it has a counter ("1/2", "0 / 5") or says "À rendre" / "Ready to turn in"
OBJECTIVE = re.compile(r"\d+\s*/\s*\d+|^[ÀA] rendre\b|^Ready to turn in|:\s*$", re.I)


@dataclass
class Quest:
    title: str          # cleaned title used for the search
    raw: str            # as read
    cut: bool = False   # ended with "..." (cut off on screen)


@dataclass
class Zone:
    name: str
    quests: list[Quest] = field(default_factory=list)
    known: bool = False  # name confirmed by the vocabulary, or read with its " -" marker


def _clean_title(t: str) -> tuple[str, bool]:
    """'...' can be part of a real title ('Un échantillon de Limon...', '... et un
    échantillon de Limon'): it is kept. A trailing one may also mean 'cut off', so
    it is flagged for an optional completion from the vocabulary."""
    t = SUFFIX.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,;:")
    t = re.sub(r"(\.{2,}|…)(\s+\S{1,2})?\s*$", "...", t)  # '..', '…', '.. Of' (arrow read as text)
    t = re.sub(r"^(\.{2,}|…)\s*", "... ", t)
    return t.strip(), t.endswith("...")


def _fix_apostrophe(t: str) -> str:
    """EllesmereUI / OCR drop the apostrophe after L: 'Laide' -> "L'aide" (verified by fuzzy match later)."""
    return re.sub(r"^L(?=[aeiouyéèêœh])", "L'", t)


def _proc(s: str) -> str:
    return utils.default_process(s.replace("œ", "oe").replace("Œ", "Oe").replace("æ", "ae"))


def _best(term: str, pool: list[str], cut: bool, cutoff: int) -> str | None:
    if not pool or not term:
        return None
    key = _proc(term)
    exact = [p for p in pool if _proc(p) == key]
    if exact:
        return exact[0]
    if cut:  # completed only when exactly one longer known title starts like it
        starts = [p for p in pool if _proc(p).startswith(key) and len(_proc(p)) > len(key)]
        if len(starts) == 1:
            return starts[0]
    m = process.extractOne(term, pool, scorer=fuzz.ratio, processor=_proc, score_cutoff=cutoff)
    return m[0] if m else None


def parse(lines: list[dict], zone_terms: list[str] | None = None, quest_terms: list[str] | None = None) -> list[Zone]:
    if not lines:
        return []
    h = sorted(l["h"] for l in lines)[len(lines) // 2] or 10
    plain = [l for l in lines if not TAG.search(l["text"]) and not ICON.match(l["text"])
             and not ICON_ONLY.match(l["text"]) and not DASH.match(l["text"].strip())]
    left = min((l["x"] for l in plain), default=min(l["x"] for l in lines))
    zones: list[Zone] = []
    state = "start"  # start | title | objective
    current: list[str] = []  # wrapped title parts
    icon_pending = False     # an icon was read on its own line: the next line is a quest

    def close_title():
        nonlocal current
        if current and zones:
            raw = " ".join(current)
            title, cut = _clean_title(raw)
            fixed = None
            apos, _ = _clean_title(_fix_apostrophe(raw))
            if apos != title:  # "Laide" -> "L'aide" only if the vocabulary knows it ("La", "Larion" stay)
                fixed = _best(apos, quest_terms or [], cut, 85)
            fixed = fixed or _best(title, quest_terms or [], cut, 85)
            zones[-1].quests.append(Quest(fixed or title, raw, cut and not fixed))
        current = []

    for l in lines:
        text = l["text"].strip()
        if not text or "∨" == text:
            continue
        text = re.sub(r"\s+[∨vV]$", "", text)  # collapse arrow at the right edge
        if ICON_ONLY.match(text):
            close_title()
            icon_pending = True
            continue
        m = TAG.search(text[:16])
        icon = ICON.match(text)
        if m or icon or (icon_pending and not DASH.match(text)):
            close_title()
            if not zones:
                zones.append(Zone("?"))
            start = m.end() if m else (icon.end() if icon else 0)
            current = [text[start:].strip()]
            state, icon_pending = "title", False
            continue
        if DASH.match(text) or (state == "title" and OBJECTIVE.search(text)):
            close_title()
            state = "objective"
            continue
        is_left = l["x"] <= left + h
        looks_header = text.rstrip().endswith(("-", "–")) or (zone_terms and _best(text.rstrip(" -–"), zone_terms, False, 75))
        if is_left:  # titles and objectives are indented: a left-aligned line is a zone header
            close_title()
            name = re.sub(r"\s*[-–]\s*$", "", text).strip()
            known = _best(name, zone_terms or [], False, 75)  # OCR misreads gold text (e->c)
            zones.append(Zone(known or name, known=bool(known or looks_header)))
            state = "start"
            continue
        if state == "title":
            current.append(text)
        # else: wrapped objective line, ignored
    close_title()
    # an empty zone whose name is unknown is a header cut off at the bottom: dropped
    return [z for z in zones if z.quests or (z.known and z.name != "?")]


def best_reading(readings: list[list["Zone"]]) -> list["Zone"]:
    """Several OCR passes (image filters): keep the one with the most quests."""
    return max(readings, key=lambda zs: (len(all_quests(zs)), sum(z.known for z in zs)), default=[])


def all_quests(zones: list[Zone]) -> list[tuple[Zone, Quest]]:
    return [(z, q) for z in zones for q in z.quests]


def pick(zones: list[Zone], index: int, zone: str | None) -> tuple[Quest | None, str]:
    """Quest number `index` (1-based, -1 = last) from the top, or within `zone`.
    Returns (quest, message when not found)."""
    if zone:
        names = [z.name for z in zones]
        m = process.extractOne(zone, names, scorer=fuzz.WRatio, processor=utils.default_process, score_cutoff=80)
        if not m:
            return None, f"Zone “{zone}” is not visible in the quest tracker."
        pool = zones[names.index(m[0])].quests
        where = f"under {m[0]}"
    else:
        pool = [q for _, q in all_quests(zones)]
        where = "in the quest tracker"
    if not pool:
        return None, f"No quest is visible {where}."
    if index == -1:
        return pool[-1], ""
    if 1 <= index <= len(pool):
        return pool[index - 1], ""
    return None, f"Only {len(pool)} quest{'s' if len(pool) > 1 else ''} visible {where}: there is no quest {index}."


def query_for(quest: Quest, video: bool) -> str:
    return f"{quest.title} wow forever" + (" video" if video else "")
