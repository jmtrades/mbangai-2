"""Junior's round on 53d72055: R-1, C-2 and D-1, D-2, D-4 (D-3 extends test_landing_public_url, C-6 extends test_schedule_parse_table).

R-1  The 409 for a guardrail-held item spelled its reason one character at a time ("H; e; l; d; :; ...").
C-2  Day 3/7/14 follow-ups to someone who was offered a call time were held by the agency opener rule whenever the owner's profile
     did not say "clinic". A follow-up to an enquiry or to a proposed booking is never a cold opener.
D-1  Approve on an already-rejected item answered 200 with the item.
D-2  The same client_id with different text stored two messages (a short id was silently ignored).
D-4  Booking drafts wrote slots as "... 10:00 UTC" to a UK owner and patient.

Over HTTP, model off (these paths are deterministic)."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

from operator_ai import db
from tests.audit596_kit import A, client, model_off

NOTE = "enquired 24 Nov about back pain"
GUARANTEE = "We guarantee you'll be pain free in 2 weeks."


def _lead(c, name="Jane Smith", email="jane@example.invalid"):
    r = c.post("/api/leads", json={"name": name, "email": email, "notes": NOTE, "message": NOTE, "source": "website form"})
    assert r.status_code == 200, r.text
    return r.json()["lead"]


def _row(qid):
    with db.use(db.DB): r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    r["meta"] = json.loads(r["meta"] or "{}"); return r


def _flags(row): return [f["rule"] for f in (row["meta"].get("guardrail") or {}).get("flags") or []]


# ------------------------------------------------------------------------------------------------------------------- R-1
def test_held_item_409_reason_is_readable(monkeypatch):
    model_off(monkeypatch)
    o = client("owner")
    with db.use(db.DB):
        qid = db.enqueue(None, "sales", "follow-up 1", "email", "Tom Reed <tom.reed@example.invalid>", "A time for our call",
                         f"Hi Tom,\n\nJust making sure my note about a call reached you. {GUARANTEE}\n\nSpeak soon,\nRiverside Physio",
                         meta={"prospect_facing": True, "followup": True, "lead_id": 999, "prior_contact": "enquiry on file"})
    held = _row(qid)
    assert held["status"] == "blocked_guardrail", (held["status"], _flags(held))
    r = o.post(f"/api/queue/{qid}/decide", json={"decision": "approved"})
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail.startswith("This draft is held by the copy rules, so it was not approved: "), detail
    assert not re.search(r"(?:\b\w; ){3,}", detail), "the reason is split into single characters: " + detail      # "H; e; l; d; :; ..."
    assert "; :;" not in detail and len(detail) < 400, detail
    from operator_ai import guardrails as G
    plain = G.plain_flags(list(dict.fromkeys(_flags(held)))).removeprefix("Held: ")
    assert plain and len(plain.split()) >= 2 and plain in detail, (plain, detail)                                  # the plain rule sentence, whole
    with db.use(db.DB):
        a = db.q("SELECT detail FROM audit WHERE action='approve_refused_guardrail' AND target=? ORDER BY id DESC LIMIT 1", (f"queue:{qid}",), one=True)
    assert a and plain in a["detail"] and not re.search(r"(?:\b\w; ){3,}", a["detail"]), a
    assert _row(qid)["status"] == "blocked_guardrail"                                                               # still held, nothing sent


# ------------------------------------------------------------------------------------------------------------------- C-2
def test_patient_followups_pass_guardrails_default_profile(monkeypatch):
    """The tester's repro: an owner workspace whose profile says nothing about a clinic."""
    model_off(monkeypatch)
    o = client("owner")
    from operator_ai import guardrails as G
    with db.use(db.DB): assert G.ruleset() == "agency"                       # the default profile: the house (agency) rule set
    jane = _lead(o)
    import datetime as _dt   # slots are always a week ahead of the run (a fixed 8 Dec 2026 slot turned into a past time on that day)
    d0 = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0, second=0, minute=0) + _dt.timedelta(days=7)
    slots = [d0.replace(hour=10).isoformat(), (d0 + _dt.timedelta(days=1)).replace(hour=14).isoformat()]
    r = o.post(f"/api/leads/{jane['id']}/propose-time", json={"slots": slots, "minutes": 45})
    assert r.status_code == 200, r.text
    j = r.json()
    assert [f["day"] for f in j["followups"]] == [3, 7, 14], j
    assert j["draft"]["status"] == "pending", j["draft"]
    for f in j["followups"]:
        row = _row(f["queue_id"])
        assert row["status"] == "pending", (row["kind"], _flags(row))                                               # all 3 pending, not blocked_guardrail
        assert not [x for x in _flags(row) if x.startswith("opener")], _flags(row)
        assert row["body"].startswith("Hi Jane,") and row["meta"].get("prospect_facing") is True and row["meta"].get("opener") is False
    with db.use(db.DB):
        body = "Hi Jane,\n\nJust making sure my note about a call reached you.\n\nSpeak soon,\nThe team"
        warm = {"prospect_facing": True, "followup": True, "lead_id": jane["id"], "source": "propose_time"}
        # the claims, money and deception rules are kept on a booking / enquiry follow-up
        for bad in (GUARANTEE, "It is only $500 a month."):
            q = db.enqueue(None, "sales", "follow-up 2", "email", "Jane Smith <jane@example.invalid>", "A time for our call", body + "\n" + bad, meta=dict(warm))
            assert _row(q)["status"] == "blocked_guardrail", bad
        q = db.enqueue(None, "sales", "follow-up 2", "email", "Jane Smith <jane@example.invalid>", "Re: our call", body, meta={**warm, "prior_contact": None})
        assert _row(q)["status"] == "blocked_guardrail"                                                             # a fake "Re:" is still a fake thread
        # a real cold opener is still checked by the opener rule
        cold = db.enqueue(None, "sales", "outreach", "email", "Sam Cold <sam@example.invalid>", "Quick idea", "Hi Sam,\n\nHope you're well. I had an idea for your gym.\n\nBest,\nThe team")
        c = _row(cold)
        assert c["status"] == "blocked_guardrail" and [x for x in _flags(c) if x.startswith("opener")], (c["status"], _flags(c))
        assert G.warm_followup({"followup": True}) is False and G.warm_followup({}) is False                         # a bare "follow-up" label is not enough


# ------------------------------------------------------------------------------------------------------------------- D-1
def test_decide_on_decided_item_409(monkeypatch):
    model_off(monkeypatch)
    o = client("owner")
    def item():
        with db.use(db.DB):
            return db.enqueue(None, "ops", "note", "in-app", "owner", "A note", "Internal note for the owner.", meta={"prospect_facing": False})
    q1 = item()
    assert o.post(f"/api/queue/{q1}/decide", json={"decision": "rejected"}).status_code == 200
    r = o.post(f"/api/queue/{q1}/decide", json={"decision": "approved"})
    assert r.status_code == 409 and "already decided (rejected)" in r.json()["detail"], r.text
    assert _row(q1)["status"] == "rejected"
    assert o.post(f"/api/queue/{q1}/decide", json={"decision": "rejected"}).status_code == 200                      # the same decision again: a quiet replay
    q2 = item()
    assert o.post(f"/api/queue/{q2}/decide", json={"decision": "approved"}).status_code == 200
    r = o.post(f"/api/queue/{q2}/decide", json={"decision": "rejected"})
    assert r.status_code == 409 and "already decided (approved)" in r.json()["detail"], r.text
    assert _row(q2)["status"] != "rejected"
    # 8 parallel calls, as in the tester's run: exactly one decision takes effect and every opposite one is a 409
    q3 = item()
    def go(i): return ("approved" if i % 2 else "rejected", o.post(f"/api/queue/{q3}/decide", json={"decision": "approved" if i % 2 else "rejected"}).status_code)
    with ThreadPoolExecutor(8) as ex: got = list(ex.map(go, range(8)))
    final = "rejected" if _row(q3)["status"] == "rejected" else "approved"
    for asked, code in got: assert code == (200 if asked == final else 409), (final, got)


# ------------------------------------------------------------------------------------------------------------------- D-2
def _user_msgs(tid):
    with db.use(db.DB): return [r["text"] for r in db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' ORDER BY id", (tid,))]


def _done(c, tid, mid):
    for _ in range(600):
        if c.get(f"{A}/threads/{tid}/messages/{mid}").json()["meta"].get("status") != "running": return
        time.sleep(0.1)
    raise AssertionError("the reply did not finish")


def test_client_id_reuse_different_text(monkeypatch):
    model_off(monkeypatch)
    o = client("owner")
    j0 = o.post(f"{A}/threads", json={"text": "note 0", "client_id": "cid-0"}).json(); tid = j0["id"]; _done(o, tid, j0["message_id"])
    r1 = o.post(f"{A}/threads/{tid}/messages", json={"text": "note 2", "client_id": "cid-2"}); assert r1.status_code == 200, r1.text
    _done(o, tid, r1.json()["message_id"])
    r2 = o.post(f"{A}/threads/{tid}/messages", json={"text": "note 8", "client_id": "cid-2"})
    assert r2.status_code == 409 and r2.json()["detail"] == "client_id already used for a different message", r2.text
    r3 = o.post(f"{A}/threads/{tid}/messages", json={"text": "note 2", "client_id": "cid-2"})                       # the same message again: replayed
    assert r3.status_code == 200 and r3.json()["message_id"] == r1.json()["message_id"] and r3.json().get("replayed") is True, r3.text
    assert _user_msgs(tid).count("note 2") == 1 and "note 8" not in _user_msgs(tid), _user_msgs(tid)
    r4 = o.post(f"{A}/threads", json={"text": "something else", "client_id": "cid-0"})                              # the new-thread route too
    assert r4.status_code == 409, r4.text
    # 9 parallel posts with 3 client ids and 9 different texts: at most one message per id
    j2 = o.post(f"{A}/threads", json={"text": "start"}).json(); t2 = j2["id"]; _done(o, t2, j2["message_id"])
    def go(i): return o.post(f"{A}/threads/{t2}/messages", json={"text": f"par {i}", "client_id": f"pcid-{i % 3}"}).status_code
    with ThreadPoolExecutor(9) as ex: codes = list(ex.map(go, range(9)))
    par = [t for t in _user_msgs(t2) if t.startswith("par ")]
    assert len(par) <= 3 and len({int(t.split()[1]) % 3 for t in par}) == len(par), (par, codes)
    assert set(codes) <= {200, 409, 429}, codes


# ------------------------------------------------------------------------------------------------------------------- D-4
def test_booking_slots_in_workspace_tz(monkeypatch):
    model_off(monkeypatch)
    o = client("owner")
    jane = _lead(o, "June Hall", "june@example.invalid")
    r = o.post(f"/api/leads/{jane['id']}/propose-time", json={"slots": ["2027-06-08T09:00:00+00:00", "2027-12-07T10:00:00+00:00"], "minutes": 45})
    assert r.status_code == 200, r.text
    j = r.json(); body = j["draft"]["body"]
    assert "Tue 08 Jun 2027 10:00 UK time" in body, body                     # 09:00 UTC in June is 10:00 in the UK (BST)
    assert "Tue 07 Dec 2027 10:00 UK time" in body, body                     # and 10:00 UTC in December is 10:00 (GMT)
    assert "UTC" not in body, body
    first = _row(j["followups"][0]["queue_id"])["body"]
    assert "Tue 08 Jun 2027 10:00 UK time" in first and "UTC" not in first, first
    assert _row(j["draft"]["id"])["meta"]["booking"]["start"] == "2027-06-08T09:00:00+00:00"                        # the booking itself is unchanged
