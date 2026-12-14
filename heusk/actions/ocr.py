"""Windows' built-in offline OCR (Windows.Media.Ocr), French and English.
Images are given as raw BGRA bytes in RAM; nothing is written to disk."""
import asyncio
import logging

log = logging.getLogger("heusk.ocr")


def languages() -> list[str]:
    try:
        from winrt.windows.media.ocr import OcrEngine
        return [l.language_tag for l in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def recognize(bgra: bytes, width: int, height: int, language: str = "fr-FR") -> list[dict]:
    """Returns lines: {'text', 'x', 'y', 'w', 'h'} in image pixels, top to bottom."""
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_language(Language(language))
    if engine is None:
        engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError("Windows OCR is not available (no OCR language installed)")
    dw = DataWriter()
    dw.write_bytes(bgra)
    bmp = SoftwareBitmap.create_copy_from_buffer(dw.detach_buffer(), BitmapPixelFormat.BGRA8, width, height,
                                                 BitmapAlphaMode.PREMULTIPLIED)

    async def run():
        return await engine.recognize_async(bmp)

    res = asyncio.run(run())
    lines = []
    for line in res.lines:
        rects = [w.bounding_rect for w in line.words]
        if not rects:
            continue
        x0, y0 = min(r.x for r in rects), min(r.y for r in rects)
        x1, y1 = max(r.x + r.width for r in rects), max(r.y + r.height for r in rects)
        lines.append({"text": line.text, "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0})
    lines.sort(key=lambda l: (round(l["y"] / 4), l["x"]))
    return lines
