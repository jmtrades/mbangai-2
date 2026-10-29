"""Full builds (webinar / ads): deck files are real, file access is allow-listed, scarcity is scrubbed. No network: llm is not called."""
import importlib, json, os, sys, tempfile
from pathlib import Path

def _fb(tmp):
    os.environ["OPERATOR_DATA_DIR"] = tmp
    from operator_ai import full_build
    full_build.FILES = Path(tmp) / "deliverable_files"
    return full_build

def test_deck_files_pptx_and_html():
    with tempfile.TemporaryDirectory() as t:
        fb = _fb(t)
        slides = [{"beat": "Hook", "headline": f"Slide {i}", "body": ["a", "b"], "notes": f"say {i}"} for i in range(5)]
        out = fb.deck_files(slides, "Test webinar", "main_run1")
        assert out.get("pptx") == "deck.pptx" and out.get("html") == "deck.html"
        from pptx import Presentation
        p = Presentation(str(fb.file_path("main_run1", "deck.pptx")))
        assert len(p.slides) >= 5
        assert any("say 3" in s.notes_slide.notes_text_frame.text for s in p.slides if s.has_notes_slide)
        assert "Slide 4" in fb.file_path("main_run1", "deck.html").read_text()

def test_file_path_allowlist():
    with tempfile.TemporaryDirectory() as t:
        fb = _fb(t)
        for bad in ("../../operator.db", "secrets.env", "deck.pptx"):
            try: fb.file_path("../x", bad); assert False
            except KeyError: pass
        assert fb.ad_package("nope") == []

def test_scarcity_scrubbed():
    from operator_ai.mbang import _deurge
    assert "Limited" not in _deurge("Apply Now - Limited Spots")
    assert "left" not in _deurge("Book now. Only 5 spots left!")
    assert _deurge("Learn more about our limited-edition guide.") == "Learn more about our limited-edition guide."
