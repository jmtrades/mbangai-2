"""M4 webinar chain + Junior's 21 Oct decisions: owner-only 1-1 notes, pricing guardrail scoped to prospect outreach."""
import json
from pathlib import Path
import pytest
from operator_ai import guardrails, critique as K, webinar_chain as W, kb_sources, config, db, llm

def test_pricing_guardrail_scoped_to_prospect_outreach():
    price = "The coaching programme is $3,000, a one-time investment, or a payment plan."
    assert guardrails.check(price)["blocked"]                                           # default (unknown item): unchanged
    assert guardrails.check(price, prospect=True)["blocked"]                             # prospect outreach: blocked
    assert guardrails.check(price, opener=True, client_asset=True)["blocked"]            # outreach wins over client_asset
    ca = guardrails.check(price, client_asset=True); assert not ca["blocked"] and ca["client_asset"]
    for bad in ("Guaranteed results in 90 days.", "Our students made $40k last month.", "Make $10,000 a month from home.",
                "This is the Jeremy Haynes method.", "Built with MBang."):
        assert guardrails.check(bad, client_asset=True)["blocked"], bad                  # claims, income, names still block
    item = guardrails.check_item({"client_asset": True, "prospect_facing": False}, "VSL", price)
    assert not item["blocked"]
    assert guardrails.check_item({"client_asset": True, "prospect_facing": True}, "DM", price)["blocked"]

def _run():
    calls = []
    orig = llm.chat; llm.chat = lambda *a, **k: calls.append(1)
    try: o = W.run()
    finally: llm.chat = orig
    return o, calls

def test_chain_end_to_end_demo_drafts_only():
    db.init()
    o, calls = _run()
    assert not calls                                                                     # zero AI
    assert o["demo"] and "DEMO" in o["student"] and o["sent"] == 0 and o["published"] == 0
    assert [s["step"] for s in o["steps"]] == ["offer_hook", "webinar_script", "registration_page", "thank_you_page", "show_up_sequence", "replay_followup",
                                               "ad_creative", "sales_followup", "outbound_openers"]
    for s in o["steps"]:
        # live-fixes-4: members never see lesson attribution. The pack is still grounded in the course (neutral method tag);
        # lesson citations are not required on the draft the member would see.
        assert s["method"] == "Taught in the course (source unconfirmed)"
        visible = (s["body"] or "") + (s.get("label") or "")
        assert "[S" not in visible and "From your playbook" not in visible and "Related lessons" not in visible
        assert s["critique"]["rewrites"]["active"] is False and s["ai_slot"]["status"] == "inactive" and s["ai_slot"]["would_add"]
        q = db.q("SELECT * FROM queue WHERE id=?", (s["queue_id"],), one=True)
        meta = json.loads(q["meta"])
        assert q["agent"] == "webinar_chain" and q["demo"] == 1 and q["status"] in ("pending", "blocked_guardrail")
        assert meta["client_asset"] == (s["step"] not in ("sales_followup", "outbound_openers")) and meta["preview_only"] and meta["method"] == "Taught in the course (source unconfirmed)"
        assert "[DEMO]" in q["subject"]
        txt = (q["subject"] + q["body"]).lower()
        for n in ("haynes", "fladlien", "devin", "mbang"): assert n not in txt
    # the price is stated in the client assets and doesn't block them
    assert "$3,000" in o["steps"][0]["body"] and o["steps"][0]["queue_status"] == "pending"
    ids = [s["queue_id"] for s in o["steps"]]
    deps = [json.loads(db.q("SELECT meta FROM queue WHERE id=?", (i,), one=True)["meta"])["depends_on"] for i in ids]
    assert deps == [None] + ids[:-1]                                                     # each step builds on the previous one

def test_chain_citations_resolve_to_real_lines():
    for key, label, kind, fn, q in W.STEPS:
        _, cites, _ = fn(W.DEMO_STUDENT)
        for c in cites:
            if not (config.SOPS_DIR.exists() and (config.STORE_VIEW / "refs/mbang_kajabi/learnings.md").exists()): pytest.skip("owner sources not on this box")
            r = K.resolve(c); assert r and r["line"] > 0, c

def test_static_previews_have_no_scripts_and_are_labelled():
    o, _ = _run()
    pages = [s["preview"] for s in o["steps"] if s["preview"]]
    assert len(pages) == 2
    for p in pages:
        h = (W.preview_dir() / p).read_text()
        assert "<script" not in h.lower() and "http" not in h.split("<style>")[1].split("</style>")[0]
        assert "PREVIEW ONLY" in h and "DEMO" in h
        if "Save my seat" in h or "save my seat" in h.lower() or 'class="btn"' in h:
            assert "<form" in h.lower() and 'type="submit"' in h.lower()
            assert 'href="#"' not in h
        for n in ("haynes", "fladlien", "devin", "mbang"): assert n not in h.lower()

def test_failing_step_is_flagged_for_human(monkeypatch):
    orig = W.STEPS[0]
    bad = lambda d: ("Guaranteed: you will make $10,000 in 30 days.", orig[3](d)[1], "n/a")
    monkeypatch.setattr(W, "STEPS", [(orig[0], orig[1], orig[2], bad, orig[4])])
    o, _ = _run()
    s = o["steps"][0]
    assert s["critique"]["status"] == "needs_human" and s["queue_status"] == "blocked_guardrail" and o["needs_human"] == ["offer_hook"]

def test_api_chain_and_preview_roles():
    import time
    from tests.test_v2 import client
    c = client("owner")
    rid = c.post("/api/chain/webinar", json={}).json()["run_id"]
    for _ in range(100):
        r = c.get(f"/api/runs/{rid}").json()
        if r["status"] != "running": break
        time.sleep(0.1)
    assert r["status"] == "done"
    page = next(s["preview"] for s in r["output"]["steps"] if s["preview"])
    h = c.get(f"/api/chain/preview/{page}")
    assert h.status_code == 200 and "default-src 'none'" in h.headers["content-security-policy"]
    assert c.get("/api/chain/preview/..%2Fsecrets.html").status_code == 404
    assert client("student").post("/api/chain/webinar", json={}).status_code == 403
    assert client("student").get(f"/api/chain/preview/{page}").status_code == 403

# ---------- owner-only 1-1 notes ----------
def test_owner_only_notes_never_reach_students(tmp_path, monkeypatch):
    from operator_ai import corpus, index
    kb = tmp_path / "kb"; (kb / "owner_notes").mkdir(parents=True)
    (kb / "owner_notes" / "o.txt").write_text("Private one to one call: zebra-unique-term pricing talk.\n")
    (kb / "owner_notes" / "p.txt").write_text("Public programme rulebook line about show rates.\n")
    (kb / "owner_notes" / "manifest.jsonl").write_text(
        json.dumps({"id": "o", "file": "o.txt", "status": "ok", "title": "1-1 notes", "visibility": "owner_only", "doc_type": "notes"}) + "\n" +
        json.dumps({"id": "p", "file": "p.txt", "status": "ok", "title": "Rulebook", "visibility": "all", "doc_type": "notes"}) + "\n")
    monkeypatch.setattr(config, "KB_DIR", kb)
    monkeypatch.setattr(kb_sources, "_ACTIVE_OVERRIDE", {"owner_notes": {"o": "o.txt", "p": "p.txt"}})
    docs = corpus.list_documents()
    assert any(d["doc_id"] == "owner_notes:p" for d in docs) and not any(d["doc_id"] == "owner_notes:o" for d in docs)
    assert not any("zebra" in ch.text for ch in corpus.build_chunks())
    ix = index.Index(corpus.build_chunks())
    assert not [r for r in ix.search("zebra-unique-term pricing", k=10) if "zebra" in r["chunk"].text]
    assert any(d["visibility"] == "owner_only" for d in kb_sources.list_documents(include_owner_only=True))

def test_owner_notes_endpoint_owner_only():
    from tests.test_v2 import client
    assert client("owner").get("/api/owner/notes?q=pricing").status_code == 200
    for role in ("coach", "setter", "closer", "student"):
        assert client(role).get("/api/owner/notes?q=pricing").status_code == 403
    p = str(Path(config.KB_DIR) / "owner_notes" / "x.txt")
    assert client("owner").get("/api/source", params={"path": p}).status_code == 403

def test_delivery_steps_follow_outreach_rules():
    """Sales follow-up and openers go to the student's prospects: no amounts, no link, value first; ads are built paused."""
    db.init()
    o, _ = _run()
    by = {s["step"]: s for s in o["steps"]}
    for k in ("ad_creative", "sales_followup", "outbound_openers"):
        assert by[k]["critique"]["status"] == "pass" and by[k]["queue_status"] == "pending", k
    for k in ("sales_followup", "outbound_openers"):
        meta = json.loads(db.q("SELECT meta FROM queue WHERE id=?", (by[k]["queue_id"],), one=True)["meta"])
        assert meta["prospect_facing"] and not meta["client_asset"] and "$" not in by[k]["body"]
        assert guardrails.check("Our programme is $3,000.", prospect=True)["blocked"]
    assert "PAUSED" in by["ad_creative"]["body"] and "http" not in by["outbound_openers"]["body"]
