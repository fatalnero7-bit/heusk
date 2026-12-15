"""Rule-based command interpreter (French, English, mixed). Always runs first;
returns None when it does not understand (the optional LLM may then try)."""
import re

from .command import Command
import unicodedata

from .normalize import CARD, norm, ordinal, original_tail, strip_accents

SEARCH_VERBS = {"cherche", "recherche", "trouve", "trouver", "chercher", "rechercher", "regarde", "search",
                "find", "google", "googler", "lookup"}
OPEN_VERBS = {"ouvre", "ouvrir", "ouvrez", "ouvres", "open", "lance", "clique", "click", "affiche", "montre"}
GO_PHRASES = ("va sur", "aller sur", "vas sur", "go to", "go on", "navigate to")
ME = {"moi", "me", "nous", "pour", "for", "us"}
SCREEN = r"(ecran|screen)"
FILLER_END = re.compile(r"\s*(sur google|on google|dans google|s'?il te pla[iî]t|s'?il vous pla[iî]t|stp|svp|please|merci)\s*$", re.I)
REF_WORDS = {"aussi", "too", "also", "ca", "cela", "it", "that", "this", "ce", "cette", "celle", "celui", "la", "le",
             "en", "une", "un", "a", "an", "de", "du", "sur", "about", "of", "sujet", "meme", "chose", "video",
             "videos", "youtube", "moi", "me", "pour", "for"}
VIDEO = re.compile(r"\b(videos?|youtube)\b")
# "lien" is often heard as "gain", "bien", "lin" by Whisper
RESOURCE = r"(lien|liens|link|links|resultat|result|guide|site|page|video|article|gain|bien|lin|liane)"
SITES = {"wowhead": "wowhead.com", "youtube": "youtube.com", "reddit": "reddit.com", "twitch": "twitch.tv",
         "google": "google.com", "wago": "wago.io", "curseforge": "curseforge.com", "icy veins": "icy-veins.com",
         "icyveins": "icy-veins.com", "raider io": "raider.io", "raiderio": "raider.io", "warcraft logs":
         "warcraftlogs.com", "warcraftlogs": "warcraftlogs.com", "battle net": "battle.net", "battlenet": "battle.net",
         "wowpedia": "wowpedia.fandom.com", "warcraft wiki": "warcraft.wiki.gg", "judgehype": "judgehype.com",
         "mmo champion": "mmo-champion.com", "discord": "discord.com"}
DOMAIN = re.compile(r"\b([a-z0-9-]+(\.[a-z0-9-]+)*\.(com|fr|net|org|io|gg|tv|eu|info|de|co\.uk))\b")


VIDEO_LEAD = re.compile(
    r"^(?:(?:une?|des|la|les|a|an|the|some)\s+)?vid[ée]os?\b(?:\s+(?:qui\s+(?:explique|montre)|that\s+(?:explains|shows)|"
    r"de|du|des|d'|d’|pour|sur|about|of|for|on|showing|explaining))?\s*", re.I)
SPLIT = re.compile(r"\s*,?\s+(?:et puis|and then|puis|then|et|and)\s+(?=(?:ouvre|ouvrir|open|cherche|recherche|trouve|search|"
                   r"find|lis|read|analyse|analyze|va sur|go to|lance|efface)\b)", re.I)


def strip_video_phrase(q: str) -> str:
    """'une vidéo pour Paladin Tank Farm AoE' -> 'Paladin Tank Farm AoE' (video is a flag, not search text)."""
    return VIDEO_LEAD.sub("", q.strip()).strip(" ,.!?")


def split_commands(text: str) -> list[str]:
    """'Cherche talent paladin et ouvre le lien 2' -> two commands. Only splits when a
    command verb follows the 'et' ('cherche talent paladin et prêtre' stays one)."""
    t = unicodedata.normalize("NFC", text)
    parts, start = [], 0
    for m in SPLIT.finditer(strip_accents(t)):
        parts.append(t[start:m.start()])
        start = m.end()
    parts.append(t[start:])
    return [p.strip() for p in parts if p.strip()]


def _original_span(text: str, norm_words: list[str]) -> str:
    """The original spelling (accents, hyphens, capitals) of a run of normalised words."""
    text = unicodedata.normalize("NFC", text)
    m = re.search(r"[\s\-'’]+".join(map(re.escape, norm_words)), strip_accents(text), re.I)
    return text[m.start():m.end()] if m else " ".join(norm_words)


def _find_index(ws: list[str], near: int | None = None, allow_cardinal=True) -> int | None:
    """Ordinal before the noun ('2e quete'), or number after it ('quete 2', 'quete numero deux')."""
    if near is not None:
        for j in (near - 1, near - 2):
            if 0 <= j < len(ws) and (o := ordinal(ws[j])) is not None:
                return o
        for j in (near + 1, near + 2):
            if j < len(ws) and ws[j] not in ("de", "of", "du") and (o := ordinal(ws[j], allow_cardinal)) is not None:
                return o
    for w in ws:
        if (o := ordinal(w)) is not None:
            return o
    return None


def interpret(text: str) -> Command | None:
    t = norm(text)
    ws = t.split()
    if not ws:
        return None

    # -- short answers and control -------------------------------------------------
    if t in ("oui", "yes", "ouais", "ok", "d accord", "yep", "vas y", "go", "confirme", "confirm"):
        return Command("yes")
    if t in ("non", "no", "nope", "pas du tout"):
        return Command("no")
    if re.fullmatch(r"(annule|annuler|cancel|laisse tomber|stop|rien|nevermind|never mind)( ca| that)?", t):
        return Command("cancel")
    if re.search(r"\b(efface|vide|nettoie|reinitialise|clear|reset|oublie)\b.*\b(session|contexte|context|tout|everything)\b", t):
        return Command("clear_session")
    if re.fullmatch(r"(aide|help|aide moi|que sais tu faire|qu est ce que tu sais faire|what can you do)", t):
        return Command("help")
    m = re.match(r"^(retiens|souviens toi|rappelle toi|note|remember)( bien)? (que|that) (.+)$", t)
    if m:
        return Command("remember", text=original_tail(text, len(m.group(0).split()) - len(m.group(4).split())))

    video = bool(VIDEO.search(t))

    # -- quest commands (section 13) ---------------------------------------------------
    qi = next((i for i, w in enumerate(ws) if w in ("quete", "quetes", "quest", "quests")), None)
    if qi is not None:
        idx = _find_index(ws, qi)
        if idx is not None:
            zone = None
            after = ws[qi + 1:]
            for k, w in enumerate(after):
                if w in ("de", "du", "des", "of", "in", "dans", "en") and k + 1 < len(after):
                    rest = after[k + 1:]
                    if rest and not re.match(r"^(mon|ma|mes|my|l|le|la|the)?\s*(" + SCREEN[1:-1] + r"|suivi|tracker|quetes?|quests?|journal)", " ".join(rest)):
                        if rest[0] not in CARD and ordinal(rest[0], True) is None and rest[0] not in ("mon", "my", "ma"):
                            zone_words = []
                            for r in rest:
                                if r in ("sur", "on", "a", "dans", "in", "pour", "for", "en") or r in ("video", "videos"):
                                    break
                                zone_words.append(r)
                            if zone_words:
                                zone = _original_span(text, zone_words)
                    break
            return Command("quest_search", index=idx, zone=zone, video=video)

    # -- screen ---------------------------------------------------------------------------
    if re.search(SCREEN, t):
        if re.search(r"\b(lis|lire|read|ocr|texte|text)\b", t):
            return Command("read_screen", mode="read")
        if re.search(r"\b(analyse|analyser|analyze|decris|decrire|describe|regarde|look|explique|qu est ce qu il y a|what s on)\b", t):
            return Command("read_screen", mode="analyse")

    # -- open a result: "ouvre le lien 1", "ouvre le premier guide", "open link 3" --------------
    m = re.search(r"\b(" + "|".join(OPEN_VERBS) + r")\b(.*)", t)
    if m:
        rest = m.group(2).split()
        ri = next((i for i, w in enumerate(rest) if re.fullmatch(RESOURCE, w)), None)
        if ri is not None:
            idx = _find_index(rest, ri)
            if idx is not None:
                return Command("open_link", index=idx, followup=True)
        if rest and rest[0] in ("le", "la", "the") and len(rest) >= 2 and (o := ordinal(rest[1])) is not None and len(rest) <= 3:
            return Command("open_link", index=o, followup=True)

    # -- open a site ------------------------------------------------------------------------------
    opener = m or next((p for p in GO_PHRASES if t.startswith(p) or f" {p} " in f" {t} "), None)
    if opener:
        d = DOMAIN.search(t)
        if d:
            return Command("open_site", site=d.group(1))
        for name, url in SITES.items():
            if re.search(r"\b" + name + r"\b", t):
                return Command("open_site", site=url)

    # -- page questions (need page reading: later feature) -------------------------------------
    if re.match(r"^(est ce que|est ce qu|does|do|is|ca explique|il explique|it explains)\b.*\b(explique|explain|parle|mention|dit|say|says)\b", t):
        return Command("page_question", text=text.strip(), followup=True)

    # -- Google search ----------------------------------------------------------------------------
    vi = next((i for i, w in enumerate(ws) if w in SEARCH_VERBS or (w == "look" and i + 1 < len(ws) and ws[i + 1] == "up")), None)
    if vi is not None and vi <= 2:
        k = vi + (2 if ws[vi] == "look" else 1)
        while k < len(ws) and (ws[k] in ME or (k == vi + 1 and ws[k] == "moins")):  # Whisper: "trouve-moi" -> "trouve moins"
            k += 1
        if k < len(ws) and ws[k] in ("sur", "on") and k + 1 < len(ws) and ws[k + 1] == "google":
            k += 2
        q = strip_video_phrase(FILLER_END.sub("", original_tail(text, k)).strip(" ,.!?"))
        content = [w for w in norm(q).split() if w not in REF_WORDS]
        if not content:  # "trouve-moi une vidéo aussi": same subject as the current task
            return Command("web_search", video=video, followup=True)
        if norm(q).split()[-1:] in (["aussi"], ["too"], ["also"]):
            q = re.sub(r"\s+(aussi|too|also)$", "", q, flags=re.I)
        return Command("web_search", query=q, video=video)
    return None
