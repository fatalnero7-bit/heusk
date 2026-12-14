"""Quest tracker parser, on the lines of the user's reference capture (spec section 13),
as Windows OCR returns them (x positions from the screenshot, OCR mistakes included)."""
from heusk.actions.tracker import parse, pick, query_for

H, X_HEAD, X_ICON, X_TEXT = 11, 1460, 1466, 1486
REF = [  # (text, x)
    ("Fossoyeuse -", X_HEAD),
    ("? [50] Laide à l'archidruide", X_ICON), ("Runetotem", X_TEXT),
    ("- Parler à l'archidruide Hamuul", X_TEXT), ("Runetotem à Thunder Bluff", X_TEXT),
    ("@ [52] Un échantillon de Limon...", X_ICON), ("- Echantillon corrompu de Gangrebois :", X_TEXT), ("0/5", X_TEXT),
    ("O [56] ... et un échantillon de Limon", X_ICON), ("- Echantillon pur d'Un'Goro : 0/5", X_TEXT),
    ("Hautes-terres Arathies -", X_HEAD),
    ("@ [50+] Linvocation de la Princesse", X_ICON), ("(Élite)", X_TEXT), ("- Chaînes indicibles : 0/1", X_TEXT),
    ("Les Hinterlands -", X_HEAD),
    ("@ [48] Les voyous Vilebranch", X_ICON), ("- Outils perdus de Slagtree : 0/1", X_TEXT),
    ("? [50+] Loeuf antique (Élite)", X_ICON), ("- À rendre", X_TEXT),
    ("Maleterres de l'ouest -", X_HEAD),
    ("? [50] Un appel aux armes : les", X_ICON), ("Maleterres", X_TEXT),
    ("- Partir à la recherche du Grand", X_TEXT), ("exécuteur Derrington. Son camp de", X_TEXT),
    ("base se trouve à la Barricade, à l'est", X_TEXT), ("des Clairières de Tirisfal et de", X_TEXT),
    ("Fossoyeuse.", X_TEXT),
    ("Prison d'Alcaz -", X_HEAD),
    ("@ [53] Plus précieux que l'or", X_ICON), ("(Donjon)", X_TEXT), ("- Trouver le trésor de Mason", X_TEXT),
    ("Connery : 0/1", X_TEXT),
    ("Profondeurs de Rochenoire -", X_HEAD),
]
LINES = [{"text": t, "x": x, "y": i * 14, "w": 150, "h": H} for i, (t, x) in enumerate(REF)]
QUESTS = ["L'aide à l'archidruide Runetotem", "Un échantillon de Limon", "... et un échantillon de Limon",
          "L'invocation de la Princesse", "Les voyous Vilebranch", "L'œuf antique", "Un appel aux armes : les Maleterres",
          "Plus précieux que l'or"]


def test_reference_capture():
    zones = parse(LINES, quest_terms=QUESTS)
    assert [z.name for z in zones] == ["Fossoyeuse", "Hautes-terres Arathies", "Les Hinterlands",
                                       "Maleterres de l'ouest", "Prison d'Alcaz", "Profondeurs de Rochenoire"]
    assert [q.title for z in zones for q in z.quests] == QUESTS
    assert zones[-1].quests == []


def test_pick_and_query():
    zones = parse(LINES, quest_terms=QUESTS)
    q, _ = pick(zones, 2, None)
    assert query_for(q, False) == "Un échantillon de Limon wow forever"
    q, _ = pick(zones, 4, None)
    assert query_for(q, True) == "L'invocation de la Princesse wow forever video"
    assert pick(zones, 2, "Fossoyeuse")[0].title == "Un échantillon de Limon"
    assert pick(zones, 2, "fosse oyeuse")[0].title == "Un échantillon de Limon"
    assert pick(zones, -1, None)[0].title == "Plus précieux que l'or"
    q, msg = pick(zones, 12, None)
    assert q is None and "Only 8" in msg
    q, msg = pick(zones, 1, "Profondeurs de Rochenoire")
    assert q is None and "No quest" in msg
    assert pick(zones, 1, "Durotar")[1].startswith("Zone")


def test_without_vocabulary_still_reasonable():
    zones = parse(LINES)
    titles = [q.title for z in zones for q in z.quests]
    assert titles[0] == "L'aide à l'archidruide Runetotem"
    assert titles[1] == "Un échantillon de Limon" and zones[0].quests[1].cut
    assert titles[2] == "... et un échantillon de Limon"
    assert titles[3] == "L'invocation de la Princesse" and titles[5] == "L'oeuf antique"
