"""Live-mode adapters driven through local provider fixtures. No external sends."""

import datetime as dt
import time
import pytest
from fastapi import HTTPException

from operator_ai import db, dm_setter as D, exec_hub as hub, settings, tenancy
from operator_ai import webinar_callback as C, webinar_ops as O, webinar_system as W
from operator_ai import auto_dial as dial, member_booking
from tests.exec_fakes import net, tenant, OWNER, _mark_tested  # noqa: F401
from tests.test_exec_social import CONN
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_webinar_ops_t932u import _event, _person, _user


def inbound(text, mid="m1", who="77", ago=10):
    when = dt.datetime.fromtimestamp(time.time() - ago, dt.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S+0000"
    )
    return {
        "id": "c1",
        "messages": {
            "data": [
                {
                    "id": mid,
                    "message": text,
                    "from": {"id": who, "name": "Sam"},
                    "created_time": when,
                }
            ]
        },
    }


@pytest.mark.parametrize(
    "text,intent",
    [
        ("talk to a real person", "human"),
        ("stop messaging me", "suppressed"),
        ("How do I book a call?", "book"),
        ("I need marketing help", "qualify"),
    ],
)
def test_routing(text, intent):
    assert D.classify(text) == intent


def test_inbox_tracks_ig_and_handoff_at_approval(net, monkeypatch):
    from operator_ai.areas import social_meta as social

    t = tenant("social_meta", dict(CONN, ig_user_id="888"), live=True)
    with tenancy.use(t):
        monkeypatch.setattr(
            member_booking,
            "booking_link",
            lambda *_: "https://calendar.example.org/meet",
        )
        data = {
            "data": [
                inbound("Can I book a call?"),
                inbound("My own last reply", "ours", "888"),
            ]
        }
        net.on("GET", "/555/conversations", {"data": []}, data, {"data": []}, data)
        ctx = hub.ctx_for("social_meta", "live")
        now = time.time()
        cfg = {
            "enabled": True,
            "owner": OWNER["username"],
            "started": now - 60,
            "stamp": hub.conn_stamp("social_meta"),
        }
        settings.put(D.KEY, cfg)
        rows = social.run_inbox(hub.Http("social_meta", "live"), {}, ctx)["unanswered"]
        assert len(rows) == 1 and rows[0]["platform"] == "instagram"
        assert D.process(rows[0], OWNER, ctx, cfg, now) == 1
        assert D.process(rows[0], OWNER, ctx, cfg, now) == 0
        a = hub.public(
            db.q("SELECT id FROM ex_actions WHERE op='reply'", one=True)["id"]
        )
        assert (
            a["status"] == "awaiting"
            and "calendar.example.org" in a["payload"]["replies"][0]["text"]
        )
        thread = D.status(OWNER)["threads"][0]
        D.configure(OWNER, {"ref": thread["ref"], "human": True})
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["result"]["sent"] == 0 and not net.urls("POST")
        D.configure(OWNER, {"ref": thread["ref"], "human": False})
        assert not D.can_reply(rows[0], rows[0], ctx)
        assert (
            D.process(dict(rows[0], message_id="during_takeover"), OWNER, ctx, cfg, now)
            == 0
        )
        new = dict(rows[0], message_id="m2", last_message="STOP")
        D.process(new, OWNER, ctx, cfg, now)
        with pytest.raises(HTTPException):
            D.configure(OWNER, {"ref": thread["ref"], "human": False})
        assert (
            D.process(
                dict(new, message_id="m3", last_message="Hi"), OWNER, ctx, cfg, now
            )
            == 0
        )


def test_recheck_refuses_stale_or_forged_dm(net):
    t = tenant("social_meta", dict(CONN, ig_user_id="888"), live=True)
    with tenancy.use(t):
        net.on(
            "GET",
            "/555/conversations",
            {"data": []},
            {"data": [inbound("Hello", "changed")]},
        )
        row = {
            "name": "Sam",
            "platform": "instagram",
            "recipient_id": "77",
            "last_user_at": time.time(),
            "message_id": "stale",
            "text": "thanks",
        }
        a = hub.propose("social_meta", "reply", {"replies": [row]}, OWNER)
        assert hub.decide(a["id"], "approved", OWNER)["result"]["sent"] == 0
        assert not net.urls("POST")


def test_rejoin_dial_only_when_still_absent_and_consented(app, monkeypatch):
    client, tid = owner(app)
    u = _user(tid)
    now = time.time()
    eid = _event(tid, u, now - 900, auto_rejoin=True)
    person = _person(
        tid,
        eid,
        "Ari",
        "ari@company.invalid",
        phone="+447700900129",
        attended=True,
        watch_s=150,
        last_seen=now - 200,
    )
    with tenancy.use(tid):
        monkeypatch.setattr(C, "binding", lambda: "bound")
        monkeypatch.setattr(dial, "capture_on", lambda: True)
        monkeypatch.setattr(dial, "plan_call", lambda *a, **k: {"allowed": True})
        ev = W.load(eid)
        ev["callback_binding"] = "bound"
        W.save(ev)
        t = person["token"]
        assert not C.request(ev, t, True, now - 240)
        dial.record_optin(
            person["phone"],
            "form",
            "Ari",
            "Europe/London",
            "ticked: " + dial.CALL_CONSENT_TEXT + " (webinar:" + eid + ")",
        )
        assert C.request(ev, t, True, now - 240)
        e = next(x for x in O.collect(u, now) if x["id"] == eid)
        p = e["people"][0]
        assert p["status"] == "left_live"
        calls = []

        def attempt(phone, now, kind, *, before_call):
            assert before_call()
            W.mark(eid, t, watch=10)
            assert not before_call()
            calls.append(kind)
            return {"dialled": False}

        monkeypatch.setattr(dial, "attempt", attempt)
        assert not C.attempt(e, p, now)
        assert not C.attempt(e, p, now)
        assert calls == ["webinar_rejoin"]
        assert C.request(ev, t, False, now)
        assert not W.by_token(eid, t)["callback_request"]


def test_policy_digest_rejects_error_and_stale_approval(monkeypatch):
    from operator_ai import setter_policy as policy

    with pytest.raises(ValueError):
        policy.digest("Please log in")
    first = policy.digest(
        "# Messenger Platform "
        + ("Instagram standard messaging policy window 24 hours " * 45)
    )
    assert len(first) == 64
    now = time.time()
    with tenancy.use(tenant()):
        monkeypatch.setattr(policy, "latest", lambda _: first)
        assert not policy.check(now)
        assert not policy.accept("anything", "boss", now)
        assert policy.accept(first, "boss", now)
        assert policy.current(now + 60)
        monkeypatch.setattr(policy, "latest", lambda _: "new")
        assert not policy.check(now + policy.INTERVAL)
        assert not policy.accept(first, "boss", now + policy.INTERVAL)
        assert policy.status()["pending"] == "new"
        monkeypatch.setattr(policy, "latest", lambda _: "")
        assert not policy.check(now + 2 * policy.INTERVAL)
        assert policy.status()["unavailable"]


def test_paid_ai_draft_has_context_and_approval_rechecks_policy(net, monkeypatch):
    from operator_ai import setter_policy as policy, setter_draft as writer, credits

    t = tenant("social_meta", dict(CONN, ig_user_id="888"), live=True, fund=True)
    with tenancy.use(t):
        now = time.time()
        with pytest.raises(HTTPException):
            D.configure(OWNER, {"enabled": True})
        _mark_tested("social_meta")
        monkeypatch.setattr(policy, "latest", lambda _: "version1")
        monkeypatch.setattr(writer.llm, "available", lambda: True)
        prompts = []

        def reply(system, context, **kwargs):
            prompts.append((system, context))
            return {
                "reply": "You mentioned your studio. What would you like to improve first?"
            }, {}

        monkeypatch.setattr(writer.llm, "chat", reply)
        st = D.configure(OWNER, {"check_policy": True})
        assert st["policy"]["pending"] == "version1"
        st = D.configure(OWNER, {"review": "version1"})
        assert st["cost"] is not None
        with pytest.raises(HTTPException):
            D.configure(OWNER, {"enabled": True, "ai": True, "cost": -1})
        D.configure(OWNER, {"enabled": True, "ai": True, "cost": st["cost"]})
        cfg = settings.get(D.KEY)
        cfg["started"] = now - 60
        settings.put(D.KEY, cfg)
        message = inbound("I need marketing help, email me at visitor@invalid.example")
        message["messages"]["data"].append(
            inbound("I run a yoga studio", "previous")["messages"]["data"][0]
        )
        data = {"data": [message]}
        net.on("GET", "/555/conversations", {"data": []}, data, {"data": []}, data)
        balance = credits.balance()["available"]
        assert D.tick(time.time()) == 1, D.status(OWNER)["notice"]
        assert len(prompts) == 1
        assert "yoga studio" in prompts[0][1] and "visitor@invalid" not in prompts[0][1]
        assert "Qualify" in prompts[0][0]
        assert credits.balance()["available"] == pytest.approx(balance - st["cost"])
        aid = db.q("SELECT id FROM ex_actions WHERE op='reply'", one=True)["id"]
        assert (
            "You mentioned your studio"
            in hub.public(aid)["payload"]["replies"][0]["text"]
        )
        assert not net.urls("POST")
        monkeypatch.setattr(policy, "latest", lambda _: "changed")
        D.tick(now + policy.INTERVAL + 100)
        assert not D.status(OWNER)["enabled"]
        d = hub.decide(aid, "approved", OWNER)
        assert d["result"]["sent"] == 0 and not net.urls("POST")


def test_ig_message_burst_and_utf8_limits(net):
    from operator_ai.areas import social_meta as social

    with tenancy.use(tenant("social_meta", dict(CONN, ig_user_id="888"), live=True)):
        msg = inbound("Thanks for your help")
        msg["messages"]["data"].append(
            inbound("Please stop contacting me", "old")["messages"]["data"][0]
        )
        data = {"data": [msg]}
        net.on("GET", "/555/conversations", {"data": []}, data, {"data": []}, data)
        h = hub.Http("social_meta", "live")
        ctx = hub.ctx_for("social_meta", "live")
        row = social.run_inbox(h, {}, ctx)["unanswered"][0]
        assert "_context" not in row
        result = social.run_reply(
            h, {"replies": [dict(row, text="Thanks"), dict(row, text="🎬" * 260)]}, ctx
        )
        assert not net.urls("POST") and result["sent"] == 0
        assert "opted out" in result["skipped"][0]["why"]
        assert "byte limit" in result["skipped"][1]["why"]


@pytest.mark.parametrize("fail", [True, False])
def test_inbound_reply_receipt_or_owner_handoff(net, monkeypatch, fail):
    from operator_ai import setter_policy as policy
    from operator_ai.areas import social_meta as social

    t = tenant("social_meta", dict(CONN, ig_user_id="888"), live=True, fund=True)
    with tenancy.use(t):
        now = time.time()
        _mark_tested("social_meta")
        monkeypatch.setattr(policy, "latest", lambda _: "approved")
        D.configure(OWNER, {"check_policy": True})
        D.configure(OWNER, {"review": "approved"})
        D.configure(OWNER, {"enabled": True})
        cfg = settings.get(D.KEY)
        cfg["started"] = now - 60
        settings.put(D.KEY, cfg)
        data = {"data": [inbound("Can I schedule an appointment?")]}
        net.on("GET", "/555/conversations", {"data": []}, data, {"data": []}, data)
        net.on("POST", "/555/messages", {"message_id": "received"})
        ctx = hub.ctx_for("social_meta", "live")
        row = social.run_inbox(hub.Http("social_meta", "live"), {}, ctx, context=True)[
            "unanswered"
        ][0]
        if fail:

            def broken(*args):
                raise ValueError()

            monkeypatch.setattr(D, "_reply", broken)
        assert D.process(row, OWNER, ctx, cfg, now) == 1
        assert D.process(row, OWNER, ctx, cfg, now) == 0
        assert not net.urls("POST")
        if fail:
            assert D.status(OWNER)["threads"][0]["state"] == "human"
            return
        aid = db.q("SELECT id FROM ex_actions WHERE op='reply'", one=True)["id"]
        assert hub.decide(aid, "approved", OWNER)["result"]["sent"] == 1
        hub.decide(aid, "approved", OWNER)
        assert len(net.urls("POST")) == 1
