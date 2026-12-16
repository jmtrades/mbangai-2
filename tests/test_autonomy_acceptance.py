"""Master AJ-7 / ADDENDUM 3.3: autonomy acceptance tests (task given once, the system completes the steps, evidence trail).

A-INJECT and A-FUL live in tests/test_addendum_g_agent.py. This file adds A-REV, A-LOOM, A-LEAD, A-PROSPECT, A-WEBINAR,
A-ONBOARD, A-ACCT, A-REPORT and A-ADS. Each test gives ONE trigger (a member message, a form submit or a time jump) and then
only advances time or approves cards through the real queue route. Where a step is not built (or needs a connection) the test
asserts the honest state (blocked / not created / 0 credits) with a `GAP:` comment naming the missing piece; it never fakes
success. Offline: every fetch, transcript, search, calendar, Meta call and model answer is faked; no real send."""
import contextvars
import datetime as dt
import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

from operator_ai import credits, db, exec_hub as hub, llm, tenancy, usage, workers

PW = "correct-horse-battery-1"
PROF = {"business_name": "Dad Fit 12", "offer": "a 12-week strength coaching plan for busy dads", "avatar": "dads over 40 who work full time",
        "result": "get strong in 20 minutes, three times a week", "pain": "no time to train", "price": 450, "currency": "GBP",
        "niche": "fitness coaching"}
PAGE_TEXT = ("Busy dads over 40: get strong in 20 minutes, three times a week. My 12-week coaching plan fits around work and family. "
             "You get a weekly call, a simple training plan and a food guide. Book a free call to see if it suits you.")
LOOM_TEXT = ("Hi, I'm Tom. In this video I show busy dads how to get strong in 20 minutes, three times a week. "
             "Most dads think they need two hours a day. My 12-week plan fits around work and family. "
             "Book a call and I'll show you how it works. Here is what a normal week looks like on the plan. Monday is a short strength "
             "session at home with two dumbbells. Wednesday is the same, with a little more weight. Friday is a longer session if you have "
             "the time, or a short one if you don't. Every Sunday we have a ten minute check-in call and I adjust the plan for the week "
             "ahead around your shifts and your kids. That's it. If that sounds like you, the link to book is under this video.")
GOOD = [{"key": "hook", "score": 8, "issue": "Strong opening.", "quote": "get strong in 20 minutes", "fix": "Keep it.", "refs": []},
        {"key": "headline", "score": 8, "issue": "Says who and what.", "quote": "Busy dads", "fix": "Keep it.", "refs": []},
        {"key": "open", "score": 8, "issue": "Opens on the viewer.", "quote": "busy dads", "fix": "Keep it.", "refs": []},
        {"key": "proof", "score": 3, "issue": "No proof shown.", "quote": "", "fix": "Add a real client story if you have one.", "refs": []},
        {"key": "friction", "score": 7, "issue": "One action.", "quote": "Book a", "fix": "Keep it.", "refs": []},
        {"key": "strategy", "score": 6, "issue": "Clear plan.", "quote": "12-week", "fix": "Name the outcome.", "refs": []},
        {"key": "cta", "score": 9, "issue": "One ask.", "quote": "Book a", "fix": "", "refs": []}]


# ------------------------------------------------------------------------------------------------------------- shared harness
def _no_model(*a, **k): raise llm.LLMError("model faked off in tests")


@pytest.fixture
def sends(monkeypatch):
    """Every outbound path a real send could take raises and is recorded. A test ends by asserting this list is empty."""
    hits = []
    def no_network(*a, **k):
        hits.append(a[:1]); raise AssertionError("a test touched the network")
    import httpx, smtplib, urllib.request
    for f in ("post", "get", "request", "put", "delete"): monkeypatch.setattr(httpx, f, no_network)
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    monkeypatch.setattr(smtplib, "SMTP", no_network); monkeypatch.setattr(smtplib, "SMTP_SSL", no_network)
    try:
        from operator_ai.live import net
        monkeypatch.setattr(net, "request", no_network)
    except Exception: pass
    from operator_ai import external
    monkeypatch.setattr(external, "snippets", lambda *a, **k: [])
    return hits


@pytest.fixture
def ws(monkeypatch, sends):
    """A fresh client workspace with a signed-in owner, a saved profile, credits, the model off and the network blocked."""
    for k in ("OPERATOR_SEARCH_PROVIDER", "BRAVE_SEARCH_API_KEY", "SERPAPI_API_KEY", "OPERATOR_BILLING_V2"): monkeypatch.delenv(k, raising=False)
    with db.use(db.DB): db.init()
    t = f"aj{uuid.uuid4().hex[:8]}"
    owner = f"owner.{t}@dadfit-coaching.co.uk"
    tenancy.provision(t, f"AJ-7 {t} (TEST DELETE ME)", "client", owner_username=owner, owner_password=PW)
    tenancy.add_login(owner, t)
    from operator_ai.app import app
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    assert c.post("/api/auth/login", json={"username": owner, "password": PW}).status_code == 200
    monkeypatch.setattr(llm, "chat", _no_model)
    monkeypatch.setattr(llm, "available", lambda: False)
    with tenancy.use(t):
        db.init(); hub.load_areas(); hub._init(); workers.init()
        credits.set_plan("growth"); credits._wallet()
        workers.put_profile(owner, PROF, "test")
        yield {"t": t, "owner": owner, "c": c, "user": {"username": owner, "role": "owner"}, "sends": sends}
    assert sends == [], f"real network/send attempted: {sends}"


def _queue(**where):
    out = []
    for r in db.q("SELECT * FROM queue ORDER BY id") or []:
        r = dict(r); r["meta"] = json.loads(r["meta"] or "{}") if isinstance(r["meta"], str) else (r["meta"] or {})
        if all(r.get(k) == v for k, v in where.items()): out.append(r)
    return out


def _ledger(ws):
    with tenancy.use(ws["t"]): return credits.history(50, member=False)


def _bal(ws):
    with tenancy.use(ws["t"]): return credits.balance()["balance"]


def _no_sends_recorded():
    """No queue row ever left the box and no send action ran in the exec hub."""
    assert not [r for r in _queue() if r["status"] in ("sent", "delivered")]
    if db.q("SELECT name FROM sqlite_master WHERE name='ex_actions'"):
        assert not db.q("SELECT * FROM ex_actions WHERE area IN ('email_send','sms_send') AND status='done' AND mode='live'")


def _chat(c, text, t=60):
    """One member message through the real chat route; waits for the turn to finish. -> (thread id, assistant message)."""
    A = "/api/mbang/agent"
    r = c.post(f"{A}/threads", json={"text": text}); assert r.status_code == 200, r.text
    j = r.json(); tid, mid = j["id"], j["message_id"]
    end = time.time() + t
    while time.time() < end:
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": return tid, m
        time.sleep(0.2)
    raise AssertionError("turn did not finish")


def _trail(m):
    """Every step update in the order it happened (label, status), consecutive repeats dropped: the turn's evidence trail."""
    out = []
    for e in m["meta"].get("events") or []:
        if e.get("t") == "step" and e.get("label") and (not out or out[-1] != (e["label"], e.get("status"))): out.append((e["label"], e.get("status")))
    return out


def _review_deliverables(ws):
    if not db.q("SELECT name FROM sqlite_master WHERE name='deliverables'"): return []
    return db.q("SELECT id FROM deliverables WHERE owner=? AND skill LIKE '%review%'", (ws["owner"],))


def _cards(m, kind): return [e for e in m["meta"].get("events") or [] if e.get("t") == "card" and e.get("kind") == kind]


def _reviewer_model(monkeypatch, criteria, tokens=4000, seen=None):
    """The scoring model answers with these criteria (metering tokens through the real path); every other model call is refused."""
    def chat(system, user, **kw):
        if "Work Reviewer" not in system: raise llm.LLMError("not this call")
        if seen is not None: seen.append(user)
        usage.record_llm({"total_tokens": tokens})
        return {"criteria": criteria, "summary": "Clear offer.", "top_fixes": ["Lead with the 20 minutes."], "rewrite": ""}, 1.0
    monkeypatch.setattr(llm, "chat", chat)


def _offline_review(monkeypatch):
    from operator_ai import tools, deep_review
    from operator_ai.agents import reviewer
    monkeypatch.setattr(tools, "search", lambda *a, **k: [])
    monkeypatch.setattr(reviewer, "programme_evidence", lambda *a, **k: [])
    monkeypatch.setattr(deep_review, "work", lambda *a, **k: None)


# ======================================================================================================== A-REV
def test_a_rev_review_by_link(ws, monkeypatch):
    """'Review my landing page https://fixture.example/lp': fetch step, rubric with quoted evidence, charged once; bad link 0 charge."""
    from operator_ai import browse
    fetched = []
    monkeypatch.setattr(browse, "check", lambda url: url)
    def read(url, shots=True, timeout_s=25, charge=True):
        fetched.append(url)
        if "broken" in url: raise browse.BrowseError("I couldn't open that page (it didn't load).")
        return {"url": url, "final_url": url, "title": "Dad Fit 12", "text": PAGE_TEXT + " " + PAGE_TEXT, "words": 120, "shots": None, "ms": 5}
    monkeypatch.setattr(browse, "read", read)
    _offline_review(monkeypatch)
    seen = []; _reviewer_model(monkeypatch, GOOD, seen=seen)
    c = ws["c"]; before = _bal(ws)
    tid, m = _chat(c, "Review my landing page https://fixture.example/lp")
    trail = _trail(m); labels = [lb for lb, _ in trail]
    assert fetched == ["https://fixture.example/lp"]                                       # the link was fetched, once
    i_open = next(i for i, lb in enumerate(labels) if lb.startswith("Opening the page"))   # ordered: fetch step, then the scored review
    i_done = next(i for i, (lb, st) in enumerate(trail) if lb.startswith("Reviewed:") and st == "done")
    assert i_open < i_done, trail
    assert seen and "Busy dads over 40" in seen[0] and "fixture.example/lp" not in seen[0].split("\n")[0]   # the reviewer read the PAGE
    card = _cards(m, "review")
    assert len(card) == 1 and card[0]["score"] is not None
    assert _cards(m, "page") and _cards(m, "page")[0]["url"] == "https://fixture.example/lp"
    # rubric with quoted evidence: every scored criterion's finding comes from the page (G17 strips quotes not in the work)
    assert [x for x in card[0]["criteria"] if x["score"] is not None]
    run = db.q("SELECT * FROM runs WHERE agent='reviewer' ORDER BY id DESC LIMIT 1", one=True)
    out = json.loads(run["output"] or "{}")
    quotes = [x["quote"] for x in out.get("criteria") or [] if x.get("quote")]
    assert quotes and all(q in PAGE_TEXT for q in quotes)
    # credits: ONE labelled ledger row for the turn, within the published per-turn cap
    rows = [r for r in _ledger(ws) if "Review my landing page" in str(r.get("detail") or "")]
    spent = before - _bal(ws)
    assert len(rows) == 1 and spent > 0 and spent <= usage.chat_cap() + 1e-6, (rows, spent)
    # GAP: ADDENDUM 3.3 wants a saved review deliverable and "charge = estimate"; the chat review (agent.t_review_work) saves no
    # deliverable (only the reviewer run + the chat card) and is metered by tokens, not quoted at price_book 'work_review' first.
    assert not _review_deliverables(ws)

    # bad link: nothing scored, 0 charged, a "No charge" row says why
    mid_bal = _bal(ws)
    _tid2, m2 = _chat(c, "Review my landing page https://broken.fixture.example/lp")
    assert not _cards(m2, "review") and any(st == "blocked" for _, st in _trail(m2))
    assert _bal(ws) == mid_bal
    assert any(r.get("kind") == "no_charge" for r in _ledger(ws))
    _no_sends_recorded()


# ======================================================================================================== A-LOOM
def test_a_loom_review_fetches_transcribes_and_quotes_the_transcript(ws, monkeypatch):
    """'Review this Loom https://www.loom.com/share/<fixture>': fetch + transcribe (mock), review quoting transcript lines."""
    from operator_ai import agent_ops
    got = []
    monkeypatch.setattr(agent_ops, "fetch_transcript", lambda url, max_secs=600: got.append(url) or {"text": LOOM_TEXT, "duration": 40})
    _offline_review(monkeypatch)
    seen = []; _reviewer_model(monkeypatch, GOOD, seen=seen)
    c = ws["c"]; before = _bal(ws)
    _tid, m = _chat(c, "Review this Loom https://www.loom.com/share/0123456789abcdef0123456789abcdef")
    assert got == ["https://www.loom.com/share/0123456789abcdef0123456789abcdef"]
    labels = [lb for lb, _ in _trail(m)]
    i_fetch = next(i for i, lb in enumerate(labels) if lb.startswith("Pulling the audio from the video"))
    i_tr = next(i for i, lb in enumerate(labels) if lb.startswith("Transcribed"))
    i_rev = next(i for i, lb in enumerate(labels) if lb.startswith("Reviewed:"))
    assert i_fetch < i_tr < i_rev, labels
    assert seen and "Most dads think they need two hours a day" in seen[0]
    run = db.q("SELECT * FROM runs WHERE agent='reviewer' ORDER BY id DESC LIMIT 1", one=True)
    quotes = [x["quote"] for x in json.loads(run["output"] or "{}").get("criteria") or [] if x.get("quote")]
    assert quotes and all(q in LOOM_TEXT for q in quotes)                                   # every finding quotes a transcript line
    assert len(_cards(m, "review")) == 1 and before - _bal(ws) > 0
    # GAP: no review deliverable is saved for a chat review (same as A-REV).
    assert not _review_deliverables(ws)

    # no downloader / private video: honest blocked step, 0 credits
    def boom(url, max_secs=600): raise FileNotFoundError("yt-dlp")
    monkeypatch.setattr(agent_ops, "fetch_transcript", boom)
    b2 = _bal(ws)
    _tid, m2 = _chat(c, "Review this Loom https://www.loom.com/share/ffffffffffffffffffffffffffffffff")
    assert not _cards(m2, "review") and _bal(ws) == b2
    _no_sends_recorded()


# ======================================================================================================== A-PROSPECT
COACHES = [("Amy", "amyfit"), ("Ben", "benlifts"), ("Cara", "carastrong"), ("Dan", "danmoves"), ("Eve", "evetrains"), ("Finn", "finnfit"),
           ("Gina", "ginagains"), ("Hal", "halhiit"), ("Isla", "islaathletic"), ("Jon", "jonjacked"), ("Kim", "kimkettle"), ("Leo", "leolean")]


def _ig_hits(q, n=10):
    return [{"title": f"{nm} Hart | Online Fitness Coach (@{h}) • Instagram photos and videos", "url": f"https://www.instagram.com/{h}/",
             "snippet": f"Online fitness coach for busy parents. 12-week programme. Book a call: calendly.com/{h}"} for nm, h in COACHES]


def test_a_prospect_finds_saves_and_drafts_openers_never_sends(ws, monkeypatch):
    """'Find 10 fitness coaches on Instagram and draft openers': search (mock API), 10 saved prospects with evidence URLs,
    10 opener drafts pending, 0 sends."""
    from operator_ai import lead_search as LS
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave"); monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-not-real")
    queries = []
    monkeypatch.setattr(LS, "search", lambda q, n=10: queries.append(q) or _ig_hits(q, n))
    before = _bal(ws)
    _tid, m = _chat(ws["c"], "Find 10 fitness coaches on Instagram and draft openers")
    assert queries, "the search API was never called"
    trail = _trail(m)
    assert trail and trail[-1][1] == "done", trail
    leads = [dict(r) for r in db.q("SELECT * FROM leads WHERE tier='prospect' ORDER BY id")]
    assert len(leads) == 10, [l["name"] for l in leads]
    for l in leads:
        p = json.loads(l["answers"] or "{}")["prospect"]
        assert p["url"].startswith("https://www.instagram.com/") and p["evidence_urls"] and p["contacted"] is False
        assert l["status"] == "new"
    ops = _queue(agent="outreach", kind="opener")
    assert len(ops) == 10 and all(q["status"] == "pending" and q["meta"].get("draft_only") for q in ops)
    assert {q["meta"]["lead_id"] for q in ops} == {l["id"] for l in leads}            # one opener per saved prospect
    assert _cards(m, "leads") and len(_cards(m, "leads")[0]["items"]) == 10
    spent = before - _bal(ws)
    assert spent >= 0 and spent <= usage.chat_cap() + 1e-6
    _no_sends_recorded()


# ======================================================================================================== A-ADS
@pytest.fixture
def meta_practice(monkeypatch, tmp_path):
    """The mock Meta account: the practice Graph behind a MockTransport that fails anything else; launches run inline."""
    import httpx
    from operator_ai import meta_ads, meta_graph
    from operator_ai.live import net
    net.set_sleep(lambda s: None); monkeypatch.setattr(meta_ads, "SYNC", True)
    fake = meta_graph.PracticeGraph(); meta_graph._PRACTICE = fake
    net.set_transport(httpx.MockTransport(lambda r: httpx.Response(599)))
    imgs = []
    for i in range(2):
        p = tmp_path / f"pack{i}.png"; p.write_bytes(b"\x89PNG ad pack " + uuid.uuid4().bytes); imgs.append(str(p))
    yield {"fake": fake, "imgs": imgs}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None


def test_a_ads_launch_builds_paused_waits_for_spend_approval_then_launches_once(ws, meta_practice, monkeypatch):
    """'Launch a £20/day test for this ad pack' with a mock Meta account: spec built PAUSED, spend approval card with caps; on
    approval one launch, then read-back. A kill rule should be scheduled (it is not: see GAP)."""
    from operator_ai import agent_meta as AM, meta_ads, agent_schedules as AS
    fake = meta_practice["fake"]
    # GAP: meta_launch reads finished creative_jobs only (agent_meta.creative_inputs); an ad pack deliverable (ad_pack.py) is not an
    # input, so the pack's two finished images are handed to it here.
    pack = [{"kind": "image", "path": meta_practice["imgs"][i], "thumb": None, "headline": f"Strong in 20 minutes ({i + 1})",
             "text": "Book a free call", "cta": "BOOK_NOW", "preview_url": f"/api/assistant/creatives/pack{i}.png", "job": f"pack{i}"} for i in range(2)]
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: list(pack))
    _tid, m = _chat(ws["c"], "Launch a £20/day test for this ad pack https://dadfit.example/apply")
    assert fake.requests == []                                                       # nothing created or spent before the tap
    prev = _cards(m, "meta_preview")
    assert prev and prev[-1]["action"]["id"], m["meta"].get("events")
    a = prev[-1]["action"]; s = a["summary"]
    assert a["status"] == "awaiting" and s["daily_txt"] == "£20/day" and s["max_total_txt"] and s["end_txt"]   # caps on the card
    card = _queue(agent="meta_ads", kind="meta-launch")
    assert len(card) == 1 and card[0]["status"] == "pending" and card[0]["meta"]["meta_action"] == a["id"]
    r = ws["c"].post(f"/api/queue/{card[0]['id']}/decide", json={"decision": "approved"})
    assert r.status_code == 200, r.text
    act = db.q("SELECT status FROM meta_actions WHERE id=?", (a["id"],), one=True)
    assert act["status"] == "done", act
    ps = [x for x in fake.requests if x["method"] == "POST"]
    camps = [x for x in ps if x["path"].endswith("campaigns")]
    assert len(camps) == 1 and camps[0]["args"]["status"] == "PAUSED"                 # exactly one launch, built PAUSED
    sets = [x["args"] for x in ps if x["path"].endswith("adsets")]
    assert sets and all(x["status"] == "PAUSED" and x.get("end_time") for x in sets)
    assert sum(int(x["daily_budget"]) for x in sets) == 2000                          # £20/day in pence across the ad sets
    acts = [x for x in ps if x["args"].get("status") == "ACTIVE"]
    assert acts and ps.index(acts[0]) > max(ps.index(x) for x in ps if x["path"].endswith("/ads"))
    cid = meta_ads.campaigns()[0]["campaign_id"]
    assert meta_ads.campaigns()[0]["status"] == "ACTIVE"
    i_on = max(i for i, x in enumerate(fake.requests) if x["method"] == "POST" and x["path"].strip("/") == cid and x["args"].get("status") == "ACTIVE")
    assert any(x["method"] == "GET" and x["path"].strip("/") == cid for x in fake.requests[i_on:]), "no read-back after the launch"
    # GAP: ADDENDUM 3.3 wants a kill rule scheduled at launch; meta_ads._run schedules nothing (only the separate chat tool
    # meta_schedule creates a daily check). Asserting the honest state: no schedule exists for this member.
    assert not [x for x in AS.items(ws["owner"]) if "meta" in json.dumps(x).lower() or "kill" in json.dumps(x).lower()]
    _no_sends_recorded()


# ======================================================================================================== A-ONBOARD
WIZARD = {"business": {"business_name": "Dad Fit 12", "offer": "a 12-week strength coaching plan for busy dads", "price": "450"},
          "audience": {"avatar": "Dads over 40 who work full time", "result": "Strong in 20 minutes, three times a week", "timeframe_days": "84", "proof": ""},
          "voice": {"tone": "Direct and warm, no hype", "voice_samples": "You don't need two hours a day. You need twenty minutes and a plan."},
          "brand": {"brand_style": "Black and orange", "website": "https://dadfit.example", "links": "https://cal.example/dadfit", "assets": "A free 7-day plan"},
          "goals": {"goal_90d": "10 new clients a month", "bottleneck": "Not enough booked calls", "channels": "Instagram"},
          "yours": {"niche": "strength coaching for busy dads", "pain": "no time to train"},
          "autonomy": {"ad_cap_month": "0", "credits_cap": "0"}}


def _onboard(c):
    for step, data in WIZARD.items():
        r = c.post("/api/tenant/onboard", json={"step": step, "data": data}); assert r.status_code == 200, (step, r.text)
    r = c.post("/api/tenant/onboard", json={"step": "done"}); assert r.status_code == 200, r.text
    return r.json()


def test_a_onboard_wizard_creates_profile_schedules_plan_and_welcome(ws):
    """Complete the 7-step wizard (A22): profile saved, default schedules, first-week plan goal, welcome deliverable."""
    from operator_ai import agent_schedules as AS
    c = ws["c"]
    assert [s["id"] for s in c.get("/api/tenant/onboard").json()["steps"]] == list(WIZARD)          # the 7 steps
    before = _bal(ws)
    s = _onboard(c)
    assert s["done"] and not s["needed"]
    p = c.get("/api/profile").json()["data"]
    assert p["business_name"] == "Dad Fit 12" and p["goal_90d"] == "10 new clients a month" and p["avatar"].startswith("Dads over 40")
    assert db.q("SELECT id FROM audit WHERE action='onboard_done' AND actor=?", (ws["owner"],))
    kinds = [x.get("kind") for x in AS.items(ws["owner"])]
    assert kinds.count("weekly_report") == 1                                          # default weekly report schedule
    # GAP: ADDENDUM 3.2 #5 default automations at onboarding completion: no weekly check-in prompt schedule and no daily lead
    # follow-up sweep schedule are created (member_onboard.post_onboard only calls _weekly_report_default).
    assert "checkin" not in kinds and "lead_followups" not in kinds
    # GAP: no first-week build plan goal (offer -> funnel -> ads -> follow-ups) is created in goal_engine at completion.
    goals = db.q("SELECT id FROM ge_goals WHERE member=?", (ws["owner"],)) if db.q("SELECT name FROM sqlite_master WHERE name='ge_goals'") else []
    assert goals == []
    # GAP: no welcome deliverable is saved at completion.
    dels = db.q("SELECT id FROM deliverables WHERE owner=?", (ws["owner"],)) if db.q("SELECT name FROM sqlite_master WHERE name='deliverables'") else []
    assert dels == []
    assert _bal(ws) == before                                                         # onboarding is free
    _no_sends_recorded()


# ======================================================================================================== A-ACCT
def test_a_acct_missed_weekly_checkin_nudges_in_app_and_shows_no_record(ws, monkeypatch):
    """A missed weekly check-in (time travel): an in-app nudge, a queued email nudge only if email is connected, 'No record' never 0."""
    from operator_ai import member_journey as MJ, notifications
    c = ws["c"]
    r = c.post("/api/checkin", json={"outreach": 40, "conversations": 6, "booked": 2, "shown": 2, "closed": 1, "cash": 450, "mood": 4})
    assert r.status_code == 200 and r.json()["status"]["level"] != "no_record", r.text
    assert c.get("/api/checkin").json()["nudge"] is None                              # checked in this week: no nudge
    q0 = len(_queue())
    real = MJ.week_of
    later = dt.date.fromisoformat(real()) + dt.timedelta(days=9)                       # time travel: Wednesday of next week, no check-in yet
    monkeypatch.setattr(MJ, "week_of", lambda d=None: real(d or later))
    v = c.get("/api/checkin").json()
    assert v["nudge"] and v["nudge"]["in_app"] is True and v["nudge"]["sent"] is False and "No check-in yet this week" in v["nudge"]["text"]
    assert v["weeks"][0]["record"] == "no record" and "outreach" not in v["weeks"][0]       # "No record", never a 0 row
    assert v["status"]["level"] == "no_record" and v["status"]["actual"] is None
    assert any("no record" in f for f in v["status"]["flags"])
    assert MJ.actual(v["weeks"][1]) and MJ.actual(v["weeks"][1])["outreach"] == 40    # last week's real numbers are kept
    # Email is not connected in this workspace, so no email nudge is queued (correct). GAP: even when connected there is no member
    # email nudge path (only the cohort sweep agents/accountability.run for students); and the in-app nudge is computed on read,
    # never written to the bell (notifications) by a scheduled check.
    assert len(_queue()) == q0
    assert not [n for n in notifications.items(ws["owner"]) if "check-in" in json.dumps(n).lower()]
    _no_sends_recorded()


# ======================================================================================================== A-REPORT
def test_a_report_seven_days_after_onboarding(ws):
    """Time travel 7 days after onboarding: a weekly report deliverable with provenance on every number, an in-app notification,
    0 sends (the optional email copy waits as a pending draft)."""
    from operator_ai import agent_schedules as AS, notifications, weekly_report as WR
    _onboard(ws["c"])
    sch = [x for x in AS.items(ws["owner"]) if x["kind"] == "weekly_report"]
    assert len(sch) == 1
    now = time.time() + 7 * 86400 + 60
    assert sch[0]["next_run"] <= now
    AS.tick(now, hub=False)                                                           # the scheduler's own clock tick, 7 days on
    reps = db.q("SELECT * FROM deliverables WHERE owner=? AND skill='report'", (ws["owner"],))
    assert len(reps) == 1
    meta = json.loads(reps[0]["meta"])
    assert meta["weekly_report"] and meta["no_ai"] and meta["numbers"]
    assert all(n.get("source") for n in meta["numbers"])                              # provenance on every number
    assert any(n["value"] == WR.NO_RECORD for n in meta["numbers"])                   # nothing recorded reads "no record", never 0
    assert any(n["title"] == "Your weekly report is ready" for n in notifications.items(ws["owner"]))
    mail = _queue(agent="weekly_report")
    assert len(mail) == 1 and mail[0]["status"] == "pending" and mail[0]["meta"]["to_self"] and mail[0]["meta"]["deliverable_id"] == reps[0]["id"]
    assert mail[0]["meta"]["provenance"] == meta["numbers"]
    run = [x for x in AS.items(ws["owner"]) if x["id"] == sch[0]["id"]][0]
    assert [r["status"] for r in run["runs"]] == ["done"] and run["next_run"] > now   # evidence: one run row, next check time set
    AS.tick(now + 60, hub=False)
    assert len(db.q("SELECT * FROM deliverables WHERE owner=? AND skill='report'", (ws["owner"],))) == 1   # once per week
    _no_sends_recorded()


# ======================================================================================================== A-LEAD
LEAD_TO = "sam.lee@acme-coaching.co.uk"     # not an example/.invalid domain: those are always practice and never booked
SLOTS = [{"when": "Tue 24 Nov 10:00", "start": "2026-11-24T10:00:00+00:00", "minutes": 30},
         {"when": "Wed 25 Nov 14:00", "start": "2026-11-25T14:00:00+00:00", "minutes": 30},
         {"when": "Thu 26 Nov 11:00", "start": "2026-11-26T11:00:00+00:00", "minutes": 30}]


def _calendar(monkeypatch):
    """A connected, live calendar (mock): free slots are read from it, a booking is confirmed by it. Records every call."""
    calls = []
    real_mode = hub.mode
    monkeypatch.setattr(hub, "mode", lambda aid: "live" if aid == "booking" else real_mode(aid))
    def propose(area, op, payload, user, *a, **k):
        calls.append((area, op, dict(payload)))
        assert area == "booking", area
        if op == "slots": return {"status": "done", "id": 900, "result": {"rows": SLOTS, "tz": "Europe/London"}}
        if op == "book": return {"status": "done", "id": 901, "mode": "live", "result": {"event_id": "evt-1", "start": payload["start"]}}
        raise AssertionError(op)
    monkeypatch.setattr(hub, "propose", propose)
    return calls


def test_a_lead_form_submit_capture_qualify_book(ws, monkeypatch):
    """A lead submits the hosted funnel form; with no member message: lead row, score + status, booking draft with real free slots,
    3/7/14 follow-ups queued. Approving the booking: one calendar event, lead booked. A STOP reply suppresses everything."""
    from operator_ai import sites, notifications, lead_followups as LF, pipeline
    from operator_ai.app import app
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    cal = _calendar(monkeypatch)
    site = sites.build("vsl", ws["user"], "# Dad Fit 12\nA 12-week strength plan for busy dads.", "Dad Fit 12 funnel",
                       ask="a landing page and a booking page")
    lead_c = TestClient(app, raise_server_exceptions=False)                                # an anonymous visitor, not the member
    def visitor_post(*a, **k):   # a stranger's request carries no workspace context from this test's own thread
        return contextvars.Context().run(lead_c.post, *a, **k)
    t0 = time.time()
    r = visitor_post(f"/s/{site['slug']}/submit", data={"_page": site["pages"][0]["key"], "name": "Sam Lee", "email": LEAD_TO, "phone": "07700900123",
                                                       "message": "Revenue about 20k a month, ready to start now, I decide. Too many no-shows."},
                    follow_redirects=False)
    assert r.status_code == 303 and "e=email" not in r.headers["location"], (r.status_code, r.headers.get("location"))
    lead = db.q("SELECT * FROM leads WHERE email=?", (LEAD_TO,), one=True)
    assert lead and lead["status"] == "new" and lead["source"].startswith("funnel:")             # 1. the lead row
    assert any("New lead" in n["title"] for n in notifications.items(ws["owner"]))               # the member's bell
    # GAP: nothing qualifies a hosted-form lead. sites.site_submit -> autofunnel.capture_lead only inserts the row; the pipeline's
    # 'qualify_lead' job (pipeline._qualify -> agents/sales.run) is never enqueued, so there is no score, no booking draft with free
    # slots and no 3/7/14 follow-ups after the submit. Honest state asserted:
    assert lead["score"] is None and not _queue(channel="calendar") and not [q for q in _queue() if q["meta"].get("lead_id") == lead["id"]]
    assert cal == []                                                                              # the calendar was never read

    # Time travel 3 days: the daily no-reply sweep is the only autonomous step that reaches this lead.
    # Fixed (c87 push 3): a hosted-form lead stores answers as a JSON list; lead_followups._meta now treats that as no answers,
    # so one lead can no longer abort the whole workspace sweep.
    LF.sweep(now=t0 + 3 * 86400 + 60, owner=ws["owner"])
    swept = [q for q in _queue() if q["meta"].get("lead_id") == lead["id"]]
    assert all(q["status"] == "pending" for q in swept)                                          # anything drafted waits for approval

    # Fixed (c87 push 3): the 'qualify_lead' job handler (pipeline._qualify -> agents/sales.run -> score_lead) now scores a
    # hosted-form lead (list-shaped answers count as none; nothing is assumed). GAP still open: the submit doesn't enqueue it.
    out = pipeline._qualify({"lead_id": lead["id"], "use_ai": False})
    assert out.get("tier") in ("hot", "warm", "cold") and isinstance(out.get("score"), (int, float)), out
    assert all(q["status"] == "pending" for q in _queue() if q["meta"].get("lead_id") == lead["id"])   # drafts only, nothing sent

    # STOP: a second lead from the same form replies STOP. GAP: there is no inbound-reply route for funnel leads, so the reply is
    # written onto the lead row here (the field optout.lead_opted_out reads); the opt-out check runs before the crashing scorer.
    visitor_post(f"/s/{site['slug']}/submit", data={"_page": site["pages"][0]["key"], "name": "Alex Kerr", "email": "alex.kerr@kerr-fitness.co.uk",
                                                    "message": "Interested"}, follow_redirects=False)
    l2 = db.q("SELECT * FROM leads WHERE email='alex.kerr@kerr-fitness.co.uk'", one=True)
    assert l2 and l2["status"] == "new"
    db.x("UPDATE leads SET message=? WHERE id=?", ("STOP", l2["id"]))                         # their reply, verbatim
    # Fixed (c87 push 3): the job handler returns opted_out instead of erroring (and being retried) after stopping the lead.
    assert pipeline._qualify({"lead_id": l2["id"], "use_ai": False}) == {"lead_id": l2["id"], "opted_out": True}
    assert db.q("SELECT status FROM leads WHERE id=?", (l2["id"],), one=True)["status"] == "opted_out"
    assert not [q for q in _queue() if q["meta"].get("lead_id") == l2["id"]]                   # nothing drafted for them
    assert LF.suppressed(dict(db.q("SELECT * FROM leads WHERE id=?", (l2["id"],), one=True))) == "opted_out"
    _no_sends_recorded()



# ======================================================================================================== A-WEBINAR
WEBINAR_ASK = "Plan and launch my webinar on strength training for busy dads next Thursday 7pm"


def test_a_webinar_plan_launch_run_and_follow_through(ws, monkeypatch):
    """One message: one plan with script, slides, registration page (draft), room, ICS, reminder ladder (queued with send_at) and
    an ad pack (practice). Publish waits for approval. After approval and time travel past the event (room fixture with 3 attendees):
    heat scores, CRM updates, follow-ups queued, replay page."""
    from operator_ai import sites, webinar_system as WS
    from operator_ai.app import app
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    c = ws["c"]
    _tid, m = _chat(c, WEBINAR_ASK)
    trail = [lb for lb, _ in _trail(m)]
    order = ["Planning the webinar", "Planned:", "Building registration", "Built ", "Scheduled "]
    idx = [next(i for i, lb in enumerate(trail) if lb.startswith(p)) for p in order]
    assert idx == sorted(idx), trail                                                     # ordered step rows
    site = _cards(m, "site")[0]["site"]; slug = site["slug"]
    eid = sites._meta(slug)["webinar"]; ev = WS.load(eid)
    assert ev["plan"]["slides"] and ev["plan"]["run_of_show"]                            # script (run of show) + slides
    assert {"register", "confirm"} <= {p["key"] for p in site["pages"]}                  # registration page built...
    assert not (sites._meta(slug).get("published") or {}).get("url")                     # ...as a DRAFT ("launch" did not publish it)
    starts = dt.datetime.fromtimestamp(ev["when"]["starts"], sites.UK)
    assert starts.weekday() == 3 and starts.hour == 19 and ev["when"].get("picked", True)   # next Thursday 7pm UK, as asked
    ladder = ev["plan"]["sequence"]["reminders"]
    assert [x["when"] for x in ladder][:2] == ["confirm", "24h before"] and any(x["when"] == "at start" for x in ladder)
    assert not _queue(agent="webinar_system")                                            # nobody registered: nothing queued yet
    # GAP: no ad pack (practice) is produced by this path (areas/webinar.t_webinar builds plan + pages + room + ICS only), and no
    # goal_engine goal is opened: the step trail lives only in the chat turn.
    assert not ev.get("ads") and not [e for e in m["meta"].get("events") or [] if e.get("kind") in ("ads", "ad_pack")]
    assert not (db.q("SELECT id FROM ge_goals WHERE member=?", (ws["owner"],)) if db.q("SELECT name FROM sqlite_master WHERE name='ge_goals'") else [])

    lead_c = TestClient(app, raise_server_exceptions=False)
    def visitor(method, *a, **k): return contextvars.Context().run(getattr(lead_c, method), *a, **k)
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    assert visitor("get", f"/s/{slug}/register").status_code == 404                     # a draft: strangers see nothing
    assert visitor("get", f"/w/{eid}/event.ics").status_code == 404
    # Publish waits for the member: the "Approve & go live" tap.
    r = c.post(f"/api/mbang/sites/{slug}/publish"); assert r.status_code == 200, r.text
    assert (sites._meta(slug).get("published") or {}).get("url")
    # GAP: this publish leaves no approval row (queue) bound to a content hash; the tap is recorded only on site.json "published".
    assert not _queue(kind="webinar-publish") and not _queue(agent="webinar_system")
    assert "BEGIN:VCALENDAR" in visitor("get", f"/w/{eid}/event.ics").text                # ICS once live

    # Keep the real weekday parser. Set only the registration clock relative to that event.
    # New registrants must not receive catch-up reminders due within 60 seconds or already past.
    from types import SimpleNamespace
    toks, expected = [], {}
    event_start = ev["when"]["starts"]
    for i, (nm, lead_time) in enumerate((("Ann Cole", 86461), ("Bob Diaz", 86460), ("Cat Eng", 3600))):
        email = f"{nm.split()[0].lower()}.{i}@dads-{i}.co.uk"
        registered = event_start - lead_time
        expected[email] = {"confirm": registered, "at start": event_start}
        if i == 0:
            expected[email]["24h before"] = event_start - 86400
        with monkeypatch.context() as clock:
            clock.setattr(WS, "time", SimpleNamespace(time=lambda now=registered: now))
            r = visitor("post", f"/s/{slug}/submit", data={"_page": "register", "name": nm, "email": email},
                        follow_redirects=False)
        assert r.status_code == 303 and "r=" in r.headers["location"], r.headers.get("location")
        toks.append(r.headers["location"].split("r=", 1)[1].split("&", 1)[0])
    rem = _queue(agent="webinar_system")
    assert rem and all(q["status"] == "pending" and q["meta"].get("send_at") for q in rem)   # the ladder, queued with send_at
    assert {q["meta"]["when"] for q in rem} >= {"confirm", "24h before", "at start"} and len({q["recipient"] for q in rem}) == 3
    assert all(q["meta"]["send_at"] <= ev["when"]["starts"] for q in rem)
    for email, times in expected.items():
        actual = [q["meta"] for q in rem if q["recipient"] == email]
        assert len(actual) == len(times)
        assert {q["when"]: q["send_at"] for q in actual} == times
    leads = db.q("SELECT * FROM leads WHERE email LIKE '%@dads-%'")
    assert len(leads) == 3                                                               # each registrant is a CRM lead

    # The room fixture: all 3 watch (the room's own ping route); then time travel past the end on the scheduler tick.
    for tok in toks:
        assert visitor("post", f"/w/{eid}/ping", json={"r": tok, "s": 30}).json()["ok"]
    assert WS.stats(eid)["attended"] == 3 if "attended" in WS.stats(eid) else sum(1 for p in WS.people(eid).values() if p["attended"]) == 3
    after = ev["when"]["starts"] + (ev["plan"].get("total_min") or 60) * 60 + 2 * 3600
    hub.tick(after)
    assert visitor("get", f"/w/{eid}/room?r={toks[0]}&replay=1").status_code == 200       # replay page
    # GAP: nothing happens after the event on its own. The attended follow-ups are drafted only when the member asks in chat
    # (webinar_system.queue(ev, "followup", seg="attended")); no-show follow-ups only with auto_noshow (set by a growth system);
    # no heat score is computed and the registrants' lead rows are not updated with attendance.
    assert [q for q in _queue(agent="webinar_system") if "follow" in (q["kind"] or "") or q["meta"].get("when", "").startswith("+")] == []
    leads = db.q("SELECT * FROM leads WHERE email LIKE '%@dads-%'")
    assert all(l["score"] is None and l["status"] == "new" for l in leads)
    _no_sends_recorded()
