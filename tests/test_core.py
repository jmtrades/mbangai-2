import json, os, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from operator_ai import corpus, index, guardrails, db, config, tools
from operator_ai.agents import coach, reviewer, sales, accountability, onboarding, fulfilment

@pytest.fixture(scope="module", autouse=True)
def setup():
    from operator_ai import seed
    db.init(); seed.seed(); index.get_index(rebuild=True)

def test_corpus_counts_and_readonly_paths():
    s = corpus.stats()
    assert s["transcripts"] == 99  # 100 course transcripts minus weekly_20 (content_policy.EXCLUDED)
    assert s["sops"] >= 30
    for d in corpus.list_documents():
        assert not d["path"].endswith((".bak", ".rejected")) and "INDEX.md" not in d["path"]

def test_retrieval_hits_expected_sops():
    ix = index.get_index()
    top = [r["chunk"].doc_id for r in ix.search("hammer them impressions frequency per lead", k=5)]
    assert any("hammer" in d.lower() for d in top)
    top = [r["chunk"].doc_id for r in ix.search("webinar registration page opt-in rate", k=5)]
    assert "sop:mastering_webinars" in top

def test_citations_point_to_real_lines():
    res = tools.search(["VSL script structure"], k=3)
    for e in tools.evidence_from(res):
        a, b = map(int, e["lines"].split("-"))
        lines = Path(e["path"]).read_text(errors="ignore").splitlines()
        assert 1 <= a <= b <= len(lines)
        first_words = " ".join(lines[a - 1].split()[:4])
        assert first_words and first_words[:20] in re.sub(r"\s+", " ", e["quote"])[:400], (e["path"], e["lines"], e["quote"][:120])
        cited = re.sub(r"\s+", " ", " ".join(lines[a - 1:b]))
        assert re.sub(r"\s+", " ", e["quote"]).strip()[:30] in cited, "quote is not drawn from the cited line range"

def test_verify_citations_strips_invented_refs():
    ev = [{"ref": "S1"}, {"ref": "S2"}]
    txt, used, bad = tools.verify_citations("A [S1]. B [S9]. C [S2, S7].", ev)
    assert used == ["S1", "S2"] and set(bad) == {"S9", "S7"} and "S9" not in txt

def test_coach_fallback_is_cited_and_honest():
    o = coach.run("What no-show rate is acceptable on booked calls?")
    assert o["citations"] or o["related"]
    assert o.get("mode") == "rules" or "doesn't cover" in o["answer"] or "lessons touch on" in o["answer"]
    o2 = coach.run("zzqx flurble wombat quantum")
    # Coach P1 (a43abe1a, 13 Nov): an answer with no valid citation is recorded as provenance "general" (it was "best_knowledge")
    # MASTER_FINAL A13 (20 Nov) supersedes the 03:11 "no refusals" order: a not-covered answer must open with the honest line and carry 0 citations
    assert o2["covered"] == "no" and o2.get("provenance") == "general" and o2.get("general_advice") is True and "doesn't cover" in o2["answer"] and not o2.get("citations")

def test_reviewer_heuristic_scores_and_cites():
    # G16: under 15 real words is not reviewed at all, so the heuristic check gets a short ad that is long enough to score
    o = reviewer.run("Unlock growth for your coaching business today! Click here, DM me, or book a call this week. Guaranteed results.", kind="ad")
    assert 0 <= o["score"] <= 100 and o["mode"] == "heuristic" and o["evidence"]
    assert any("guarantee" in f for f in o["checks"]["guardrail_flags"])

@pytest.mark.parametrize("text", ["There's a one-time setup fee of $500.", "Our retainer is $2k/mo.", "10% revenue share on cash collected.",
    "The investment is $3,000 upfront.", "Pricing starts at $997.", "Guaranteed results in 30 days.", "We made $2M for clients last year.",
    "Hope you're well, just checking in.", "I'm reaching out because I loved your page.", "As MBang says, this works.", "[TARGET $ needs numbers]",
    "We're going to add $40,000/month to Acme.", "Let's add $12K a month to your income."])   # P6 item 3: income promises block
def test_guardrail_blocks_pricing_claims_and_style(text):
    assert guardrails.check(text)["blocked"], text

@pytest.mark.parametrize("text", ["Let me help Acme grow through webinars, starting with the booked calls.",
    "Your cost per call is the lever.", "Tuesday 10:00 or Thursday 14:00 UK work for a quick look?"])
def test_guardrail_allows_outcome_targets(text):
    assert not guardrails.check(text)["blocked"], guardrails.check(text)

def test_queue_blocks_then_requires_clean_edit_and_never_sends():
    qid = db.enqueue(None, "test", "reply", "email", "x@example.invalid", "s", "Setup fee is $500", demo=True)
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "blocked_guardrail"
    r = db.decide(qid, "approved")
    assert r["status"] == "blocked_guardrail"
    r = db.decide(qid, "approved", body="Let me help Acme grow through webinars, starting with the booked calls.")
    assert r["status"] == "approved"
    acts = [a["action"] for a in db.q("SELECT action FROM audit")]
    assert "approve_refused_guardrail" in acts and "approved" in acts
    assert not any("sent" in a for a in acts)

def test_sales_agent_scores_targets_and_queues():
    lead = {"name": "Test Lead (DEMO)", "email": "t@example.invalid", "demo": 1, "answers": {"revenue": 20000, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "lots of no-shows on booked calls"}}
    o = sales.run(lead)
    # P6 item 3: no income figure for any lead (the old fixed range is gone)
    assert o["score"]["tier"] == "hot" and o["target_internal"]["figure"] is None
    assert o["drafts"]["reply"].startswith("Let me help your programme grow through webinars, starting with the booked calls that never show up.")
    big = sales.run({**lead, "name": "Big Lead (DEMO)", "answers": {**lead["answers"], "revenue": 300000}})
    assert big["drafts"]["reply"].splitlines()[0] == o["drafts"]["reply"].splitlines()[0]
    assert sales.target({"revenue": 2_000_000}, "warm")["figure"] is None and sales.target({"revenue": 2_000_000}, "cold")["figure"] is None
    items = db.q("SELECT * FROM queue WHERE run_id=(SELECT MAX(id) FROM runs WHERE agent='sales')")
    assert items and all(i["status"] in ("pending", "blocked_guardrail") for i in items)
    assert not any(i["kind"] == "booking" for i in items) and o["booking"]["mode"] in ("none", "link")   # G21: no calendar -> no placeholder booking row

def test_other_agents_run_offline():
    assert accountability.run()["students"]
    assert onboarding.run({"name": "On Test (DEMO)", "niche": "dentists", "demo": 1})["plan"]["days_30"]
    f = fulfilment.run({"name": "Client (DEMO)", "demo": 1, "model": {"monthly_goal": 30000, "offer_value": 3000, "close_rate": .2, "show_rate": .6, "book_rate": .1, "cost_per_lead": 10}})
    assert f["model"]["expected"]["sales"] == 10

def test_runs_have_visible_plan_and_tool_steps():
    r = db.q("SELECT trace FROM runs WHERE agent='coach' ORDER BY id DESC LIMIT 1", one=True)
    t = json.loads(r["trace"]); assert t["plan"] and t["steps"] and all("tool" in s for s in t["steps"])

def test_ui_white_label_and_demo_labels():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    html = c.get("/classic/").text
    assert config.BRAND in html and "i am mbang" not in html.lower() and "DEMO" in html
    assert all("(DEMO)" in s["name"] for s in c.get("/api/students").json() if s["demo"])
    assert c.get("/api/source", params={"path": "/etc/passwd"}).status_code == 403

def test_no_secrets_in_repo():
    root = Path(__file__).resolve().parent.parent
    key = os.environ.get("XAI_API_KEY", "")
    for p in root.rglob("*"):
        if any(x in p.parts for x in (".venv", ".git", "data", "backups", "__pycache__")) or not p.is_file(): continue
        t = p.read_text(errors="ignore")
        assert not re.search(r"xai-[A-Za-z0-9]{20,}", t), p
        if key: assert key not in t, p

def test_focus_window_picks_the_passage_part_that_matches_the_question():
    from operator_ai import tools, index
    text = ("Intro about something else entirely. " * 40) + "Ideally the warm-up videos are 1-3 minutes in length. " + ("Unrelated closing remarks here. " * 30)
    w = tools.focus_window(text, set(index.tokens("How long should the warm-up videos be?", expand=True)))
    assert "1-3 minutes" in w and len(w) <= 900
    assert tools.focus_window("short text", {"x"}) == "short text"

def test_consolidate_citations_prefers_main_lesson_and_keeps_support():
    from operator_ai import tools
    ev = [{"ref": "S1", "doc_id": "sop:main", "quote": "Exclude a three second video view audience from every ad set so nobody sees the same ad twice."},
          {"ref": "S2", "doc_id": "sop:main", "quote": "Each ad set gets its own daily budget with one creative per ad set in the test."},
          {"ref": "S3", "doc_id": "sop:side", "quote": "Exclude three second video viewers so nobody sees the same ad twice; frequency matters for retargeting."}]
    ans = "- Exclude a three second video view audience so nobody sees the same ad twice [S3].\n- Give each ad set its own daily budget [S2]. One creative per ad set [S2]."
    out = tools.consolidate_citations(ans, ev)
    assert "[S3]" not in out and "[S1]" in out and out.count("[S2]") == 2
    # a claim the main lesson does not state keeps its side source
    ans2 = "- Frequency matters for retargeting audiences [S3].\n- Each ad set gets its own daily budget [S2]. One creative per ad set [S2]."
    assert "[S3]" in tools.consolidate_citations(ans2, ev)

def test_answer_runs_during_ai_outage_are_excluded_from_scores():
    from operator_ai import evaluation
    assert evaluation.valid({"ai_fallback_share": 0.0}) and evaluation.valid({}) and not evaluation.valid({"ai_fallback_share": 0.26})

def test_reviewer_cta_rule_check_ignores_descriptive_verbs_and_counts_asks():
    from operator_ai.agents import reviewer
    good = "Dentists: 14 empty chairs a week.\nWe call every new enquiry within 5 minutes.\nTap 'Book a call' to see the 3-step follow-up."
    h = reviewer.heuristics(good, "ad"); assert h["cta_asks"] == 1 and h["cta_in_close"]
    bad = "Our agency helps businesses grow. Click the link to learn more, or DM me, or book a call today!"
    assert reviewer.heuristics(bad, "ad")["cta_asks"] == 3
    assert reviewer.heuristics("We do ads and SEO. Cheers.", "ad")["cta_asks"] == 0
    crit = reviewer.calibrate([{"key": "cta", "score": 5, "issue": "x"}], h, "ad"); assert crit[0]["score"] == 7
    crit = reviewer.calibrate([{"key": "cta", "score": 8, "issue": "x"}], reviewer.heuristics(bad, "ad"), "ad"); assert crit[0]["score"] == 4
    crit = reviewer.calibrate([{"key": "cta", "score": 3, "issue": "x"}], reviewer.heuristics("Click below to join now.", "vsl"), "vsl"); assert crit[0]["score"] == 3
