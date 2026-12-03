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

def test_carousel_slides_are_distinct():
    """Live check 3 Dec 2026: a 7-slide carousel rendered 5 identical mid cards because only `headline` changed
    and the callout layout paints `pain`. Each slide must now carry a unique hook the layout will actually show."""
    c = ia.default_copy("Walkthrough Test Co webinar", "business owners")
    c["pain"] = "Stuck without a clear testing plan?"
    slides = ia.carousel_slides(c)
    assert 3 <= len(slides) <= 7
    hooks = [(s.get("pain") or s.get("headline") or "") for s in slides]
    assert len(set(hooks)) == len(hooks), hooks
    assert hooks[0] == c["pain"] or hooks[0] == c["headline"]
    # mid-cards are the points, not a repeat of the cover hook
    for s in slides[1:-1]:
        assert s.get("pain") and s["pain"] != c["pain"]
        assert s.get("old_way") == []
    assert (slides[-1].get("pain") or slides[-1].get("headline")) == (c.get("cta") or c.get("headline"))
    assert slides[-1].get("bullets") == c["bullets"]
    # the cover keeps the "new way" bullets (previously cleared, leaving an empty panel)
    assert slides[0].get("bullets") == c["bullets"]


@pytest.mark.skipif(not os.path.exists(ia.CHROME), reason="needs chrome")
def test_carousel_pngs_are_distinct(tmp_path, monkeypatch):
    from operator_ai import creatives as C
    monkeypatch.setattr(C, "FILES", tmp_path)
    c = ia.default_copy("Walkthrough Test Co webinar", "business owners")
    c["pain"] = "Stuck without a clear testing plan?"
    out = ia._make_carousel(c, "testcar-distinct", "1:1", ia.D.DEFAULT)
    paths = [tmp_path / out["file"]] + [tmp_path / v["file"] for v in out["variants"]]
    assert len(paths) >= 3
    hashes = [(p.read_bytes() if p.exists() else b"") for p in paths]
    assert all(h.startswith(b"\x89PNG") for h in hashes)
    assert len(set(hashes)) == len(hashes), "carousel slides must not be identical PNGs"
