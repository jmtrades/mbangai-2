"""P6 step 3: generation truth rules (acceptance #5-#8) and the proof vault (F5.8). LLM is off in tests (fallback copy);
one test feeds hostile LLM output through the scrubber."""
import os, re
from urllib.parse import unquote
import pytest
from operator_ai import profile_funnel as PF
from operator_ai.funnel_engine import teardown as T, blueprint as B, generate as G, sections as S
from operator_ai.funnel_engine import htmltree

FIX = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "refs", "r001")


def _read(n):
    with open(os.path.join(FIX, n), encoding="utf-8") as f: return f.read()


@pytest.fixture(scope="module")
def td():
    return T.teardown([{"role": "register", "html": _read("register.html")}, {"role": "confirm", "html": _read("thanks.html")}], "R-001")


INTAKE = {"niche": "business coaching for agency owners", "audience": "agency owners", "outcome": "fill their calendar with qualified calls",
          "mechanism": "the Clear Pipeline Plan", "brand": "Brightpath", "host_name": "Sam Carter", "brand_colour": "#0f766e",
          "event": {"start": "2026-12-03T19:00", "tz": "Europe/London", "tz2": "America/New_York", "minutes": 60, "replay": "none", "title": "Clear Pipeline live"}}


def _proof(n):
    out = []
    for i in range(n):
        it = PF.vault_item({"kind": "screenshot", "file": f"/u/p{i}.png", "caption": f"Client pipeline in week {i + 2}"})
        assert PF.vault_verify(it, "member", True)[0]
        out.append(it)
    return out


def _gen(td, intake=INTAKE, proof=()):
    bp = B.build(td, intake=intake, tenant_id="t1", proof_items=list(proof))
    return bp, G.build(bp, intake, member={"proof": list(proof)}, use_llm=False)


def _seq(html):
    return T.sequence(T.page(html, "register"))


def test_sequence_ctas_and_form_follow_reference(td):
    bp, out = _gen(td, proof=_proof(3))
    reg = out["pages"]["register"]
    seq = _seq(reg)
    assert seq == ["hero", "learn", "host", "proof_dashboard", "proof_wall", "challenge_close", "final_cta", "disclaimer"]
    p = T.page(reg, "register")
    assert 3 <= p["cta_total"] <= 5
    assert p["form"]["two_step_modal"] and {"first", "last", "email", "phone_cc"} <= set(p["form"]["fields"])


def test_countdown_targets_real_event_in_two_zones(td):
    bp, out = _gen(td)
    reg = out["pages"]["register"]
    assert 'data-deadline="2026-12-03T19:00:00Z"' in reg          # 7pm London in December = 19:00 UTC
    assert "Thursday 3 December · 7:00pm GMT / 2:00pm EST" in reg
    assert 'data-evergreen' not in reg


def test_thank_you_calendar_links_resolve_to_start(td):
    bp, out = _gen(td)
    conf = out["pages"]["confirm"]
    g = re.search(r'href="(https://calendar\.google\.com[^"]+)"', conf).group(1)
    assert "dates=20261203T190000Z/20261203T200000Z" in g
    o = re.search(r'href="(https://outlook\.live\.com[^"]+)"', conf).group(1)
    assert "startdt=2026-12-03T19:00:00Z" in o.replace("&amp;", "&")
    ics = unquote(re.search(r'href="data:text/calendar;charset=utf-8,([^"]+)"', conf).group(1))
    assert "DTSTART:20261203T190000Z" in ics and "DTEND:20261203T200000Z" in ics
    assert "DTSTART:20261203T190000Z" in out["ics"]
    seq = T.sequence(T.page(conf, "confirm"))
    assert seq[:3] == ["progress", "countdown", "steps"] and "survey" in seq and seq[-1] == "disclaimer"
    assert "<iframe" not in conf                                   # confirmation video hidden until supplied


def test_no_proof_means_no_proof_section_and_a_todo(td):
    bp, out = _gen(td, proof=[])
    reg = out["pages"]["register"]
    assert "data-proof" not in reg and "proof_dashboard" not in _seq(reg) and "proof_wall" not in _seq(reg)
    assert "proof_placeholder" not in reg.lower() and "coming soon" not in reg.lower()
    assert "Add 3 real results to unlock the proof wall." in out["todos"]


def test_three_verified_items_show_exactly_three(td):
    proof = _proof(3)
    unverified = PF.vault_item({"kind": "screenshot", "file": "/u/x.png", "caption": "not ticked"})
    bp, out = _gen(td, proof=proof + [unverified])
    reg = out["pages"]["register"]
    shown = set(re.findall(r'data-proof="([^"]+)"', reg))
    assert shown == {p["id"] for p in proof}


def test_every_number_traces_to_a_source(td):
    proof = _proof(3)
    bp, out = _gen(td, intake={**INTAKE, "timeframe": "90 days"}, proof=proof)
    for role, html in out["pages"].items():
        for n in G.page_numbers(html):
            assert n in out["numbers"], f"{role}: figure {n} has no source"
    assert out["numbers"]["90"] == "profile:timeframe" and out["numbers"]["19"] if "19" in out["numbers"] else True


def test_member_typed_unlicensed_figure_is_dropped(td):
    intake = {**INTAKE, "learn_points": ["How we made £250k last year", "The weekly review that keeps the pipeline full"], "bio": "Sam has helped 400 clients. Sam runs Brightpath."}
    bp, out = _gen(td, intake=intake)
    reg = out["pages"]["register"]
    nums = G.page_numbers(reg)
    assert "250" not in nums and "400" not in nums and "250k" not in reg
    assert "weekly review that keeps the pipeline full" in reg and "Sam runs Brightpath." in reg


def test_scrub_blocks_hostile_llm_copy():
    allowed = {"60": "event"}
    member = {"proof": []}
    bad = ("Join 5,000 students. Only 3 seats left! Guaranteed results or your money back. Our clients love us. "
           "It takes 60 minutes. Learn the plan.")
    assert G.scrub(bad, allowed, member) == "It takes 60 minutes. Learn the plan."


def test_replay_text_matches_setting(td):
    for setting, phrase in (("none", "There is no replay."), ("24h", "24 hours"), ("available", "A replay is sent")):
        intake = {**INTAKE, "event": {**INTAKE["event"], "replay": setting}}
        bp, out = _gen(td, intake=intake)
        assert phrase in out["pages"]["register"]


def test_conversion_fires_only_after_server_success(td):
    bp, out = _gen(td, intake={**INTAKE, "meta_pixel_id": "123456789012"})
    reg, conf = out["pages"]["register"], out["pages"]["confirm"]
    assert "fbq('track','PageView')" in reg and "fbq('track','PageView')" in conf
    assert "CompleteRegistration" not in conf and "'Lead'" not in conf
    i = reg.index("fbq('track','Lead')")
    assert reg.rfind("x.j.ok", 0, i) != -1 and i - reg.rfind("x.j.ok", 0, i) < 40


def test_no_ai_footer_or_nav_by_default(td, monkeypatch):
    monkeypatch.delenv("OPERATOR_SITE_AI_FOOTER", raising=False)
    bp, out = _gen(td)
    reg = out["pages"]["register"]
    assert "Page drafted with AI" not in reg and "<nav" not in reg and 'name="generator"' in reg
    monkeypatch.setenv("OPERATOR_SITE_AI_FOOTER", "1")
    assert "Page drafted with AI" in G.build(bp, INTAKE, use_llm=False)["pages"]["register"]


def test_demo_label(td):
    bp, out = _gen(td, intake={**INTAKE, "demo": True})
    assert "DEMO" in out["pages"]["register"] and out["demo"] is True


def test_every_section_type_has_three_distinct_variants():
    ctx = {"countdown_target": "2026-12-03T19:00:00Z", "proof_items": [{"id": "a", "file": "/a.png", "caption": "x"}], "photos": ["/p.jpg"],
           "calendar": {"google": "https://g"}, "video_url": "https://v", "guarantee": "real", "offer_items": ["x"],
           "authority": {"src": "/press.png", "caption": "Press"}}
    copy = {"h2": "Heading", "h1_pre": "A", "h1_em": "B", "bullets": ["one", "two", "three"], "bio": ["b"], "body": ["b"], "cta": "Go",
            "items": [{"h": "x", "p": "y"}], "questions": ["q"], "for": ["a"], "not_for": ["b"], "steps": [("a", "b")], "lines": ["l"]}
    for t in S.RENDER:
        if t in ("disclaimer", "guarantee", "video", "countdown", "authority", "survey", "offer", "progress", "content"): continue
        outs = {S.render({"type": t, "variant": v}, copy if t != "faq" else {**copy, "items": [("q", "a")]}, ctx) for v in range(3)}
        assert len(outs) == 3, t


def test_css_keeps_structure_tokens(td):
    bp, out = _gen(td)
    reg = out["pages"]["register"]
    assert "font-weight:800" in reg and "letter-spacing:-0.025em" in reg and "--w:1100px" in reg and "prefers-reduced-motion" in reg
    assert "background-clip:text" in reg or bp["emphasis"] == "chrome-underline"


# ---- proof vault ----

def test_vault_verify_rules():
    it = PF.vault_item({"kind": "screenshot", "caption": "dashboard"})
    assert PF.vault_verify(it, "m", True) == (False, "Add the screenshot, video or link that shows this is real.")
    it = PF.vault_item({"kind": "screenshot", "file": "/a.png", "caption": "£4,200 in sales"})
    assert PF.vault_verify(it, "m", False)[0] is False and it["verified"] is False
    assert PF.vault_verify(it, "m", True)[0] and it["results_vary"]
    q = PF.vault_item({"kind": "quote", "url": "https://example.com/review", "caption": "Great"})
    assert PF.vault_verify(q, "m", True)[0] is False
    q2 = PF.vault_item({"kind": "quote", "url": "https://example.com/review", "caption": "Great", "subject_consent": True})
    assert PF.vault_verify(q2, "m", True)[0]
    with pytest.raises(ValueError): PF.vault_item({"kind": "fake"})
    with pytest.raises(ValueError): PF.vault_item({"kind": "screenshot", "url": "javascript:alert(1)"})


def test_results_vary_caption_rendered(td):
    it = PF.vault_item({"kind": "metric", "file": "/m.png", "caption": "£4,200 in sales"}); PF.vault_verify(it, "m", True)
    bp, out = _gen(td, proof=[it])
    reg = out["pages"]["register"]
    assert "Results vary." in reg and "4200" in out["numbers"]
