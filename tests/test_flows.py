"""Automation flows (flows.py / api_flows.py, addendum section 11): versioned definitions and pinning, publish/activation gating,
disabled-until-reviewed imports, signed callbacks (signature / replay / event identity / account generation), dedupe across retries,
aliases and concurrent worker PROCESSES, the shared qualification normaliser's negation / uncertainty / unit table, re-checks before
every action step (consent, suppression, quiet hours in the recipient's zone, buyer / refund status, legal requirements), dry run,
rollback, pause / resume / cancel, two tenants with two materially different businesses, two members in one tenant, and proof that
no message is ever executed by a flow: every outgoing step is a pending approval card.

Offline: conftest gives a temp data dir and OPERATOR_DISABLE_LLM=1; contacts are DEMO fixtures on example.com / reserved numbers."""
import json, os, subprocess, sys, time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest

os.environ["OPERATOR_FLOWS_WORKER"] = "0"   # the background loop must not tick while these tests control time
from operator_ai import db, flows as F, lifecycle as LC
from operator_ai.agents import sales as Q

ROOT = Path(__file__).resolve().parents[1]
OWNER = {"username": "boss", "role": "owner"}
COACH = {"username": "coach1", "role": "coach"}
COACH2 = {"username": "coach2", "role": "coach"}
# Pinned in the future (a Tuesday in GMT season): approval hooks stamp next_due with the wall clock, so a pinned "now" in the past stalls resumes.
LONDON_NOON = datetime(2037, 11, 10, 12, 0, tzinfo=ZoneInfo("Europe/London")).timestamp()
LONDON_2330 = datetime(2037, 11, 10, 23, 30, tzinfo=ZoneInfo("Europe/London")).timestamp()

@pytest.fixture
def ws(tmp_path):
    tok = db.bind(tmp_path / "flows.db")
    try:
        db.init()
        from operator_ai import auth
        auth.init()
        for u in (OWNER, COACH, COACH2):
            db.x("INSERT INTO users(username, role, display, pw, demo) VALUES(?,?,?,?,0)", (u["username"], u["role"], u["username"], "x"))
        yield tmp_path / "flows.db"
    finally:
        db.unbind(tok)

def C(email="ava.demo@example.com", tz="Europe/London", consent=True, **kw):
    c = {"email": email, "first_name": "Ava", "timezone": tz, **kw}
    if consent: c["consent"] = {"email": {"given": True, "text": "Yes, email me (DEMO form)"}}
    return c

def msg_flow(text="Hi {first_name}, here is the checklist you asked for. Reply STOP to opt out.", purpose="marketing", trigger=None, extra_nodes=(), extra_edges=None, settings=None):
    nodes = [{"id": "t", "type": "trigger", "trigger": trigger or {"type": "webhook", "event": "lead.created"}},
             {"id": "m1", "type": "action", "action": "send_message", "channel": "email", "text": text, "purpose": purpose},
             {"id": "end", "type": "end"}, *extra_nodes]
    edges = extra_edges or [{"from": "t", "to": "m1"}, {"from": "m1", "to": "end"}]
    return {"nodes": nodes, "edges": edges, "settings": settings or {"currency": "GBP"}}

def queue_rows(**where):
    rows = db.q("SELECT * FROM queue ORDER BY id")
    return [r for r in rows if all(r.get(k) == v for k, v in where.items())]

def approve(qid, by="boss"): return db.decide(qid, "approved", by)

def live(defn, user=OWNER, name="DEMO flow"):
    """Create -> review -> publish (owner approves the card) -> activate (owner approves). Returns the flow id."""
    f = F.create_flow(user, {"name": name, "definition": defn}); fid = f["id"]
    F.review(user, fid, 1)
    f = F.request_publish(user, fid, 1)
    if f["pending"]: approve(f["pending"]["queue_id"]); F.reconcile()
    f = F.request_activate(user, fid)
    if f["pending"]: approve(f["pending"]["queue_id"]); F.reconcile()
    assert F.get_flow(user, fid)["state"] == "active"
    return fid

def event(contact, eid, now, typ="lead.created", data=None, ns="crm"):
    return F.accept_event({"source": "webhook", "ns": ns, "event_id": eid, "kind": "webhook", "type": typ, "contact": contact, "data": data or {}}, now)

def enr_of(fid):
    return db.q("SELECT * FROM fl_enrollments WHERE flow_id=? ORDER BY created", (fid,))

# ================================================================ normaliser table (>= 30 cases, shared parser)
AMOUNTS = [
    ("1.5k", "answered", "1500.00", "1500.00", None), ("1.5K", "answered", "1500.00", "1500.00", None), ("£2k-3k", "range", "2000.00", "3000.00", "GBP"),
    ("£2,500-5k", "range", "2500.00", "5000.00", "GBP"), ("10-20k", "range", "10000.00", "20000.00", None), ("between 4k and 6k", "range", "4000.00", "6000.00", None),
    ("$20,000/mo", "answered", "20000.00", "20000.00", "USD"), ("£1,500 a month", "answered", "1500.00", "1500.00", "GBP"), ("€3.2k", "answered", "3200.00", "3200.00", "EUR"),
    ("2,500 pounds", "answered", "2500.00", "2500.00", "GBP"), ("about 3 grand", "answered", "3000.00", "3000.00", None), ("two and a half k", "answered", "2500.00", "2500.00", None),
    ("10k in 2024", "answered", "10000.00", "10000.00", None), ("none yet", "answered", "0.00", "0.00", None), ("10k or maybe 50k", "range", "10000.00", "50000.00", None),
    ("rather not say", "refused", None, None, None), ("I'd rather not say", "refused", None, None, None), ("prefer not to say", "refused", None, None, None),
    ("what budget do I need?", "question", None, None, None), ("is 2k enough?", "question", None, None, None), ("how much do people usually spend", "question", None, None, None),
    ("", "unanswered", None, None, None), ("n/a", "unknown", None, None, None), ("idk", "unknown", None, None, None), ("lots", "unknown", None, None, None),
    ("£2k or $3k", "unknown", None, None, None), (Decimal("1499.995"), "answered", "1500.00", "1500.00", None),
]
@pytest.mark.parametrize("raw, status, low, high, cur", AMOUNTS)
def test_amount_table_exact_units_ranges_refusals_questions(raw, status, low, high, cur):
    p = Q.parse_amount(raw)
    assert p["status"] == status, (raw, p)
    assert (str(p["low"]) if p["low"] is not None else None) == low and (str(p["high"]) if p["high"] is not None else None) == high, (raw, p)
    assert p["currency"] == cur
    if p["low"] is not None: assert isinstance(p["low"], Decimal) and isinstance(p["high"], Decimal)   # exact, never a float

REPLIES = [
    ("not ready", "negative"), ("not now", "negative"), ("not me", "negative"), ("not interested", "negative"), ("I'm not ready yet", "negative"),
    ("no", "negative"), ("no thanks", "negative"), ("not me, try my partner", "negative"), ("maybe later", "negative"), ("wrong number", "negative"),
    ("do not contact", "opt_out"), ("Please do not contact me again", "opt_out"), ("stop", "opt_out"), ("STOP", "opt_out"), ("unsubscribe", "opt_out"),
    ("yes, stop texting me", "opt_out"), ("leave me alone", "opt_out"), ("yes please", "positive"), ("I'm interested", "positive"), ("ready", "positive"),
    ("sounds good", "positive"), ("maybe", "uncertain"), ("not sure", "uncertain"), ("I think so", "uncertain"), ("sounds good, but not now", "uncertain"),
    ("how much is it?", "question"), ("can you tell me the price?", "question"), ("\U0001F44D", "reaction"), ("\U0001F525\U0001F525", "reaction"), ("", "unanswered"),
    ("   ", "unanswered"),
]
@pytest.mark.parametrize("raw, intent", REPLIES)
def test_reply_intent_table_negation_is_never_positive(raw, intent):
    r = Q.classify_reply(raw)
    assert r["intent"] == intent, (raw, r)
    if any(w in raw.lower() for w in ("not ready", "not now", "not me", "not interested", "do not contact", "stop", "unsubscribe")):
        assert r["intent"] != "positive"

def test_member_specific_definitions_keep_negation_and_opt_out_precedence():
    d = {"positive": ["book me in"], "negative": ["already have a coach"], "intents": {"pricing": ["how much", "price"]}}
    assert Q.classify_reply("book me in for thursday", d)["intent"] == "positive"
    assert Q.classify_reply("don't book me in", d)["intent"] == "negative"                 # a member positive, negated, is not positive
    assert Q.classify_reply("we already have a coach", d)["intent"] == "negative"
    assert Q.classify_reply("how much does it cost", d)["intent"] == "pricing"
    assert Q.classify_reply("book me in. actually stop messaging me", d)["intent"] == "opt_out"   # opt-out can't be overridden

def test_existing_monthly_money_parser_unchanged():
    assert Q.money("1.5k") == 1500 and Q.parse_money("£2k-5k")["high"] == 5000 and Q.parse_money("rather not say")["status"] == "unknown"

# ================================================================ conditions: amounts, refusals, questions
@pytest.mark.parametrize("answer, op, value, outcome", [
    ("1.5k", "gte", "1500", "true"), ("1.4k", "gte", "1500", "false"), ("£2k-3k", "gte", "2500", "unknown"), ("£2k-3k", "gte", "2000", "true"),
    ("£2k-3k", "lt", "2000", "false"), ("rather not say", "gte", "1000", "unknown"), ("what budget do you need?", "gte", "1000", "unknown"),
    ("$5k", "gte", "1000", "unknown"), (None, "gte", "1000", "unknown"), ("£1,500 a year", "gte", "100", "unknown"),
])
def test_amount_conditions_never_guess(answer, op, value, outcome):
    node = {"id": "c", "type": "condition", "field": "answers.budget", "op": op, "value": value, "currency": "GBP", **({"period": "month"} if "year" in str(answer) else {})}
    o, why = F.eval_condition(node, {"answers": {"budget": answer}}, {}, {"settings": {"currency": "GBP"}})
    assert o == outcome, (answer, why)

# ================================================================ validation: DAG / bounded loops / unsupported
def test_validation_rules_and_unsupported_nodes():
    ok = F.validate(msg_flow()); assert ok["ok"] and ok["external"] and "email_send" in ok["connections"]
    loop = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "x"}}, {"id": "a", "type": "action", "action": "notify_team", "text": "hi"},
                      {"id": "b", "type": "condition", "field": "answers.x", "op": "exists"}, {"id": "e", "type": "end"}],
            "edges": [{"from": "t", "to": "a"}, {"from": "a", "to": "b"}, {"from": "b", "to": "a", "when": "false"}, {"from": "b", "to": "e", "when": "true"}]}
    v = F.validate(loop); assert not v["ok"] and any("delay" in e["error"] for e in v["errors"]) and any("max_loop_iterations" in e["error"] for e in v["errors"])
    loop["nodes"].append({"id": "d", "type": "delay", "seconds": 3600})
    loop["edges"] = [{"from": "t", "to": "a"}, {"from": "a", "to": "b"}, {"from": "b", "to": "d", "when": "false"}, {"from": "d", "to": "a"}, {"from": "b", "to": "e", "when": "true"}]
    loop["limits"] = {"max_loop_iterations": 3}
    v = F.validate(loop); assert v["ok"] and v["loops"] == 1, v
    br = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "x"}}, {"id": "b", "type": "branch", "on": "reply", "wait_seconds": 60}, {"id": "e", "type": "end"}],
          "edges": [{"from": "t", "to": "b"}, {"from": "b", "to": "e", "when": "positive"}, {"from": "b", "to": "e", "when": "opt_out"}]}
    errs = " ".join(e["error"] for e in F.validate(br)["errors"]); assert "opt-outs are not routable" in errs and "default" in errs
    ig = msg_flow(); ig["nodes"][1]["channel"] = "instagram"
    v = F.validate(ig); assert not v["ok"] and v["unsupported"][0]["node"] == "m1" and "instagram" in v["unsupported"][0]["reason"]
    two = msg_flow(); two["nodes"].append({"id": "t2", "type": "trigger", "trigger": {"type": "webhook", "event": "y"}})
    assert any("exactly one trigger" in e["error"] for e in F.validate(two)["errors"])
    caps = F.trigger_capabilities()
    assert set(caps) == set(F.TRIGGER_TYPES) and "instagram" in caps["comment_keyword"]["unsupported"]

# ================================================================ versioning, pinning, publish gating, imports
def test_versions_are_immutable_and_running_enrolments_stay_pinned(ws):
    fid = live(msg_flow(text="Version one: here is the checklist, {first_name}."))
    event(C("a.demo@example.com"), "e1", LONDON_NOON)
    d2 = msg_flow(text="Version two: here is the new guide, {first_name}.")
    v = F.edit_draft(OWNER, fid, d2); assert v["version"] == 2 and v["state"] == "draft"
    v1 = F.get_flow(OWNER, fid)["versions"][0]; assert v1["state"] == "published" and "Version one" in json.dumps(v1["definition"])
    F.edit_draft(OWNER, fid, {**d2, "settings": {"currency": "GBP", "quiet_hours": [22, 7]}}); assert len(F.get_flow(OWNER, fid)["versions"]) == 2   # draft edited in place
    F.review(OWNER, fid, 2); f = F.request_publish(OWNER, fid, 2); approve(f["pending"]["queue_id"]); F.reconcile()
    f = F.get_flow(OWNER, fid); assert f["active_version"] == 2 and [x["state"] for x in f["versions"]] == ["superseded", "published"]
    v3 = F.edit_draft(OWNER, fid, msg_flow(text="Version three")); assert v3["version"] == 3                      # editing a published flow = new draft
    assert F.get_flow(OWNER, fid)["versions"][1]["def_hash"] == f["versions"][1]["def_hash"]
    event(C("b.demo@example.com"), "e2", LONDON_NOON)
    a, b = enr_of(fid); assert (a["version"], b["version"]) == (1, 2)
    F.run_due(LONDON_NOON + 1)
    bodies = {r["recipient"]: r["body"] for r in queue_rows(kind="email flow message")}
    assert "Version one" in bodies["a.demo@example.com"] and "Version two" in bodies["b.demo@example.com"]

def test_publish_and_activation_are_owner_approved_external_changes(ws):
    f = F.create_flow(COACH, {"name": "Coach flow DEMO", "definition": msg_flow()}); fid = f["id"]
    with pytest.raises(F.TransitionError): F.request_publish(COACH, fid, 1)                       # not reviewed
    F.review(COACH, fid, 1)
    f = F.request_publish(COACH, fid, 1); qid = f["pending"]["queue_id"]
    card = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    assert card["kind"] == "flow-publish" and card["status"] == "pending" and F.get_flow(COACH, fid)["active_version"] is None
    approve(qid, by="coach1"); F.reconcile()                                                       # decided by a coach: refused
    f = F.get_flow(COACH, fid); assert f["active_version"] is None and "not the workspace owner" in f["reason"] and f["versions"][0]["state"] == "draft"
    f = F.request_publish(COACH, fid, 1); db.decide(f["pending"]["queue_id"], "rejected", "boss"); F.reconcile()
    assert F.get_flow(COACH, fid)["versions"][0]["state"] == "draft"
    f = F.request_publish(COACH, fid, 1); approve(f["pending"]["queue_id"]); F.reconcile()
    assert F.get_flow(COACH, fid)["active_version"] == 1 and F.get_flow(COACH, fid)["state"] == "disabled"   # published is not switched on
    f = F.request_activate(COACH, fid); assert f["state"] == "activation_pending"
    from operator_ai import connections
    connections.save("telegram", {"bot_token": "DEMO-not-a-real-token"}, "test")                  # unrelated connection: no effect
    approve(f["pending"]["queue_id"]); F.reconcile(); assert F.get_flow(COACH, fid)["state"] == "active"

def test_connection_change_between_request_and_approval_makes_the_card_stale(ws):
    from operator_ai import connections
    d = msg_flow(); d["nodes"][1]["channel"] = "telegram"; d["nodes"][1]["purpose"] = "reply"
    f = F.create_flow(OWNER, {"name": "TG", "definition": d}); F.review(OWNER, f["id"], 1)
    f = F.request_publish(OWNER, f["id"], 1)
    connections.save("telegram", {"bot_token": "DEMO-rotated-token"}, "test")                     # generation moves after the request
    approve(f["pending"]["queue_id"]); F.reconcile()
    g = F.get_flow(OWNER, f["id"]); assert g["active_version"] is None and "no longer valid" in g["reason"]

def test_new_and_imported_flows_are_disabled_until_reviewed(ws):
    imp = F.create_flow(OWNER, {"name": "Imported DEMO", "definition": msg_flow(), "imported": {"platform": "manychat", "source_id": "DEMO-1"}})
    assert imp["state"] == "disabled" and imp["source"] == "imported" and imp["versions"][0]["reviewed"] is False
    with pytest.raises(F.TransitionError): F.request_activate(OWNER, imp["id"])
    with pytest.raises(F.TransitionError): F.request_publish(OWNER, imp["id"], 1)
    r = event(C(), "imp-1", LONDON_NOON); assert r["enrolled"] == [] and enr_of(imp["id"]) == []
    F.edit_draft(OWNER, imp["id"], msg_flow(text="edited")); F.review(OWNER, imp["id"], 1)
    F.edit_draft(OWNER, imp["id"], msg_flow(text="edited again"))                                   # an edit after review needs a new review
    with pytest.raises(F.TransitionError): F.request_publish(OWNER, imp["id"], 1)

# ================================================================ callbacks: signature, replay, identity, generation
def _signed(hook, body, ts):
    raw = json.dumps(body).encode()
    return raw, {"X-Flow-Timestamp": str(int(ts)), "X-Flow-Signature": F.sign(hook["secret"], int(ts), raw)}

def test_callback_verification_before_enrolment(ws):
    from operator_ai import connections
    v = connections._load(); v.setdefault(connections.IDENT_KEY, {})["slack"] = {"account": "DEMO-team-1", "verified": True}; connections._save(v)
    fid = live(msg_flow())
    hook = F.create_hook(OWNER, "crm", conn="slack")
    assert "secret" not in json.dumps(F.list_hooks(OWNER)).replace("secret_hint", "")
    body = {"id": "evt-100", "type": "lead.created", "contact": C(), "account": "DEMO-team-1"}
    raw, h = _signed(hook, body, LONDON_NOON)
    bad = dict(h, **{"X-Flow-Signature": "0" * 64})
    assert F.ingest(hook["id"], raw, bad, now=LONDON_NOON)[0] == 401
    assert F.ingest(hook["id"], raw + b" ", h, now=LONDON_NOON)[0] == 401                         # body changed after signing
    assert F.ingest(hook["id"], raw, h, now=LONDON_NOON + F.REPLAY_WINDOW + 5)[0] == 401          # replayed too late
    r2, h2 = _signed(hook, {"type": "lead.created", "contact": C()}, LONDON_NOON)
    assert F.ingest(hook["id"], r2, h2, now=LONDON_NOON)[0] == 400                                # no event identity
    r3, h3 = _signed(hook, {**body, "id": "evt-101", "account": "DEMO-team-2"}, LONDON_NOON)
    assert F.ingest(hook["id"], r3, h3, now=LONDON_NOON)[0] == 409                                # a different account
    assert enr_of(fid) == []                                                                       # nothing above enrolled anyone
    code, res = F.ingest(hook["id"], raw, h, now=LONDON_NOON); assert code == 200 and res["status"] == "accepted" and len(res["enrolled"]) == 1
    assert F.ingest(hook["id"], raw, h, now=LONDON_NOON + 2) == (200, {"status": "duplicate", "event": res["event"], "enrolled": []})   # retry
    connections.save("slack", {"bot_token": "DEMO-x", "signing_secret": "DEMO-y"}, "test")          # reconnect: generation moves
    r4, h4 = _signed(hook, {**body, "id": "evt-102"}, LONDON_NOON)
    code, res = F.ingest(hook["id"], r4, h4, now=LONDON_NOON); assert code == 409 and "generation" in res["reason"]
    rej = [e for e in F.events(OWNER) if e["status"] == "rejected"]; assert len(rej) == 6 and all(e["reason"] for e in rej)

def test_dedupe_across_retries_and_aliases(ws):
    fid = live(msg_flow())
    a = F.accept_event({"source": "webhook", "ns": "crm", "event_id": "lead-9", "aliases": ["form-77"], "kind": "webhook", "type": "lead.created", "contact": C()}, LONDON_NOON)
    b = F.accept_event({"source": "webhook", "ns": "crm", "event_id": "form-77", "kind": "webhook", "type": "lead.created", "contact": C()}, LONDON_NOON)
    c = F.accept_event({"source": "webhook", "ns": "crm", "event_id": "lead-10", "aliases": ["lead-9"], "kind": "webhook", "type": "lead.created", "contact": C()}, LONDON_NOON)
    assert a["status"] == "accepted" and b == {"status": "duplicate", "event": a["event"], "enrolled": []} and c["status"] == "duplicate"
    d = event(C(email="AVA.DEMO@example.com"), "lead-11", LONDON_NOON)                              # same person, new event, still in the flow
    assert d["enrolled"] == [] and "already in this flow" in d["skipped"][0]["why"]
    assert len(enr_of(fid)) == 1

WORKER = r"""
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from operator_ai import db, flows as F
db.bind(sys.argv[2]); spec = json.loads(sys.argv[3])
while time.time() < spec["go"]: time.sleep(0.002)
out = []
for e in spec["events"]:
    raw = json.dumps(e).encode(); ts = spec["now"]
    code, res = F.ingest(spec["hook"], raw, {"X-Flow-Timestamp": str(ts), "X-Flow-Signature": F.sign(spec["secret"], ts, raw)}, now=ts)
    out.append(res["status"])
ran = F.run_due(spec["now"] + 1, worker="p%s" % os.getpid())
print(json.dumps({"statuses": out, "ran": len(ran)}))
"""

def test_concurrent_multiprocess_delivery_enrols_and_drafts_exactly_once(ws, tmp_path):
    fid = live(msg_flow())
    hook = F.create_hook(OWNER, "crm")
    people = [C(email=f"p{i}.demo@example.com") for i in range(5)]
    evs = []
    for i, p in enumerate(people):
        evs.append({"id": f"lead-{i}", "aliases": [f"form-{i}"], "type": "lead.created", "contact": p})
        evs.append({"id": f"form-{i}", "type": "lead.created", "contact": p})                    # the same lead under its other id
    script = tmp_path / "flow_worker.py"; script.write_text(WORKER)
    spec = {"go": time.time() + 3.0, "now": int(LONDON_NOON), "hook": hook["id"], "secret": hook["secret"], "events": evs}
    env = {**os.environ, "PYTHONUTF8": "1"}
    procs = [subprocess.Popen([sys.executable, str(script), str(ROOT), str(ws), json.dumps({**spec, "events": evs[k:] + evs[:k]})], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
             for k in range(6)]
    outs = [p.communicate(timeout=180) for p in procs]
    for p, (o, e) in zip(procs, outs): assert p.returncode == 0, e.decode()[-2000:]
    res = [json.loads(o.decode().strip().splitlines()[-1]) for o, _ in outs]
    statuses = [s for r in res for s in r["statuses"]]
    assert statuses.count("accepted") == 5 and statuses.count("duplicate") == len(statuses) - 5
    assert len(db.q("SELECT id FROM fl_events WHERE status='accepted'")) == 5
    assert len(enr_of(fid)) == 5
    cards = queue_rows(kind="email flow message")
    assert sorted(r["recipient"] for r in cards) == sorted(p["email"] for p in people)              # one draft per person, not one per process
    assert all(r["status"] == "pending" and r["decided"] is None for r in cards)
    assert len(db.q("SELECT id FROM fl_actions")) == 5

# ================================================================ re-checks before every step
def _two_step(settings=None, purpose="marketing"):
    return {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}},
                      {"id": "m1", "type": "action", "action": "send_message", "channel": "email", "text": "Here is the checklist, {first_name}.", "purpose": purpose},
                      {"id": "d", "type": "delay", "seconds": 86400},
                      {"id": "m2", "type": "action", "action": "send_message", "channel": "email", "text": "Day two: the worked example.", "purpose": purpose},
                      {"id": "end", "type": "end"}],
            "edges": [{"from": "t", "to": "m1"}, {"from": "m1", "to": "d"}, {"from": "d", "to": "m2"}, {"from": "m2", "to": "end"}],
            "settings": settings or {"currency": "GBP"}}

@pytest.mark.parametrize("between, expect_state, reason_has", [
    (lambda c: LC.record_event(c["email"], "opted_out", channel="email"), "stopped", "suppressed"),
    (lambda c: LC.record_event(c["email"], "purchased", channel="email", ts=LONDON_NOON + 60), "stopped", "purchased"),
    (lambda c: LC.record_event(c["email"], "refunded", channel="email", ts=LONDON_NOON + 60), "stopped", "refunded"),
    (lambda c: LC.update_preferences(c["email"], channels=["sms"]), "completed", None),
])
def test_every_step_rechecks_suppression_status_and_preferences(ws, between, expect_state, reason_has):
    fid = live(_two_step()); c = C()
    event(c, "x1", LONDON_NOON); F.run_due(LONDON_NOON + 1)
    first = queue_rows(kind="email flow message"); assert len(first) == 1
    approve(first[0]["id"]); F.run_due(LONDON_NOON + 2)                                              # approved -> into the delay
    assert enr_of(fid)[0]["state"] == "waiting"
    between(c)
    F.run_due(LONDON_NOON + 86400 + 5)
    e = enr_of(fid)[0]; assert e["state"] == expect_state, e
    if reason_has: assert reason_has in (e["reason"] or "")
    assert len(queue_rows(kind="email flow message")) == 1                                         # the second message was never drafted
    if expect_state == "completed":
        h = F.enrollment(OWNER, e["id"])["history"]; assert any(x["outcome"] == "skip" and "accepts sms only" in x["detail"]["reason"] for x in h)

def test_quiet_hours_in_the_recipients_own_zone_and_unknown_zone_held(ws):
    fid = live(msg_flow())
    event(C("ny.demo@example.com", tz="America/New_York"), "q1", LONDON_2330)                      # 18:30 in New York: fine
    event(C("ldn.demo@example.com"), "q2", LONDON_2330)                                            # 23:30 in London: quiet
    event(C("nozone.demo@example.com", tz=None), "q3", LONDON_2330)
    F.run_due(LONDON_2330 + 1)
    assert [r["recipient"] for r in queue_rows(kind="email flow message")] == ["ny.demo@example.com"]
    st = {json.loads(e["contact"])["email"]: e for e in enr_of(fid)}
    ldn = st["ldn.demo@example.com"]
    assert ldn["state"] == "active" and "quiet hours in Europe/London" in ldn["reason"]
    assert datetime.fromtimestamp(ldn["next_due"], ZoneInfo("Europe/London")).hour == 8
    assert st["nozone.demo@example.com"]["state"] == "held" and "timezone is unknown" in st["nozone.demo@example.com"]["reason"]
    F.run_due(ldn["next_due"] + 1)
    assert "ldn.demo@example.com" in [r["recipient"] for r in queue_rows(kind="email flow message")]

def test_follow_comment_or_emoji_is_not_consent(ws):
    fid = live(msg_flow())
    c = C("follower.demo@example.com", consent=False, followed=True, reaction="\U0001F44D")
    LC.record_event(c["email"], "clicked", channel="email")
    event(c, "f1", LONDON_NOON); F.run_due(LONDON_NOON + 1)
    assert queue_rows(kind="email flow message") == []
    e = enr_of(fid)[0]; h = F.enrollment(OWNER, e["id"])["history"]
    assert e["state"] == "completed" and any("not consent" in (x["detail"].get("reason") or "") for x in h)

def test_reply_purpose_needs_a_substantive_message_not_a_reaction(ws):
    d = msg_flow(text="Thanks for your message, {first_name|there}. A person will answer you today.", purpose="reply", trigger={"type": "inbound_message", "channel": "sms"})
    d["nodes"][1]["channel"] = "sms"
    fid = live(d)
    F.on_inbound("sms", "+447700900123", "\U0001F44D", "m1", contact={"timezone": "Europe/London"}, now=LONDON_2330)
    F.on_inbound("sms", "+447700900124", "how much is the programme?", "m2", contact={"timezone": "Europe/London"}, now=LONDON_2330)
    F.run_due(LONDON_2330 + 1)
    cards = queue_rows(kind="sms flow message")
    assert [r["recipient"] for r in cards] == ["+447700900124"] and cards[0]["status"] == "pending" and cards[0]["agent"] == "sms"
    meta = json.loads(cards[0]["meta"]); assert meta["conn_stamp"] is not None and meta["flow"] == fid

def test_sms_marketing_needs_legal_requirements_not_just_consent(ws):
    d = msg_flow(); d["nodes"][1]["channel"] = "sms"
    fid = live(d)
    event({"phone": "+447700900200", "timezone": "Europe/London", "consent": {"sms": True}, "fields": {"country": "GB"}}, "s1", LONDON_NOON)
    F.run_due(LONDON_NOON + 1)
    assert queue_rows(kind="sms flow message") == []
    h = F.enrollment(OWNER, enr_of(fid)[0]["id"])["history"]
    assert any("legal requirements not met" in (x["detail"].get("reason") or "") and "a2p_registration" in x["detail"]["reason"] for x in h)

# ================================================================ branching on replies, opt-out, escalation
def _qualify_flow():
    return {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}},
                      {"id": "ask", "type": "action", "action": "send_message", "channel": "email", "text": "Is now a good time to start, {first_name}?", "purpose": "marketing"},
                      {"id": "b", "type": "branch", "on": "reply", "wait_seconds": 172800},
                      {"id": "budget", "type": "condition", "field": "answers.budget", "op": "gte", "value": "1500", "currency": "GBP"},
                      {"id": "crm", "type": "action", "action": "crm_update", "changes": {"tags_add": ["qualified"], "pipeline_stage": "qualified", "source": True,
                                                                                       "opportunity": {"amount_from": "answers.budget", "currency": "GBP"}}},
                      {"id": "human", "type": "human_escalation", "reason": "unclear answer or budget: a setter reads it"},
                      {"id": "end", "type": "end"}],
            "edges": [{"from": "t", "to": "ask"}, {"from": "ask", "to": "b"}, {"from": "b", "to": "budget", "when": "positive"}, {"from": "b", "to": "end", "when": "negative"},
                      {"from": "b", "to": "human", "when": "default"}, {"from": "budget", "to": "crm", "when": "true"}, {"from": "budget", "to": "end", "when": "false"},
                      {"from": "budget", "to": "human", "when": "unknown"}, {"from": "crm", "to": "end"}],
            "settings": {"currency": "GBP"}}

def _to_branch(fid, email, budget):
    event(C(email), "q-" + email, LONDON_NOON, data={"answers": {"budget": budget}}); F.run_due(LONDON_NOON + 1)
    card = [r for r in queue_rows(kind="email flow message") if r["recipient"] == email][-1]; approve(card["id"]); F.run_due(LONDON_NOON + 2)
    return [e for e in enr_of(fid) if json.loads(e["contact"])["email"] == email][0]

@pytest.mark.parametrize("reply, budget, final, crm_amount", [
    ("not ready", "£5k", "completed", None), ("not now", "£5k", "completed", None), ("yes please", "£2,500", "completed", "2500.00"),
    ("yes please", "£1k-3k", "escalated", None), ("yes please", "£2k-3k", "completed", "2000.00"), ("yes please", "rather not say", "escalated", None), ("maybe", "£5k", "escalated", None),
    ("how much is it?", "£5k", "escalated", None), ("\U0001F44D", "£5k", "escalated", None),
])
def test_reply_branching_and_budget_conditions_end_to_end(ws, reply, budget, final, crm_amount):
    fid = live(_qualify_flow()); email = "lead.demo@example.com"
    e = _to_branch(fid, email, budget); assert e["state"] == "waiting_reply"
    F.on_inbound("email", email, reply, "r-1", now=LONDON_NOON + 100)
    F.run_due(LONDON_NOON + 101)
    e = enr_of(fid)[0]
    if crm_amount:
        assert e["state"] == "awaiting_approval"
        card = queue_rows(kind="flow-crm-proposal")[0]; prop = json.loads(card["meta"])["crm_proposal"]["changes"]
        opp = [c for c in prop if c["kind"] == "opportunity_amount"][0]["to"]
        assert opp == {"amount": crm_amount, "currency": "GBP"} and card["status"] == "pending"
        assert any(c["kind"] == "source_attribution" and c["to"]["trigger"] == "webhook" for c in prop)
        approve(card["id"]); F.run_due(LONDON_NOON + 102); e = enr_of(fid)[0]
    else: assert queue_rows(kind="flow-crm-proposal") == []
    assert e["state"] == final, (reply, budget, e)

def test_unanswered_question_times_out_to_a_person(ws):
    fid = live(_qualify_flow()); _to_branch(fid, "quiet.demo@example.com", "£5k")
    F.run_due(LONDON_NOON + 3600); assert enr_of(fid)[0]["state"] == "waiting_reply"
    F.run_due(LONDON_NOON + 2 + 172800 + 1)
    e = enr_of(fid)[0]; assert e["state"] == "escalated"
    assert any(h["kind"] == "branch" and h["outcome"] == "unanswered" for h in F.enrollment(OWNER, e["id"])["history"])

def test_stop_reply_stops_every_flow_and_suppresses_the_person(ws):
    f1 = live(_qualify_flow(), name="one"); f2 = live(_two_step(), name="two")
    email = "stopper.demo@example.com"; _to_branch(f1, email, "£5k")
    before = [r["recipient"] for r in queue_rows(kind="email flow message")].count(email)
    assert before == 2 and len(enr_of(f2)) == 1                                                    # one draft from each flow so far
    F.on_inbound("email", email, "STOP", "r-stop", now=LONDON_NOON + 50)
    assert all(e["state"] == "stopped" and e["reason"] == "opted out" for e in enr_of(f1) + enr_of(f2))
    assert not LC.consent(email, "email")["ok"]
    event(C(email), "after-stop", LONDON_NOON + 60); F.run_due(LONDON_NOON + 61)
    assert [r["recipient"] for r in queue_rows(kind="email flow message")].count(email) == before    # nothing new after the opt-out

def test_crm_refused_budget_proposes_no_amount_and_writes_nothing(ws):
    d = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}},
                   {"id": "crm", "type": "action", "action": "crm_update", "changes": {"fields": {"company": "{answers.company}"}, "assign_to": "coach1",
                                                                                    "task": {"title": "Call back", "due_in_hours": 24}, "custom_fields": {"niche": "{answers.niche|unknown}"},
                                                                                    "opportunity": {"amount_from": "answers.budget"}}},
                   {"id": "end", "type": "end"}], "edges": [{"from": "t", "to": "crm"}, {"from": "crm", "to": "end"}], "settings": {"currency": "GBP"}}
    fid = live(d)
    event(C(), "c1", LONDON_NOON, data={"answers": {"budget": "rather not say", "company": "Brooks Physio (DEMO)"}}); F.run_due(LONDON_NOON + 1)
    card = queue_rows(kind="flow-crm-proposal")[0]; ch = json.loads(card["meta"])["crm_proposal"]["changes"]
    by = {c["kind"]: c for c in ch}
    assert by["opportunity_amount"]["to"] is None and "refused" in by["opportunity_amount"]["skipped"]
    assert by["field"]["to"] == "Brooks Physio (DEMO)" and by["custom_field"]["to"] == "unknown" and by["assignment"]["to"] == "coach1" and by["task"]["to"]["title"] == "Call back"
    assert card["status"] == "pending" and enr_of(fid)[0]["state"] == "awaiting_approval"
    try: assert db.q("SELECT COUNT(*) n FROM ghl_contacts", one=True)["n"] == 0
    except Exception as ex: assert "no such table" in str(ex)

def test_duplicate_identities_become_a_proposed_merge_never_an_automatic_one(ws):
    d = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}}, {"id": "mg", "type": "action", "action": "crm_merge"}, {"id": "e", "type": "end"}],
         "edges": [{"from": "t", "to": "mg"}, {"from": "mg", "to": "e"}]}
    a, _ = F.resolve_contact({"email": "twin.demo@example.com"}); b, _ = F.resolve_contact({"phone": "+447700900333"})
    assert a != b
    live(d)
    event({"email": "twin.demo@example.com", "phone": "+447700900333"}, "m1", LONDON_NOON); F.run_due(LONDON_NOON + 1)
    card = queue_rows(kind="flow-crm-proposal")[0]
    assert "never merged automatically" in card["body"] and card["status"] == "pending"
    assert {r["contact_id"] for r in db.q("SELECT contact_id FROM fl_contacts")} == {a, b}            # nothing merged

# ================================================================ dry run, rollback, controls, loop limits
def test_dry_run_shows_decisions_and_unsupported_without_side_effects(ws):
    d = _qualify_flow(); d["nodes"].append({"id": "ig", "type": "action", "action": "send_message", "channel": "instagram", "text": "hi", "purpose": "reply"})
    d["edges"][-1] = {"from": "crm", "to": "ig"}; d["edges"].append({"from": "ig", "to": "end"})
    f = F.create_flow(OWNER, {"name": "dry", "definition": d})
    out = F.dry_run(OWNER, f["id"], {"sample": {"contact": C(), "answers": {"budget": "1.5k"}, "replies": ["yes please"]}, "now": LONDON_NOON})
    by = {s["node"]: s for s in out["steps"]}
    assert "would draft for approval" in by["ask"]["decision"] and by["b"]["outcome"] == "positive" and by["budget"]["outcome"] == "true"
    assert by["ig"]["unsupported"] and "instagram" in by["ig"]["unsupported"]
    assert out["side_effects"] == "none (dry run)" and queue_rows() == [] and db.q("SELECT * FROM fl_enrollments") == []
    out2 = F.dry_run(OWNER, f["id"], {"sample": {"contact": C(), "answers": {"budget": "rather not say"}, "replies": ["not now"]}, "now": LONDON_NOON})
    assert [s["node"] for s in out2["steps"]][-1] == "end" and {s["node"]: s for s in out2["steps"]}["b"]["outcome"] == "negative"
    out3 = F.dry_run(OWNER, f["id"], {"sample": {"contact": C(), "replies": ["unsubscribe"]}, "now": LONDON_NOON})
    assert out3["steps"][-1]["outcome"] == "opt_out"

def test_rollback_affects_new_enrolments_only_unless_migrated(ws):
    fid = live(msg_flow(text="One, {first_name}."))
    F.edit_draft(OWNER, fid, _two_step()); F.review(OWNER, fid, 2); f = F.request_publish(OWNER, fid, 2); approve(f["pending"]["queue_id"]); F.reconcile()
    event(C("v2.demo@example.com"), "r1", LONDON_NOON)
    with pytest.raises(PermissionError): F.rollback(COACH, fid, 1)
    F.edit_draft(OWNER, fid, msg_flow(text="Three"))
    with pytest.raises(F.TransitionError): F.rollback(OWNER, fid, 3)                                # a draft was never approved
    out = F.rollback(OWNER, fid, 1); assert out["active_version"] == 1 and out["migration"]["moved"] == []
    event(C("v1.demo@example.com"), "r2", LONDON_NOON)
    vs = {json.loads(e["contact"])["email"]: e["version"] for e in enr_of(fid)}; assert vs == {"v2.demo@example.com": 2, "v1.demo@example.com": 1}
    out = F.rollback(OWNER, fid, 1, migrate=True)                                                   # v2 enrolment sits on node m1, which v1 also has
    assert len(out["migration"]["moved"]) == 1 and {e["version"] for e in enr_of(fid)} == {1}

def test_pause_resume_cancel_flow_and_enrolment(ws):
    fid = live(_two_step()); event(C(), "p1", LONDON_NOON)
    F.pause(OWNER, fid); assert F.run_due(LONDON_NOON + 1) == [] and queue_rows() and not queue_rows(kind="email flow message")
    with pytest.raises(F.TransitionError): F.pause(OWNER, fid)
    F.resume(OWNER, fid); F.run_due(LONDON_NOON + 2); assert len(queue_rows(kind="email flow message")) == 1
    eid = enr_of(fid)[0]["id"]
    assert F.control_enrollment(OWNER, eid, "pause")["state"] == "paused"
    assert F.control_enrollment(OWNER, eid, "resume")["state"] == "awaiting_approval"
    F.cancel_flow(OWNER, fid); assert enr_of(fid)[0]["state"] == "cancelled" and F.get_flow(OWNER, fid)["state"] == "cancelled"
    with pytest.raises(F.TransitionError): F.request_activate(OWNER, fid)
    acts = [h["action"] for h in F.history(OWNER, fid)]
    assert acts[:2] == ["created", "reviewed"] and "paused" in acts and "resumed" in acts and acts[-1] == "cancelled"

def test_bounded_loop_stops_at_its_limit(ws):
    d = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "lead.created"}},
                   {"id": "c", "type": "condition", "field": "answers.never", "op": "exists"}, {"id": "d", "type": "delay", "seconds": 3600},
                   {"id": "e", "type": "end"}],
         "edges": [{"from": "t", "to": "c"}, {"from": "c", "to": "e", "when": "true"}, {"from": "c", "to": "d", "when": "false"}, {"from": "d", "to": "c"}],
         "limits": {"max_loop_iterations": 2}}
    fid = live(d); event(C(), "l1", LONDON_NOON)
    for k in range(6): F.run_due(LONDON_NOON + 1 + k * 3601)
    e = enr_of(fid)[0]; assert e["state"] == "escalated" and "limit" in e["reason"]

def test_member_isolation_inside_one_workspace(ws):
    f1 = F.create_flow(COACH, {"name": "coach one", "definition": msg_flow()})
    with pytest.raises(F.NotFound): F.get_flow(COACH2, f1["id"])
    with pytest.raises(F.NotFound): F.edit_draft(COACH2, f1["id"], msg_flow())
    assert [f["id"] for f in F.list_flows(COACH2)] == [] and f1["id"] in [f["id"] for f in F.list_flows(OWNER)]
    with pytest.raises(PermissionError): F.create_hook(COACH, "crm")
    with pytest.raises(PermissionError): F.events(COACH)

# ================================================================ HTTP: two tenants, two businesses, roles, shapes, signed ingress
PW = "flows-test-password-1"
@pytest.fixture(scope="module")
def w():
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    out = {"app": app}
    for k, biz in (("a", "Physio Clinic DEMO"), ("b", "Pottery School DEMO")):
        buyer._RL.clear()
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json={"invite": buyer.new_invite("flows", 7, "test"), "business": biz, "display": "Boss " + k, "username": f"flows-boss-{k}",
                                        "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        out[k], out["t" + k] = c, r.json()["tenant"]["id"]
    for role, name in (("coach", "flows-coach1-a"), ("coach", "flows-coach2-a"), ("student", "flows-stu-a")):
        buyer._RL.clear()
        code = out["a"].post("/api/tenant/team/invite", json={"role": role, "display": name}).json()["code"]
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/join", json={"accept_terms": True, "code": code, "username": name, "password": PW, "display": name})
        assert r.status_code == 200 and r.json()["role"] == role, r.text
        out[name] = c
    out["anon"] = TestClient(app, raise_server_exceptions=False)
    yield out

P = "/api/flows"
SERVICE = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "form_submission", "form": "assessment"}},
                     {"id": "m", "type": "action", "action": "send_message", "channel": "email", "text": "Thanks {first_name}, your assessment request is in. A physio will confirm a time; nothing is booked yet.", "purpose": "transactional"},
                     {"id": "e", "type": "end"}], "edges": [{"from": "t", "to": "m"}, {"from": "m", "to": "e"}], "settings": {"currency": "GBP"}}
EDU = {"nodes": [{"id": "t", "type": "trigger", "trigger": {"type": "webhook", "event": "webinar.registered"}},
                 {"id": "m", "type": "action", "action": "send_message", "channel": "email", "text": "You're registered for the glazing workshop, {first_name}. The replay is for registrants only.", "purpose": "transactional"},
                 {"id": "e", "type": "end"}], "edges": [{"from": "t", "to": "m"}, {"from": "m", "to": "e"}], "settings": {"currency": "USD"}}

def _queue(tid, kind):
    from operator_ai import tenancy
    with tenancy.use(tid): return db.q("SELECT * FROM queue WHERE kind=? ORDER BY id", (kind,))

def _go_live(c, owner, defn, name):
    r = c.post(P, json={"name": name, "definition": defn}); assert r.status_code == 200, r.text
    f = r.json(); fid = f["id"]; assert f["state"] == "disabled"
    assert c.post(P + f"/{fid}/versions/1/review").status_code == 200
    f = c.post(P + f"/{fid}/publish", json={"version": 1}).json(); assert f["pending"]["kind"] == "publish"
    assert owner.post(f"/api/queue/{f['pending']['queue_id']}/decide", json={"decision": "approved"}).status_code == 200
    f = c.post(P + f"/{fid}/activate").json(); assert f["state"] == "activation_pending"
    assert owner.post(f"/api/queue/{f['pending']['queue_id']}/decide", json={"decision": "approved"}).status_code == 200
    assert c.get(P + f"/{fid}").json()["state"] == "active"
    return fid

def test_http_two_businesses_two_tenants_full_cycle(w):
    a, b = w["a"], w["b"]
    fa = _go_live(a, a, SERVICE, "Assessment follow-up"); fb = _go_live(b, b, EDU, "Workshop registration")
    w["fa"], w["fb"] = fa, fb
    ha = a.post(P + "/hooks", json={"provider": "site"}).json(); hb = b.post(P + "/hooks", json={"provider": "lms"}).json()
    w["ha"], w["hb"] = ha, hb
    now = int(time.time())
    body = {"id": "reg-1", "type": "webinar.registered", "contact": {"email": "student.demo@example.com", "first_name": "Kai", "timezone": "America/Chicago"}}
    raw = json.dumps(body).encode()
    hdr = {"X-Flow-Timestamp": str(now), "X-Flow-Signature": F.sign(hb["secret"], now, raw), "content-type": "application/json"}
    r = w["anon"].post(f"{P}/webhooks/{w['tb']}/{hb['id']}", content=raw, headers=hdr); assert r.status_code == 200 and r.json()["status"] == "accepted", r.text
    assert w["anon"].post(f"{P}/webhooks/{w['tb']}/{hb['id']}", content=raw, headers=hdr).json()["status"] == "duplicate"
    assert w["anon"].post(f"{P}/webhooks/{w['ta']}/{hb['id']}", content=raw, headers=hdr).status_code == 404     # tenant B's hook under tenant A's URL
    bad = dict(hdr, **{"X-Flow-Signature": F.sign(ha["secret"], now, raw)})
    assert w["anon"].post(f"{P}/webhooks/{w['tb']}/{hb['id']}", content=raw, headers=bad).status_code == 401  # signed with the other tenant's secret
    assert b.post(P + "/tick").status_code == 200                                                    # the route works at whatever time it is now
    from operator_ai import tenancy
    z = ZoneInfo("America/Chicago"); d = datetime.fromtimestamp(time.time(), z)
    noon = datetime(d.year, d.month, d.day, 12, tzinfo=z).timestamp() + (86400 if d.hour >= 12 else 0)
    with tenancy.use(w["tb"]): F.tick(now=noon)                                                       # and deterministically at noon in the person's zone
    cards = _queue(w["tb"], "email flow message")
    assert len(cards) == 1 and cards[0]["status"] == "pending" and "glazing workshop" in cards[0]["body"] and "Kai" in cards[0]["body"]
    assert _queue(w["ta"], "email flow message") == []                                                  # tenant A never saw it
    en = b.get(P + f"/{fb}/enrollments").json()["enrollments"]; assert len(en) == 1 and en[0]["state"] == "awaiting_approval"
    d = b.get(P + f"/enrollments/{en[0]['id']}").json(); assert [h["kind"] for h in d["history"]][:1] == ["enrolled"]
    ev = b.get(P + "/events").json()["events"]; assert any(e["status"] == "accepted" for e in ev) and any(e["status"] == "rejected" for e in ev)
    assert a.get(P + "/events").json()["events"] == []

def test_http_role_member_and_tenant_denials(w):
    a, b = w["a"], w["b"]; c1, c2, stu = w["flows-coach1-a"], w["flows-coach2-a"], w["flows-stu-a"]
    assert stu.get(P).status_code == 403 and stu.post(P, json={"name": "x"}).status_code == 403
    assert c1.get(P + "/events").status_code == 403 and c1.post(P + "/hooks", json={"provider": "x"}).status_code == 403
    r = c1.post(P, json={"name": "Coach one DEMO", "definition": SERVICE}); assert r.status_code == 200; fid = r.json()["id"]
    assert c2.get(P + f"/{fid}").status_code == 404 and c2.put(P + f"/{fid}/draft", json={"definition": SERVICE}).status_code == 404
    assert fid not in [f["id"] for f in c2.get(P).json()["flows"]] and fid in [f["id"] for f in a.get(P).json()["flows"]]
    for path, meth in ((f"/{w['fa']}", "GET"), (f"/{w['fa']}/history", "GET"), (f"/{w['fa']}/enrollments", "GET"), (f"/{w['fa']}/pause", "POST"),
                       (f"/{w['fa']}/dry-run", "POST"), (f"/{w['fa']}/rollback", "POST")):
        r = b.request(meth, P + path, json={"version": 1} if "rollback" in path else {})
        assert r.status_code == 404, (path, r.status_code)
    assert c1.post(P + f"/{fid}/rollback", json={"version": 1}).status_code == 403
    assert c1.post(P + f"/{fid}/versions/1/review").status_code == 200
    f = c1.post(P + f"/{fid}/publish", json={"version": 1}).json(); qid = f["pending"]["queue_id"]
    assert c1.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).status_code == 403   # a coach's tap never publishes: refused outright
    card = [x for x in _queue(w["ta"], "flow-publish") if x["id"] == qid]; assert card and card[0]["status"] == "pending" and card[0]["decided"] is None
    assert c1.get(P + f"/{fid}").json()["active_version"] is None

def test_http_wrong_shapes_are_400(w):
    a = w["a"]
    for path, meth in ((P, "POST"), (P + "/validate", "POST"), (P + f"/{w['fa']}/draft", "PUT"), (P + f"/{w['fa']}/dry-run", "POST"), (P + f"/{w['fa']}/publish", "POST")):
        for raw in (b"[1, 2]", b"\"text\"", b"{not json"):
            r = a.request(meth, path, content=raw, headers={"content-type": "application/json"}); assert r.status_code == 400, (path, raw, r.status_code)
    assert a.post(P, json={"name": ""}).status_code == 400
    assert a.post(P, json={"name": "x", "definition": "nodes"}).status_code == 400
    assert a.post(P + f"/{w['fa']}/publish", json={"version": "two"}).status_code == 400
    assert a.post(P + f"/{w['fa']}/dry-run", json={"sample": []}).status_code == 400
    assert a.post(P + "/validate", json={"definition": {"nodes": []}}).json()["ok"] is False
    assert a.post(P + f"/{w['fa']}/rollback", json={"version": 1, "migrate": "yes"}).status_code == 400
    assert a.post(P + "/hooks", json={"provider": "Bad Name!"}).status_code == 400

def test_http_dry_run_pause_resume_and_no_message_ever_executed(w):
    a = w["a"]
    out = a.post(P + f"/{w['fa']}/dry-run", json={"sample": {"contact": {"email": "x.demo@example.com", "first_name": "Jo", "timezone": "Europe/London"}}, "now": LONDON_NOON}).json()
    assert out["side_effects"] == "none (dry run)" and "would draft for approval" in out["steps"][1]["decision"]
    assert a.post(P + f"/{w['fa']}/pause").json()["state"] == "paused"
    assert a.post(P + f"/{w['fa']}/resume").json()["state"] == "active"
    assert [h["action"] for h in a.get(P + f"/{w['fa']}/history").json()["history"]][-2:] == ["paused", "resumed"]
    from operator_ai import tenancy
    for tid in (w["ta"], w["tb"]):
        with tenancy.use(tid):
            msgs = db.q("SELECT * FROM queue WHERE kind LIKE '%flow message'")
            assert all(m["status"] == "pending" and m["decided"] is None for m in msgs)                 # waiting for a person, never executed by a flow
            if db.q("SELECT 1 FROM sqlite_master WHERE name='channel_messages'", one=True):
                assert db.q("SELECT * FROM channel_messages WHERE status LIKE 'delivered%'") == []


def test_flow_worker_only_starts_for_leader_and_stops_on_shutdown(monkeypatch):
    from operator_ai import api_flows as worker, leader, shutdown
    import threading
    role = ["follower"]
    monkeypatch.setattr(leader, "role", lambda: role[0])
    monkeypatch.setattr(shutdown, "requested", lambda: False)
    hooks = set()
    monkeypatch.setattr(shutdown, "on_stop", hooks.add)
    monkeypatch.setattr(worker, "_WORKER", None)
    monkeypatch.setattr(worker, "_STOP", None)
    called = threading.Event()
    monkeypatch.setattr(F, "tick_all", called.set)
    monkeypatch.setenv("OPERATOR_FLOWS_WORKER", "1")
    monkeypatch.setenv("OPERATOR_FLOWS_WORKER_S", "0.02")
    worker._start_worker()
    assert worker._WORKER is None
    role[0] = "leader"
    monkeypatch.setenv("OPERATOR_FLOWS_WORKER", "0")
    worker._start_worker()
    assert worker._WORKER is None
    monkeypatch.setenv("OPERATOR_FLOWS_WORKER", "1")
    worker._start_worker()
    first = worker._WORKER
    try:
        worker._start_worker()
        assert worker._WORKER is first and called.wait(3)
        assert hooks == {worker._stop_worker}
    finally:
        worker._stop_worker()
        first.join(3)
    assert not first.is_alive()
    called.clear()
    monkeypatch.setenv("OPERATOR_FLOWS_WORKER_S", "nan")
    worker._start_worker()
    second = worker._WORKER
    worker._stop_worker()
    second.join(3)
    assert second is not first and not second.is_alive() and not called.is_set()
