"""Windows OCR (CI runner): the wrapper on rendered text, then the real reference
capture of the quest tracker if the French OCR language is installed."""
import json
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows OCR only")
FIX = Path(__file__).with_name("fixtures")


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_ocr_wrapper_on_rendered_text():
    _app()
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from heusk.actions import capture, ocr
    img = QImage(900, 120, QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setFont(QFont("Segoe UI", 28))
    p.setPen(QColor("black"))
    p.drawText(20, 70, "Search the second quest on my screen")
    p.end()
    data, w, h = capture.to_bgra(img)
    lang = "en-US" if "en-US" in ocr.languages() else ocr.languages()[0]
    lines = ocr.recognize(data, w, h, lang)
    assert "second quest" in " ".join(l["text"] for l in lines).lower()


def test_reference_tracker_capture():
    from heusk.actions import capture, ocr, tracker
    if "fr-FR" not in ocr.languages():
        pytest.skip(f"French OCR not installed on this runner ({ocr.languages()})")
    _app()
    from PySide6.QtGui import QImage
    img = QImage(str(FIX / "tracker_reference.jpg")).copy(1459, 215, 226, 501)
    terms = json.loads((Path(__file__).resolve().parent.parent / "heusk/data/vocab_wow.json").read_text("utf-8"))["terms"]
    zones, raw = [], []
    for enhance in (True, False):
        data, w, h = capture.to_bgra(img, 2.0, enhance)
        lines = ocr.recognize(data, w, h, "fr-FR")
        raw.append([(l["text"], int(l["x"])) for l in lines])
        zones = tracker.parse(lines, terms, terms)
        if len(tracker.all_quests(zones)) >= 6:
            break
    seen = str({z.name: [q.title for q in z.quests] for z in zones}) + " OCR: " + str(raw)
    assert len(tracker.all_quests(zones)) >= 6, seen
    assert "chantillon de Limon" in tracker.pick(zones, 2, None)[0].title, seen
    assert any("Fossoyeuse" in z.name for z in zones), seen
