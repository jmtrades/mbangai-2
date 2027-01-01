"""A4 entry points (Junior's spec): three "optional" paths become real member entry points without a second engine.

  1. Chat -> goal_engine.intake: an outcome with a measurable target ("get me 10 qualified booked calls a month ... by December") is
     dispatched from agent.plan() to the closed-loop engine's intake (the HTTP path's function); the older task runner (goals.route_chat)
     keeps its own phrasings; a missing deadline / target is asked for, never invented; nothing external starts.
  2. webinar_system.create(template=, variant=): explicit, validated, stored on the event and shown in public().
  3. db.decide -> flows: a decision on a flow card runs the flows handler at decision time with the tick's owner-only / stale checks.

Offline: conftest gives a temp data dir and OPERATOR_DISABLE_LLM=1; every person and account here is a DEMO fixture."""
import datetime as dt
import os
import pytest
from zoneinfo import ZoneInfo

os.environ["OPERATOR_FLOWS_WORKER"] = "0"
from operator_ai import db, goals, goal_engine as GE, flows as F, webinar_system as W, tenancy, threads
from tests.exec_fakes import tenant, OWNER

TODAY = dt.date(2026, 11, 8)
LON = ZoneInfo("Europe/London")
OUTCOME = "get me 10 qualified booked calls a month for my coaching offer by December"


class FakeTurn:
    """A lightweight stand-in for agent.Turn: records what the tool shows (steps, cards, prose, questions)."""
    def __init__(self, tid, text):
        self.tid, self.user_text, self.events, self.said, self.steps, self.questions = tid, text, [], [], {}, []
    def emit(self, ev, save=True): self.events.append(ev); return ev
    def step(self, sid, **kw): self.steps.setdefault(sid, {}).update(kw)
    def say(self, text, **kw): self.said.append(text); return text
    def question(self, text, options): self.questions.append((text, options))
    def cards(self, kind=None): return [e for e in self.events if e.get("t") == "card" and (kind is None or e.get("kind") == kind)]


# ================================================================ 1. chat -> goal_engine.intake
def test_chat_dispatch_picks_the_goal_engine_for_outcomes_and_leaves_task_phrasings_to_the_older_router():
    U = dict(OWNER)
    for t in (OUTCOME, "book 4 discovery calls a week from my inbound leads", "I want 25 registrations for my workshop by 15 March 2027"):
        r = GE.route_chat(t, 1, U)
        assert r and r[1] == "fast" and r[0]["calls"][0]["tool"] == "goal_engine_intake", t
        assert goals.route_chat(t, 1, U) is None, t                                          # one engine, not two
    # the older router keeps its phrasings (hire / find prospects + draft openers / launch); the engine stays out of them
    for t in ("hire me a VA", "find me 10 gym owner prospects and draft openers", "launch a VSL funnel and ads for my coaching offer"):
        assert GE.route_chat(t, 1, U) is None, t
        assert goals.route_chat(t, 1, U)[0]["calls"][0]["tool"] == "goal_start", t
    t = "get me 10 booked calls from gym owners on autopilot"                                  # the swarm runner named by name keeps its message
    assert GE.route_chat(t, 1, U) is None and goals.route(t, 1, U)[0]["calls"][0]["tool"] == "goal_start"
    # questions, negations, plain builds, lead finding and non-members never reach the engine
    for t in ("how do I get 10 booked calls a month?", "don't find me 10 clients", "find 20 leads", "Build my webinar", "write a job description for a VA"):
        assert GE.route_chat(t, 1, U) is None, t
    assert GE.route_chat(OUTCOME, 1, {"role": "student", "username": "s"}) is None


@pytest.fixture
def intake_clock():
    # Resolve relative dates and validate the resulting goal against the same
    # reference day as the expected calendar dates, including at year end.
    clock = GE._CLOCK.set(dt.datetime.combine(TODAY, dt.time(12), LON).timestamp())
    try:
        yield
    finally:
        GE._CLOCK.reset(clock)


def test_chat_intake_body_is_built_from_the_message_only(intake_clock):
    p = GE.parse_chat_goal(OUTCOME)
    assert p["complete"] and p["criteria"] == ["10 qualified booked calls a month"] and p["scope"] == ["coaching offer"] and p["noun"] == "calls"
    assert p["deadline"].startswith(f"{TODAY.year if TODAY.month < 12 else TODAY.year + 1}-12-31")
    b = GE.chat_intake_body(p)
    assert b["outcome"] == OUTCOME and b["success_criteria"] == p["criteria"] and b["deadline"] == p["deadline"] and b["scope"] == ["coaching offer"]
    assert GE.chat_deadline("by 31 March", TODAY) == "2027-03-31T23:59:00" and GE.chat_deadline("within 8 weeks", TODAY) == "2027-01-03T23:59:00"
    assert GE.chat_deadline("by 2027-01-15", TODAY) == "2027-01-15T23:59:00" and GE.chat_deadline("10 calls a month", TODAY) is None   # a rate is not a deadline


def test_agent_plan_sends_an_outcome_to_the_goal_engine_and_a_task_to_the_older_runner():
    from operator_ai import agent
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "g")
        out = agent.plan(OUTCOME, th, dict(OWNER))
        assert out[0]["calls"][0]["tool"] == "goal_engine_intake" and "goal_engine_intake" in agent.TOOLS, out
        out = agent.plan("hire me a video editor", th, dict(OWNER))
        assert out[0]["calls"][0]["tool"] == "goal_start", out


def test_chat_intake_creates_the_goal_record_like_the_http_path_and_starts_nothing_external(intake_clock):
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "g")
        before = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
        r = GE.route_chat(OUTCOME, th, dict(OWNER)); turn = FakeTurn(th, OUTCOME)
        res = GE.TOOLS_CHAT["goal_engine_intake"](turn, "s1", r[0]["calls"][0], dict(OWNER))
        gid = res["goal_id"]
        rows = GE.list_goals(OWNER); assert [g["id"] for g in rows] == [gid]
        v = GE.view(OWNER, gid)                                                                # the same view the HTTP route returns
        assert v["intake"]["success_criteria"] == ["10 qualified booked calls a month"] and v["intake"]["scope"] == ["coaching offer"]
        assert v["deadline"] and dt.datetime.fromtimestamp(v["deadline"], LON).month == 12 and v["status"] in GE.STATUSES
        assert v["status"] not in GE.FINAL and v["outcome"] == "inbound_qualification"
        card = turn.cards("goal_engine"); assert len(card) == 1 and card[0]["id"] == gid and card[0]["status"] == v["status"] and card[0]["href"] == "#/goal-engine"
        assert turn.said and "Nothing is sent" in turn.said[-1] and not turn.questions
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == before                   # intake queued no card: no external effect started
        assert GE.chat_pending(th, OWNER) is None


def test_chat_intake_asks_for_a_missing_deadline_instead_of_inventing_one_then_takes_the_answer():
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "g")
        text = "book 4 discovery calls a week from my inbound leads"
        r = GE.route_chat(text, th, dict(OWNER)); assert r and not r[0]["calls"][0]["parsed"]["deadline"]
        turn = FakeTurn(th, text)
        res = GE.TOOLS_CHAT["goal_engine_intake"](turn, "s1", r[0]["calls"][0], dict(OWNER))
        assert res["asked"] == "deadline" and len(turn.questions) == 1 and "when" in turn.questions[0][0].lower()
        assert GE.list_goals(OWNER) == [] and not turn.cards()                                 # nothing recorded, nothing started
        pend = GE.chat_pending(th, OWNER); assert pend and pend["criteria"] == ["4 discovery calls a week"]
        assert GE.route_chat("thanks, that's all", th, dict(OWNER)) is None                    # an unrelated reply is not a deadline
        r2 = GE.route_chat("by the end of March", th, dict(OWNER))
        assert r2 and r2[0]["calls"][0]["parsed"]["complete"] and r2[0]["calls"][0]["parsed"]["deadline"].endswith("-03-31T23:59:00")
        turn2 = FakeTurn(th, "by the end of March")
        res2 = GE.TOOLS_CHAT["goal_engine_intake"](turn2, "s1", r2[0]["calls"][0], dict(OWNER))
        v = GE.view(OWNER, res2["goal_id"])
        assert v["intake"]["success_criteria"] == ["4 discovery calls a week"] and dt.datetime.fromtimestamp(v["deadline"], LON).month == 3
        assert GE.chat_pending(th, OWNER) is None
        # the other way round: a deadline without a measurable target asks for the number
        text3 = "get more booked calls by the end of June"
        r3 = GE.route_chat(text3, th, dict(OWNER)); turn3 = FakeTurn(th, text3)
        assert GE.TOOLS_CHAT["goal_engine_intake"](turn3, "s1", r3[0]["calls"][0], dict(OWNER))["asked"] == "criteria"
        assert "how many" in turn3.questions[0][0].lower() and len(GE.list_goals(OWNER)) == 1
        r4 = GE.route_chat("12 a month", th, dict(OWNER)); assert r4 and r4[0]["calls"][0]["parsed"]["criteria"] == ["12 calls a month"]


# ================================================================ 2. webinar_system.create(template, variant)
def test_webinar_create_takes_explicit_template_and_variant_and_refuses_unknown_ones():
    t = tenant()
    with tenancy.use(t):
        req = "run a webinar on getting booked calls from Instagram for my offer Client Engine Coaching $2,000 on Thursday at 7pm"
        ev = W.create(req, dict(OWNER), demo=True)                                             # existing positional callers: unchanged defaults
        assert ev["template"] == "classic" and ev["variant"] == "recorded" and W.public(ev)["template"] == "classic" and W.public(ev)["variant"] == "recorded"
        assert [s["key"] for s in ev["plan"]["run_of_show"]] == [k for _, _, k in W.SEGMENTS]
        ev = W.create(req, dict(OWNER), demo=True, template="cold", variant="automated")
        assert ev["template"] == "cold" and ev["variant"] == "automated" and ev["plan"]["template"] == "cold" and ev["plan"]["variant"] == "automated"
        assert [s["key"] for s in ev["plan"]["run_of_show"]] == [k for _, _, k in W.COLD_SEGMENTS]   # wired through plan(): no parallel mechanism
        pub = W.public(W.load(ev["id"]))
        assert pub["template"] == "cold" and pub["variant"] == "automated" and pub["variant_label"] == W.VARIANTS["automated"]
        assert "live" not in pub["variant_label"].split("(")[0].lower()
        with pytest.raises(ValueError, match="variant must be one of"): W.create(req, dict(OWNER), demo=True, variant="cold multiple-permissioned-pitch")
        with pytest.raises(ValueError, match="template must be one of"): W.create(req, dict(OWNER), demo=True, template="recurring")
        with pytest.raises(ValueError): W.create(req, dict(OWNER), demo=True, template="popup")       # a variant name is not a template
        assert len([e for e in W.mine(OWNER) if e["template"] == "cold"]) == 1


# ================================================================ 3. db.decide -> flows at decision time
BOSS = {"username": "boss", "role": "owner"}
COACH1 = {"username": "coach1", "role": "coach"}

@pytest.fixture
def ws(tmp_path):
    tok = db.bind(tmp_path / "wiring.db")
    try:
        db.init()
        from operator_ai import auth
        auth.init()
        for u in (BOSS, COACH1):
            db.x("INSERT INTO users(username, role, display, pw, demo) VALUES(?,?,?,?,0)", (u["username"], u["role"], u["username"], "x"))
        yield tmp_path / "wiring.db"
    finally:
        db.unbind(tok)

def _msg_flow():
    return {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}},
                      {"id": "m1", "type": "action", "action": "send_message", "channel": "email", "text": "Hi {first_name}, here is the checklist. Reply STOP to opt out.", "purpose": "marketing"},
                      {"id": "end", "type": "end"}],
            "edges": [{"from": "t", "to": "m1"}, {"from": "m1", "to": "end"}], "settings": {"currency": "GBP"}}

def _published_audits(fid): return db.q("SELECT * FROM fl_audit WHERE flow_id=? AND action='published'", (fid,))
def _raw(fid):
    """The stored state right after a decision, read WITHOUT get_flow() / reconcile() / tick() (those settle a card lazily when someone looks;
    the entry point is the decision itself reaching flows)."""
    r = db.q("SELECT state, active_version, pending_queue, reason FROM fl_flows WHERE id=?", (fid,), one=True)
    v = db.q("SELECT state FROM fl_versions WHERE flow_id=? AND version=1", (fid,), one=True)
    return {**r, "v1": v["state"]}

def test_flow_card_decision_reaches_flows_at_decision_time_owner_only_and_once(ws):
    f = F.create_flow(COACH1, {"name": "Coach flow DEMO", "definition": _msg_flow()}); fid = f["id"]
    F.review(COACH1, fid, 1)
    f = F.request_publish(COACH1, fid, 1); qid = f["pending"]["queue_id"]
    assert db.q("SELECT kind FROM queue WHERE id=?", (qid,), one=True)["kind"] == "flow-publish" and _raw(fid)["v1"] == "publish_pending"
    # a coach approves: refused at decision time (no tick, reconcile or read in between), the version goes back to draft
    db.decide(qid, "approved", "coach1")
    g = _raw(fid); assert g["active_version"] is None and g["pending_queue"] is None and "not the workspace owner" in g["reason"] and g["v1"] == "draft"
    assert _published_audits(fid) == []
    # a rejection by the owner: settled at decision time too
    f = F.request_publish(COACH1, fid, 1); db.decide(f["pending"]["queue_id"], "rejected", "boss")
    g = _raw(fid); assert g["pending_queue"] is None and g["v1"] == "draft" and "not approved by boss" in g["reason"]
    # the owner approves: applied once, synchronously
    f = F.request_publish(COACH1, fid, 1); qid = f["pending"]["queue_id"]
    db.decide(qid, "approved", "boss")
    g = _raw(fid); assert g["active_version"] == 1 and g["pending_queue"] is None and g["v1"] == "published" and g["state"] == "disabled"
    assert len(_published_audits(fid)) == 1
    # a second decision on the same card (double tap, late reject) does nothing
    again = db.decide(qid, "approved", "boss"); assert again["already_decided"]
    late = db.decide(qid, "rejected", "boss"); assert late["already_decided"] and late["status"] == "approved"
    assert _raw(fid)["v1"] == "published" and len(_published_audits(fid)) == 1
    F.reconcile()                                                                              # the tick finds nothing left to settle
    g = F.get_flow(COACH1, fid); assert g["active_version"] == 1 and g["versions"][0]["state"] == "published" and len(_published_audits(fid)) == 1
    # activation: same path, same owner check
    f = F.request_activate(COACH1, fid); assert f["state"] == "activation_pending" and _raw(fid)["state"] == "activation_pending"
    db.decide(f["pending"]["queue_id"], "approved", "coach1")
    g = _raw(fid); assert g["state"] == "disabled" and g["pending_queue"] is None and "not the workspace owner" in g["reason"]
    f = F.request_activate(COACH1, fid); db.decide(f["pending"]["queue_id"], "approved", "boss")
    assert _raw(fid)["state"] == "active" and F.get_flow(COACH1, fid)["state"] == "active"

def test_flow_card_stale_after_a_connection_change_is_refused_at_decision_time(ws):
    from operator_ai import connections
    d = _msg_flow(); d["nodes"][1]["channel"] = "telegram"; d["nodes"][1]["purpose"] = "reply"
    f = F.create_flow(BOSS, {"name": "TG", "definition": d}); F.review(BOSS, f["id"], 1)
    f = F.request_publish(BOSS, f["id"], 1)
    connections.save("telegram", {"bot_token": "DEMO-rotated-token"}, "test")
    db.decide(f["pending"]["queue_id"], "approved", "boss")                                   # no reconcile / read: the decision itself settles it
    g = _raw(f["id"]); assert g["active_version"] is None and g["pending_queue"] is None and "no longer valid" in g["reason"] and g["v1"] == "draft"

def test_flow_action_card_decision_makes_the_waiting_enrolment_due_now(ws):
    f = F.create_flow(BOSS, {"name": "DEMO flow", "definition": _msg_flow()}); fid = f["id"]
    F.review(BOSS, fid, 1)
    f = F.request_publish(BOSS, fid, 1); db.decide(f["pending"]["queue_id"], "approved", "boss")
    f = F.request_activate(BOSS, fid); db.decide(f["pending"]["queue_id"], "approved", "boss")
    assert F.get_flow(BOSS, fid)["state"] == "active"
    now = dt.datetime(2026, 11, 10, 12, 0, tzinfo=LON).timestamp()
    contact = {"email": "ava.demo@example.com", "first_name": "Ava", "timezone": "Europe/London", "consent": {"email": {"given": True, "text": "Yes, email me (DEMO form)"}}}
    F.accept_event({"source": "webhook", "ns": "crm", "event_id": "e1", "kind": "webhook", "type": "lead.created", "contact": contact, "data": {}}, now)
    F.run_due(now, "w1")
    e = db.q("SELECT * FROM fl_enrollments WHERE flow_id=?", (fid,), one=True)
    assert e["state"] == "awaiting_approval" and e["next_due"] > now                           # polls the card every APPROVAL_POLL seconds
    card = db.q("SELECT * FROM queue WHERE kind='email flow message'", one=True); assert card and card["status"] == "pending"
    db.decide(card["id"], "approved", "boss")
    e2 = db.q("SELECT * FROM fl_enrollments WHERE id=?", (e["id"],), one=True)
    assert e2["next_due"] <= dt.datetime.now().timestamp() + 1 and e2["state"] == "awaiting_approval"   # due now; the worker advances it with its re-checks
    assert db.q("SELECT status FROM queue WHERE id=?", (card["id"],), one=True)["status"] == "approved"
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == 3                            # publish, activate, one message: nothing else was created


def test_a_booked_calls_goal_needs_no_pointless_outcome_question():
    """Found in the UI journey: "booked discovery calls" fell outside the pattern, so the engine asked which result the member wanted right after they said it."""
    assert GE._classify("Get me 12 booked discovery calls a month for my physio clinic by 31 March") == ("inbound_qualification", None)
    assert GE._classify("Book 4 sales calls a week") == ("inbound_qualification", None) and GE._classify("12 intro calls by March")[0] == "inbound_qualification"
    assert GE._classify("Run a webinar") == ("webinar_funnel", None)
    assert GE._classify("Make me famous") == (None, "none")                     # a vague ask still gets the question
    assert GE._classify("book a webinar and booked calls") == (None, ["webinar_funnel", "inbound_qualification"])    # two results still ask which comes first (the candidates are named since 03dc0521)


def test_an_unevaluated_goal_has_no_evaluation_object():
    """Found in the UI journey: `evaluation: {}` made the Goals screen crash on every goal that hadn't finished. It must be null until there is one."""
    db.init(); u = {"username": "pat", "role": "owner"}
    v = GE.intake(u, {"outcome": "Get me 12 booked discovery calls a month", "success_criteria": ["12 booked discovery calls a month"]})
    assert v["evaluation"] is None
    assert GE.view(u, v["id"])["evaluation"] is None

