"""t215u: MBang AI BUILDS the system instead of describing it. Follow-up + CRM, webinar funnel registrations captured, and the
off-script asks (referral, onboarding portal, objection tracker, content calendar, survey, 'give me the link'). Sends stay drafts."""
import json
import pytest
from operator_ai import db, growth_systems as G

U = {"username": "owner", "role": "owner", "id": 1}

class T:
    def __init__(s, txt=""): s.ev = []; s.user_text = txt; s.tid = None; s.deliverables = []
    def say(s, t, pace=True): s.ev.append(("say", t))
    def emit(s, e, save=True): s.ev.append(("emit", e))
    def step(s, sid, **k): s.ev.append(("step", k))
    def question(s, t, o): s.ev.append(("q", t))
    def said(s): return "\n".join(e[1] for e in s.ev if e[0] in ("say", "q"))
    def cards(s, k=None): return [e[1] for e in s.ev if e[0] == "emit" and e[1].get("t") == "card" and (k is None or e[1].get("kind") == k)]

@pytest.fixture(autouse=True)
def _db():
    db.init(); G._init()

def _run(txt):
    t = T(txt); r = G.chat_turn(t, txt, U, None); return t, r

def test_followup_system_is_built_with_steps_config_and_asks_for_credentials():
    t, r = _run("Build me a follow-up system and connect it to my CRM")
    assert r is True
    s = G.latest()
    assert s and len(s["steps"]) >= 5 and s["trigger"] and s["crm"]["primary"] in ("ghl", "webhook", "csv")
    assert all(st.get("delay_h") is not None for st in s["steps"])
    assert t.cards("ex_table") and "approval" in t.said().lower()
    assert "Location ID" in t.said() and t.cards("ex_connect")          # missing credentials: asked for, rest finished
    for w in ("testimonial", "guarantee", "made $", "income"): assert w not in json.dumps(s["steps"]).lower()

def test_new_lead_enrolls_and_queues_a_draft_only():
    _run("Build me a follow-up system")
    from operator_ai import autofunnel
    n0 = db.q("SELECT COUNT(*) c FROM queue WHERE agent='followup_system'", one=True)["c"]
    G.on_new_lead(None, "Pat Lead", "pat@example.com", "", "test form")
    G.on_new_lead(None, "Pat Lead", "pat@example.com", "", "test form")   # dedupe by email
    rows = db.q("SELECT * FROM queue WHERE agent='followup_system'")
    assert len(rows) == n0 + 1 and rows[-1]["status"] in ("pending", "blocked_guardrail") and rows[-1]["recipient"] == "pat@example.com"
    sid = G.latest()["id"]
    assert "pat@example.com" in G.export_csv(sid)

def test_webhook_validation_rejects_private_and_tailnet_hosts():
    _run("Build me a follow-up system")
    sid = G.latest()["id"]
    for bad in ("http://hooks.example.com/x", "https://127.0.0.1/x", "https://10.0.0.5/x", "https://box.tail1234.ts.net/x", "https://localhost/x"):
        with pytest.raises(Exception): G.set_webhook(sid, bad)
    G.set_webhook(sid, "https://hooks.example.com/abc")
    t, r = _run("Connect it to my webhook https://hooks.example.com/abc2")
    assert r is True and "hooks.example.com" in t.said() and "export.csv" in t.said()

@pytest.mark.parametrize("ask,needle", [("Build me a referral program", "Referral page"), ("Build me a client onboarding portal", "Welcome form"),
                                        ("Make me a client feedback survey", "survey is live")])
def test_off_script_asks_build_hosted_pages(ask, needle):
    from operator_ai import sites
    t, r = _run(ask)
    assert r is True and needle in t.said()
    cs = t.cards("site"); assert cs
    for c in cs:
        m = sites._meta(c["site"]["slug"]); assert m["kind"] == "tool"

def test_onboarding_portal_never_creates_a_client():
    n0 = db.q("SELECT COUNT(*) c FROM clients", one=True)["c"] if db.q("SELECT name FROM sqlite_master WHERE name='clients'") else 0
    _run("Build me a client onboarding portal")
    n1 = db.q("SELECT COUNT(*) c FROM clients", one=True)["c"] if db.q("SELECT name FROM sqlite_master WHERE name='clients'") else 0
    assert n1 == n0

def test_objection_tracker_built_and_script_ask_passed_on():
    t, r = _run("Write me a sales script and an objection tracker")
    assert isinstance(r, str) and "sales script" in r.lower() and "objection tracker" not in r.lower() and t.cards("site")

def test_content_calendar_queues_scheduled_posts_for_approval():
    t, r = _run("Build me a content calendar for this month and schedule the posts")
    assert r is True
    rows = db.q("SELECT * FROM queue WHERE kind='social_post'")
    assert len(rows) >= 7 and all(json.loads(x["meta"]).get("scheduled_at") for x in rows)
    assert all(x["status"] in ("pending", "blocked_guardrail") for x in rows)

def test_link_ask_with_no_webinar_builds_one_instead_of_dead_end():
    t, r = _run("Give me the link to my webinar registration page")
    # F-143 (15 Nov): it offers to build one and waits for a yes, instead of starting a build (which used to publish) by itself
    assert r is True and "webinar" in t.said().lower()
    assert "your webinar platform" not in t.said().lower()

def test_webinar_registration_lands_in_leads_registrants_and_reminders():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import sites, agent, webinar_system as W
    with TestClient(app) as c:
        site = sites.build("webinar", U, "# Free training: calmer pets\nA DEMO webinar.", "DEMO Calm pets training", ask="build me a webinar funnel")
        ev = agent._link_webinar_event(site, U)
        W.reschedule(ev["id"], ev["when"]["starts"]); ev = W.load(ev["id"])   # master I-3: reminders only once a date is picked
        assert sites._meta(site["slug"])["webinar"] == ev["id"]
        _run("Build me a follow-up system")
        r = c.post(f"/s/{site['slug']}/submit", data={"_page": "register", "name": "Robin Reg", "email": "robin@example.com"}, follow_redirects=False)
        assert r.status_code in (302, 303)
        assert any(p["email"] == "robin@example.com" for p in W.people(ev["id"]).values())
        assert db.q("SELECT * FROM leads WHERE email='robin@example.com'")
        rem = db.q("SELECT * FROM queue WHERE agent='webinar_system' AND recipient='robin@example.com'")
        assert rem and all(x["status"] in ("pending", "blocked_guardrail") for x in rem)
        t, rr = _run("Give me the link to my webinar")
        assert rr is True and f"/s/{site['slug']}/" in t.said()

def test_tick_queues_the_next_due_step_and_stops_on_booked():
    _run("Build me a follow-up system")
    r = G.enroll({"id": None, "name": "Tia Tick", "email": "tia@example.com", "source": "t"})
    n1 = len(db.q("SELECT id FROM queue WHERE agent='followup_system' AND recipient='tia@example.com'"))
    import time
    G.tick(time.time() + 2 * 86400)   # two days on: the Day 1 email falls due
    n2 = len(db.q("SELECT id FROM queue WHERE agent='followup_system' AND recipient='tia@example.com'"))
    assert n2 > n1
    lid = db.x("INSERT INTO leads(name,email,status,created) VALUES(?,?,?,?)", ("Bo Booked", "bo@example.com", "new", time.time()))
    G.on_new_lead(lid, "Bo Booked", "bo@example.com", "", "t")
    db.x("UPDATE leads SET status='booked' WHERE id=?", (lid,))
    G.tick(time.time() + 3 * 86400)
    e = db.q("SELECT status FROM followup_enrollments WHERE email='bo@example.com'", one=True)
    assert e["status"] == "stopped"

@pytest.mark.parametrize("q,k", [("Build me a follow-up system for new leads and connect it to my CRM. I use GoHighLevel.", "followup"),
    ("Set up an automated email follow-up for my leads", "followup"), ("Also send new leads to my other CRM through a webhook, and give me a CSV export of the follow-ups too.", "crm"),
    ("What's the link I can share for people to register?", "link"), ("Set up a client onboarding portal for people who just paid.", "portal"),
    ("Create a 2-week content calendar for Instagram and schedule the posts.", "calendar"), ("Can you build me a referral program?", "referral"),
    ("What is a content calendar?", None), ("How should a referral program work?", None), ("Build me a webinar funnel.", None), ("Should I use GoHighLevel or HubSpot?", None)])
def test_routing(q, k):
    assert G.wants(q) == k

def test_noshow_followup_hangs_off_the_webinar_and_queues_only_real_noshows_once():
    from operator_ai import sites, agent, webinar_system as W
    if not G._sites_of(U, "webinar"):
        t, r = _run("Set up an automated email follow-up for my webinar no-shows.")
        assert isinstance(r, str) and "webinar funnel" in r.lower()      # no webinar yet: builds one, no dead end
    site = sites.build("webinar", U, "# Free training: calmer pets\nA DEMO webinar.", "DEMO Calm pets training", ask="build me a webinar funnel")
    ev = agent._link_webinar_event(site, U)
    W.reschedule(ev["id"], ev["when"]["starts"]); ev = W.load(ev["id"])   # master I-3: reminders only once a date is picked
    a = W.register(ev["id"], "Nora Noshow", "nora@example.com", "", "registration page")
    b = W.register(ev["id"], "Andy Attend", "andy@example.com", "", "registration page")
    W.mark(ev["id"], b["token"], watch=600)
    G._init(); systems_before = db.q("SELECT COUNT(*) n FROM followup_systems", one=True)["n"]
    t, r = _run("Set up an automated email follow-up for my webinar no-shows.")
    assert r is True and "didn't attend" in t.said() and "{" not in t.said() and t.cards("ex_table")
    assert db.q("SELECT COUNT(*) n FROM followup_systems", one=True)["n"] == systems_before   # hangs off the webinar: no generic new-lead system was created
    assert not db.q("SELECT id FROM followup_systems WHERE LOWER(COALESCE(trigger,'')) LIKE '%no-show%'")
    assert W.load(ev["id"])["auto_noshow"]
    assert W.queue_noshows(ev["id"], now=ev["when"]["starts"] - 10) == 0      # not before the session ends
    end = ev["when"]["starts"] + 4 * 3600
    assert W.noshow_tick(now=end) >= 1
    rows = db.q("SELECT * FROM queue WHERE agent='webinar_system' AND kind LIKE 'webinar no-show%'")
    assert rows and {x["recipient"] for x in rows} == {"nora@example.com"} and all(x["status"] in ("pending", "blocked_guardrail") for x in rows)
    assert W.noshow_tick(now=end + 60) == 0                                    # once per event

def test_lead_magnet_reply_never_claims_an_email_tool_is_wired():
    from operator_ai import agent
    out = agent._safe("Test the opt-in form – it connects straight to your email tool and delivers the checklist on submit.")
    assert "email tool" not in out and "Leads" in out
