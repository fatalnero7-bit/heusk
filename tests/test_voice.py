"""Voice tests. The audio ones need Windows text-to-speech (GitHub Actions
runner): synthetic "Hey Jarvis" clips and an English command sentence."""
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
import pytest

from heusk.core.hotkey import parse
from heusk.speech.vocabulary import Vocabulary

DATA = Path(__file__).resolve().parent.parent / "heusk" / "data" / "vocab_wow.json"
windows = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows text-to-speech and native libraries")


def test_hotkey_parse():
    assert parse("Ctrl+Alt+T") == (0x3, ord("T"))
    assert parse("ctrl + shift + F9") == (0x6, 0x78)
    assert parse("T") is None and parse("Ctrl+Banana") is None


def test_vocabulary_correction(tmp_path):
    u = tmp_path / "v.txt"
    u.write_text("")
    v = Vocabulary(DATA, u)
    assert v.correct("cherche la deuxième quête de fosse oyeuse") == "cherche la deuxième quête de Fossoyeuse"
    assert v.correct("cherche la 2e quête sur mon écran") == "cherche la 2e quête sur mon écran"
    assert v.correct("trouve la quête un échantillon de limon", ["Un échantillon de Limon"]) == \
        "trouve la quête Un échantillon de Limon"
    assert v.correct("trouve moi le guide de farm AoE tank pour Paladin") == \
        "trouve moi le guide de farm AoE tank pour Paladin"
    assert v.correct("la quête dans les hinterland") == "la quête dans Les Hinterlands"
    assert 30 <= len(v.hotwords()) <= 50
    v.add_user_term("Krasus")
    assert "Krasus" in v.hotwords()


# ---------------------------------------------------------------- Windows audio
def tts(text: str, rate: int = 0) -> np.ndarray:
    out = Path(tempfile.mkdtemp()) / "t.wav"
    ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          f"$s.Rate={rate}; $f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
          "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono);"
          f"$s.SetOutputToWaveFile('{out}',$f); $s.Speak('{text}'); $s.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    with wave.open(str(out)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


@windows
def test_noise_suppression_engines():
    from heusk.audio import denoise
    rng = np.random.default_rng(0)
    noise = (rng.normal(0, 0.05, 48000)).astype(np.float32)
    for engine in ("rnnoise", "deepfilternet"):
        ns = denoise.create(True, engine, 100)
        assert ns.name == engine, f"{engine} did not load"
        out = np.concatenate([ns.process(noise[i:i + 480]) for i in range(0, 48000, 480)])
        ns.close()
        assert np.isfinite(out).all()
        assert np.sqrt(np.mean(out[9600:] ** 2)) < np.sqrt(np.mean(noise ** 2)) * 0.7, f"{engine} removed too little noise"


@windows
def test_vad_endpoint_on_speech():
    from heusk.audio.vad import CommandEndpoint
    x = tts("Hey Jarvis, search the second quest on my screen.")
    x = np.concatenate([np.zeros(8000, np.int16), x, np.zeros(32000, np.int16)]).astype(np.float32) / 32768
    e = CommandEndpoint(start_timeout=3)
    res = None
    for i in range(0, len(x), 1280):
        res = e.feed(x[i:i + 1280]) or res
        if res:
            break
    assert res == "done" and e.speech_started


@windows
def test_wake_word_training_and_detection():
    from heusk.audio import wakeword
    clips = [tts("Hey Jarvis", rate) for rate in (-3, -2, -1, 0, 0, 1, 1, 2, 3, -1)]
    neg = [tts("I am going to farm this dungeon again tonight with my guild, then we will try the raid.")]
    ok = [tts("OK Jarvis", rate) for rate in (-2, -1, 0, 1, 2)]
    m = wakeword.load_base_model()
    res = wakeword.train(m, clips + ok, neg, ["Hey Jarvis"] * len(clips) + ["Ok Jarvis"] * len(ok))
    assert res["per_phrase"]["Hey Jarvis"][0] >= 8 and res["per_phrase"]["Ok Jarvis"][1] == 5
    print("Ok Jarvis detected", res["per_phrase"]["Ok Jarvis"])
    assert res["false"] == 0
    det = wakeword.Detector(m, res["filter"], res["base_gate"], res["filter_threshold"])
    assert det.best_filter_score(tts("Hey Jarvis", 0)) >= res["filter_threshold"]


@windows
def test_whisper_pipeline_cpu(monkeypatch):
    """Same code path as the app, with the small 'tiny' model on the CPU."""
    from faster_whisper.utils import download_model
    from heusk.speech import components
    from heusk.speech.whisper import Transcriber
    mdir = Path(download_model("tiny"))
    monkeypatch.setattr(components, "model_dir", lambda: mdir)
    t = Transcriber()
    assert t.load("cpu") == "cpu"
    text, lang = t.transcribe(tts("Search the second quest on my screen."), ["quest", "wow forever"])
    assert lang == "en" and "quest" in text.lower()


def test_hallucination_filter():
    from heusk.speech.whisper import HALLUCINATIONS
    for t in ["Sous-titrage Société Radio-Canada", "Merci d'avoir regardé !", "Thanks for watching.", "Merci."]:
        assert HALLUCINATIONS.search(t)
    for t in ["cherche la 2e quête sur mon écran", "merci de chercher la quête", "search the last quest"]:
        assert not HALLUCINATIONS.search(t)


@windows
def test_wake_word_alone_is_not_a_command():
    """Silence after activation must end as 'timeout', never as a command."""
    from heusk.audio.vad import CommandEndpoint
    e = CommandEndpoint(start_timeout=3)
    res = None
    for _ in range(60):
        res = e.feed(np.zeros(1280, np.float32))
        if res:
            break
    assert res == "timeout" and e.speech_seconds == 0


def test_detector_keeps_listening_while_recording(monkeypatch):
    """Regression: the detector must get every chunk, also while a command is recorded."""
    import types
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    from heusk.audio import engine as E
    monkeypatch.setattr(E, "Vocabulary", lambda: types.SimpleNamespace())
    monkeypatch.setattr(E, "MicStream", lambda *a, **k: types.SimpleNamespace(running=True))
    seen = []
    det = types.SimpleNamespace(base_gate=0.1, filter_threshold=0.5, last=0.0,
                                process=lambda c: (seen.append(1), (0.0, 0.0, False))[1])
    st = types.SimpleNamespace(get=lambda s, k: {"start_timeout_s": 3.0, "sounds": False, "sound_volume": 15}.get(k))
    eng = E.VoiceEngine(st)
    eng.detector = det
    eng.activate("hotkey")
    for _ in range(5):
        eng._on_chunk(np.zeros(1280, np.int16))
    assert len(seen) == 5 and len(eng.recording) == 5


def test_wake_tail_is_skipped(monkeypatch):
    from heusk.audio import vad

    class FakeVAD:
        def __init__(self):
            self.queue = []

        def feed(self, a):
            out, self.queue = self.queue, []
            return out

    def run(probs):
        monkeypatch.setattr(vad, "StreamingVAD", FakeVAD)
        e = vad.CommandEndpoint(start_timeout=3)
        res = None
        for p in probs:
            e.vad.queue = [p]
            res = e.feed(np.zeros(1, np.float32))
            if res:
                break
        return res, e

    tail, sil, speech = [0.9] * 8, [0.0] * 10, [0.9] * 30  # 0.26 s "…vis", 0.32 s pause, ~1 s command
    res, e = run(tail + sil + speech + [0.0] * 40)
    assert res == "done" and e.trim > 0 and e.speech_seconds > 0.5        # tail skipped, command kept
    res, e = run(tail + [0.0] * 120)
    assert res == "timeout"                                               # only the tail: no command
    res, e = run([0.9] * 40 + [0.0] * 40)
    assert res == "done" and e.trim == 0                                  # one breath: tail is the command


def test_language_label():
    from heusk.speech.whisper import text_language
    assert text_language("Find me a guide for mining route level 300", "fr") == "en"
    assert text_language("Cherche la deuxième quête sur mon écran", "en") == "fr"
    assert text_language("Paladin AoE", "fr") == "fr"



def test_both_wake_phrases_are_removed_from_the_command():
    from heusk.audio.engine import WAKE_PREFIX
    for t in ("Hey Jarvis, cherche la 2e quête", "Ok Jarvis cherche la 2e quête", "Okay, Jarvis. cherche la 2e quête",
              "OK. Jarvis cherche la 2e quête", "Jarvis cherche la 2e quête"):
        assert WAKE_PREFIX.sub("", t).strip() == "cherche la 2e quête", t
