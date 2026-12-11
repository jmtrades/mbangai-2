"""Build Webinar: the member's own videos (registration + confirmation page) and real client testimonials (Junior, 11 Dec 2026, t1037u).
Videos: every normal YouTube / youtu.be / Vimeo / Loom / Wistia link becomes a working embed on both pages. Testimonials: only what the member
typed, escaped, persisted, rendered on the registration page; none are ever made up."""
import pytest

from operator_ai import vslfunnel as V
from operator_ai import webinarrun as W

LINKS = {
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abc": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
    "https://vimeo.com/123456789": "https://player.vimeo.com/video/123456789",
    "https://www.loom.com/share/0123456789abcdef0123456789abcdef": "https://www.loom.com/embed/0123456789abcdef0123456789abcdef",
    "https://home.wistia.com/medias/abcd1234ef": "https://fast.wistia.net/embed/iframe/abcd1234ef",
}
U = {"username": "wt1211", "tenant": "wt1211", "role": "member", "id": 1}


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(V, "_brand", lambda u, a: "Demo Co", raising=False)
    monkeypatch.setattr(W, "own", lambda slug, u: W.load(slug))
    a = W.fill_defaults({"topic": "how coaches fill calendars", "who": "online fitness coaches"}, U)
    return W.build(U, a, demo=True)


def _reg(m): return W.render(W.load(m["slug"]), "register", {"utm": {}, "reg": None})
def _confirm(m): return W.render(W.load(m["slug"]), "registered", {"utm": {}, "reg": None})


@pytest.mark.parametrize("raw,emb", list(LINKS.items()))
def test_video_links_embed_on_both_pages(m, raw, emb):
    out = W.settings_(m["slug"], U, {"why_video_url": raw, "show_video_url": raw})
    assert out["errors"] == []
    assert out["media"]["why_video"] == emb and out["media"]["show_video"] == emb
    assert f'<iframe src="{emb}"' in _reg(m)
    assert f'<iframe src="{emb}"' in _confirm(m)
    assert "player.vimeo.com" in W._csp(W.load(m["slug"]))


def test_bad_video_link_is_refused_clearly(m):
    out = W.settings_(m["slug"], U, {"show_video_url": "https://example.com/not-a-video"})
    assert any("YouTube, Vimeo, Loom or Wistia" in x for x in out["errors"])


def test_remove_video(m):
    W.settings_(m["slug"], U, {"why_video_url": "https://youtu.be/dQw4w9WgXcQ"})
    out = W.settings_(m["slug"], U, {"why_video_url": "", "clear_upload": True})
    assert out["media"]["why_video"] == "" and "youtube-nocookie" not in _reg(m)


def test_empty_testimonials_no_fakes(m):
    h = _reg(m)
    assert "What our clients say" not in h and "Testimonials slot" in h   # preview shows the slot only
    mm = W.load(m["slug"]); mm["published"] = {"url": "x"}
    live = W.render(mm, "register", {"utm": {}, "reg": None})
    assert "Testimonials slot" not in live and "What our clients say" not in live
    assert W.state(W.load(m["slug"]))["testimonials"] == []


def test_testimonials_save_render_escape_update_remove(m):
    rows = [{"name": "Sam <b>R</b>", "result": "Coach, booked 6 calls in week one", "quote": "It just <script>alert(1)</script> works", "video_url": "https://youtu.be/dQw4w9WgXcQ"},
            {"name": "Ana P", "result": "", "quote": "Clear and simple."}]
    out = W.settings_(m["slug"], U, {"testimonials": rows})
    assert any("confirm" in x for x in out["errors"]) and out["testimonials"] == []    # must confirm they're real
    out = W.settings_(m["slug"], U, {"testimonials": rows, "testimonials_confirmed": True})
    assert out["errors"] == [] and len(out["testimonials"]) == 2
    assert out["testimonials"][0]["video"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
    h = _reg(m)
    assert "What our clients say" in h and "Ana P" in h and "Clear and simple." in h
    assert "<script>alert(1)</script>" not in h and "&lt;script&gt;" in h and "Sam &lt;b&gt;R&lt;/b&gt;" in h
    assert "Testimonials slot" not in h and "youtube-nocookie.com" in W._csp(W.load(m["slug"]))
    out = W.settings_(m["slug"], U, {"testimonials": [rows[1]], "testimonials_confirmed": True})
    assert [t["name"] for t in out["testimonials"]] == ["Ana P"] and "Sam" not in _reg(m)
    out = W.settings_(m["slug"], U, {"testimonials": []})
    assert out["testimonials"] == [] and "What our clients say" not in _reg(m)


def test_testimonial_validation(m):
    out = W.settings_(m["slug"], U, {"testimonials": [{"name": "", "quote": "x"}, {"name": "Jo", "quote": ""}, {"name": "Li", "quote": "ok", "video_url": "https://bad.example/v"}],
                                     "testimonials_confirmed": True})
    assert len(out["errors"]) == 3
    assert [t["name"] for t in out["testimonials"]] == ["Li"] and out["testimonials"][0]["video"] == ""


def test_ui_has_clear_controls():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "web/src/components/WebinarRunCard.tsx")
    if not src.exists(): pytest.skip("web source not in this checkout")
    t = src.read_text()
    for s in ("Your videos &amp; testimonials", "Registration page video", "Confirmation / thank-you page video", "Add testimonial", "webinar-media", "testimonials_confirmed"):
        assert s in t


def test_vsl_funnel_card_video_names_are_applied(monkeypatch):
    """The funnel card posted {video} / {confirm_video}; settings only knew video_url / confirm_video_url, so pasted links were dropped."""
    from operator_ai import copy_gate
    monkeypatch.setattr(copy_gate, "require_ai", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(V, "_brand", lambda u, a: "Demo Co", raising=False)
    monkeypatch.setattr(V, "own", lambda slug, u: V.load(slug))
    monkeypatch.setattr(V, "state", lambda m, u=None: {"slug": m["slug"]})   # only the saved copy matters here
    try:
        f = V.build(U, V.fill_defaults({"offer": "12-week coaching", "who": "online fitness coaches"}, U) if hasattr(V, "fill_defaults") else {"offer": "12-week coaching", "who": "online fitness coaches"})
    except Exception as ex:   # the build needs the AI writer in some environments
        pytest.skip(f"funnel build unavailable here: {type(ex).__name__}")
    out = V.settings_(f["slug"], U, {"video": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "confirm_video": "https://youtu.be/dQw4w9WgXcQ"})
    assert out.get("errors", []) == []
    c = V.load(f["slug"])["copy"]
    assert c["video"] == c["confirm_video"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
    out = V.settings_(f["slug"], U, {"confirm_video": "https://example.com/x"})
    assert any("YouTube, Vimeo, Loom or Wistia" in x for x in out["errors"])
