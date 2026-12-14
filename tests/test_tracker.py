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
QUESTS = ["L'aide à l'archidruide Runetotem", "Un échantillon de Limon...", "... et un échantillon de Limon",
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
    assert query_for(q, False) == "Un échantillon de Limon... wow forever"
    q, _ = pick(zones, 4, None)
    assert query_for(q, True) == "L'invocation de la Princesse wow forever video"
    assert pick(zones, 2, "Fossoyeuse")[0].title == "Un échantillon de Limon..."
    assert pick(zones, 2, "fosse oyeuse")[0].title == "Un échantillon de Limon..."
    assert pick(zones, -1, None)[0].title == "Plus précieux que l'or"
    q, msg = pick(zones, 12, None)
    assert q is None and "Only 8" in msg
    q, msg = pick(zones, 1, "Profondeurs de Rochenoire")
    assert q is None and "No quest" in msg
    assert pick(zones, 1, "Durotar")[1].startswith("Zone")


def test_without_vocabulary_still_reasonable():
    zones = parse(LINES)
    titles = [q.title for z in zones for q in z.quests]
    assert titles[0] == "Laide à l'archidruide Runetotem"  # no vocabulary: kept as read
    assert titles[1] == "Un échantillon de Limon..." and zones[0].quests[1].cut
    assert titles[2] == "... et un échantillon de Limon"
    assert titles[3] == "Linvocation de la Princesse" and titles[5] == "Loeuf antique"


def test_real_ocr_mistakes():
    """Text as Windows OCR actually read the reference capture in CI."""
    seen = [("Fossoyeuse", 0), ("? (50) Laide à l'archidruide", 12), ("Runetotem", 50),
            ("- Parler à l'archidruide Hamuul", 50), ("Q) [52) Un échantillon de Limon...", 10),
            ("- Echantillon corrompu de Gangrebois :", 50), ("O", 12), ("... et un échantillon de Limon", 50),
            ("Hautcs-tcrrcs Arathics", 0), ("G) (50+1 L'invocation de la Princesse v", 10), ("(Élite)", 50),
            ("Les Hinterlands", 0), ("Q) (48) Les voyous Vilebranch", 10), ("? Coeuf antique (Élite)", 12),
            ("- À rendre", 50)]
    lines = [{"text": t, "x": 1000 + x, "y": i * 30, "w": 300, "h": 22} for i, (t, x) in enumerate(seen)]
    zones = parse(lines, ["Fossoyeuse", "Hautes-terres Arathies", "Les Hinterlands"], QUESTS)
    assert [z.name for z in zones] == ["Fossoyeuse", "Hautes-terres Arathies", "Les Hinterlands"]
    assert [q.title for q in zones[0].quests] == QUESTS[:3]
    assert [q.title for z in zones[1:] for q in z.quests] == ["L'invocation de la Princesse", "Les voyous Vilebranch",
                                                                "L'œuf antique"]


def test_articles_and_names_keep_their_l():
    """'La', 'Le', 'Les' and names like 'Larion' never get an apostrophe; the ∨ arrow read as 'Of' is removed."""
    seen = [("Cratère d'Un'Goro -", 0), ("@ [51] La machine volante de", 10), ("Shizzle", 30),
            ("@ [52] Larion et Muigin", 10), ("@ [53] Le sauvetage de", 10), ("l'expédition", 30),
            ("@ [55] Les gorilles d'Un'Goro", 10), ("Fossoyeuse -", 0), ("@ [52] Un échantillon de Limon.. Of", 10),
            ("Hanfp«-tprrps arathios", 0)]
    lines = [{"text": t, "x": 1000 + x, "y": i * 30, "w": 300, "h": 22} for i, (t, x) in enumerate(seen)]
    zones = parse(lines, ["Fossoyeuse", "Cratère d'Un'Goro", "Hautes-terres Arathies"], QUESTS)
    assert [q.title for z in zones for q in z.quests] == [
        "La machine volante de Shizzle", "Larion et Muigin", "Le sauvetage de l'expédition", "Les gorilles d'Un'Goro",
        "Un échantillon de Limon..."]
    assert [z.name for z in zones] == ["Cratère d'Un'Goro", "Fossoyeuse"]  # cut-off unknown header dropped


def test_objective_without_dash_is_not_part_of_the_title():
    seen = [("Cratère d'Un'Goro -", 0), ("@ [55] Les gorilles d'Un'Goro", 10), ("Peau de gorille d'Un'Goro : 1/2", 30),
            ("Peau de Marteleur d'Un'Goro : 2/2", 30), ("? [53] La nourriture de Lar'korwi", 10), ("À rendre", 30),
            ("@ [53] Le sauvetage de", 10), ("l'expédition", 30)]
    lines = [{"text": t, "x": 1000 + x, "y": i * 30, "w": 300, "h": 22} for i, (t, x) in enumerate(seen)]
    assert [q.title for z in parse(lines) for q in z.quests] == [
        "Les gorilles d'Un'Goro", "La nourriture de Lar'korwi", "Le sauvetage de l'expédition"]
