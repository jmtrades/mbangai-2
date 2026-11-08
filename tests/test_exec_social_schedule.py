"""Scheduled posting: one approval for the plan, tick publishes when due via the IG/FB executor, missed/stopped/cancel, parsing, chat routing."""
import datetime as dt, json, time, pytest
from zoneinfo import ZoneInfo
from operator_ai import tenancy, db, settings, exec_hub as hub
from operator_ai.areas import social_schedule as S
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"page_id": "PG1", "page_access_token": "EAApagesecret", "ig_user_id": "IG1"}
@pytest.fixture(autouse=True)
def _no_ai(monkeypatch): monkeypatch.setattr(S.llm, "budget_zero", lambda: True)

def _live():
    return tenant("social_meta", CONN, live=True, area="social_schedule")

def test_plan_gated_then_tick_publishes(net):
    net.on("POST", "/PG1/feed", {"id": "PG1_9"})
    t = _live(); now = time.time()
    with tenancy.use(t):
        assert hub.mode("social_schedule") == "live"
        posts = [{"network": "facebook", "caption": f"Tip {i}", "at": now + 3600 * (i + 1)} for i in range(3)]
        a = hub.propose("social_schedule", "plan", {"posts": posts}, OWNER); assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done" and d["result"]["queued"] == 3 and not net.calls
        assert hub.tick(now + 3700) == 1 and len(net.calls) == 1 and net.calls[0]["url"].endswith("/PG1/feed")
        assert hub.tick(now + 3800) == 0
        rows = db.q("SELECT status FROM ex_social_queue ORDER BY at"); assert [r["status"] for r in rows] == ["posted", "queued", "queued"]
        q = hub.propose("social_schedule", "queue", {}, OWNER); assert [p["status"] for p in q["result"]["posts"]] == ["posted", "queued", "queued"]
        c = hub.propose("social_schedule", "cancel", {}, OWNER); assert c["result"]["cancelled"] == 2
        assert hub.tick(now + 99999) == 0 and len(net.calls) == 1

def test_missed_and_stopped_and_retry(net):
    net.on("POST", "/PG1/feed", Resp(500, {"error": {"message": "x"}}), {"id": "ok"})
    t = _live(); now = time.time()
    with tenancy.use(t):
        a = hub.propose("social_schedule", "plan", {"posts": [{"network": "facebook", "caption": "A", "at": now + 120}, {"network": "facebook", "caption": "B", "at": now + 600},
                                                              {"network": "facebook", "caption": "C", "at": now + 900}]}, OWNER)
        hub.decide(a["id"], "approved", OWNER)
        db.x("UPDATE ex_social_queue SET at=? WHERE caption='A'", (now - 13 * 3600,))
        hub.tick(now + 650)
        st = {r["caption"]: r["status"] for r in db.q("SELECT caption,status FROM ex_social_queue")}
        assert st["A"] == "missed" and st["B"] == "unknown"   # a 500 may have posted: held, not repeated
        hub.tick(now + 700)
        assert len(net.urls("POST")) == 1 and db.q("SELECT status FROM ex_social_queue WHERE caption='B'", one=True)["status"] == "unknown"   # nor on a later tick
        hub.set_live("social_schedule", False, OWNER); hub.tick(now + 1000)
        assert db.q("SELECT status FROM ex_social_queue WHERE caption='C'", one=True)["status"] == "stopped"

def test_validation_rejects_whole_plan(net):
    t = _live(); now = time.time()
    with tenancy.use(t):
        a = hub.propose("social_schedule", "plan", {"posts": [{"network": "instagram", "caption": "no image", "at": now + 600},
                                                              {"network": "facebook", "caption": "Guaranteed results", "at": now + 600},
                                                              {"network": "facebook", "caption": "past", "at": now - 10}]}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "failed" and "Post 1" in d["error"]["message"] and "Post 3" in d["error"]["message"]
        S._init(); assert db.q("SELECT COUNT(*) n FROM ex_social_queue", one=True)["n"] == 0
        b = hub.propose("social_schedule", "plan", {"posts": [{"network": "facebook", "caption": "x", "at": now + 600}]}, COACH)
        with pytest.raises(PermissionError): hub.decide(b["id"], "approved", COACH)

def test_parse_plan():
    z = ZoneInfo("Europe/London"); now = dt.datetime(2026, 11, 2, 10, 0, tzinfo=z)   # Monday
    p = S.plan_from_text("schedule 5 facebook posts about my webinar, daily at 6pm", now)
    assert p["n"] == 5 and p["networks"] == ["facebook"] and p["topic"] == "webinar" and p["start"] == dt.datetime(2026, 11, 3, 18, 0, tzinfo=z) and p["gap"] == 1
    p = S.plan_from_text("schedule three instagram and facebook posts every other day starting thursday 9am https://x.co/a.jpg", now)
    assert p["n"] == 3 and p["networks"] == ["facebook", "instagram"] and p["gap"] == 2 and p["start"].day == 5 and p["images"] == ["https://x.co/a.jpg"]
    p = S.plan_from_text("schedule facebook posts for next week", now); assert p["n"] == 7 and p["topic"] == "our offer"
    caps, ai = S.captions("lead generation", 4); assert len(set(caps)) == 4 and not ai

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("schedule 5 facebook posts about my webinar, daily at 9am") == "social_schedule_plan"
    assert tool("post on instagram every day for 5 days https://x.co/a.jpg") == "social_schedule_plan"
    assert tool("show my scheduled posts") == "social_schedule_queue"
    assert tool("cancel my scheduled posts") == "social_schedule_cancel"
    assert tool("every monday send me my numbers") == "schedule"
    t = tenant()
    with tenancy.use(t):
        tn = T("schedule 3 instagram posts about my webinar"); X.TOOLS["social_schedule_plan"](tn, 1, {}, OWNER); assert "need a photo" in " ".join(tn.said)
        tn = T("schedule 3 facebook posts about my webinar, daily at 9am"); X.TOOLS["social_schedule_plan"](tn, 1, {}, OWNER)
        assert len(tn.cards("ex_table")[-1]["rows"]) == 3
        a = tn.cards("ex_action")[-1]["action"]; assert a["status"] == "awaiting"
        assert hub.decide(a["id"], "approved", OWNER)["result"]["queued"] == 3
        assert sum(hub.tick(time.time() + h * 3600) for h in range(1, 24 * 4)) == 3  # hourly, like the real scheduler loop (time-of-day independent)
    assert net.calls == []


# ---------------------------------------------------------------- Package 36: publish gating (consent, connection generation, cancel state, no code-only approval)
def test_tick_does_nothing_for_revoked_connection_or_cancelled_item(net):
    from operator_ai import connections
    net.on("POST", "/PG1/feed", {"id": "PG1_9"})
    t = _live(); now = time.time()
    with tenancy.use(t):
        a = hub.propose("social_schedule", "plan", {"posts": [{"network": "facebook", "caption": "A", "at": now + 3600}, {"network": "facebook", "caption": "B", "at": now + 3600}]}, OWNER)
        assert hub.decide(a["id"], "approved", OWNER)["result"]["queued"] == 2 and not net.calls
        assert all(r["conn_gen"] for r in db.q("SELECT conn_gen FROM ex_social_queue"))
        db.x("UPDATE ex_social_queue SET status='cancelled' WHERE caption='B'")
        connections.clear("social_meta", "boss")                                # the owner disconnected: grant revoked
        assert hub.tick(now + 3700) == 0 and net.calls == []
        st = {r["caption"]: r["status"] for r in db.q("SELECT caption,status FROM ex_social_queue")}
        assert st == {"A": "stopped", "B": "cancelled"}
        assert hub.tick(now + 3800) == 0 and net.calls == []                    # a second tick changes nothing either

def test_tick_does_nothing_after_a_reconnect_moved_the_generation(net):
    from operator_ai import connections
    net.on("POST", "/PG1/feed", {"id": "PG1_9"})
    t = _live(); now = time.time()
    with tenancy.use(t):
        g0 = connections.generation("social_meta")
        a = hub.propose("social_schedule", "plan", {"posts": [{"network": "facebook", "caption": "A", "at": now + 3600}]}, OWNER)
        hub.decide(a["id"], "approved", OWNER)
        connections.clear("social_meta", "boss"); connections.save("social_meta", {**CONN, "page_id": "PG2"}, "boss")   # disconnect + reconnect another Page
        assert connections.generation("social_meta") > g0 and hub.mode("social_schedule") == "live"
        assert hub.tick(now + 3700) == 0 and net.calls == []
        r = db.q("SELECT status,error FROM ex_social_queue", one=True); assert r["status"] == "stopped" and "connection changed" in r["error"]

@pytest.mark.real_guard
def test_code_only_approval_never_publishes(net):
    net.on("POST", "/PG1/feed", {"id": "PG1_9"})
    t = _live(); now = time.time()
    with tenancy.use(t):
        a = hub.propose("social_schedule", "plan", {"posts": [{"network": "facebook", "caption": "A", "at": now + 120}]}, OWNER)
        assert a["status"] == "awaiting"
        S._init(); assert db.q("SELECT COUNT(*) n FROM ex_social_queue", one=True)["n"] == 0
        assert hub.tick(now + 200) == 0 and net.calls == []                      # nothing queued, nothing posted before a decision
        qid = db.q("SELECT qid FROM ex_actions WHERE id=?", (a["id"],), one=True)["qid"]
        with pytest.raises(PermissionError): db.decide(qid, "approved", "boss")  # approving the queue card from code (no person's tap) is refused
        assert hub.public(a["id"])["status"] == "awaiting" and db.q("SELECT COUNT(*) n FROM ex_social_queue", one=True)["n"] == 0
        assert hub.tick(now + 300) == 0 and net.calls == []
