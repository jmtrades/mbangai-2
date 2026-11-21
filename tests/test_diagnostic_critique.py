"""Milestones M2 (diagnostic engine) + M3 (self-critique): deterministic, zero AI; every cited quote is really on its line;
mbang_all ingest keeps pending material out of the live index."""
import json, os
from pathlib import Path
import pytest
from operator_ai import diagnostic as D, critique as K, kb_sources, config, llm

def _line(c):
    p = D._src(c["file"])
    if not p.exists(): pytest.skip(f"source not on this box: {p}")
    return p.read_text(errors="ignore").splitlines()[c["line"] - 1]

def _all_cites():
    out = list(D.C.values()) + [c for f in D.FIXES.values() for c in f["cite"]]
    out += [r[4] for rb in K.RUBRICS.values() for r in rb["rules"] if r[4].get("file")]
    return out

def test_every_benchmark_and_rule_quote_is_verbatim_on_its_line():
    for c in _all_cites():
        if not D._src(c["file"]).exists(): pytest.skip(f"source not on this box: {c['file']}")
        r = K.resolve(c)                       # line 0 = "find it": the quote must be in the file verbatim
        assert r and c["quote"] in _line(r), (c["file"], c["line"], c["quote"])

def test_benchmarks_only_from_owner_material_and_missing_ones_say_so():
    for c in _all_cites():
        assert c["file"].split("/")[0] in ("sops", "course") or c["file"].startswith("refs/mbang_kajabi/"), c   # his SOP library / course / Kajabi notes, never third-party corpora
    a = D.analyse({"outbound": {"channel": "cold", "sent": 100, "opened": 60, "quality_conversation": 30, "link_sent": 25, "booked": 20, "showed": 15, "closed": 4},
                   "webinar": {"registrations": 300, "attendees": 60, "sales": 3}})
    st = {s["key"]: s for s in a["stages"]}
    for k in ("open_rate", "reply_rate", "link_rate", "book_rate", "webinar_show_rate"):   # none in his material for cold outreach / webinar show
        assert st[k]["benchmark"] == D.NO_BENCH and st[k]["status"] == "no_benchmark"
    assert st["show_rate"]["benchmark"]["min_pct"] == 65.0 and st["webinar_close_rate"]["benchmark"]["min_pct"] == 5.0
    warm = D.analyse({"outbound": {"channel": "warm", "opened": 100, "quality_conversation": 30}})
    assert warm["stages"][0]["benchmark"]["min_pct"] == 40.0   # warm-intro figure exists, cold doesn't

def test_single_bottleneck_is_deterministic_maths():
    a = D.analyse(D.DEMO_INPUT); b = D.analyse(D.DEMO_INPUT)
    assert a == b and a["bottleneck"]["key"] == "show_rate"            # 50% vs 65% is the furthest below (x1.3)
    assert a["bottleneck"]["if_fixed"]["extra_closes_at_benchmark_min"] == 0.9
    st = {s["key"]: s["status"] for s in a["stages"]}
    assert st["close_rate"] == "too_few_to_judge"                      # 12 shows < 20 events
    assert st["ctr"] == "below_but_profitable"                         # SOP: don't touch profitable ads under 2% CTR
    # lower the close rate on enough volume and it becomes the bottleneck instead
    x = json.loads(json.dumps(D.DEMO_INPUT)); x["outbound"].update(booked=100, showed=70, closed=3)
    assert D.analyse(x)["bottleneck"]["key"] == "close_rate"
    none = D.analyse({"outbound": {"booked": 100, "showed": 90, "closed": 30}})
    assert none["bottleneck"] is None

def test_ad_costs_have_no_invented_benchmark():
    a = D.analyse({"ads": {"spend": 1000, "leads": 50, "target_cpl": 15, "booked_calls": 10, "cash_collected": 20000}})["ads"]
    assert a["cpl"]["value"] == 20.0 and a["cpl"]["benchmark"] == D.NO_BENCH and a["cpl"]["vs_target"] == "above target"
    r = a["cash_per_call_ratio"]; assert r["value"] == 20.0 and r["sop_band"] == "scale"      # the SOP trigger band still reads from the ratio
    # Package 54: a ratio alone is not a scale recommendation; without cash/settlement/capacity/margin the prerequisites are unknown
    assert r["recommendation"] == "prerequisites_unknown" and "not a scale recommendation" in r["reading"] and r["basis"] == "rules"

def test_prescription_works_with_ai_off_and_cites_owner_material_only():
    calls = []
    orig = llm.chat; llm.chat = lambda *a, **k: calls.append(1)
    try: p = D.diagnose(D.DEMO_INPUT)["prescription"]
    finally: llm.chat = orig
    assert not calls and p["ai_prescription"]["status"] == "inactive"
    assert "video" in p["rules_only_fix"] and p["fix_cite"]
    for e in p["evidence"]: assert e["method"] and "mbang" not in e["method"].lower() and e["provenance"] in ("mbang_confirmed", "source_unconfirmed")

def test_api_diagnostic_and_demo_label():
    from tests.test_v2 import client
    c = client("owner")
    d = c.get("/api/diagnostic/demo").json(); assert d["demo"] and "DEMO" in d["label"]
    r = c.post("/api/diagnostic", json=d).json()
    assert r["demo"] and r["bottleneck"]["key"] == "show_rate"
    assert c.post("/api/diagnostic", json={}).status_code == 400
    assert client("student").post("/api/diagnostic", json=d).status_code == 403
    s = json.dumps(r).lower()
    for n in ("haynes", "fladlien", "devin"): assert n not in s

# ---------- self-critique ----------
BAD_FOLLOWUP = "Hi Sam, just following up on my last message. Are you still interested? I have 15 min free tomorrow: https://calendly.com/x"
GOOD_FOLLOWUP = "Sam, noticed your registration page asks for a phone number before the email. Made you a 90-second video with one idea to fix the order. Worth sending over?"

def test_critique_rules_and_needs_human_when_no_budget():
    r = K.run(BAD_FOLLOWUP, "follow_up")
    assert r["status"] == "needs_human" and not r["passed"]
    keys = {f["key"] for f in r["failing"]}
    assert {"not_selfish", "adds_value", "no_link_cta"} <= keys
    assert r["rewrites"] == {**r["rewrites"], "cap": 2, "used": 0, "active": False, "tokens_spent": 0}
    assert "rules only" in r["rewrites"]["stopped"]   # G32: no rewriter here, so it says so (not "no AI budget")
    assert "inactive" in K.run(BAD_FOLLOWUP, "follow_up", rewriter=lambda t, f: (t, 0))["rewrites"]["stopped"]   # a rewriter with budget 0
    g = K.run(GOOD_FOLLOWUP, "follow_up"); assert g["status"] == "pass" and g["score"] == 100

def test_critique_guardrails_block_money_claims_and_names():
    for t in ("Let me make you $250k a month with our webinar system.", "We use the same method as Jeremy Haynes to fill webinars.",
              "Guaranteed results: we doubled every client's revenue.", "Built on MBang's programme."):
        r = K.score(t, "dm_opener"); assert r["blocking"] and not r["passed"], t
    bad = K.score("Let me make Acme $50k-$100k a month through webinars, starting with your registration page.", "dm_opener")
    assert bad["blocking"] and not bad["passed"]   # P6 item 3: the old range blocks now
    ok = K.score("Let me help Acme grow through webinars, starting with your registration page.", "dm_opener")
    assert not [b for b in ok["blocking"] if b["group"] == "money"]

def test_rewrite_cap_and_token_budget():
    n = []
    def fake(text, failing): n.append(1); return text + " ok", 400       # never fixes it: must stop at the cap
    r = K.run(BAD_FOLLOWUP, "follow_up", rewriter=fake, max_rewrites=5, token_budget=10_000)
    assert len(n) == 2 and r["rewrites"]["cap"] == 2 and r["status"] == "needs_human" and "cap" in r["rewrites"]["stopped"]
    n.clear(); r = K.run(BAD_FOLLOWUP, "follow_up", rewriter=fake, token_budget=300)
    assert len(n) == 1 and "budget" in r["rewrites"]["stopped"]
    fix = lambda t, f: (GOOD_FOLLOWUP, 100)
    r = K.run(BAD_FOLLOWUP, "follow_up", rewriter=fix, token_budget=1000)
    assert r["status"] == "pass" and r["rewrites"]["used"] == 1 and r["text"] == GOOD_FOLLOWUP

def test_vsl_rubric_uses_signed_sop():
    vsl = ("If you run a coaching offer, I can help you fill your calendar. We've helped 40 coaches. Most people miss the bigger opportunity here. "
           "Here's how the offer works: you'll get a done-with-you webinar build. You might be thinking you need a big list; you don't. "
           "This is for coaches already selling; it's not for beginners. Here's what a student said about results. "
           "The price is $3,000, paid upfront or over three months. So if this sounds like you, click below to book a call.")
    r = K.score(vsl, "vsl_script"); assert r["passed"], [f["label"] for f in r["failing"]]
    # Junior 21 Oct: price upfront is a real scored rule for client assets, and the price doesn't trip the pricing guardrail there
    assert {x["key"]: x for x in r["rules"]}["price_upfront"]["weight"] > 0 and {x["key"]: x for x in r["rules"]}["price_upfront"]["pass"]
    no_price = K.score(vsl.replace(" The price is $3,000, paid upfront or over three months.", ""), "vsl_script")
    assert "price_upfront" in {f["key"] for f in no_price["failing"]}
    # ...but the same price line in prospect outreach is still blocked
    assert K.score("Saw your page. The price is $3,000 for the programme, want the details?", "dm_opener")["blocking"]
    stack = K.score(vsl + " It's worth $20,000 but today only $997.", "vsl_script")
    assert "no_fake_stack" in {f["key"] for f in stack["failing"]}
    assert all(r_[4].get("title", "").endswith("(signed)") for r_ in K.RUBRICS["vsl_script"]["rules"] if r_[4].get("file"))

def test_api_critique_flags_human():
    from tests.test_v2 import client
    c = client("owner")
    r = c.post("/api/critique", json={"text": BAD_FOLLOWUP, "kind": "follow_up"}).json()
    assert r["status"] == "needs_human" and r["rewrites"]["active"] is False
    a = c.get("/api/audit").json()
    rows = a if isinstance(a, list) else a.get("rows", a.get("audit", []))
    assert any(x.get("action") == "critique_needs_human" for x in rows)

# ---------- mbang_all ingest ----------
def test_mbang_all_pending_never_live(tmp_path, monkeypatch):
    src = tmp_path / "mbang_all"; (src / "public" / "tx").mkdir(parents=True)
    (src / "yt_ABCDEFGHIJK_some_video.md").write_text("breakdown of a public video\n")
    (src / "public" / "tx" / "ABCDEFGHIJK.raw.txt").write_text("transcript words\n")
    (src / "sops_by_mbang.md").write_text("# Signed SOPs\nShow rate: memes, selfie video.\nJunior's own outreach rule: drop this line.\n")
    (src / "1to1_call_2026-10-20.md").write_text("private call notes\n")
    rb = tmp_path / "rulebook.md"; rb.write_text("# GrowthOps Rulebook\ninternal header\n## outreach\n1. Add value.\n")
    kb = tmp_path / "kb"
    monkeypatch.setattr(config, "KB_DIR", kb)
    import importlib, sys
    monkeypatch.setenv("OPERATOR_MBANG_ALL_DIR", str(src)); monkeypatch.setenv("OPERATOR_RULEBOOK", str(rb))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import kb_ingest_mbang_all as M; importlib.reload(M)
    monkeypatch.setattr(M, "KAJABI_SUMMARY", tmp_path / "no_summary.md")   # the Kajabi final summary is tested in test_content_policy
    s = M.run(); assert s["live_docs"] == 3 and s["held_docs"] == 2
    assert M.run()["unchanged"] == 5 and M.run()["new"] == 0                 # idempotent
    notes = {r["id"]: r for r in kb_sources.read_manifest("owner_notes")}
    assert notes["owner-1to1-call-2026-10-20"]["visibility"] == "owner_only" and notes["owner-1to1-call-2026-10-20"]["status"] == "ok"
    digest = (kb / "owner_notes" / notes["signed-sops-digest"]["file"]).read_text()
    assert "Junior" not in digest and "selfie video" in digest
    rbt = (kb / "owner_notes" / notes["course-rulebook"]["file"]).read_text()
    assert "GrowthOps" not in rbt and "Add value" in rbt
    pend = kb_sources.read_manifest("owner_pending")
    assert pend and all(r["status"] == kb_sources.PENDING for r in pend)
    assert not kb_sources.enabled(kb_sources.PENDING, third_party=True)        # off even with the third-party switch on
    snap = {cid: {m["id"]: m["file"] for m in kb_sources.read_manifest(cid) if m.get("status") == "ok"} for cid in kb_sources.CORPORA}
    monkeypatch.setattr(kb_sources, "_ACTIVE_OVERRIDE", snap)
    live = kb_sources.list_documents(third_party=True)
    assert {d["corpus"] for d in live} == {"owner_notes"} and all(d["licence_status"] == "owner" for d in live)
    assert all(d["visibility"] != "owner_only" for d in live) and len(live) == 2          # 1-1 notes never in the shared list
    own = kb_sources.list_documents(include_owner_only=True)
    assert any(d["visibility"] == "owner_only" for d in own)
