"""Local AI fallback, run in CI with the real llama.cpp CPU build and a tiny
model (same server, same JSON-schema request as the app)."""
import os
from pathlib import Path

import pytest

ENGINE, MODEL = os.environ.get("HEUSK_CI_LLAMA_DIR"), os.environ.get("HEUSK_CI_TINY_MODEL")
needs = pytest.mark.skipif(not (ENGINE and MODEL), reason="CI only: needs llama.cpp and a tiny model")


@needs
def test_llm_returns_schema_valid_command():
    from heusk.brain.command import INTENTS
    from heusk.brain.llm import LocalLLM
    server = next(Path(ENGINE).rglob("llama-server.exe"))
    llm = LocalLLM(2048, model=Path(MODEL), mmproj=Path("none"), server=server)
    try:
        assert llm.start(), "llama-server did not start"
        out = llm.raw("pourrais-tu me dénicher des infos sur le donjon de Rochenoire")
        assert out is not None and set(out) >= {"intent", "index", "query", "video"}
        assert out["intent"] in INTENTS + ("unknown",)
    finally:
        llm.stop()
    assert not llm.ready()
