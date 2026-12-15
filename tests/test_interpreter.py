import pytest

from heusk.brain.interpreter import interpret

Q = "quest_search"
CASES = [
    # quest commands (spec section 13)
    ("cherche la 2e quête sur mon écran", Q, {"index": 2, "zone": None}),
    ("Cherche la deuxième quête de mon écran", Q, {"index": 2, "zone": None}),
    ("recherche la 3ème quête", Q, {"index": 3}),
    ("trouve la première quête dans mes quêtes", Q, {"index": 1, "zone": None}),
    ("regarde la quête numéro 4", Q, {"index": 4}),
    ("cherche la quête 5 à l'écran", Q, {"index": 5, "zone": None}),
    ("cherche la dernière quête", Q, {"index": -1}),
    ("cherche la seconde quête dans le suivi", Q, {"index": 2, "zone": None}),
    ("cherche la 1re quête", Q, {"index": 1}),
    ("cherche la quête numéro deux", Q, {"index": 2}),
    ("cherche la 2e quête de Fossoyeuse", Q, {"index": 2, "zone": "Fossoyeuse"}),
    ("cherche la 1ère quête des Hautes-terres Arathies", Q, {"index": 1, "zone": "Hautes-terres Arathies"}),
    ("trouve la deuxième quête de Fossoyeuse sur mon écran", Q, {"index": 2, "zone": "Fossoyeuse"}),
    ("trouve une vidéo de la 2e quête", Q, {"index": 2, "video": True, "zone": None}),
    ("search the second quest on my screen", Q, {"index": 2, "zone": None}),
    ("find quest 2", Q, {"index": 2}),
    ("search the last quest", Q, {"index": -1}),
    ("find the third quest of Fossoyeuse", Q, {"index": 3, "zone": "Fossoyeuse"}),
    ("find a video for the 2nd quest", Q, {"index": 2, "video": True}),
    ("Hey cherche la 2e quête sur mon écran stp", Q, {"index": 2}),
    # Google search
    ("Cherche moi un guide pour farm en AoE en Paladin Tank au niveau 50", "web_search",
     {"query": "un guide pour farm en AoE en Paladin Tank au niveau 50"}),
    ("Trouve-moi le guide de farm AoE pour Paladin", "web_search", {"query": "le guide de farm AoE pour Paladin"}),
    ("recherche meilleur talent paladin protection", "web_search", {"query": "meilleur talent paladin protection"}),
    ("cherche sur google les mécaniques de Ragnaros", "web_search", {"query": "les mécaniques de Ragnaros"}),
    ("search best rotation for frost mage", "web_search", {"query": "best rotation for frost mage"}),
    ("look up Onyxia attunement", "web_search", {"query": "Onyxia attunement"}),
    ("find me a video of the Molten Core route", "web_search", {"video": True}),
    ("google world boss timers", "web_search", {"query": "world boss timers"}),
    ("trouve moi une vidéo aussi", "web_search", {"video": True, "followup": True, "query": None}),
    ("Trouve moins de vidéos aussi", "web_search", {"video": True, "followup": True, "query": None}),
    ("Trouve moi une vidéo pour Paladin Tank Farm AoE", "web_search", {"video": True, "query": "Paladin Tank Farm AoE"}),
    ("cherche une vidéo qui explique le farm de minerai", "web_search", {"video": True, "query": "le farm de minerai"}),
    ("find me a video of the Molten Core route", "web_search", {"video": True, "query": "the Molten Core route"}),
    ("trouve moins cher un sac de 16", "web_search", {"query": "cher un sac de 16"}),
    ("Find me a video too.", "web_search", {"video": True, "followup": True, "query": None}),
    ("cherche une vidéo de ça", "web_search", {"video": True, "followup": True}),
    ("cherche les mécaniques du boss stp", "web_search", {"query": "les mécaniques du boss"}),
    # open results
    ("ouvre le lien 1", "open_link", {"index": 1}),
    ("open link 3", "open_link", {"index": 3}),
    ("Open the first guide.", "open_link", {"index": 1}),
    ("ouvre le premier lien", "open_link", {"index": 1}),
    ("ouvre le deuxième résultat", "open_link", {"index": 2}),
    ("ouvre le lien numéro trois", "open_link", {"index": 3}),
    ("open the second result", "open_link", {"index": 2}),
    ("ouvre la 2e vidéo", "open_link", {"index": 2}),
    ("ouvre le troisième", "open_link", {"index": 3}),
    ("Ouvrez le deuxième gain", "open_link", {"index": 2}),
    ("ouvre le premier bien", "open_link", {"index": 1}),
    # open sites
    ("ouvre wowhead", "open_site", {"site": "wowhead.com"}),
    ("va sur youtube", "open_site", {"site": "youtube.com"}),
    ("ouvre raider.io", "open_site", {"site": "raider.io"}),
    ("open icy veins", "open_site", {"site": "icy-veins.com"}),
    ("go to warcraftlogs.com", "open_site", {"site": "warcraftlogs.com"}),
    # screen
    ("lis mon écran", "read_screen", {"mode": "read"}),
    ("read my screen", "read_screen", {"mode": "read"}),
    ("analyse mon écran", "read_screen", {"mode": "analyse"}),
    ("analyze my screen", "read_screen", {"mode": "analyse"}),
    ("décris ce qu'il y a sur mon écran", "read_screen", {"mode": "analyse"}),
    # page question (later feature)
    ("Does it explain the boss mechanics?", "page_question", {}),
    ("est-ce que ça explique les mécaniques du boss", "page_question", {}),
    # control
    ("efface la session", "clear_session", {}),
    ("clear the session", "clear_session", {}),
    ("oublie tout", "clear_session", {}),
    ("annule", "cancel", {}),
    ("laisse tomber", "cancel", {}),
    ("aide", "help", {}),
    ("what can you do", "help", {}),
    ("oui", "yes", {}),
    ("non", "no", {}),
    ("retiens que je préfère des réponses courtes", "remember", {"text": "je préfère des réponses courtes"}),
    ("remember that I like short answers", "remember", {"text": "I like short answers"}),
]


@pytest.mark.parametrize("text,intent,fields", CASES)
def test_interpreter(text, intent, fields):
    c = interpret(text)
    assert c is not None, f"not understood: {text}"
    assert c.intent == intent, (text, c)
    for k, v in fields.items():
        assert getattr(c, k) == v, (text, k, getattr(c, k))


@pytest.mark.parametrize("text", ["bonjour", "il fait beau aujourd'hui", "Test !", "", "merci"])
def test_not_understood(text):
    assert interpret(text) is None


def test_split_commands():
    from heusk.brain.interpreter import split_commands
    assert split_commands("Cherche talent paladin et ouvre le lien 2") == ["Cherche talent paladin", "ouvre le lien 2"]
    assert split_commands("search frost mage rotation and then open link 1") == ["search frost mage rotation", "open link 1"]
    assert split_commands("cherche talent paladin et prêtre") == ["cherche talent paladin et prêtre"]
    assert split_commands("lis mon écran puis efface la session") == ["lis mon écran", "efface la session"]


def test_compound_command_runs_both(tmp_path):
    from heusk.brain.brain import Brain
    from heusk.brain.preferences import PreferenceStore
    from heusk.core.settings import Settings
    b = Brain(Settings(tmp_path / "s.json"), prefs=PreferenceStore(tmp_path / "p", lambda x: x, lambda x: x))
    out = b.handle_all("Cherche talent paladin et ouvre le lien 2")
    assert [o.action for o in out] == [("google", "talent paladin", False, None), ("firefox_link", 2)]
