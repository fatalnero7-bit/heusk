"""Section 10G checks for the session context."""
import time

from heusk.brain.command import Command
from heusk.brain.context import ContextManager
from heusk.brain.interpreter import interpret
from heusk.brain.preferences import PreferenceStore


def r(cm, text):
    return cm.resolve(interpret(text))


def test_followups_use_context():
    cm = ContextManager()
    r(cm, "cherche la 2e quête sur mon écran")
    res = r(cm, "Open the first guide.")
    assert res.command.intent == "open_link" and res.task.subject == "quest 2 on screen" and res.task.selected == 1
    res = r(cm, "Find me a video too.")
    assert res.command.video and res.command.extra["quest_index"] == 2


def test_unrelated_commands_stay_separate():
    cm = ContextManager()
    r(cm, "cherche la 2e quête de Fossoyeuse")
    r(cm, "ouvre wowhead")  # no task change
    r(cm, "cherche talents paladin protection")
    assert [t.subject for t in cm.tasks] == ["quest 2 of Fossoyeuse", "talents paladin protection"]
    assert cm.tasks[0].query is None and cm.tasks[1].zone is None


def test_ambiguous_reference_asks_and_answer_resolves():
    cm = ContextManager()
    r(cm, "cherche la 2e quête de Fossoyeuse")
    r(cm, "cherche talents paladin protection")
    res = r(cm, "trouve moi une vidéo aussi")
    assert res.question and "Fossoyeuse" in res.question and res.command is None
    res = cm.resolve(Command("answer", text="la quête de Fossoyeuse"))
    assert res.command and res.task.subject == "quest 2 of Fossoyeuse" and res.task.wants_video


def test_old_task_is_not_ambiguous():
    cm = ContextManager(ambiguity_seconds=120)
    r(cm, "cherche la 2e quête de Fossoyeuse")
    cm.tasks[0].updated -= 300
    r(cm, "cherche talents paladin")
    assert r(cm, "trouve une vidéo aussi").task.subject == "talents paladin"


def test_expiry_and_limits():
    cm = ContextManager(timeout_minutes=1, max_tasks=3)
    for q in ("a1 x", "b2 x", "c3 x", "d4 x"):
        r(cm, "cherche " + q)
    assert [t.subject for t in cm.tasks] == ["b2 x", "c3 x", "d4 x"]
    for t in cm.tasks:
        t.updated = time.monotonic() - 120
    assert "empty" in cm.summary()
    assert r(cm, "ouvre le lien 1").message


def test_clear_and_disabled():
    cm = ContextManager()
    r(cm, "cherche guide paladin")
    cm.clear()
    assert not cm.tasks and "empty" in cm.summary()
    off = ContextManager(enabled=False)
    r(off, "cherche guide paladin")
    assert not off.tasks and r(off, "trouve une vidéo aussi").message


def test_no_raw_history_is_kept():
    cm = ContextManager()
    r(cm, "Cherche moi un guide pour farm en AoE en Paladin Tank au niveau 50 s'il te plaît")
    stored = repr(cm.tasks)
    assert "Cherche moi" not in stored and "plaît" not in stored  # only the subject, no wording/filler


def test_search_receives_only_the_query():
    from heusk.brain.brain import Brain
    from heusk.core.settings import Settings
    import tempfile, pathlib
    st = Settings(pathlib.Path(tempfile.mkdtemp()) / "s.json")
    b = Brain(st, prefs=PreferenceStore(pathlib.Path(tempfile.mkdtemp()) / "p", lambda x: x, lambda x: x))
    b.handle("cherche la 2e quête de Fossoyeuse")
    o = b.handle("cherche talents paladin protection")
    assert o.action == ("google", "talents paladin protection", False, None)


def test_preferences_separate_and_confirmed(tmp_path):
    from heusk.brain.brain import Brain
    from heusk.core.settings import Settings
    st = Settings(tmp_path / "s.json")
    store = PreferenceStore(tmp_path / "p.bin", lambda x: x[::-1], lambda x: x[::-1])
    b = Brain(st, prefs=store)
    assert "off" in b.handle("retiens que je préfère des réponses courtes").message
    st.set("privacy", "preferences_enabled", True)
    o = b.handle("retiens que je préfère des réponses courtes")
    assert o.listen_again and store.load() == []
    b.handle("oui")
    assert store.load() == ["je préfère des réponses courtes"]
    b.handle("efface la session")
    assert store.load() == ["je préfère des réponses courtes"]  # session clear never touches preferences



def test_every_search_ends_with_wow_forever():
    from heusk.actions.runner import with_wow_forever
    assert with_wow_forever("un guide pour Paladin Tank") == "un guide pour Paladin Tank wow forever"
    assert with_wow_forever("talents paladin WoW Forever") == "talents paladin WoW Forever"
    assert with_wow_forever("Un échantillon de Limon... wow forever") == "Un échantillon de Limon... wow forever"



def test_open_link_uses_the_task_with_results():
    cm = ContextManager()
    r(cm, "cherche guide paladin tank")
    cm.tasks[-1].results = [{"n": 1, "title": "a", "url": "https://a"}, {"n": 2, "title": "b", "url": "https://b"}]
    failed = r(cm, "cherche la 2e quête de gain").task
    cm.drop(failed)
    res = r(cm, "ouvre le deuxième lien")
    assert res.task.subject == "guide paladin tank" and res.task.selected == 2
    r(cm, "cherche la 3e quête")  # even if a newer task without results exists
    assert r(cm, "ouvre le lien 1").task.subject == "guide paladin tank"



def test_relevant_wow_terms_for_the_local_ai(tmp_path):
    from pathlib import Path
    from heusk.speech.vocabulary import Vocabulary
    u = tmp_path / "v.txt"
    u.write_text("")
    v = Vocabulary(Path(__file__).resolve().parent.parent / "heusk/data/vocab_wow.json", u)
    assert "Fossoyeuse" in v.relevant("un guide pour farm vers Fossoyeuse", 10)
    assert v.names_in("la quête dans les Hautes-terres Arathies")[0] == "Hautes-terres Arathies"
