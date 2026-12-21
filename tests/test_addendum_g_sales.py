"""CLAUDE_ADDENDUM_GAPS section 2, sales items G21 / G22 / G23 / G25 / G30.

G21  member booking uses the real calendar engine: a booking draft carries meta.booking only when free times were READ from the connected
     calendar; approving it books once through the booking area and marks the lead booked. No calendar: the member's own booking link,
     else plain "Booking isn't connected". Never a made-up slot, never a placeholder row.
G22  one follow-up cadence (default day 3/7/14, owner-configurable) for sales, the no-reply sweep and outreach drafts. Drafts only.
G23  find_leads: a search API adapter switched by env. Not configured -> "Lead search isn't connected" and no rows (never DEMO rows
     for a member). Configured -> real results saved to Leads with evidence and opener drafts queued; nothing sent.
G25  the webinar hand-off reads attendance from the member's hosted webinar room and writes to their own Leads (+ drafts for hot leads).
G30  the weekly report runs through the scheduler: Deliverable + bell + an email copy as a pending draft; once per week; never sent.

Everything is faked: no network, no model, no paid call."""
import json
import time
import uuid

import pytest
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

from operator_ai import db, exec_hub as hub, llm, tenancy, workers
from operator_ai import app as A
from operator_ai import followup_cadence as FC, member_booking as MB, lead_search as LS, weekly_report as WR
from operator_ai.agents import sales

PW = "correct-horse-battery-1"
LEAD_TO = "sam.lee@acme-coaching.co.uk"
HOT = {"revenue": 20000, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "lots of no-shows on booked calls"}
PROF = {"business_name": "Back Right Physio", "offer": "a 6-week back pain rehab programme", "avatar": "desk workers with lower back pain",
        "result": "get through the workday without pain", "pain": "another month of painkillers", "price": 450, "currency": "GBP"}
SLOTS = [{"when": "Tue 24 Nov 10:00", "start": "2026-11-24T10:00:00+00:00", "minutes": 30},
         {"when": "Wed 25 Nov 14:00", "start": "2026-11-25T14:00:00+00:00", "minutes": 30},
         {"when": "Thu 26 Nov 11:00", "start": "2026-11-26T11:00:00+00:00", "minutes": 30}]


def _no_model(*a, **k): raise llm.LLMError("model faked off in tests")


@pytest.fixture
def ws(monkeypatch):
    for k in ("OPERATOR_SEARCH_PROVIDER", "BRAVE_SEARCH_API_KEY", "SERPAPI_API_KEY"): monkeypatch.delenv(k, raising=False)
    with db.use(db.DB): db.init()
    t = f"gs{uuid.uuid4().hex[:8]}"
    owner = f"owner.{t}@acme-coaching.co.uk"
    tenancy.provision(t, f"G sales {t} (TEST DELETE ME)", "client", owner_username=owner, owner_password=PW)
    def no_network(*a, **k): raise AssertionError("a test touched the network")
    import httpx, urllib.request
    monkeypatch.setattr(httpx, "post", no_network); monkeypatch.setattr(httpx, "request", no_network); monkeypatch.setattr(httpx, "get", no_network)
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    try:
        from operator_ai.live import net
        monkeypatch.setattr(net, "request", no_network)
    except Exception: pass
    monkeypatch.setattr(llm, "chat", _no_model)
    monkeypatch.setattr(llm, "available", lambda: False)
    from operator_ai import external
    monkeypatch.setattr(external, "snippets", lambda *a, **k: [])
    with tenancy.use(t):
        db.init(); hub.load_areas(); hub._init(); workers.init()
        workers.put_profile(owner, PROF, "test")
        yield {"t": t, "owner": owner}


def _calendar(monkeypatch, fail=False):
    """A connected, live calendar: slots are read from it; a booking is confirmed by it. Records every call."""
    calls = []
    real_mode = hub.mode
    monkeypatch.setattr(hub, "mode", lambda aid: "live" if aid == "booking" else real_mode(aid))
    def propose(area, op, payload, user, *a, **k):
        calls.append((area, op, payload))
        assert area == "booking", area
        if op == "slots":
            if fail: return {"status": "failed", "error": {"message": "calendar timed out"}}
            # Real executor responses identify the mode. An unstamped or practice
            # response cannot be used for a live offer (test_calendar_inbox_integrity).
            return {"status": "done", "mode": "live", "id": 900, "result": {"rows": SLOTS, "tz": "Europe/London"}}
        if op == "book":
            return {"status": "done", "id": 901, "mode": "live", "result": {"event_id": "evt-1", "start": payload["start"]}}
        raise AssertionError(op)
    monkeypatch.setattr(hub, "propose", propose)
    return calls


def _queue(**where):
    rows = db.q("SELECT * FROM queue ORDER BY id") or []
    out = []
    for r in rows:
        r = dict(r); r["meta"] = json.loads(r["meta"] or "{}") if isinstance(r["meta"], str) else (r["meta"] or {})
        if all(r.get(k) == v for k, v in where.items()): out.append(r)
    return out


def _sales(email=LEAD_TO, **kw):
    return sales.run({"name": "Sam Lee", "email": email, "answers": dict(HOT), **kw})


# ---------------------------------------------------------------- G21 booking

def test_g21_calendar_live_one_real_booking_draft_then_books_once_and_marks_lead_booked(ws, monkeypatch):
    calls = _calendar(monkeypatch)
    o = _sales()
    assert o["booking"]["mode"] == "calendar" and o["slots"] == [s["when"] for s in SLOTS]
    assert "Tue 24 Nov 10:00" in o["drafts"]["reply"]                     # the times the lead sees were read from the calendar
    bk = _queue(channel="calendar")
    assert len(bk) == 1 and bk[0]["kind"] == "booking" and bk[0]["status"] == "pending"
    b = bk[0]["meta"]["booking"]
    assert b["start"] == SLOTS[0]["start"] and b["options"] == [s["start"] for s in SLOTS] and bk[0]["meta"]["lead_id"] == o["lead_id"]
    assert [c[1] for c in calls] == ["slots"]                            # nothing booked before approval
    assert db.q("SELECT status FROM leads WHERE id=?", (o["lead_id"],), one=True)["status"] != "booked"

    db.x("UPDATE queue SET status='approved', decided_by=? WHERE id=?", (ws["owner"], bk[0]["id"]))
    r = _queue(id=bk[0]["id"])[0]
    assert A._delivery_fn(r)[0] == "calendar"
    out = A._run_delivery(dict(r), ws["owner"])
    assert out["delivery_ok"] and out.get("delivery_sent") is True, out["delivery"]
    assert [c[1] for c in calls].count("book") == 1 and calls[-1][2]["email"] == LEAD_TO and calls[-1][2]["start"] == SLOTS[0]["start"]
    assert db.q("SELECT status FROM leads WHERE id=?", (o["lead_id"],), one=True)["status"] == "booked"

    again = A._run_delivery(dict(r), ws["owner"])                          # double tap on Approve
    assert "not sent again" in again["delivery"].lower()
    assert [c[1] for c in calls].count("book") == 1


def test_g21_no_calendar_no_link_says_not_connected_and_queues_no_booking_row(ws, monkeypatch):
    monkeypatch.setattr(hub, "propose", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no calendar call without a calendar")))
    o = _sales()
    assert o["booking"]["mode"] == "none" and o["slots"] == []
    assert "Booking isn't connected" in o["booking"]["note"] and "Booking isn't connected" in o["routing"]["booking"]
    assert _queue(channel="calendar") == [] and not _queue(kind="booking")
    assert "15-minute look" in o["drafts"]["reply"] and not any(s["when"] in o["drafts"]["reply"] for s in SLOTS)


def test_g21_no_calendar_uses_the_members_own_booking_link(ws, monkeypatch):
    workers.put_profile(ws["owner"], {**PROF, "links": "Instagram https://instagram.com/backright, booking page https://book.acme-coaching.co.uk/sam."}, "test")
    assert MB.booking_link() == "https://book.acme-coaching.co.uk/sam"   # Brand > Links: only the booking-page URL counts
    workers.put_profile(ws["owner"], {"calendar": "https://calendly.com/backright/15min"}, "test")
    assert MB.booking_link() == "https://calendly.com/backright/15min"   # Tools > Booking tool wins
    o = _sales()
    assert o["booking"]["mode"] == "link" and "https://calendly.com/backright/15min" in o["drafts"]["reply"]
    assert _queue(channel="calendar") == []                               # nothing can be booked from here, so no booking row
    workers.put_profile(ws["owner"], {"calendar": "Calendly", "links": "https://instagram.com/backright"}, "test")
    assert MB.booking_link() == ""                                        # a tool name or a social link is never treated as a booking link


def test_g21_calendar_unreadable_falls_back_honestly(ws, monkeypatch):
    _calendar(monkeypatch, fail=True)
    o = MB.offer(2)
    assert o["mode"] == "none" and o["slots"] == [] and "couldn't be read" in o["note"] and MB.NOT_CONNECTED in o["note"]
    assert MB.queue_draft(None, "sales", LEAD_TO, "Call", o) is None
    assert "Reply with a time" in MB.lead_ask(o)


def test_g21_booking_draft_needs_a_real_email_and_demo_is_never_booked(ws, monkeypatch):
    calls = _calendar(monkeypatch)
    o = MB.offer(2)
    assert MB.queue_draft(None, "sales", "Sam (no email)", "Call", o) is None
    qid = MB.queue_draft(None, "sales", LEAD_TO, "Call", o, {"lead_id": 0}, demo=True)
    db.x("UPDATE queue SET status='approved', decided_by=? WHERE id=?", (ws["owner"], qid))
    out = A._run_delivery(dict(_queue(id=qid)[0]), ws["owner"])
    assert "nothing was sent" in out["delivery"].lower() and [c[1] for c in calls].count("book") == 0


def test_g21_onboarding_kickoff_has_no_placeholder_booking_without_a_calendar(ws):
    from operator_ai.agents import onboarding
    o = onboarding.run({"name": "New Client", "email": "new.client@acme-coaching.co.uk", "niche": "dentists"})
    assert o["plan"]["kickoff"]["mode"] == "none" and "Booking isn't connected" in o["plan"]["kickoff"]["note"]
    assert _queue(channel="calendar") == []


# ---------------------------------------------------------------- G22 cadence

def test_g22_cadence_default_and_validation():
    assert FC.DEFAULT == (3, 7, 14)
    assert FC.clean([2, 5, 10]) == (2, 5, 10)
    for bad in ([7, 3], [0, 3], [3, 3], [3, 100], [], "3,7,14", [1, 2, 3, 4, 5, 6, 7], None):
        assert FC.clean(bad) is None, bad
    assert FC.pick({3: "a", 7: "b", 14: "c"}, 10, (2, 5, 10)) == "c" and FC.pick({3: "a", 7: "b", 14: "c"}, 5, (2, 5, 10)) == "b"


def test_g22_sales_follow_ups_follow_the_cadence_and_owner_override(ws):
    _sales()
    fus = [r for r in _queue(agent="sales") if r["kind"].startswith("follow-up")]
    assert [r["meta"]["day"] for r in fus] == [3, 7, 14] and all(r["status"] in ("pending", "blocked_guardrail") for r in fus)
    from operator_ai import settings
    settings.put("followup_cadence", [2, 5], "test")
    assert FC.days() == (2, 5)
    _sales(email="jo.bloggs@acme-coaching.co.uk")
    fus2 = [r for r in _queue(agent="sales") if r["kind"].startswith("follow-up") and r["recipient"] == "jo.bloggs@acme-coaching.co.uk"]
    assert [r["meta"]["day"] for r in fus2] == [2, 5]
    settings.put("followup_cadence", "nonsense", "test")
    assert FC.days() == FC.DEFAULT                                        # an invalid stored value never breaks the cadence


def test_g22_settings_api_validates_the_cadence(ws):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    tenancy.add_login(ws["owner"], ws["t"])
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": ws["owner"], "password": PW}).status_code == 200
    assert c.post("/api/settings", json={"followup_cadence": [14, 7]}).status_code == 400
    r = c.post("/api/settings", json={"followup_cadence": ["3", 10, 21]})
    assert r.status_code == 200 and r.json()["followup_cadence"] == [3, 10, 21]


def test_g22_outreach_drafts_and_no_reply_sweep_use_the_cadence(ws):
    from operator_ai import outreach_loop as OL, lead_followups as LF
    d = OL.lead_drafts({"name": "Sam Lee", "company": "Northside Studio", "email": LEAD_TO}, PROF)
    assert d["days"] == [3, 7, 14] and len(d["followups"]) == 3 and d["template"] is True
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
               ("Sam Lee", LEAD_TO, "form", "hi", "{}", 70, "hot", "qualified", time.time() - 30 * 86400))
    lead = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    LF._init()
    res = LF.draft(lead, owner=ws["owner"])
    if "queue_id" in res:                                                 # a real asset existed: the draft carries the cadence day
        m = _queue(id=res["queue_id"])[0]["meta"]
        assert m["day"] == 3 and m["cadence_step"] == 1 and _queue(id=res["queue_id"])[0]["status"] in ("pending", "blocked_guardrail")
    else:
        assert res["held"] in ("no_asset",), res
    LF.sweep(now=time.time())                                             # the sweep's default no-reply window is the cadence's first step
    assert db.q("SELECT target FROM audit WHERE action='sweep' ORDER BY id DESC LIMIT 1", one=True)["target"] == "days:3"


# ---------------------------------------------------------------- G23 lead search

def test_g23_not_connected_member_gets_no_rows_and_plain_words(ws):
    assert not LS.connected()
    r = LS.find("find 10 fitness coaches on instagram")
    assert r["connected"] is False and r["rows"] == [] and r["message"] == LS.NOT_CONNECTED
    assert "isn't connected" in r["message"] and "DEMO" not in r["message"]
    assert (db.q("SELECT COUNT(*) n FROM leads", one=True)["n"]) == 0 and _queue() == []


def test_g23_find_leads_tool_in_a_member_workspace_never_shows_demo_rows(ws):
    from operator_ai import agent
    emitted = []
    class Turn:
        user_text = "find me 10 yoga teachers on instagram"
        def step(self, *a, **k): pass
        def emit(self, x): emitted.append(x)
    out = agent.t_find_leads(Turn(), "s1", {"query": Turn.user_text}, {"username": ws["owner"], "role": "owner"})
    assert out["count"] == 0 and out["connected"] is False and "isn't connected" in out["message"]
    assert not emitted and "DEMO" not in json.dumps(out)


def test_g23_env_switch_and_status_never_show_the_key(monkeypatch):
    for k in ("OPERATOR_SEARCH_PROVIDER", "BRAVE_SEARCH_API_KEY", "SERPAPI_API_KEY"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave")
    assert not LS.connected() and "BRAVE_SEARCH_API_KEY" in LS.provider()[1]
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "sk-test-not-real-123")
    assert LS.provider() == ("brave", "BRAVE_SEARCH_API_KEY") and "sk-test-not-real-123" not in json.dumps(LS.status())
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "bing")
    assert not LS.connected()
    seen = []
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "serpapi"); monkeypatch.setenv("SERPAPI_API_KEY", "serp-test-not-real")
    monkeypatch.setattr(LS, "_get", lambda url, headers=None, timeout=15: seen.append(url) or
                        {"organic_results": [{"title": "Jo Fit | Coach", "link": "https://www.instagram.com/jofit/", "snippet": "Online coach"},
                                             {"title": "no link"}]})
    rows = LS.search("fitness coach instagram", 5)
    assert rows == [{"title": "Jo Fit | Coach", "url": "https://www.instagram.com/jofit/", "snippet": "Online coach"}] and "serpapi.com" in seen[0]
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave")
    monkeypatch.setattr(LS, "_get", lambda url, headers=None, timeout=15: {"web": {"results": [{"title": "A", "url": "https://a.co.uk", "description": "<b>x</b>y"}]}})
    assert LS.search("x", 3) == [{"title": "A", "url": "https://a.co.uk", "snippet": "xy"}]


def test_g23_live_results_save_leads_with_evidence_and_queue_openers_nothing_sent(ws, monkeypatch):
    import operator_ai.prospect_finder as PF
    rows = [{"name": "Jo Fit", "handle": "jofit", "platform": "instagram", "url": "https://www.instagram.com/jofit/", "fit": 72, "reasons": "online fitness coach",
             "facts": [{"source_url": "https://www.instagram.com/jofit/"}]},
            {"name": "Ray Runs", "handle": "rayruns", "platform": "instagram", "url": "https://www.instagram.com/rayruns/", "fit": 64, "reasons": "run coach", "facts": []}]
    monkeypatch.setattr(PF, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(r) for r in rows])
    r = LS.find("find 2 fitness coaches on instagram", user={"username": ws["owner"]}, search_fn=lambda q, n=10: [])
    assert r["connected"] and len(r["rows"]) == 2 and all(x["label"] == LS.LABEL for x in r["rows"])
    leads = db.q("SELECT * FROM leads ORDER BY id")
    assert [l["source"] for l in leads] == ["Lead search: https://www.instagram.com/jofit/", "Lead search: https://www.instagram.com/rayruns/"]
    assert json.loads(leads[0]["answers"])["prospect"]["evidence_urls"] == ["https://www.instagram.com/jofit/"] and not any(l["demo"] for l in leads)
    ops = _queue(kind="opener")
    assert len(ops) == 2 and all(o["status"] in ("pending", "blocked_guardrail") and o["meta"]["lead_search"] for o in ops)
    assert "Nobody has been contacted" in r["message"]
    assert not db.q("SELECT * FROM ex_actions") if db.q("SELECT name FROM sqlite_master WHERE name='ex_actions'") else True
    r2 = LS.find("find 2 fitness coaches on instagram", user={"username": ws["owner"]}, search_fn=lambda q, n=10: [])
    assert db.q("SELECT COUNT(*) n FROM leads", one=True)["n"] == 2 and r2["openers"] == []   # deduplicated: no second lead, no second opener


# ---------------------------------------------------------------- G25 webinar hand-off

def _room(slug="spring-masterclass"):
    from operator_ai import webinarrun
    webinarrun._ensure()
    people = [("Hot Hannah", "hannah@acme-coaching.co.uk", 85 * 60, 4, time.time(), "yes", 0),
              ("Warm Will", "will@acme-coaching.co.uk", 50 * 60, 1, None, "", 0),
              ("Stop Steve", "steve@acme-coaching.co.uk", 88 * 60, 5, time.time(), "yes", 1)]
    ids = []
    for i, (name, email, live_s, chats, click, applied, oo) in enumerate(people):
        lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
                   (name, email, f"webinar:{slug}", "registered", "{}", 0, "", "new", time.time() - 10 * 86400))
        db.x("INSERT INTO web_regs(token,slug,lead_id,name,email,created,live_s,chat_n,offer_click,applied,attended,demo,opted_out) VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?)",
             (f"tok{i}{uuid.uuid4().hex[:6]}", slug, lid, name, email, time.time() - 3600 + i, live_s, chats, click, applied, 1, oo))
        ids.append(lid)
    return ids


def test_g25_handoff_reads_the_room_and_updates_the_members_own_leads(ws):
    from operator_ai.agents import webinar_ops as W
    ids = _room()
    slug, att = W.room_attendees()
    assert slug == "spring-masterclass" and [a["lead_id"] for a in att] == ids
    o = W.run({"title": "Spring masterclass", "registrants": 40, "length_min": 90})
    assert o.get("attendance_source") and "room" in json.dumps(o.get("attendance_source")).lower()
    leads = {l["id"]: l for l in db.q("SELECT * FROM leads")}
    assert all(json.loads(leads[i]["answers"])["webinar"]["slug"] == "spring-masterclass" for i in ids)
    assert leads[ids[0]]["tier"] == "hot" and leads[ids[2]]["tier"] == "hot" and leads[ids[1]]["tier"] in ("warm", "cold")
    fus = [r for r in _queue() if r["meta"].get("webinar") == "spring-masterclass"]
    assert all(r["meta"]["lead_id"] != ids[2] for r in fus)                # opted out: nothing drafted
    assert all(r["meta"]["lead_id"] != ids[1] for r in fus)                # not hot: no follow-up
    assert all(r["status"] in ("pending", "blocked_guardrail") for r in fus)
    assert "DEMO" not in json.dumps(o.get("attendee_note", "")) and not any("(DEMO)" in str(r["recipient"]) for r in _queue())


def test_g25_member_workspace_never_uses_demo_attendees(ws, monkeypatch):
    from operator_ai.agents import webinar_ops as W
    monkeypatch.setattr(W, "demo_attendees", lambda *a, **k: (_ for _ in ()).throw(AssertionError("DEMO attendees in a member workspace")))
    o = W.run({"title": "Empty webinar", "registrants": 10})
    assert W._real() and o is not None


# ---------------------------------------------------------------- G30 weekly report

def test_g30_default_schedule_is_created_once(ws):
    from operator_ai import agent_schedules as AS
    u = {"username": ws["owner"], "role": "owner"}
    s = WR.ensure_default(u)
    assert s and s["kind"] == "weekly_report" and s["freq"] == "weekly" and s["hour"] == 8 and s["active"]
    assert WR.ensure_default(u) is None and sum(1 for x in AS.items(ws["owner"]) if x["kind"] == "weekly_report") == 1
    AS.delete(ws["owner"], s["id"])
    assert WR.ensure_default(u) is None and not AS.items(ws["owner"])     # a deleted one is not recreated


def test_g30_scheduler_builds_the_report_once_a_week_and_sends_nothing(ws):
    from operator_ai import agent_schedules as AS, notifications
    u = db.q("SELECT * FROM users WHERE username=?", (ws["owner"],), one=True)
    s = WR.ensure_default({"username": ws["owner"], "role": "owner"})
    now = s["next_run"] + 60                                              # time travel to the first Monday 08:01
    db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
         ("Sam Lee", LEAD_TO, "form", "hi", "{}", 70, "hot", "new", now - 2 * 86400))
    AS.run(dict(u), s["id"], False, now)
    reps = db.q("SELECT * FROM deliverables WHERE owner=? AND skill='report'", (ws["owner"],))
    assert len(reps) == 1
    meta = json.loads(reps[0]["meta"])
    assert meta["weekly_report"] and meta["no_ai"]
    nums = {n["name"]: n for n in meta["numbers"]}
    assert nums["New leads"]["value"] == 1 and nums["New hot leads"]["value"] == 1 and all(n["source"] for n in meta["numbers"])
    assert any(n["value"] == WR.NO_RECORD for n in meta["numbers"])       # no check-in: "no record", never 0
    mail = _queue(agent="weekly_report")
    assert len(mail) == 1 and mail[0]["status"] == "pending" and mail[0]["channel"] == "email" and mail[0]["recipient"] == ws["owner"]
    assert mail[0]["meta"]["to_self"] and mail[0]["meta"]["deliverable_id"] == reps[0]["id"]
    assert any("weekly report" in json.dumps(n).lower() for n in notifications.list(ws["owner"])) if hasattr(notifications, "list") else True
    acts = db.q("SELECT * FROM ex_actions WHERE area='email_send'") if db.q("SELECT name FROM sqlite_master WHERE name='ex_actions'") else []
    assert not acts                                                       # nothing sent
    AS.run(dict(u), s["id"], False, now + 3600)                           # a retry in the same week
    assert len(db.q("SELECT * FROM deliverables WHERE owner=? AND skill='report'", (ws["owner"],))) == 1 and len(_queue(agent="weekly_report")) == 1
    AS.run(dict(u), s["id"], False, now + 7 * 86400)                      # next week: a new one
    assert len(db.q("SELECT * FROM deliverables WHERE owner=? AND skill='report'", (ws["owner"],))) == 2
    run = [x for x in AS.items(ws["owner"]) if x["id"] == s["id"]][0]
    assert run["next_run"] > now + 7 * 86400 and [r["status"] for r in run["runs"]] == ["done", "skipped", "done"]


def test_g30_approving_the_email_copy_goes_through_the_bridge_not_auto_sent(ws, monkeypatch):
    from operator_ai import delivery_bridge as B
    r = WR.deliver({"username": ws["owner"]}, time.time())
    q = _queue(id=r["queue_id"])[0]
    assert q["status"] == "pending" and "weekly_report" in B.AGENTS
    monkeypatch.setattr(hub, "mode", lambda aid: "setup")
    db.x("UPDATE queue SET status='approved', decided_by=? WHERE id=?", (ws["owner"], q["id"]))
    out = A._run_delivery(dict(_queue(id=q["id"])[0]), ws["owner"])
    assert "nothing was sent" in out["delivery"].lower()
