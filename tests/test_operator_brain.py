"""addendum c87a9f85 OB-10: acceptance tests for the operator brain (section 0c). Each scenario runs 14 simulated days against a scripted
sandbox account with one losing version, one winner (and, for ads, a platform warning in its own job). Pass means:
  * the loser is stopped at the taught threshold and the winner is scaled by the taught step, inside the member's caps;
  * a platform warning stops the job and asks;
  * every decision cites a playbook rule (lesson + line) or is labelled judgement;
  * every number in a timeline entry is a value that was read (or the member's own target / cap / the taught step);
  * the member is never asked to do an internal step, and nothing is changed, sent or spent before an approval.
No network, no AI, no credits."""
import json
import re

import pytest

from operator_ai import db, operator_brain as B, playbook

DAY = B.DAY


@pytest.fixture()
def owner():
    from tests.test_v2 import client
    c = client("owner")
    B.init()
    return c


def _run(jid, base, days, owner=None, approve=True):
    """One check per simulated day; approve whatever the brain queued (the owner's own tap through the real queue route)."""
    for d in range(days + 1):
        B.check(jid, base + d * DAY + 60)
        if approve and owner is not None:
            for q in _pending(jid):
                r = owner.post(f"/api/queue/{q['id']}/decide", json={"decision": "approved"})
                assert r.status_code == 200, r.text


def _pending(jid):
    out = []
    for q in db.q("SELECT * FROM queue WHERE agent='operator_brain' AND status='pending'"):
        m = json.loads(q["meta"] or "{}")
        if (m.get("brain") or {}).get("job") == jid: out.append(dict(q))
    return out


def _queued(jid):
    out = []
    for q in db.q("SELECT * FROM queue WHERE agent='operator_brain'"):
        m = json.loads(q["meta"] or "{}")
        if (m.get("brain") or {}).get("job") == jid: out.append({**dict(q), "meta": m})
    return out


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers_match(jid, names):
    """Every number in every entry is one of that decision's recorded (read) values."""
    for d in B.decisions(jid):
        text = d["entry"]
        for n in sorted(names, key=len, reverse=True): text = text.replace(n, "")
        allowed = set()
        for v in (d["shown"] or {}).values():
            if isinstance(v, (int, float)):
                allowed |= {round(float(v), 2), round(float(v), 1), float(round(float(v)))}
        for tok in _NUM.findall(text):
            x = float(tok.replace(",", ""))
            assert x in allowed or round(x, 1) in allowed, (tok, d["entry"], d["shown"])


def _every_decision_cites(jid):
    for d in B.decisions(jid):
        if d["rule"] is None: continue   # connect / warning / setup steps make no playbook decision
        t = d["trail"]
        assert t.get("judgement") is True and t.get("label") == playbook.JUDGEMENT or (t.get("lesson") and t.get("line")), d
        if t.get("judgement"): assert "judgement" in d["entry"].lower() or "my judgement" in d["entry"].lower()


def _no_internal_asks(jid):
    """next-da246 N12: no approval card for an internal step (analysis, waiting, building a draft); exactly one card per outward publish or
    send: an account change (pause / budget) or a built draft's publish. Every `draft` decision has a real deliverable and its one card."""
    qs = _queued(jid)
    for q in qs:
        b = q["meta"]["brain"]
        assert b.get("op") in ("pause", "set_budget") or (q["kind"] == "brain-draft" and b.get("deliverable")), q
    for d in B.decisions(jid):
        if d["action"] != "draft" or d["status"] != "applied": continue
        p = d["params"] if isinstance(d["params"], dict) else json.loads(d["params"] or "{}")
        assert p.get("deliverable_id") and db.q("SELECT 1 FROM deliverables WHERE id=?", (p["deliverable_id"],), one=True), d
        cards = [q for q in qs if q["kind"] == "brain-draft" and q["meta"]["brain"]["deliverable"] == p["deliverable_id"]]
        assert len(cards) == 1 and d["queue_id"] == cards[0]["id"], (d, cards)
        assert "I'm drafting" not in d["entry"] and "draft is saved" in d["entry"]


# ---------------------------------------------------------------- the playbook itself
def test_playbook_rules_cite_real_lines():
    from operator_ai import config
    if not (config.TRANSCRIPTS_DIR.exists() and config.SOPS_DIR.exists()): pytest.skip("knowledge store not present here")
    assert playbook.verify_sources() == []


def test_playbook_rules_are_data_with_taught_numbers():
    assert playbook.rule("ads.scale")["step_pct"] in range(10, 31)          # taught 10-30%
    assert playbook.rule("ads.refresh")["bad_days"] == 2 and playbook.rule("ads.refresh")["of_days"] == 3   # 72-hour rule
    assert playbook.rule("ads.ctr_low")["below"] == 2.0
    assert playbook.rule("funnel.optin")["below"] == 30.0 and playbook.rule("outreach.reply")["below"] == 7.0
    for r in playbook.RULES:
        assert r.get("source") or r.get("judgement"), r["id"]
        title = (r.get("source") or {}).get("title", "")
        assert not re.search(r"haynes|jeremy|kajabi|module|mgo|claude|openai|gpt", title, re.I), title


# ---------------------------------------------------------------- ads: loser, winner, scaling inside caps
ADS = {"kind": "sandbox", "currency": "USD", "variants": {
    "a": {"name": "Ad set Alpha", "budget": 40.0, "status": "ACTIVE", "days": [{"spend": 40, "impressions": 2000, "clicks": 60, "results": 2}] * 15},
    "b": {"name": "Ad set Bravo", "budget": 60.0, "status": "ACTIVE", "days": [{"spend": 60, "impressions": 3000, "clicks": 30, "results": 0}] * 15}}}


def test_ads_kills_loser_scales_winner_within_caps_and_asks_first(owner):
    base = 1_800_000_000.0
    jid = B.start("brain-ads", "ads", "Booked calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100, "monthly_spend_cap": 3000}, source=ADS, now=base)
    for d in range(3): B.check(jid, base + d * DAY + 60)
    assert not _pending(jid)                                       # under 72 hours of numbers: no decision
    B.check(jid, base + 3 * DAY + 60)
    q = _pending(jid)
    ops = sorted((x["recipient"], json.loads(x["meta"])["brain"]["op"]) for x in q)
    assert ops == [("Ad set Alpha", "set_budget"), ("Ad set Bravo", "pause")]
    sb = B.Sandbox(jid, ADS)
    assert sb.get("b")["status"] == "ACTIVE" and sb.get("a")["budget"] == 40.0   # nothing changed before the tap
    for x in q: assert owner.post(f"/api/queue/{x['id']}/decide", json={"decision": "approved"}).status_code == 200
    assert sb.get("b")["status"] == "PAUSED" and sb.get("a")["budget"] == 48.0     # read back after the approved change
    _run(jid, base + 4 * DAY, 10, owner)
    budgets = [d["params"]["budget"] for d in B.decisions(jid) if d["action"] == "set_budget" and d["rule"] == "ads.scale"]
    assert budgets[0] == 48.0
    for a, b in zip([40.0] + budgets, budgets): assert abs(b - round(a * 1.2, 2)) < 0.01 and b <= 100   # taught step, under the cap
    loser = next(d for d in B.decisions(jid) if d["action"] == "pause")
    assert loser["shown"]["spend"] == 180 and loser["shown"]["results"] == 0 and loser["rule"] == "ads.refresh"
    assert loser["trail"]["lesson"] == "4efllssh61" and loser["trail"]["line"] == 192
    assert all(d["status"] != "applied" or d["approval"] in ("approved", "none", "standing") for d in B.decisions(jid))
    assert all(d["approval"] == "approved" for d in B.decisions(jid) if d["action"] in ("pause", "set_budget") and d["status"] == "applied")
    assert len([d for d in B.decisions(jid) if d["action"] == "confirmed"]) == len([d for d in B.decisions(jid) if d["approval"] == "approved"])
    _every_decision_cites(jid); _no_internal_asks(jid); _numbers_match(jid, ["Ad set Alpha", "Ad set Bravo"])


def test_ads_next_step_outside_caps_stops_and_asks(owner):
    base = 1_800_100_000.0
    jid = B.start("brain-ads-cap", "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 45}, source=ADS, now=base)
    _run(jid, base, 3, owner)
    j = B.job(jid)
    assert j["status"] == "needs_member" and "caps" in j["blocked"]["reason"]
    ask = [d for d in B.decisions(jid) if d["rule"] == "ads.scale"][0]
    assert ask["action"] == "ask" and ask["status"] == "waiting" and B.Sandbox(jid, ADS).get("a")["budget"] == 40.0


def test_ads_platform_warning_stops_the_job(owner):
    base = 1_800_200_000.0
    spec = {**ADS, "warnings": {"4": ["Ad rejected: policy review"]}}
    jid = B.start("brain-ads-warn", "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=spec, now=base)
    _run(jid, base, 8, owner)
    j = B.job(jid)
    assert j["status"] == "needs_member" and j["blocked"]["reason"] == "platform warning"
    warn = [d for d in B.decisions(jid) if d["stage"] == "warning"]
    assert len(warn) == 1 and "policy review" in warn[0]["entry"]
    assert not [d for d in B.decisions(jid) if d["day"] > warn[0]["day"]]   # nothing after the warning


def test_ads_standing_approval_in_practice_pauses_without_a_tap_but_never_raises_spend(owner, monkeypatch):
    base = 1_800_300_000.0
    monkeypatch.setattr(B, "_standing", lambda j: True)
    jid = B.start("brain-ads-standing", "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=ADS, now=base)
    _run(jid, base, 3, owner=None, approve=False)
    sb = B.Sandbox(jid, ADS)
    assert sb.get("b")["status"] == "PAUSED"                                     # pause: practice + standing approval
    assert sb.get("a")["budget"] == 40.0                                         # budget raise: still waiting for a tap (d4 off)
    assert [json.loads(q["meta"])["brain"]["op"] for q in _pending(jid)] == ["set_budget"]


def test_single_losing_ad_cuts_budget_and_drafts_from_the_best_creative_so_far(owner):
    base = 1_800_400_000.0
    B.init(); db.x("DELETE FROM brain_memory WHERE member='brain-mem'")
    B._mem({"member": "brain-mem", "domain": "ads"}, "creative", "Ad set Alpha", "won", "cost per result", 20.0)
    spec = {"kind": "sandbox", "variants": {"b": ADS["variants"]["b"]}}
    jid = B.start("brain-mem", "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=spec, now=base)
    _run(jid, base, 3, owner)
    cut = [d for d in B.decisions(jid) if d["rule"] == "ads.cpa_high"][0]
    assert cut["params"]["budget"] == 48.0 and B.Sandbox(jid, spec).get("b")["budget"] == 48.0
    draft = [d for d in B.decisions(jid) if d["action"] == "draft"][0]
    assert "Ad set Alpha" in draft["entry"] and draft["params"]["from"] == "Ad set Alpha"   # OB-8: starts from what worked


# ---------------------------------------------------------------- funnel, webinar, outreach, organic
def _page(name, visits, optins): return {"name": name, "status": "ACTIVE", "days": [{"visits": visits, "optins": optins}] * 15}


def test_funnel_switches_off_the_losing_page_and_keeps_the_winner(owner):
    base = 1_800_500_000.0
    spec = {"kind": "sandbox", "variants": {"p1": _page("Page one", 50, 20), "p2": _page("Page two", 50, 5)}}
    jid = B.start("brain-funnel", "funnel", "Opt-ins", source=spec, now=base)
    _run(jid, base, 14, owner)
    ds = B.decisions(jid)
    kill = [d for d in ds if d["action"] == "pause"][0]
    assert kill["variant"] == "p2" and kill["shown"]["opt-in rate"] == 10.0 and kill["rule"] == "funnel.optin" and kill["day"] == 2
    assert [d for d in ds if d["action"] == "keep_winner"][0]["variant"] == "p1"
    assert B.Sandbox(jid, spec).get("p2")["status"] == "PAUSED"
    _every_decision_cites(jid); _no_internal_asks(jid); _numbers_match(jid, ["Page one", "Page two"])


def test_webinar_title_below_registration_floor_is_switched_off(owner):
    base = 1_800_600_000.0
    spec = {"kind": "sandbox", "variants": {"t1": {"name": "Title A", "status": "ACTIVE", "days": [{"visits": 60, "regs": 24}] * 15},
                                            "t2": {"name": "Title B", "status": "ACTIVE", "days": [{"visits": 60, "regs": 9}] * 15}}}
    jid = B.start("brain-web", "webinar", "Registrations", source=spec, now=base)
    _run(jid, base, 14, owner)
    kill = [d for d in B.decisions(jid) if d["action"] == "pause"][0]
    assert kill["variant"] == "t2" and kill["shown"]["registration rate"] == 15.0
    _every_decision_cites(jid); _no_internal_asks(jid); _numbers_match(jid, ["Title A", "Title B"])


def test_outreach_drops_the_weak_opener_and_drafts_more_of_the_winner(owner):
    base = 1_800_700_000.0
    spec = {"kind": "sandbox", "variants": {"o1": {"name": "Opener one", "status": "ACTIVE", "days": [{"sent": 50, "replies": 5}] * 15},
                                            "o2": {"name": "Opener two", "status": "ACTIVE", "days": [{"sent": 50, "replies": 1}] * 15}}}
    jid = B.start("brain-out", "outreach", "Replies", source=spec, now=base)
    _run(jid, base, 14, owner)
    ds = B.decisions(jid)
    kill = [d for d in ds if d["action"] == "pause"][0]
    assert kill["variant"] == "o2" and kill["shown"]["reply rate"] == 2.0 and kill["trail"]["line"] == 375
    more = [d for d in ds if d["rule"] == "outreach.scale"][0]
    assert more["trail"]["judgement"] and "waits for your approval" in more["entry"]
    _every_decision_cites(jid); _no_internal_asks(jid); _numbers_match(jid, ["Opener one", "Opener two"])


def test_organic_keeps_the_winning_angle_and_drops_the_loser(owner):
    base = 1_800_800_000.0
    posts = [("Client wins", 3000), ("Client wins", 2800), ("Tips", 60), ("Tips", 50), ("Tips", 40), ("Story", 900), ("Story", 800)]
    spec = {"kind": "sandbox", "variants": {f"post{i}": {"name": f"Post {i}", "angle": a, "status": "ACTIVE", "days": [{"views": v}]}
                                            for i, (a, v) in enumerate(posts)}}
    jid = B.start("brain-org", "organic", "Reach", source=spec, now=base)
    _run(jid, base, 14, owner)
    ds = B.decisions(jid)
    assert [d["params"]["angle"] for d in ds if d["rule"] == "organic.winner"] == ["Client wins"]
    assert [d["params"]["angle"] for d in ds if d["rule"] == "organic.loser"] == ["Tips"]
    assert all(d["trail"]["judgement"] for d in ds if d["rule"])
    _every_decision_cites(jid); _numbers_match(jid, [f"Post {i}" for i in range(7)] + ["Client wins", "Tips", "Story"])


# ---------------------------------------------------------------- blocked, resume, report, no credits
def test_not_connected_is_one_honest_blocked_step_then_resumes_by_itself(owner):
    base = 1_800_900_000.0
    jid = B.start("brain-blocked", "ads", "Calls", goal={"target_cpr": 50}, now=base)
    for d in range(3): B.check(jid, base + d * DAY + 60)
    j = B.job(jid)
    assert j["status"] == "blocked" and j["blocked"]["charged"] == 0 and j["blocked"]["connect"] == "meta"   # MASTER_ALL NEW-09: a target /api/oauth/<id>/start accepts
    assert len([d for d in B.decisions(jid) if d["action"] == "blocked"]) == 1
    B._set(jid, source=ADS)                                                    # the account gets connected
    B.check(jid, base + 3 * DAY + 60)
    assert B.job(jid)["status"] == "running" and any(d["action"] == "resumed" for d in B.decisions(jid))


def test_weekly_operator_report_has_every_section_with_provenance(owner):
    base = 1_801_000_000.0
    jid = B.start("brain-report", "ads", "Calls", goal={"target_cpr": 50}, caps={"daily_budget_cap": 100}, source=ADS, now=base)
    _run(jid, base, 6, owner)
    rep = B.weekly_report("brain-report", now=base + 7 * DAY)
    assert rep["did"] and rep["worked"] and rep["killed"] and rep["scaling"] and rep["provenance"]
    q = db.q("SELECT * FROM queue WHERE id=?", (rep["queue_id"],), one=True)
    m = json.loads(q["meta"])
    assert m["report"] and m["provenance"] and q["channel"] == "internal (not sent)"


def test_member_api_shows_timeline_without_internal_trail(owner):
    r = owner.post("/api/operator/jobs", json={"domain": "funnel", "name": "My funnel"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["status"] == "blocked" and v["blocked"]["charged"] == 0 and v["timeline"]
    blob = json.dumps(v)
    assert "trail" not in blob and "lesson" not in blob and ".txt" not in blob
    assert owner.get("/api/operator/jobs").status_code == 200 and owner.get("/api/operator/report").status_code == 200


def test_brain_makes_no_ai_calls():
    import pathlib
    src = (pathlib.Path(B.__file__)).read_text(encoding="utf-8")
    assert "import llm" not in src and "llm." not in src and "credits.charge" not in src


def test_a_stop_that_lands_during_a_check_is_not_undone_by_the_check(owner, monkeypatch):
    """Full suite on f962d961: the timer's check read the job as running, the member's Stop landed, then the check wrote 'blocked' over
    it and the stopped job was back in the list. The blocked write now applies only while the job is still running or blocked."""
    now = 1_700_000_000.0
    jid = B.start("owner", "funnel", "Follow-up and show-up", goal={}, source={"from": "chat"}, now=now)
    def connector(j):
        B.stop(jid, "owner", now)                      # the Stop arrives after the check has read the job, before it writes
        raise B.Blocked("the reader isn't built.", not_built=True)
    monkeypatch.setattr(B, "connector", connector)
    assert B.check(jid, now) == []
    assert B.job(jid)["status"] == "stopped"
    jid2 = B.start("owner", "funnel", "Follow-up and show-up", goal={}, source={"from": "chat"}, now=now)   # no Stop: still blocked as before
    monkeypatch.setattr(B, "connector", lambda j: (_ for _ in ()).throw(B.Blocked("the reader isn't built.", not_built=True)))
    B.check(jid2, now)
    j2 = B.job(jid2); assert j2["status"] == "blocked" and j2["blocked"]["not_built"] is True
