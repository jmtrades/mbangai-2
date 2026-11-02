"""roles-v1 growth team: each role produces real artifacts; ad changes stay approval-gated; member output is name-scrubbed; swarm wiring."""
import pytest
from operator_ai import tenancy, db, actions, agent, goals, mbang
from operator_ai.roles import chat, core, media_buyer as MB, copywriter as CW, editor as ED, ideation as ID, extras as EX
from tests.exec_fakes import tenant, OWNER

U = {"username": OWNER["username"] if isinstance(OWNER, dict) else OWNER, "role": "owner"}

def test_routes():
    r = lambda t: (chat.route(t, None, U) or [{}])[0].get("calls", [{}])[0].get("tool")
    assert r("media buyer: plan a Meta campaign at £60/day for leads") == "media_buyer"
    assert r("optimise my ads") == "media_buyer"
    assert r("write me an email sequence") == "copywriter"
    assert r("write me a VSL script") == "copywriter"
    assert r("ad designer: make a variation set") == "ad_designer"
    assert r("campaign ideas for my offer") == "ideation"
    assert r("editor: " + "you will love this very really great offer. " * 5) == "editor"
    assert r("build me a retargeting plan") == "growth_task"
    assert r("make me a UTM tracking setup") == "growth_task"
    assert r("hello there") is None

def test_media_buyer_builds_paused_and_queues_launch():
    with tenancy.use(tenant()):
        actions.init()
        p = MB.plan("plan a meta campaign at £60/day for leads", U["username"])
        assert MB._objective("media buyer: get leads for busy mums") == "LEADS" and MB._objective("sales for my course") == "SALES"
        assert p["daily_budget"] == 60 and len(p["audiences"]) == 3 and sum(p["budgets"].values()) == pytest.approx(60)
        b = MB.build(p)
        assert b["adsets"] == 3 and b["ads"] == 6 and b["launch_status"] == "awaiting_approval"
        a = actions._adapter("ads", MB.PRACTICE)
        assert a.get(b["campaign"])["status"] == "PAUSED"
        assert db.q("SELECT status FROM queue WHERE id=(SELECT queue_id FROM actions WHERE id=?)", (b["launch_action"],), one=True)["status"] == "pending"
        # role builds live in their own practice account, never mixed with the seeded DEMO campaigns
        assert MB.PRACTICE != MB.SEEDED_DEMO and "separate" in a.account()["name"]
        assert all(o["name"].startswith("[PRACTICE]") for o in a.list_objects())
        assert not any(o["name"].startswith("[PRACTICE]") for o in actions._adapter("ads", MB.SEEDED_DEMO).list_objects())

def test_optimiser_only_proposes():
    with tenancy.use(tenant()):
        actions.init(); a = actions._adapter("ads", MB.SEEDED_DEMO)
        before = {r["id"]: (r["status"], r["daily_budget"]) for r in a.insights("adset")}
        o = MB.optimise()
        assert o["actions"], "demo account has losers and winners"
        assert o["account"] == MB.SEEDED_DEMO and "seeded DEMO" in MB.optimise_md(o)   # role practice account has no spend yet -> drill
        assert all(x[4] in ("awaiting_approval", "suggestion", "executed") for x in o["actions"])
        assert all(x[4] == "awaiting_approval" for x in o["actions"] if x[0] in ("kill", "scale"))
        after = {r["id"]: (r["status"], r["daily_budget"]) for r in a.insights("adset") if r["id"] in before}
        assert after == before   # nothing changed on its own

def test_copywriter_grounded_and_clean(monkeypatch):
    monkeypatch.setattr(core, "ai_json", lambda *a, **k: None)
    monkeypatch.setattr(core, "ground", lambda r, q, k=6: [{"ref": "S1", "title": "Lesson by Haynes", "quote": "hook first", "file": "x"}])
    for kind in CW.ASSETS:
        k, title, md, ev, ai = CW.write(f"write me {kind}", U, kind=kind)
        assert len(md) > 300 and ev
    monkeypatch.setattr(core, "member", lambda: True)
    out = core.scrub("MBang says make $10k per month guaranteed") + core.evidence_md([{"title": "Lesson by Fladlien"}])
    assert "MBang" not in out and "Fladlien" not in out and "$10k" not in out

def test_editor_scores_and_improves(monkeypatch):
    md, s = ED.review("We are very really excited. We basically help people. Our programme is guaranteed to make $10k per month. We actually rock.", token_budget=0)
    assert s["after"] > s["before"] and "## Revised version" in md and "guaranteed" not in md.split("## Revised version")[1]

def test_ideation_and_gap_tasks(monkeypatch):
    from operator_ai import ad_research as AR
    monkeypatch.setattr(AR, "research", lambda *a, **k: {"sources": [{"source": "Meta Ad Library", "status": "blocked", "detail": "login wall"}], "winners": []})
    md, ev, rows = ID.ideas("campaign ideas", U)
    assert len(rows) >= 5 and rows[0][6] >= rows[-1][6]
    for k in EX.TASKS:
        title, md, ev, ai = EX.run(k, f"{k} please", U)
        assert len(md) > 150, k

def test_swarm_registration():
    chat.register()
    assert {"media_buyer", "copywriter", "ad_designer", "ideation", "editor", "growth_task"} <= set(agent.TOOLS)
    assert goals.classify("run my growth team for a fitness offer") == "growth"
    steps = goals.plan("growth team", "growth")
    assert [s[1] for s in steps][1:6] == ["role_ideas", "role_copy", "role_design", "role_edit", "role_media_plan"]
    assert all(s[1] in goals.TOOLS for s in steps)

def test_editor_not_hijacked_by_claim_guard():
    t = "editor: Our programme is guaranteed to make you lose 20kg. Click here or book a call or DM us."
    assert agent._claim_guard(t, True) is None
    assert chat.route(t, None, U)[0]["calls"][0]["tool"] == "editor"


def test_teardown_reads_public_ad_library(monkeypatch):
    from operator_ai import ad_research as AR
    ad = {"advertiser": "Acme Fitness", "body": "Still stuck at the same weight? Here's the 3-step process our clients use. Book a free call.", "days": 41, "video": True,
          "multi_versions": True, "headline": "Free call", "cta": "Book now"}
    fake = lambda *a, **k: {"sources": [{"source": "Meta Ad Library", "status": "ok", "detail": "9 ads"}], "winners": [ad], "keyword": "fat loss coach", "when": "01 Nov 2026"}
    md = EX.teardown({"niche": "fat loss coaches", "offer": "12-week programme"}, "competitor teardown", research=fake)
    assert "live, public Meta Ad Library" in md and "Acme Fitness" in md and "41" in md and "Still stuck" in md
    blocked = EX.teardown({"niche": "x"}, "t", research=lambda *a, **k: {"sources": [{"source": "Meta Ad Library", "status": "blocked", "detail": "login"}], "winners": []})
    assert "template" in blocked and "blocked" in blocked

def test_quality_guards_from_ai_spotcheck():
    # findings from the real-AI spot check: new members have no profile -> use the request; invented stats/results get flagged
    assert core.from_request("plan a campaign at £30/day to get leads for my fat loss coaching for busy mums") == {"offer": "fat loss coaching", "audience": "busy mums", "price": None, "promise": None}
    f = core.facts("nobody-has-this-profile", "ideas for my yoga studio for new mums")
    assert f["niche"] == "new mums" and f["offer"] == "yoga studio"
    s = core.scrub("The shift that helped 47 busy mums drop a dress size. Lose 10kg in 2 weeks.")
    assert "47" not in s and "10kg" not in s and "[PROOF" in s
    md, sc = ED.review("We are really excited to announce our amazing programme. It is guaranteed to make you lose 10kg in 2 weeks. Join now.", token_budget=0)
    rev = md.split("## Revised version")[1]
    assert "10kg" not in rev and "guaranteed" not in rev and "amazing" not in rev and "book a call" not in rev and sc["after"] > sc["before"]


def test_swarm_runs_in_a_bare_ticker_process(tmp_path):
    """Staging QA: a process that only imports goals (no chat turn, no agent import) must still run role_* members."""
    import os, subprocess, sys, textwrap
    code = textwrap.dedent('''
        import time, sys
        from operator_ai import db, auth, goals
        db.init(); auth.init()
        assert "role_ideas" not in goals.TOOLS
        auth.create_user("qa_coach", "coach", "QA coach")
        u = dict(db.q("SELECT * FROM users WHERE username='qa_coach'", one=True))
        rid = goals.start(u, "run my growth team for my online yoga classes for new runners")["id"]
        for _ in range(120):
            goals.tick(); r = goals.get(rid)
            if r["status"] not in ("queued", "running"): break
            time.sleep(0.5)
        bad = [(s["tool"], s["status"], s.get("error")) for s in r["steps"] if s["status"] != "done"]
        print(r["status"], bad); sys.exit(0 if r["status"] == "done" and not bad else 1)
    ''')
    env = {**os.environ, "OPERATOR_DATA_DIR": str(tmp_path), "OPERATOR_LLM_STUB": "1", "OPERATOR_LLM_STUB_MS": "0"}
    p = subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env, capture_output=True, text=True, timeout=240)
    assert p.returncode == 0, (p.stdout[-800:], p.stderr[-1500:])
