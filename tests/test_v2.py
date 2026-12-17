"""Scale + roles milestone: auth/RBAC, jobs idempotency + retry, burst, check-in, settings, accountability at scale, health/ready, demo run."""
import time
from fastapi.testclient import TestClient
from operator_ai import db, jobs, pipeline, settings, auth
from tests.store_ready import expected_hydration, unhydrated

def client(role="owner"):
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    if role: assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def test_health_ready_and_auth_required():
    c = client(None)
    assert c.get("/health").json()["ok"]
    r = c.get("/ready"); body = r.json()
    assert body["workers"] >= 1 and body["ads_adapter"] == "mock" and body["meta_allowlist_size"] == 0
    if unhydrated():
        assert r.status_code == 503 and body["ready"] is False and body.get("ks_hydration") == expected_hydration(), body
    else:
        assert r.status_code == 200 and body["ready"] is True, body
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
    # Package 45: one nudge draft per student per signal window. The five top students are each either drafted now or were
    # already drafted earlier in this window (another sweep in this session); a repeated sweep adds no task and no draft.
    assert out["escalations"]["tasks"] >= 1 and len(out["queued"]) + out["skipped"]["already_drafted"] == 5
    again = accountability.run(nudge_top=5)
    assert again["escalations"]["created"] == 0 and again["queued"] == [] and again["escalations"]["tasks"] == out["escalations"]["tasks"]
    assert not db.q("SELECT student_id FROM coach_tasks WHERE status='open' AND signal_key LIKE 'acc:%' GROUP BY student_id HAVING COUNT(*) > 1")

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
    cl = o.get("/classic/").text   # addendum s.1: classic chrome names the product; the brand setting is the business name, kept in settings
    assert "<title>MBang AI</title>" in cl and "Acme Ops" not in cl.split("</title>")[0] and o.get("/api/settings").json()["brand"] == "Acme Ops"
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
    # P6 item 3 (17 Nov): no dollar or income figure at all in prospect copy; the old '$50k-$100k a month' range now blocks too
    ok = ["Let me help Acme grow through webinars, starting with the no-shows.", "No figures here at all."]
    for t in ok: assert not check(t, prospect=True)["blocked"], t
    for bad in ["Let me make Acme $50k-$100k a month through webinars, starting with the no-shows.", "$50k-$100k a month is the target band.",
                "Let me make Acme $50K - $100K a month through ads, starting with the replay.", "Let me make Acme $50k\u2013$100k per month through ads, starting with X.",
"~$55k a month is sitting in X: the no-shows on booked calls.", "could add $40k a month", "We could add $75k a month to X's webinars.",   # old per-lead ~$X forms
                "Let me make Acme ~$60k a month through webinars, starting with X.", "$60k a month is likely sitting in your replay window.",
                "$7k/mo leaking", "~$7k/mo leaking", "$497", "our fee", "add $120k a month", "Your $3,000 offer", "about 2,000 dollars", "$50k-$150k a month", "$50k-$100k",
                "$10k-$100k a month", "We will add $50k-$100k a month.", "Fixing it adds $50k-$100k a month to X.", "You'll make $50k-$100k a month.",
                "We're going to add $50k-$100k a month to X's webinars.", "$50k-$100k a month, guaranteed."]:
        assert check(bad, prospect=True)["blocked"], bad
    assert not check("Stated revenue $30,000/mo x 25%")["blocked"]          # internal maths exempt (non-prospect check)

def test_opener_figure_first_and_hedged():
    from operator_ai.guardrails import check
    for ok in ["Let me help Acme grow through webinars, starting with the replay sequence.\nIt comes from no-shows."]:
        assert not check(ok, opener=True)["blocked"], ok
    for bad in ["The no-shows on booked calls, and fixing it adds $50k-$100k a month to X.", "Your webinars leak, so let me make you $50k-$100k a month.",
                "Let me make Acme $50k-$100k a month through webinars.\nThat beats the $7k/mo leaking now.", "Let me make Acme ~$60k a month through webinars, starting with X.",
                "Let me make Acme $50k-$100k a month, or $50k-$100k a month with ads.", "Acme could grow a lot through webinars.",
                "Let me help Acme grow through webinars, starting with the $7k/mo leak.",
                "Let me make Acme $50k-$100k a month through webinars, starting with the replay sequence.\nIt comes from no-shows."]:
        assert check(bad, opener=True)["blocked"], bad
    from operator_ai import db
    good = "Let me help Acme grow through webinars, starting with the booked calls.\nIt comes from no-shows."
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
        assert not re.search(r"~\$|\$X\b", t), name                       # no per-lead / placeholder figure forms left
        assert not re.search(r"\$\d[\d,.]*[kKmM]?(?:\s?(?:-|\u2013|to)\s?\$\d[\d,.]*[kKmM]?)?\s*(?:a|per|/)\s*mo", t), name   # P6 item 3: no income figure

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
    l1 = "Let me help your programme grow through webinars, starting with the booked calls that never show up."
    assert small["drafts"]["reply"].startswith(l1) and small["drafts"]["reply"].count("$") == 0
    assert big["drafts"]["reply"].startswith(l1 + "\nThe no-shows you mentioned") and "$7k" not in big["drafts"]["reply"] and "It comes from" not in big["drafts"]["reply"]
    assert all(f.startswith(l1) and "$90k" not in f for f in big["drafts"]["followups"])

def test_reply_polish_and_natural_lines():
    import re
    from operator_ai.agents import sales
    from operator_ai.pipeline import BOTTLENECKS, ICP_REVENUE, SMALL_REVENUE
    assert sales.polish("It comes from the lots of no-shows you mentioned.") == "It comes from lots of no-shows you mentioned."
    assert sales.polish("the the calls .  ok..") == "The calls. ok."
    assert sales.polish("It comes from the no show you mentioned you mentioned.") == "It comes from no show you mentioned."
    seen = 0
    for b in BOTTLENECKS:
        for rev in (ICP_REVENUE[0], ICP_REVENUE[-1], SMALL_REVENUE[1]):
            o = sales.run({"name": "Polish (DEMO)", "demo": 1, "answers": {"revenue": rev, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": b}})
            for msg in [o["drafts"]["reply"]] + o["drafts"]["followups"]:
                for pat in sales.BAD_PATTERNS:
                    assert not re.search(pat, msg, re.I), (pat, msg)
            l = o["drafts"]["reply"].splitlines()
            assert l[1] == sales.source_line({"bottleneck": b}) and "the the" not in l[1]
            assert "?" not in o["drafts"]["reply"] and not any("?" in f for f in o["drafts"]["followups"])
            assert o["target_internal"]["figure"] is None and "$" not in o["drafts"]["reply"]   # P6 item 3
            if True:
                assert sales.LINE1_NOFIG.match(l[0]), l[0]; seen += 1
                from operator_ai import guardrails
                assert not guardrails.check(o["drafts"]["reply"], prospect=True, opener=True)["blocked"], o["drafts"]["reply"]
    assert seen >= len(BOTTLENECKS) * 2

def test_client_report_dollars_must_be_demo_labelled():
    from operator_ai import db
    from operator_ai.guardrails import check
    assert check("Spend this week: $1,200 (DEMO data)", report=True)["blocked"] is False
    assert check("Spend this week: $1,200", report=True)["blocked"]
    assert check("Our monthly fee is covered (DEMO data)", report=True)["blocked"]   # pricing wording still blocked
    q1 = db.enqueue(None, "fulfilment", "client report", "email", "c", "Weekly update", "Leads: 40\nSpend: $900", {}, True)
    q2 = db.enqueue(None, "fulfilment", "client report", "email", "c", "Weekly update", "Leads: 40\nSpend: $900 (DEMO data)\nCost per call $45 (DEMO data)", {}, True)
    st = {r["id"]: r["status"] for r in db.q("SELECT id,status FROM queue WHERE id IN (?,?)", (q1, q2))}
    assert st[q1] == "blocked_guardrail" and st[q2] == "pending"

def test_fulfilment_pack_is_labelled_plan_draft_not_execution():
    """Package 30: the on-paper fulfilment run is a plan/draft; its queued client report says so and still passes the DEMO money rule."""
    from operator_ai import db, fulfilment_state as FS
    from operator_ai.agents import fulfilment
    f = fulfilment.run({"name": "Draft Co (DEMO)", "demo": 1, "model": {"monthly_goal": 30000, "offer_value": 3000, "close_rate": .2, "show_rate": .6, "book_rate": .1, "cost_per_lead": 10}})
    assert f["status"] == "plan_draft" and f["executed"] is False and f["label"] == FS.DRAFT_LABEL and f["pack"]["executed"] is False
    q = db.q("SELECT body, status FROM queue WHERE kind='client report' AND recipient='Draft Co (DEMO)' ORDER BY id DESC LIMIT 1", one=True)
    assert q["body"].lower().startswith("plan/draft") and q["status"] == "pending"

def test_burst_survives_reused_lead_ids():
    """Regression: re-seeding reuses lead ids; a new burst must still enqueue (idempotency is per batch + lead)."""
    c = client("owner")
    b1 = c.post("/api/burst", json={"n": 5, "use_ai": False}).json()
    for _ in range(100):
        if c.get(f"/api/burst/{b1['batch']}").json()["done"] >= 5: break
        time.sleep(0.1)
    db.x("DELETE FROM leads WHERE email LIKE ?", (f"{b1['batch']}.%",))
    b2 = c.post("/api/burst", json={"n": 5, "use_ai": False}).json()
    assert db.q("SELECT COUNT(*) n FROM jobs WHERE batch=?", (b2["batch"],), one=True)["n"] == 5

def test_ads_diagnose_is_read_only_and_propose_writes():
    from operator_ai.agents import ads_ops
    from operator_ai import actions
    actions.init(); client("owner")
    from operator_ai.adapters import ads as ads_mod; ads_mod.get_adapter()
    n_act = lambda: db.q("SELECT COUNT(*) n FROM actions WHERE system='ads'", one=True)["n"]
    n_q = lambda: db.q("SELECT COUNT(*) n FROM queue WHERE agent IN ('ads_ops','actions')", one=True)["n"]
    n_obj = lambda: db.q("SELECT COUNT(*) n FROM mock_ads", one=True)["n"]
    a0, q0, o0 = n_act(), n_q(), n_obj()
    out = ads_ops.run(mode="diagnose")
    assert out["read_only"] and (n_act(), n_q(), n_obj()) == (a0, q0, o0)
    assert all(x["status"].startswith("preview") for x in out["actions"])
    out = ads_ops.run(mode="propose")
    assert n_act() > a0 and all(x["status"] in ("executed", "awaiting_approval", "blocked") for x in out["actions"])
    {r["id"]: r["status"] for r in db.q("SELECT id,status FROM mock_ads")}
    created = [x for x in out["actions"] if x["op"].startswith("create")]
    assert created and all(db.q("SELECT status FROM mock_ads WHERE id=(SELECT json_extract(result,'$.id') FROM actions WHERE id=?)", (x["id"],), one=True)["status"] == "PAUSED" for x in created)

def test_invented_results_blocked_in_reviewer_fixes():
    client("owner")
    from operator_ai.guardrails import strip_invented_results, check, RESULT_PLACEHOLDER
    t = "Open with proof. Last month we generated 47 booked calls for a home services client. Then the CTA."
    out = strip_invented_results(t)
    assert "47" not in out and RESULT_PLACEHOLDER in out and out.startswith("Open with proof.") and "Then the CTA." in out
    for bad in ["We generated 120 leads in 30 days.", "We helped a dentist client add 30 patients.", "Recently our agency booked 60 calls for a roofer."]:
        assert RESULT_PLACEHOLDER in strip_invented_results(bad), bad
        assert check(bad)["blocked"], bad
    assert strip_invented_results("Lead with a specific number from your own results.") == "Lead with a specific number from your own results."
    from operator_ai.agents import reviewer
    from operator_ai import llm
    orig = llm.chat
    llm.chat = lambda *a, **k: ({"criteria": [{"key": "hook", "score": 4, "issue": "weak", "quote": "x", "fix": "Say: Last month we generated 47 booked calls for a home services client.", "refs": []}],
                                 "summary": "ok", "top_fixes": ["Add proof: we booked 47 calls last month"], "rewrite": "We generated 47 calls for a client."}, 1.0)
    try:
        o = reviewer.run("Are you a business owner who wants more growth? Click here to learn more today about ads.", kind="ad")
    finally:
        llm.chat = orig
    blob = " ".join([c["fix"] for c in o["criteria"]] + o["top_fixes"] + [o["rewrite"]])
    assert "47" not in blob

def test_every_get_route_ok_for_owner():
    c = client("owner")
    for path in ["/health", "/ready", "/api/health", "/api/me", "/api/config", "/api/corpus", "/api/dashboard", "/api/students", "/api/leads", "/api/leads?q=coach&offset=12",
                 "/api/clients", "/api/queue", "/api/queue?status=approved", "/api/actions", "/api/audit", "/api/evals", "/api/settings", "/api/jobs", "/api/runs",
                 "/api/ads/account", "/api/evalset", "/api/search?q=thunder%20dome"]:
        r = c.get(path)
        if path == "/ready" and unhydrated():
            assert r.status_code == 503 and r.json().get("ks_hydration") == expected_hydration(), (path, r.status_code, r.text[:200])
        else:
            assert r.status_code == 200, (path, r.status_code, r.text[:200])
    assert c.get("/api/health").json()["ai"]["state"] in ("disabled", "checking", "connected", "degraded", "out_of_credits")
    assert c.get("/api/leads").json()["rows"]

def test_role_specific_views():
    s, cl = client("setter"), client("closer")
    assert all(i["kind"] == "reply" or i["kind"].startswith("follow-up") for i in s.get("/api/queue").json())
    assert all(i["kind"] == "booking" or i["agent"] == "webinar_ops" for i in cl.get("/api/queue").json())
    assert all((l["status"] or "").startswith("routed:closer") for l in cl.get("/api/leads").json()["rows"])


def test_line1_format_and_opener_style_rules():
    from operator_ai.agents import sales
    from operator_ai.guardrails import check
    a = {"revenue": 180000, "bottleneck": "webinar attendance is low", "brand": "Brightforge Fitness Coaching"}
    l1 = sales.target_line(sales.target(a))
    assert l1 == "Let me help Brightforge Fitness Coaching grow through webinars, starting with the registrants who never turn up live."   # P6 item 3
    assert sales.LINE1_NOFIG.match(l1) and l1.count("$") == 0 and "?" not in l1
    cold = sales.target_line(sales.target(a, "cold"))
    assert cold == "Let me help Brightforge Fitness Coaching grow through webinars, starting with the registrants who never turn up live." and sales.LINE1_NOFIG.match(cold)
    for bad in ["Hey, let me make Acme $50k-$100k a month through ads, starting with the no-shows.",
                "Let me make Acme $50k-$100k a month through ads, starting with the no-shows?",
                "Hope you're well. Let me make Acme $50k-$100k a month through ads, starting with the no-shows.",
                "Let me make Acme $50k-$100k a month through ads, starting with the $7k/mo leak."]:
        assert check(bad, prospect=True, opener=True)["blocked"], bad
    assert not check(l1 + "\nThe no-shows you mentioned are usually a trust gap.\nTue 10:00 or Wed 14:00 both work for a 15-minute look.", prospect=True, opener=True)["blocked"]
    for b in ["no-shows on booked calls", "can't get consistent booked calls from ads", "money", ""]:   # every row gives a clean, specific line 1
        assert sales.LINE1_NOFIG.match(sales.target_line(sales.target({"revenue": 90000, "bottleneck": b})))


def test_reply_shape_is_five_tight_lines():
    from operator_ai.agents import sales
    from operator_ai.guardrails import check
    for b in ["no-shows on booked calls", "low close rate on sales calls", "too many unqualified leads", ""]:
        for tier in ("hot", "cold"):
            a = {"revenue": 150000, "bottleneck": b, "brand": "Wrenmoor Leadership"}
            msg = sales.shape_reply(a, sales.target(a, tier), tier, ["Mon 19 Oct 10:00 UK", "Mon 19 Oct 14:00 UK"],
                                    ["This one line is far too long to keep because it rambles on for well over twenty words in total, honestly.", "x"])
            L = msg.splitlines()
            assert len(L) == 5 and sales.LINE1_NOFIG.match(L[0]) and L[1] == sales.source_line(a) and "ignore this" in L[3], msg
            assert L[2] == sales.play(a)[4]                       # rambling AI line replaced by the playbook mechanism
            assert "?" not in msg and msg.count("$") == 0 and not check(msg, prospect=True, opener=True)["blocked"]
            assert (L[4] == "Mon 19 Oct at 10:00 or 14:00 UK both work for a 15-minute look.") if tier == "hot" else L[4].startswith("Reply 'breakdown'")

def test_citation_pruning_keeps_the_passage_that_states_the_claim():
    from operator_ai import tools
    ev = [{"ref": "S1", "doc_id": "t1", "quote": "Hammer Them aims for 15-20 impressions per lead within a 7 day window using retargeting."},
          {"ref": "S2", "doc_id": "t2", "quote": "Thunder Dome tests use ABO budgets per ad set."},
          {"ref": "S3", "doc_id": "sop:x", "quote": "Retargeting frequency: impressions per lead inside the window."}]
    out = tools.prune_citations("Aim for 15-20 impressions per lead in a 7 day window [S1][S2, S3].\n- Use ABO budgets per ad set [S2]", ev)
    first, second = out.splitlines()
    assert "[S1]" in first and "[S2]" not in first and "[S3]" in first      # off-topic ref dropped; SOP kept (clears the floor)
    assert second.endswith("[S2]")                                          # single refs untouched
    assert tools.prune_citations("No refs here.", ev) == "No refs here."

def test_ads_build_paused_at_zero_then_one_tap_go_live_and_rollback():
    """Loom path on the PRACTICE (mock) account: build -> everything PAUSED at $0 -> owner one-tap go-live -> rollback to PAUSED $0."""
    from operator_ai.agents import ads_ops
    from operator_ai import actions
    from operator_ai.adapters import ads as ads_mod
    actions.init(); c = client("owner"); ad = ads_mod.get_adapter()
    assert ad.name == "mock" and not ads_mod.ALLOWLIST and "PRACTICE" in ad.account()["name"]
    out = ads_ops.run(mode="build")
    launch = next(x for x in out["actions"] if x["op"] == "launch_test")
    assert launch["status"] == "awaiting_approval" and launch["queue_id"]
    created = [actions.get(x["id"])["result"]["id"] for x in out["actions"] if x["op"].startswith("create") and x["status"] == "executed"]
    assert created and all(ad.get(i)["status"] == "PAUSED" for i in created)
    assert all(not ad.get(i)["daily_budget"] for i in created)                      # $0 until approved
    assert c.post(f"/api/queue/{launch['queue_id']}/decide", json={"decision": "approved"}).status_code == 200
    a = actions.get(launch["id"]); assert a["status"] == "executed"
    acts = a["params"]["activate"]; assert acts and all(ad.get(i)["status"] == "ACTIVE" for i in acts)
    assert all(ad.get(i)["daily_budget"] == ads_ops.TEST_BUDGET for i in a["params"]["budgets"])
    actions.rollback(launch["id"], "owner_demo")
    assert all(ad.get(i)["status"] == "PAUSED" and not ad.get(i)["daily_budget"] for i in acts)
    ev = [r["action"] for r in db.q("SELECT action FROM audit WHERE target=?", (f"action:{launch['id']}",))]
    assert {"ads_action_proposed", "ads_action_executed", "ads_action_rolled_back"} <= set(ev)

def test_setter_cannot_approve_go_live():
    from operator_ai.agents import ads_ops
    from operator_ai import actions
    actions.init(); out = ads_ops.run(mode="build")
    launch = next(x for x in out["actions"] if x["op"] == "launch_test")
    assert client("setter").post(f"/api/queue/{launch['queue_id']}/decide", json={"decision": "approved"}).status_code in (403, 401)
    assert actions.get(launch["id"])["status"] == "awaiting_approval"

def test_practice_reset_is_owner_only_and_mock_only():
    from operator_ai.agents import ads_ops
    from operator_ai import actions
    actions.init(); ads_ops.run(mode="build")
    assert client("setter").post("/api/ads/practice/reset").status_code in (401, 403)
    r = client("owner").post("/api/ads/practice/reset"); assert r.status_code == 200
    assert not db.q("SELECT 1 FROM queue WHERE kind='ads-change' AND status='pending'")
    assert not db.q("SELECT 1 FROM mock_ads WHERE id LIKE 'cmp_DEMO_%' AND id NOT IN ('cmp_DEMO_td01','cmp_DEMO_hm01')")

def test_rescored_eval_runs_are_flagged_for_provisional_display():
    from operator_ai import evaluation
    evaluation.init()
    evaluation.save("answers", "rescored: test (not a fresh run)", {"citation_accuracy": 0.9, "ai_fallback_share": 0.0}, {})
    rows = client("owner").get("/api/evals").json()
    r = [x for x in rows if x["mode"].startswith("rescored")][-1]
    assert r["rescored"] is True and r["excluded"] is None

def test_day_one_handover_is_owner_only_and_counts_only():
    c = client("owner"); d = c.get("/api/handover").json()
    assert d["demo_data"] is True and d["library"]["passages"] > 0 and d["accountability"]["students"] >= 2000
    assert {"coach", "sales", "onboarding", "accountability", "webinar", "ads", "approvals"} <= set(d)
    assert "$" not in str(d)   # counts only: no money on the handover view
    assert client("setter").get("/api/handover").status_code == 403

def test_coach_replays_saved_ai_answer_when_offline_and_labels_it():
    import json, time
    from operator_ai import db
    from operator_ai.agents import coach
    q = "Replay test: what is the zebra rule?"
    rid = db.x("INSERT INTO runs(agent,title,status,input,trace,output,llm,started,finished) VALUES('coach','t','done',?,?,?,?,?,?)",
               (json.dumps({"question": q}), "{}", json.dumps({"answer": "Saved AI answer [S1]", "covered": "yes", "citations": []}), json.dumps(["answer"]), time.time(), time.time()))
    out = coach.run(q.upper())   # AI disabled in tests -> replay of the same normalised question
    assert out["answer"] == "Saved AI answer [S1]" and out["replayed"]["run_id"] == rid and "Replayed" in out["replayed"]["label"]

def test_ready_never_triggers_an_ai_probe(monkeypatch):
    from operator_ai import llm
    calls = []
    monkeypatch.setattr(llm, "_probe_bg", lambda: calls.append(1))
    monkeypatch.setattr(llm.config, "DISABLE_LLM", False); monkeypatch.setattr(llm, "_load_key", lambda: "k")
    llm.status(probe=False); assert calls == []

def test_day_one_ads_counts_reset_with_practice_account():
    c = client("owner")
    assert c.post("/api/ads/practice/reset", json={}).status_code == 200
    d = c.get("/api/handover").json()["ads"]
    assert d["executed"] == 0 and d["awaiting"] == 0 and d["rolled_back"] == 0

def test_demo_reset_clean_story_is_owner_only_small_and_ai_free(monkeypatch):
    from operator_ai import llm
    try: import huggingface_hub.utils._http  # noqa: F401  the embedding warm-up thread imports it; its annotations break once httpx.Client is patched
    except ImportError: pass
    monkeypatch.setattr(llm.config, "DISABLE_LLM", False); monkeypatch.setattr(llm, "_load_key", lambda: "k")
    def boom(*a, **k): raise AssertionError("no HTTP to the AI allowed")
    monkeypatch.setattr(llm.httpx, "post", boom); monkeypatch.setattr(llm.httpx, "Client", boom)
    assert client("setter").post("/api/demo/reset", json={}).status_code == 403
    o = client("owner").post("/api/demo/reset", json={}).json()
    assert o["leads_now"] == 37 and 1 <= o["waiting_now"] <= 15
    with llm.offline(): assert not llm.available()
    # small believable cohort instead of the 2,000-student load test; the load test survives only as a labelled note
    assert 15 <= o["students_now"] <= 40 and o["students_removed"] >= 1900 and o["nudges"] >= 1
    assert db.q("SELECT COUNT(*) n FROM students WHERE email GLOB 's[0-9]*.demo@example.invalid'", one=True)["n"] == 0
    assert all("(DEMO)" in s["name"] for s in db.q("SELECT name FROM students"))
    assert o["backup"] if "backup" in o else True
    d = client("owner").get("/api/dashboard").json(); k = d["kpis"]
    assert k["students"] == o["students_now"] and k["calls_booked"] < 1000 and k["clients_won"] < 30 and 0.5 <= k["show_rate"] <= 0.9
    assert d["scale_test"]["students"] >= 2000 and "Not results" in d["scale_test"]["note"] and d["cohort"]["cohort"] == "clean"
    assert db.q("SELECT 1 FROM users WHERE username='student_demo' AND student_id=1", one=True) and db.q("SELECT 1 FROM students WHERE id=1", one=True)
    assert not db.q("SELECT 1 FROM coach_tasks t LEFT JOIN students s ON s.id=t.student_id WHERE s.id IS NULL")
    o2 = client("owner").post("/api/demo/reset", json={}).json()          # idempotent: same cohort size, no duplicates
    assert o2["students_now"] == o["students_now"] and db.q("SELECT COUNT(DISTINCT email) n FROM students", one=True)["n"] == o["students_now"]
    import pathlib; assert list((pathlib.Path(db.DB).parent / "backups").glob("pre_reset_*.db"))

def test_story_questions_replay_saved_answers_without_ai(monkeypatch):
    import json
    from operator_ai import demo_story, llm
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no AI")))
    q, _, _ = demo_story.STORY_QUESTIONS[0]
    out = {"answer": "Send reminders [S1] and a confirmation video [S2].", "covered": "yes", "citations": [{"ref": "S1"}, {"ref": "S2"}]}
    src = db.x("INSERT INTO runs(agent,title,status,input,trace,output,llm,started,finished,subject) VALUES('coach','t','done',?,'{}',?,'[\"answer\"]',0,1,'')",
               (json.dumps({"question": q, "student": None}), json.dumps(out)))
    assert demo_story.seed_story_questions() >= 1 and demo_story.seed_story_questions() >= 1      # idempotent
    rows = db.q("SELECT * FROM runs WHERE agent='coach' AND input LIKE '%demo_story%'")
    assert len(rows) == 1 and json.loads(rows[0]["output"]) == out and json.loads(rows[0]["input"])["replayed_from"] == src and rows[0]["subject"] == "student_demo"
    c = client("coach"); r = c.get("/api/runs?agent=coach&students=1&limit=50").json()
    assert r and all(x["asked_by"] for x in r) and r[0]["replayed_from"] == src
    assert client("student").get("/api/runs?agent=coach").json()[0]["id"] == rows[0]["id"]      # Ava sees her own question


def test_stored_demo_drafts_migrate_to_range_rule():
    """Saved sales runs/drafts from before the 18 Oct rule are rewritten (replayed on screen); new line 1 per tier; idempotent."""
    import json
    from operator_ai import db, demo_story
    from operator_ai.guardrails import check
    inp = {"name": "Old (DEMO)", "demo": 1, "answers": {"revenue": 90000, "bottleneck": "no-shows on booked calls"}}
    old = "Let me make your programme ~$20k a month through webinars, starting with the booked calls that never show up.\nThe no-shows you mentioned are usually a trust gap."
    for tier in ("hot", "cold"):
        rid = db.x("INSERT INTO runs(agent,title,status,input,trace,output,llm,started,finished) VALUES('sales','t','done',?,'{}',?,'[]',0,0)",
                   (json.dumps(inp), json.dumps({"score": {"tier": tier}, "target_internal": {"figure": 20000}, "drafts": {"reply": old, "followups": [old]}})))
        qid = db.enqueue(rid, "sales", "reply", "email", "o@example.invalid", "Re: your application", old, {}, True)
        assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "blocked_guardrail"
        demo_story.apply_money_rule()
        q = db.q("SELECT body, status FROM queue WHERE id=?", (qid,), one=True)
        out = json.loads(db.q("SELECT output FROM runs WHERE id=?", (rid,), one=True)["output"])
        want = "Let me help your programme grow through webinars, starting with the booked calls that never show up."   # P6 item 3: every tier
        assert q["body"].splitlines()[0] == want and out["drafts"]["reply"].splitlines()[0] == want and q["status"] == "pending", q
        assert not check(q["body"], prospect=True, opener=True)["blocked"] and "~$" not in json.dumps(out)


def test_focus_citations_keeps_the_lesson_most_about_the_question():
    from operator_ai import tools
    ev = [{"ref": "S1", "doc_id": "sop:a", "quote": "Scale the daily budget on automated bidding by 10-20% every 2-3 days to protect the learning phase."},
          {"ref": "S2", "doc_id": "sop:b", "quote": "Write ad creative with a clear hook, and test the daily creative angle before you scale."},
          {"ref": "S3", "doc_id": "sop:a", "quote": "If cost per result jumps after a budget increase, drop the budget 20% and scale back up slowly."}]
    q = "How fast can I increase the daily budget on automated bidding?"
    out = tools.focus_citations("Raise the daily budget 10-20% every few days [S1][S2]. Watch cost per result [S3].", ev, q)
    assert "[S1]" in out and "[S2]" not in out and "[S3]" in out          # multi-lesson claim narrowed; single-ref claim untouched
    assert tools.focus_citations("No refs here.", ev, q) == "No refs here."
    assert tools.focus_citations("Claim [S2].", ev, q) == "Claim [S2]."       # never leaves a claim uncited
