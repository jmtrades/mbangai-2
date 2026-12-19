"""Perfection round (16 Dec 2026), section 5: the owner's design gallery, the phone jump button and the editorial hero on phones.

  * the gallery routes are for the platform owner only: signed out 401, any other role 403, a member workspace cannot reach them;
  * the file route serves only the gallery's own PNGs (no path tricks);
  * problems() names each failed measurement in plain words, and the first-screen button rule applies to pages with one main action;
  * a page whose form sits under the headline on a phone gets a jump button with the form button's own words; a page without a
    form in the hero is left byte for byte as it was;
  * the editorial hero's two columns are a laptop layout only (on a phone they squeezed the headline and the form);
  * built in a real browser, the gallery passes every check for the five DEMO businesses.
Browser tests use the machine's Chrome and skip when there is none. All data is fictional and marked DEMO."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import config
from operator_ai import design_gallery as G
from operator_ai import design_system as DS
from operator_ai import design_variety as DV
from operator_ai import funnel_design as FD
from operator_ai import sites
from tests.test_parity_v3 import client


def _has_browser():
    try:
        import playwright.sync_api  # noqa: F401
        from operator_ai.chrome_bin import path
        p = path()
        return bool(p) and Path(p).exists()
    except Exception:
        return False


browser = pytest.mark.skipif(not _has_browser(), reason="no Chrome on this machine")


def _page(p, page="register", **lock):
    t = DS.generate(p, p["business_name"], lock=lock)
    c = {**sites._rules_copy("webinar", "", p, None, ""), "brand": p["business_name"], "accent": t["accent"]}
    return sites.render("webinar", page, c, lambda x: f"/{x}"), t


# ------------------------------------------------------------------ routes: owner only
def test_gallery_routes_need_a_sign_in():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    for url in ("/api/owner/design-gallery", "/api/owner/design-gallery/page", "/api/owner/design-gallery/file/register-demo-fitness-390.png"):
        assert c.get(url).status_code == 401, url
    assert c.post("/api/owner/design-gallery/build").status_code == 401


@pytest.mark.parametrize("role", ["coach", "student"])
def test_gallery_routes_refuse_every_role_but_the_owner(role):
    c = client(role)
    assert c.get("/api/owner/design-gallery").status_code == 403
    assert c.get("/api/owner/design-gallery/page").status_code == 403
    assert c.post("/api/owner/design-gallery/build").status_code == 403


def test_a_member_workspace_cannot_reach_the_gallery():
    from operator_ai.app import client_path_ok
    for path in ("/api/owner/design-gallery", "/api/owner/design-gallery/build", "/api/owner/design-gallery/page", "/api/owner/design-gallery/file/x.png"):
        assert client_path_ok(path) is False, path


def test_the_owner_sees_not_built_then_the_saved_summary(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = client("owner")
    r = c.get("/api/owner/design-gallery")
    assert r.status_code == 200 and r.json()["built"] is False and r.json()["building"] is False
    assert "Not built yet" in c.get("/api/owner/design-gallery/page").text
    res = {"built": True, "at": 1765843200, "max": 0.5, "pictures": True, "ok": True, "profiles": [], "pages": []}
    (G.root() / "gallery.json").write_text(json.dumps(res), encoding="utf-8")
    assert c.get("/api/owner/design-gallery").json()["built"] is True
    page = c.get("/api/owner/design-gallery/page")
    assert page.status_code == 200 and "Design gallery" in page.text and page.headers["cache-control"] == "no-store"


def test_the_file_route_serves_only_the_gallery_pngs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    c = client("owner")
    (G.root() / "register-demo-fitness-390.png").write_bytes(b"\x89PNG\r\n\x1a\nDEMO")
    (G.root() / "gallery.json").write_text("{}", encoding="utf-8")
    (tmp_path / "secret.png").write_bytes(b"no")
    ok = c.get("/api/owner/design-gallery/file/register-demo-fitness-390.png")
    assert ok.status_code == 200 and ok.content.endswith(b"DEMO") and ok.headers["content-type"] == "image/png"
    for bad in ("gallery.json", "..%2Fsecret.png", "%2e%2e%2fsecret.png", "missing.png", "REGISTER.png", "a.png.html", ".png"):
        assert c.get(f"/api/owner/design-gallery/file/{bad}").status_code == 404, bad


# ------------------------------------------------------------------ measurements in plain words
def _m(**phone):
    base = {"hscroll": False, "lowcontrast": [], "cta_top": 400, "h1_share": 0.9}
    return {"widths": {"1440": dict(base), "768": dict(base), "390": {**base, **phone}}, "bytes": 90_000}


def test_problems_is_empty_for_a_page_that_passes():
    assert G.problems(_m(), "register") == []


def test_problems_names_each_failed_measurement():
    assert G.problems(_m(hscroll=True), "register") == ["scrolls sideways at 390px"]
    assert G.problems(_m(lowcontrast=[{"t": "x", "c": "2.1"}]), "register") == ["1 low-contrast text at 390px"]
    assert G.problems(_m(h1_share=0.41), "register") == ["headline squeezed into a narrow column on a phone"]
    assert G.problems(_m(cta_top=1040), "register") == ["no button on the first phone screen"]
    heavy = _m(); heavy["bytes"] = G.MAX_BYTES + 1
    assert G.problems(heavy, "register") == [f"page weighs {(G.MAX_BYTES + 1) // 1000} KB"]


def test_the_first_screen_button_rule_is_for_pages_with_one_main_action():
    assert G.problems(_m(cta_top=1040), "confirm") == []          # a thank-you page has no action to put first
    assert {"register", "optin", "apply", "order", "watch"} <= G.ACTION_PAGES


def test_the_gallery_page_escapes_names_and_marks_a_failing_pair():
    res = {"built": True, "at": 0, "max": 0.5, "pictures": True, "ok": False,
           "profiles": [{"username": "demo-x", "business": "DEMO <b>Co</b>", "niche": "n", "accent": "#112233", "paper": "#ffffff", "mode": "light", "fonts": "f",
                         "hero": "h", "backdrop": "b", "order": "o", "button": "c", "aa": True}],
           "pages": [{"kind": "webinar", "page": "register", "ok": False, "worst": {"score": 0.61},
                      "pairs": [{"a": "demo-x", "b": "demo-y", "score": 0.61, "parts": {"picture": 0.7, "palette": 0.5, "type": 0.3, "layout": None, "copy": 0.6}}],
                      "members": {"demo-x": {"widths": {}, "bytes": 90000, "shots": ["register-demo-x-390.png"], "problems": ["scrolls sideways at 390px"]}}}]}
    h = G.page_html(res)
    assert "DEMO &lt;b&gt;Co&lt;/b&gt;" in h and "<b>Co</b>" not in h
    assert 'class="bad">0.610' in h and "not measured" in h and "scrolls sideways at 390px" in h and "Some checks fail" in h
    assert 'alt="DEMO &lt;b&gt;Co&lt;/b&gt;, register page at 390 pixels wide"' in h and 'loading="lazy"' in h


def test_page_weight_counts_the_html_and_the_font_files_it_names():
    h, t = _page(DV.DEMO_PROFILES[0]); h = FD.apply(h, t)
    fonts = set(re.findall(r"/fx/fonts/([a-z0-9]+)\.woff2", h))
    assert fonts and G._weight(h) > len(h.encode("utf-8")) and G._weight(h) < G.MAX_BYTES


# ------------------------------------------------------------------ the phone jump button
def test_a_register_page_gets_a_jump_button_with_the_form_buttons_words():
    raw, t = _page(DV.DEMO_PROFILES[0])
    h = FD.jump_button(raw)
    words = re.search(r'<button class="btn" type="submit">(.*?)</button>', raw).group(1)
    assert f'<a class="btn jump" href="#form">{words}</a>' in h and '<form class="card" id="form"' in h
    assert h.index('class="btn jump"') < h.index("<form") and h.index('class="sub"') < h.index('class="btn jump"')
    assert h.count('class="btn jump"') == 1 and FD.jump_button(h) == h          # once only, however often it runs
    assert h.replace(f'<a class="btn jump" href="#form">{words}</a>', "").replace(' id="form"', "", 1) == raw     # nothing else changed


def test_a_page_without_a_form_in_the_hero_is_left_as_it_was():
    raw, _ = _page(DV.DEMO_PROFILES[0], "confirm")
    assert FD.jump_button(raw) == raw
    assert FD.jump_button("<html><body><p>plain</p></body></html>") == "<html><body><p>plain</p></body></html>"


def test_the_jump_button_is_hidden_on_a_laptop_and_shown_on_a_phone():
    _, t = _page(DV.DEMO_PROFILES[0])
    css = FD.css(t)
    assert ".btn.jump{display:none}" in css and "@media(max-width:860px){.btn.jump{display:block;margin-top:18px}}" in css
    assert "form.card{scroll-margin-top:84px}" in css          # the sticky bar does not cover the form after the jump


def test_apply_adds_the_jump_button():
    raw, t = _page(DV.DEMO_PROFILES[1])
    assert 'class="btn jump"' in FD.apply(raw, t) and 'class="btn jump"' not in raw


# ------------------------------------------------------------------ the editorial hero on phones
def test_the_editorial_two_columns_are_inside_a_laptop_only_rule():
    _, t = _page(DV.DEMO_PROFILES[3], hero="editorial")
    css = FD.css(t)
    rule = "body.v-editorial .hero .grid,body.v-editorial .hero2 .grid{grid-template-columns:1.4fr .6fr;gap:64px}"
    assert "@media(min-width:861px){" + rule + "}" in css
    assert css.count(rule) == 1


def test_no_hero_sets_grid_columns_outside_a_laptop_rule_except_single_column():
    for hero in DS.HEROES:
        _, t = _page(DV.DEMO_PROFILES[0], hero=hero)
        css = re.sub(r"@font-face\{[^}]*\}", "", FD.css(t))
        phone = re.sub(r"@media\(min-width:\d+px\)\{(?:[^{}]*\{[^{}]*\})*\}", "", css)       # what applies at every width
        for cols in re.findall(r"grid-template-columns:([^;}]+)", phone):
            assert cols.strip() == "1fr", (hero, cols)


# ------------------------------------------------------------------ rendered
@browser
def test_the_built_gallery_passes_every_check(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    res = G.build(profiles=DV.DEMO_PROFILES)
    assert res["pictures"] is True and len(res["profiles"]) == 5 and all(p["aa"] for p in res["profiles"])
    for pg in res["pages"]:
        assert pg["ok"], (pg["page"], pg["worst"])
        for u, m in pg["members"].items():
            assert m["problems"] == [], (pg["page"], u, m["problems"])
            assert set(m["widths"]) == {"1440", "768", "390", "320"} and len(m["shots"]) == 2
            assert all((G.root() / s).stat().st_size > 5000 for s in m["shots"])
    assert res["ok"] is True
    assert (G.root() / "index.html").exists() and G.load()["ok"] is True
    assert not list(G.root().glob("*.html")) == [] and [f.name for f in G.root().glob("*.html")] == ["index.html"]     # working copies are removed


@browser
@pytest.mark.parametrize("hero", sorted(DS.HEROES))
def test_every_hero_gives_the_headline_the_width_of_a_phone(hero, tmp_path):
    raw, t = _page(DV.DEMO_PROFILES[3], hero=hero)
    m = G.measure({f"h-{hero}": FD.apply(raw, t)}, tmp_path)[f"h-{hero}"]
    assert m["widths"]["390"]["h1_share"] >= 0.7, (hero, m["widths"]["390"])
    assert G.problems(m, "register") == [], (hero, G.problems(m, "register"))


def test_gallery_does_not_hide_a_repeated_look_behind_a_weighted_average():
    parts = dict(picture=0.25, layout=0.25, copy=0.25)
    assert G.pair_ok(dict(score=0.3, parts=parts))
    for name in parts:
        for value in (0.5, 0.91, None):
            assert not G.pair_ok(dict(score=0.3, parts={**parts, name: value}))


@browser
def test_owner_gallery_measures_six_distinct_offers(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    result = G.build()
    assert {("vsl", "watch"), ("vsl", "apply"), ("webinar", "register"), ("webinar", "confirm")} <= {
        (page["kind"], page["page"]) for page in result["pages"]
    }
    assert result["pictures"] and len(result["profiles"]) == 6
    assert all(p["aa"] and p["business"].startswith("DEMO ") for p in result["profiles"])
    assert len({p["niche"] for p in result["profiles"]}) == 6
    for page in result["pages"]:
        assert len(page["members"]) == 6 and len(page["pairs"]) == 15
        for pair in page["pairs"]:
            assert pair["score"] < .5, pair
            for part in ("picture", "layout", "copy"):
                assert pair["parts"][part] is not None and pair["parts"][part] < .5, pair
        for member in page["members"].values():
            assert set(member["widths"]) == {"1440", "768", "390", "320"}
            assert member["problems"] == []
            for metrics in member["widths"].values():
                assert not metrics["small_taps"], (page["page"], metrics)
                assert metrics["min_body_px"] >= 15.5, (page["page"], metrics)
        assert page["ok"]
    assert result["ok"]


def test_application_questions_follow_public_offer_and_do_not_replace_saved_copy():
    from operator_ai import sites
    from operator_ai.application_brief import application

    def build(p):
        return sites._rules_copy("vsl", "", p, None, p["headline"])

    profiles = G.PROFILES
    briefs = [build(p) for p in profiles]
    assert len({tuple(b["questions"]) for b in briefs}) == len(profiles)
    assert all(len(b["questions"]) == 4 and len(set(b["questions"])) == 4 for b in briefs)
    assert "equipment" in " ".join(briefs[0]["questions"])
    assert "time" in " ".join(briefs[0]["questions"])
    custom = application("ceramics", "DEMO Winter Kiln", "potters", "improve glazing", "a firing log")
    assert "Winter Kiln" in custom["questions"][0] and "firing log" in custom["questions"][2]
    assert "DEMO" not in str(custom)
    private = application("fitness", "Private name $500", "", "earn 200%", "name@example.test")
    assert not any(x in str(private) for x in ("Private name", "200%", "example.test"))
    saved = {**briefs[0], "questions": ["When can you attend in person?"], "apply_head": "Pick your workshop"}
    h = sites.render("vsl", "apply", saved, lambda x: "/" + x)
    assert "When can you attend in person?" in h and "Pick your workshop" in h
    assert "equipment" not in h
    watches = DV.demo_pages("vsl", "watch", profiles=profiles)
    assert all("plays here" not in h and "Paste the video link" not in h for h in watches.values())


def test_touch_target_checks_and_saved_design_compatibility():
    assert G.problems(_m(small_taps=["Apply"]), "watch") == [
        "1 control below 44px at 390px"
    ]
    assert G.problems(_m(small_taps=["FAQ", "Apply"]), "register") == [
        "2 controls below 44px at 390px"
    ]
    raw, tokens = _page(DV.DEMO_PROFILES[0])
    saved = {k: v for k, v in tokens.items() if k != "touch_targets"}
    old_html = FD.apply(raw, saved)
    new_html = FD.apply(raw, tokens)
    for selector in ("details>summary{min-height:44px", ".workshop .work-label{font-size:16px"):
        assert selector in new_html
        assert selector not in old_html
    assert "touch_targets" not in saved
    assert FD.apply(raw, saved) == old_html
