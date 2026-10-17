"""Scale + roles milestone: auth/RBAC, jobs idempotency + retry, burst, check-in, settings, accountability at scale, health/ready, demo run."""
import time
from fastapi.testclient import TestClient
from operator_ai import db, jobs, pipeline, settings, auth, guardrails

def client(role="owner"):
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    if role: assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def test_health_ready_and_auth_required():
    c = client(None)
    assert c.get("/health").json()["ok"]
    r = c.get("/ready").json(); assert r["ready"] and r["workers"] >= 1 and r["ads_adapter"] == "mock" and r["meta_allowlist_size"] == 0
    assert c.get("/api/dashboard").status_code == 401
    assert c.post("/api/auth/login", json={"username": "owner_demo", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "owner_demo", "password": auth.DEMO_PASSWORD}).status_code == 200
    assert c.get("/api/dashboard").status_code == 200

def test_rbac_matrix():
    s = client("setter")
    assert s.get("/api/dashboard").status_code == 403 and s.get("/api/settings").status_code == 403 and s.post("/api/burst", json={"n": 1}).status_code == 403
    assert s.get("/api/leads").status_code == 200 and s.get("/api/actions").status_code == 403
    st = client("student")
    assert st.get("/api/queue").status_code == 403 and st.get("/api/students").status_code == 403
    me = st.get("/api/me").json(); assert me["user"]["role"] == "student" and "coach" in me["features"] and "ads" not in me["features"]

def test_seed_scale_and_accountability_at_scale():
    client("owner")
    assert db.q("SELECT COUNT(*) n FROM students", one=True)["n"] >= 2000
    assert db.q("SELECT COUNT(*) n FROM leads", one=True)["n"] >= 300
    assert all("(DEMO)" in s["name"] for s in db.q("SELECT name FROM students WHERE demo=1 LIMIT 500"))
    from operator_ai.agents import accountability
    t = time.time(); sc = accountability.score_all(); assert len(sc) >= 2000 and time.time() - t < 5
    out = accountability.run(nudge_top=5)
    assert out["distribution"]["high"] + out["distribution"]["medium"] + out["distribution"]["low"] == len(sc)
    assert out["escalations"]["tasks"] >= 1 and len(out["queued"]) == 5

def test_jobs_idempotent_and_retry():
    jobs.init(); calls = {"n": 0}
    @jobs.handler("flaky_test")
    def flaky(p):
        calls["n"] += 1
        if calls["n"] < 2: raise RuntimeError("transient")
        return {"ok": True}
    a = jobs.enqueue("flaky_test", {}, "flaky:1", batch="t"); b = jobs.enqueue("flaky_test", {}, "flaky:1", batch="t")
    assert a == b
    db.x("UPDATE jobs SET not_before=0 WHERE id=?", (a,)); jobs.start(2)
    for _ in range(100):
        j = db.q("SELECT * FROM jobs WHERE id=?", (a,), one=True)
        if j["status"] == "queued": db.x("UPDATE jobs SET not_before=0 WHERE id=?", (a,))
        if j["status"] == "done": break
        time.sleep(0.1)
    assert j["status"] == "done" and j["attempts"] == 2 and calls["n"] == 2

def test_burst_heuristic_scores_and_routes():
    c = client("owner")
    b = c.post("/api/burst", json={"n": 40, "use_ai": False}).json()
    for _ in range(150):
        r = c.get(f"/api/burst/{b['batch']}").json()
        if r["done"] >= 40: break
        time.sleep(0.2)
    assert r["done"] == 40 and r["counts"].get("failed", 0) == 0 and sum(r["tiers"].values()) == 40 and sum(r["routed_to"].values()) == 40
    assert db.q("SELECT COUNT(*) n FROM queue WHERE meta LIKE ?", (f"%{b['batch']}%",), one=True) is not None
    again = pipeline.burst_report(b["batch"]); assert again["done"] == 40   # idempotent report

def test_checkin_and_settings():
    st = client("student")
    assert st.post("/api/checkin", json={"outreach": 10, "calls_booked": 1, "calls_shown": 3}).status_code == 400
    r = st.post("/api/checkin", json={"outreach": 10, "calls_booked": 2, "calls_shown": 1, "mood": 2}).json()
    assert r["ok"] and r["risk"]["level"] in ("medium", "high") and any("outreach" in f for f in r["risk"]["flags"])
    o = client("owner")
    assert o.post("/api/settings", json={"brand": "Acme Ops"}).json()["brand"] == "Acme Ops"
    assert "Acme Ops" in o.get("/").text
    assert o.post("/api/settings", json={"brand": "setup fee club"}).status_code == 400
    assert o.post("/api/settings", json={"nope": 1}).status_code == 400
    o.post("/api/settings", json={"brand": settings.DEFAULTS["brand"]})

def test_non_owner_cannot_approve_external_changes():
    from operator_ai import actions
    actions.init()
    qid = db.enqueue(None, "ads_ops", "ads-change", "ads", "act_DEMO_0001", "Activate", "Activate DEMO ad set", {"action_id": 0}, True)
    assert client("closer").post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).status_code == 403

def test_demo_run_end_to_end_without_llm():
    client("owner")
    out = pipeline.demo_run()
    s = out["summary"]
    assert s["routing"] and s["ads_actions"] and all(st in ("executed", "awaiting_approval", "blocked") for _, st in s["ads_actions"])
    assert all(v for v in out["children"].values())
    paused = db.q("SELECT status FROM mock_ads WHERE name LIKE '%DEMO%' AND id LIKE '%_DEMO_%'")
    assert paused

def test_prospect_money_rule():
    from operator_ai.guardrails import check
    ok = ["~$55k a month is sitting in X: the no-shows on booked calls.", "could add $40k a month", "~$10k a month is likely sitting in your no-shows.", "We could add $75k a month to X's webinars.", "$60k a month is likely sitting in your replay window."]
    for t in ok: assert not check(t, prospect=True)["blocked"], t
    for bad in ["$7k/mo leaking", "~$7k/mo leaking", "$497", "our fee", "add $120k a month", "~$120k a month is sitting in X", "could add $8k a month", "~$9,500 a month is sitting in X",
                "Your $3,000 offer", "about 2,000 dollars", "could add $75k",
                "We're going to add $75k a month to X's webinars.", "Fixing it adds $55k a month to X.", "We will add $60k a month.", "You'll make $60k a month.", "$60k a month to X."]:
        assert check(bad, prospect=True)["blocked"], bad
    assert not check("Stated revenue $30,000/mo x 25%")["blocked"]          # internal maths exempt (non-prospect check)

def test_opener_figure_first_and_hedged():
    from operator_ai.guardrails import check
    for ok in ["~$55k a month is sitting in X: the no-shows on booked calls.", "$60k a month is likely sitting in your replay window.\nIt comes from no-shows.",
               "Let me make Acme ~$60k a month through ads/webinars, starting with the replay sequence.", "We could add $75k a month to X's webinars."]:
        assert not check(ok, opener=True)["blocked"], ok
    for bad in ["The no-shows on booked calls, and fixing it adds $55k a month to X.", "Your webinars leak, so I could add ~$55k a month.",
                "~$55k a month will be added for sure.", "Let me make Acme ~$60k a month through webinars.\nThat beats the $7k/mo leaking now.",
                "Let me make Acme ~$60k a month, or ~$70k a month with ads.", "Let me make Acme ~$120k a month through webinars."]:
        assert check(bad, opener=True)["blocked"], bad
    from operator_ai import db
    good = "~$75k a month is likely sitting in your booked calls.\nIt comes from no-shows."
    q1 = db.enqueue(None, "sales", "reply", "email", "x@example.invalid", "Re: your application", good + "\nIt leaks $7k/mo.", {}, True)
    q2 = db.enqueue(None, "sales", "reply", "email", "x@example.invalid", "Re: your application", good, {}, True)
    q3 = db.enqueue(None, "sales", "follow-up 1", "email", "x@example.invalid", "", "Quick one.\n" + good, {}, True)
    st = {r["id"]: r["status"] for r in db.q("SELECT id,status FROM queue WHERE id IN (?,?,?)", (q1, q2, q3))}
    assert st[q1] == "blocked_guardrail" and st[q2] == "pending" and st[q3] == "blocked_guardrail"
    assert db.decide(q1, "approved")["status"] == "blocked_guardrail"
    assert db.decide(q1, "approved", body=good)["status"] == "approved"

def test_docs_client_facing_openers_follow_money_rule():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for name in ("docs/PITCH.md", "LOOM_SCRIPT.md"):
        p = root / name
        if not p.exists(): continue
        t = p.read_text()
        assert not re.search(r"going to add \$|\badds \$|will add \$", t, re.I), name
        for line in re.findall(r'^"?(~?\$X[^\n]*)', t, re.M):
            assert line.startswith("~$X") and re.search(r"sitting in|likely|could", line), line

def test_sales_line1_is_always_the_computed_target():
    from operator_ai.agents import sales
    from operator_ai import llm
    orig = llm.chat
    llm.chat = lambda *a, **k: ({"reply": "$50k-$100k a month is likely sitting in your calls.\nIt comes from no-shows.\nIt leaks $7k/mo.", "setter_script": "-", "pre_call_brief": "-",
                                 "followups": ["We're going to add $90k a month.\nOne idea."]}, {})
    try:
        small = sales.run({"name": "Small (DEMO)", "demo": 1, "answers": {"revenue": 20000, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "no-shows"}})
        big = sales.run({"name": "Big (DEMO)", "demo": 1, "answers": {"revenue": 120000, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "no-shows"}})
    finally:
        llm.chat = orig
    assert small["drafts"]["reply"].startswith("[TARGET: no figure") and "$" not in small["drafts"]["reply"].split("\n", 1)[1]
    assert big["drafts"]["reply"].startswith("~$30k a month is likely sitting in") and "$7k" not in big["drafts"]["reply"]
    assert all(f.startswith("~$30k a month") and "$90k" not in f for f in big["drafts"]["followups"])
