"""Text normalisation and number/ordinal parsing for French and English."""
import re
import unicodedata

FR_ORD = {"premier": 1, "premiere": 1, "deuxieme": 2, "second": 2, "seconde": 2, "troisieme": 3, "quatrieme": 4,
          "cinquieme": 5, "sixieme": 6, "septieme": 7, "huitieme": 8, "neuvieme": 9, "dixieme": 10,
          "onzieme": 11, "douzieme": 12, "treizieme": 13, "quatorzieme": 14, "quinzieme": 15}
EN_ORD = {"first": 1, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
          "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12}
CARD = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
        "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10}
LAST = {"derniere", "dernier", "last"}
NUM_RE = re.compile(r"^(\d{1,2})(e|eme|er|ere|re|nd|nde|st|rd|th)?$")


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm(text: str) -> str:
    t = strip_accents(text.lower()).replace("’", "'")
    t = re.sub(r"[-'](?=\w)", " ", t)              # trouve-moi -> trouve moi, l'aide -> l aide
    t = re.sub(r"[^\w.\s]", " ", t)                 # keep dots (domains), drop punctuation
    t = re.sub(r"\.(?!\w)", " ", t)                 # sentence dots
    return re.sub(r"\s+", " ", t).strip()


def words(text: str) -> list[str]:
    return norm(text).split()


def ordinal(tok: str, allow_cardinal: bool = False) -> int | None:
    """'2e' -> 2, 'deuxieme' -> 2, 'last' -> -1; cardinals ('deux') only if allowed."""
    if tok in LAST:
        return -1
    m = NUM_RE.match(tok)
    if m:
        return int(m.group(1))
    if tok in FR_ORD:
        return FR_ORD[tok]
    if tok in EN_ORD:
        return EN_ORD[tok]
    if allow_cardinal and tok in CARD:
        return CARD[tok]
    return None


def original_tail(original: str, n_norm_words: int) -> str:
    """The original text after its first n normalised words (keeps accents and case)."""
    toks = re.findall(r"[^\s\-’']+[’']?|[\-]", original)
    count, i = 0, 0
    while i < len(toks) and count < n_norm_words:
        count += len(norm(toks[i]).split())
        i += 1
    return " ".join(t for t in toks[i:] if t != "-").replace("' ", "'").replace("’ ", "’").strip(" ,.!?;:")
