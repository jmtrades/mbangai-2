"""In-house ad fallback: a deterministic template renderer (real fonts, headless Chrome), not an AI model.
It only runs when Higgsfield can't (no credits, daily cap, no key, failed) and is always labelled as made in-house."""
import os, struct, tempfile
import pytest
from operator_ai import inhouse_ad as ia

def test_clean_strips_claims_names_and_swearing():
    assert ia.clean("Make £10k/month guaranteed") == "Make"
    assert "MBang" not in ia.clean("MBang's method for dads")
    assert ia.clean("No gym. No bullshit") == "No gym"
    assert "only 3 spots" not in ia.clean("Join now, only 3 spots left").lower()

def test_default_copy_shape():
    c = ia.default_copy("12-week coaching", "busy dads", "image ad")
    for k in ("headline", "sub", "cta", "offer", "bullets", "hook_lines", "vo"):
        assert c.get(k), k
    assert len(c["bullets"]) == 3

@pytest.mark.skipif(not os.path.exists(ia.CHROME), reason="needs chrome")
def test_render_three_sizes():
    c = ia.default_copy("12-week coaching", "busy dads", "image ad")
    d = tempfile.mkdtemp()
    ia.render_images(c, [("editorial", "1:1", "a.png"), ("bold", "4:5", "b.png"), ("hook", "9:16", "c.png")], d)
    for n, (w, h) in (("a.png", (1080, 1080)), ("b.png", (1080, 1350)), ("c.png", (1080, 1920))):
        b = open(os.path.join(d, n), "rb").read(32)
        assert b[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", b[16:24]) == (w, h)
