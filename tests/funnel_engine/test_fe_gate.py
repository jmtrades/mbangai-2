"""P6 step 4: quality gate (F5.9) and engine loop. Acceptance #2, #12, #13, #15 and parts of #9 (rubric plumbing)."""
import io, os
import pytest
from operator_ai import profile_funnel as PF
from operator_ai.funnel_engine import teardown as T, blueprint as B, generate as G, gate as Q, engine as EN, discovery

FIX = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "refs", "r001")


def _read(n):
    with open(os.path.join(FIX, n), encoding="utf-8") as f: return f.read()


@pytest.fixture(scope="module")
def td():
    return T.teardown([{"role": "register", "html": _read("register.html")}, {"role": "confirm", "html": _read("thanks.html")}], "R-001")


@pytest.fixture(scope="module")
def refs():
    return [{"text": T.raw_text(_read("register.html")) + T.raw_text(_read("thanks.html")), "names": ["Northwind", "northwindgrowth.com", "Northwind Growth Method"],
             "image_hashes": []}]


INTAKE = {"niche": "business coaching for agency owners", "audience": "agency owners", "outcome": "fill their calendar with qualified calls",
          "mechanism": "the Clear Pipeline Plan", "brand": "Brightpath", "host_name": "Sam Carter",
          "event": {"start": "2026-12-03T19:00", "tz": "Europe/London", "tz2": "America/New_York", "minutes": 60, "replay": "none"}}


def _build(td, intake=INTAKE, tenant="t1", proof=()):
    bp = B.build(td, intake=intake, tenant_id=tenant, proof_items=list(proof))
    return bp, G.build(bp, intake, {"proof": list(proof)}, use_llm=False)


def test_levenshtein_similarity():
    ref = ["hero", "learn", "host", "proof_dashboard", "proof_wall", "challenge_close", "final_cta", "disclaimer"]
    assert Q.seq_similarity(ref, ref) == 1.0
    no_proof = [t for t in ref if not t.startswith("proof")]
    assert Q.seq_similarity(no_proof, ref) == 0.75
    assert Q.seq_similarity(no_proof, ref, omitted=["proof_dashboard", "proof_wall"]) == 1.0
    assert Q.seq_similarity(["hero", "faq", "final_cta"], ref) < 0.75


def test_gate_passes_clean_build(td, refs):
    bp, out = _build(td)
    g = Q.run(out, bp, td, refs=refs)
    assert g["ok"], g["failed"]
    assert g["structure"]["similarity"] == 1.0 and g["visual"]["rubric"] == "not_scored" and not g["visual"]["token_problems"]


def test_originality_blocks_verbatim_copy_and_names(td, refs):
    bp, out = _build(td)
    sentence = T.raw_text(_read("register.html"))[5]          # the challenge section text
    bad = out["pages"]["register"].replace("<h2>Still working it out on your own?</h2>", f"<h2>{sentence[:120]}</h2>")
    r = Q.originality(bad, refs)
    assert not r["ok"] and any("8-word" in p or "5-word" in p for p in r["problems"])
    named = out["pages"]["register"].replace("Meet Sam Carter", "Meet Sam, a Northwind alumnus")
    assert any("competitor" in p for p in Q.originality(named, refs)["problems"])


def test_originality_blocks_reused_image():
    from PIL import Image
    def png(color, box):
        im = Image.new("RGB", (64, 64), color); im.paste((255, 255, 255), box)
        b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
    a, same, other = png((0, 0, 0), (0, 0, 32, 64)), png((5, 5, 5), (0, 0, 32, 64)), png((0, 0, 0), (0, 0, 64, 32))
    refs = [{"text": [], "names": [], "image_hashes": [Q.ahash(a)]}]
    assert not Q.originality("<body><p>x</p></body>", refs, gen_images=[Q.ahash(same)])["ok"]
    assert Q.originality("<body><p>x</p></body>", refs, gen_images=[Q.ahash(other)])["ok"]


def test_engine_regenerates_when_llm_copies_reference(td, refs, monkeypatch):
    sentence = T.raw_text(_read("register.html"))[5]
    def fake_llm(role, secs, f, bp, voice=""):
        return {i: {"h2": sentence, "body": [sentence], "cta": "Save my seat"} for i, s in enumerate(secs) if s["type"] == "challenge_close"}
    monkeypatch.setattr(G, "_llm_page", fake_llm)
    disc = {"funnels": [], "providers_used": ["house"]}
    r = EN.build(INTAKE, "t1", disc=disc, refs=refs, use_llm=True)
    assert r["gate"]["originality"]["ok"] and sentence[:40] not in r["pages"]["register"]


def test_distinctness_two_members_and_ten(td):
    fps = []
    for i in range(10):
        intake = {**INTAKE, "brand": f"Brand {i}", "host_name": f"Host {i}", "outcome": ["book more calls", "grow retainers", "hire a closer", "raise prices",
                                                                                         "cut churn", "land bigger clients", "fix delivery", "win referrals",
                                                                                         "launch a webinar", "systemise sales"][i]}
        bp, out = _build(td, intake=intake, tenant=f"t{i}")
        fps.append(Q.fingerprint(bp, out["pages"]["register"]))
    sims = [Q.similarity(a, b) for i, a in enumerate(fps) for b in fps[i + 1:]]
    assert max(sims) < Q.DISTINCT_MAX
    assert fps[0]["identity"] != fps[1]["identity"] and fps[0]["variants"] != fps[1]["variants"]


def test_engine_reseeds_on_collision(td):
    bp, out = _build(td)
    twin = Q.fingerprint(bp, out["pages"]["register"])
    r = EN.build(INTAKE, "t1", disc={"funnels": []}, others=[twin], use_llm=False)
    assert len(r["attempts"]) >= 2 and r["attempts"][0]["max_similarity"] >= Q.DISTINCT_MAX
    assert r["gate"]["distinctness"]["ok"] or r["flagged"]


def test_truth_blocks_fake_numbers_timers_and_proof(td):
    bp, out = _build(td)
    pages = dict(out["pages"])
    pages["register"] = pages["register"].replace("<h2>Still working it out on your own?</h2>", "<h2>Join 4,000 owners. Only 3 seats left</h2>")
    pages["confirm"] = pages["confirm"].replace('data-deadline="2026-12-03T19:00:00Z"', 'data-deadline="2026-12-01T00:00:00Z"')
    r = Q.truth(pages, out["numbers"], out["event"]["iso"], has_verified_proof=False)
    txt = " ".join(r["problems"])
    assert not r["ok"] and "4000" in txt and "fake scarcity" in txt and "countdown target" in txt
    assert not Q.truth({"register": '<body><figure data-proof="x"></figure></body>'}, {}, None)["ok"]
    assert not Q.truth({"register": '<body><div data-countdown data-evergreen="1"></div></body>'}, {}, None)["ok"]


def test_guarantee_blocked_unless_configured(td):
    bp, out = _build(td)
    out = dict(out); out["pages"] = dict(out["pages"])
    out["pages"]["register"] = out["pages"]["register"].replace("Free. No card needed.", "Money-back guarantee.")
    assert "truth" in Q.run(out, bp, td)["failed"]
    assert "truth" not in Q.run(out, bp, td, guarantee_ok=True)["failed"]


def test_visual_rubric_plumbing(td):
    bp, out = _build(td)
    ok = Q.visual(out["pages"]["register"], td["design_tokens"], shots={"desktop": (b"g", b"r"), "mobile": (b"g", b"r")},
                  vision=lambda imgs, p: {k: 8.5 for k in Q.RUBRIC})
    assert ok["ok"] and ok["rubric"]["desktop"]["mean"] == 8.5
    bad = Q.visual(out["pages"]["register"], td["design_tokens"], shots={"desktop": (b"g", b"r")},
                   vision=lambda imgs, p: {**{k: 9 for k in Q.RUBRIC}, "imagery": 6})
    assert not bad["ok"] and bad["rubric"]["desktop"]["low"] == ["imagery"]
    off = Q.token_checks({"head_weight": 600, "container_px": 1100, "mode": "light"}, td["design_tokens"])
    assert any("head_weight" in x for x in off) and any("mode" in x for x in off)


def test_no_token_builds_from_house_without_adlibrary_requests(monkeypatch):
    """Acceptance #2: no token, no licensed provider -> house + member links, and no request to facebook.com/ads/library."""
    import requests
    monkeypatch.delenv("OPERATOR_META_AD_LIBRARY_TOKEN", raising=False)
    monkeypatch.delenv("OPERATOR_FOREPLAY_API_KEY", raising=False)
    calls = []
    monkeypatch.setattr(requests, "request", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("network")))
    monkeypatch.setattr(requests, "get", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("network")))
    r = EN.build({**INTAKE, "links_text": "https://www.facebook.com/ads/library/?id=123 https://lp.example.com/x"}, "t1", use_llm=False)
    assert calls == []
    assert "house" in r["sources"]["used"] and "member_links" in r["sources"]["used"]
    assert r["blueprint"]["ref_id"] == "R-001" and r["pages"]["register"].startswith("<!doctype html>")


def test_demo_never_publishable(td):
    r = EN.build({**INTAKE, "demo": True}, "t1", disc={"funnels": []}, use_llm=False)
    assert r["demo"] and r["publishable"] is False and "DEMO" in r["pages"]["register"]
    r2 = EN.build(INTAKE, "t1", disc={"funnels": []}, use_llm=False)
    assert r2["publishable"] is r2["gate"]["ok"]


def test_why_card_member_vs_owner():
    ev = [{"days_active": 60, "url": "https://a.com"}, {"days_active": 140, "url": "https://b.com"}]
    assert "60–140 days" in Q.why_card(ev, owner=True)["text"] and Q.why_card(ev, owner=True)["links"]
    m = Q.why_card(ev)
    assert m["links"] == [] and "a.com" not in m["text"] and "top-running" in m["text"]
