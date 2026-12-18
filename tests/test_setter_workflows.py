"""Live-mode adapters driven through local provider fixtures. No external sends."""

import datetime as dt
import time
import pytest
from fastapi import HTTPException

from operator_ai import db, dm_setter as D, exec_hub as hub, settings, tenancy
from operator_ai import webinar_callback as C, webinar_ops as O, webinar_system as W
from operator_ai import auto_dial as dial, member_booking
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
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
