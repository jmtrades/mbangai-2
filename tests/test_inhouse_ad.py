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


_CAPTURE_ERROR = "Page.screenshot: Protocol error (Page.captureScreenshot): Unable to capture screenshot"


def test_capture_retries_only_the_interrupted_ad(tmp_path, monkeypatch):
    """The first and third card must not be repeated when only the middle surface is busy."""
    from unittest.mock import MagicMock
    from playwright.sync_api import Error

    browser = MagicMock()
    pages = [MagicMock() for _ in range(3)]
    browser.new_page.side_effect = pages
    pages[1].screenshot.side_effect = [Error(_CAPTURE_ERROR), b"retry"]
    monkeypatch.setattr(ia, "_browser", lambda pw: browser)
    monkeypatch.setattr("playwright.sync_api.sync_playwright", MagicMock())
    copy = ia.default_copy("DEMO ceramics", "studio owners", "image ad")
    cards = [("editorial", "1:1", "a.png"), ("bold", "4:5", "b.png"), ("hook", "9:16", "c.png")]
    assert ia.render_images(copy, cards, tmp_path) == [tmp_path / n for _, _, n in cards]
    assert [pg.screenshot.call_count for pg in pages] == [1, 2, 1]
    first, again = pages[1].screenshot.call_args_list
    assert first == again
    assert again.kwargs["clip"] == {"x": 0, "y": 0, "width": 1080, "height": 1350}
    assert all(pg.close.call_count == 1 for pg in pages)
    browser.close.assert_called_once()


@pytest.mark.parametrize("reason, calls", [(_CAPTURE_ERROR, 3), ("Target page has been closed", 1),
                                             ("Invalid clip size", 1)])
def test_capture_preserves_failures_and_caps_attempts(reason, calls):
    from unittest.mock import Mock
    from playwright.sync_api import Error

    pg = Mock()
    pg.screenshot.side_effect = Error(reason)
    with pytest.raises(Error) as caught:
        ia._capture(pg, path="frame.jpg", type="jpeg", quality=92)
    assert str(caught.value) == reason
    assert pg.screenshot.call_count == calls
    assert pg.wait_for_timeout.call_count == calls - 1
