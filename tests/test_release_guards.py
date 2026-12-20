"""Fictional workspaces, practice adapters and signed test deliveries only."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from operator_ai import automation, exec_hub as hub, office, settings, tenancy
from operator_ai import commas_billing as billing
from tests.test_api_exec import P, OWNER, LAUNCH, app, owner  # noqa: F401
from tests.test_commas_billing import START, buy, deliver, event, merchant, wallet  # noqa: F401
from tests.test_commas_order_safety import lookup, next_notice


@pytest.mark.parametrize("stage", ["awaiting", "running"])
def test_tightening_rule_stops_an_existing_card(app, monkeypatch, stage):
    c, tid = owner(app)
    assert (
        c.post(P + "/areas/google_ads/practice", json={"on": True}).status_code == 200
    )
    with tenancy.use(tid):
        calls = []
        card = hub.propose("google_ads", "launch", LAUNCH, OWNER)
        assert card["status"] == "awaiting"
        monkeypatch.setitem(
            hub.AREAS["google_ads"]["ops"]["launch"], "run", lambda *a: calls.append(1)
        )
        if stage == "running":
            with monkeypatch.context() as patch:
                patch.setattr(hub, "_run", lambda xid: None)
                assert (
                    hub.decide(card["id"], "approved", OWNER, wait=True)["status"]
                    == "running"
                )
        office.set_rule("google_ads", "block", "DEMO")
        if stage == "running":
            hub._run(card["id"])
        else:
            hub.decide(card["id"], "approved", OWNER, wait=True)
        assert not calls
        held = hub.public(card["id"])
        assert (
            held["status"] == "failed" and "blocked" in held["error"]["message"].lower()
        )
        assert not held["calls"]


def test_concurrent_choices_do_not_erase_other_rules(app):
    _, tid = owner(app)
    hub.load_areas()
    modes = list(automation.INTERNAL)[:4]
    tools = list(hub.AREAS)[:8]
    changes = [(office.set_rule, t, "block") for t in tools]
    changes += [(automation.set_mode, k, "ask") for k in modes]
    barrier = Barrier(len(changes))

    def change(job):
        fn, key, value = job
        with tenancy.use(tid):
            barrier.wait(timeout=12)
            return fn(key, value, "DEMO")

    with ThreadPoolExecutor(max_workers=len(changes)) as pool:
        assert len(list(pool.map(change, changes))) == len(changes)
    with tenancy.use(tid):
        assert all(office.rule(k) == "block" for k in tools)
        assert all(automation.mode(k) == "ask" for k in modes)
        office.set_rule(tools[0], "ask", "DEMO")
        assert office.rule(tools[0]) == "ask"
        assert all(office.rule(k) == "block" for k in tools[1:])
        assert automation.mode("send") == "approval"


@pytest.mark.parametrize("value", ["bad", ["bad"], None, {"google_ads": ["ask"]}])
def test_damaged_approval_settings_never_relax_permissions(app, value):
    _, tid = owner(app)
    with tenancy.use(tid):
        settings.put("office_tool_rules", value)
        assert office.rule("google_ads") == "block"
        with pytest.raises(ValueError):
            office.set_rule("google_ads", "ask", "DEMO")
        assert settings.get("office_tool_rules") == value


def test_late_signed_membership_recovery_requires_verified_readback(
    app, merchant, monkeypatch
):
    c, tid = owner(app)
    order = buy(c, merchant)
    paid = event(order)
    assert deliver(app, paid) == "paid"
    ref = order[1]["metadata"]["mbang_order"]
    now = time.time()
    with billing._store() as conn:
        conn.execute(
            "UPDATE commas_orders SET created=?,paid_until=? WHERE ref=?",
            (now - 40 * 86400, now - 8 * 86400, ref),
        )
    billing.sync(tid)
    assert wallet(tid)["plan"] == "free"
    recovered = next_notice(paid, "subscription.recovered")
    recovered["data"].pop("payment_id")
    assert deliver(app, recovered) == "reconcile"
    assert wallet(tid)["plan"] == "free"
    read = lookup(
        order[0],
        1069,
        subscription={"subscription_id": paid["data"]["subscription"]["id"]},
    )
    monkeypatch.setattr(billing, "_api", read)
    billing.recover_pending()
    assert wallet(tid)["plan"] == "membership"
    assert deliver(app, recovered) == "duplicate"
    assert billing.recover_pending() == 0


@pytest.mark.parametrize(
    "change",
    [
        {"amount_cents": 1},
        {"type": "onetime_non_reusable"},
        {"metadata": {"mbang_order": "other"}},
        {"subscription": {"frequency_days": 365}},
    ],
)
def test_inconsistent_merchant_reply_never_reaches_buyer(
    app, merchant, monkeypatch, change
):
    c, tid = owner(app)
    real = billing._api

    def altered(method, path, **kw):
        response = real(method, path, **kw)
        return response | change if method == "POST" else response

    monkeypatch.setattr(billing, "_api", altered)
    response = c.post(START, json={"item": "monthly"})
    assert response.status_code == 502
    assert "checkout_url" not in response.json()
    assert c.post(START, json={"item": "monthly"}).status_code == 409
    assert len(merchant) == 1 and wallet(tid)["plan"] == "free"


def test_cancelled_link_is_not_reoffered(app, merchant):
    c, _ = owner(app)
    order = buy(c, merchant)
    assert deliver(app, next_notice(event(order), "subscription.canceled")) == "closed"
    assert c.post(START, json={"item": "monthly"}).status_code == 409
    assert len(merchant) == 1


def test_pause_during_limits_check_survives_a_late_save(app, monkeypatch):
    from operator_ai import autonomy

    _, tid = owner(app)
    with tenancy.use(tid):

        def slow_limits():
            autonomy.kill(OWNER)
            return {"ad_cap_month": 200, "credits_cap": 300}

        monkeypatch.setattr(autonomy, "limits", slow_limits)
        saved = autonomy.save({"credits_cap": 100}, OWNER)
        assert saved["paused"] and autonomy.paused()
        assert autonomy.get()["credits_cap"] == 100
        assert not autonomy.resume(OWNER)["paused"]


def test_invalid_selection_is_not_saved_as_a_different_list(app):
    from operator_ai import autonomy

    _, tid = owner(app)
    with tenancy.use(tid):
        first = autonomy.save({"channels": ["calendar"]}, OWNER)
        with pytest.raises(ValueError, match="40"):
            autonomy.save({"channels": [f"demo-{i}" for i in range(41)]}, OWNER)
        assert autonomy.get() == first


@pytest.mark.parametrize("action", ["pause", "block", "always_ask"])
def test_practice_worker_rechecks_current_permission(app, monkeypatch, action):
    from operator_ai import autonomy

    c, tid = owner(app)
    assert (
        c.post(P + "/areas/email_send/practice", json={"on": True}).status_code == 200
    )
    with tenancy.use(tid):
        settings.put(
            autonomy.KEY,
            {**autonomy.DEFAULT, "standing": True, "channels": ["email_send"]},
        )
        assert hub.standing("email_send")["on"]
        with monkeypatch.context() as patch:
            patch.setattr(hub, "_run", lambda xid: None)
            a = hub.propose(
                "email_send",
                "send",
                {
                    "to": ["fictional@example.invalid"],
                    "subject": "DEMO",
                    "body": "DEMO only.",
                },
                OWNER,
            )
            assert a["auto"] and a["status"] == "running"
        if action == "pause":
            autonomy.kill(OWNER)
        else:
            office.set_rule("email_send", action, "DEMO")
        assert not hub.standing("email_send")["on"]
        assert not next(
            r for r in office.rules_view()["rules"] if r["id"] == "email_send"
        )["standing"]
        hub._run(a["id"])
        final = hub.public(a["id"])
        assert final["status"] == "failed" and not final["calls"]


def test_dispute_before_status_response_never_confirms_payment(
    app, merchant, monkeypatch
):
    from tests.test_commas_billing import CHECK

    c, _ = owner(app)
    order = buy(c, merchant)
    paid = event(order)
    assert deliver(app, paid) == "paid"
    real = billing.apply

    def concurrent(ref):
        real(ref)
        assert deliver(app, next_notice(paid, "dispute.created")) == "review"

    monkeypatch.setattr(billing, "apply", concurrent)
    r = c.post(CHECK, json={"order": order[1]["metadata"]["mbang_order"]})
    assert r.status_code == 409 and not r.json().get("confirmed")


def test_invalid_standing_state_cannot_start_a_worker(app):
    from operator_ai import autonomy

    _, tid = owner(app)
    with tenancy.use(tid):
        settings.put(autonomy.KEY, {"standing": "false", "channels": "calendar"})
        assert autonomy.paused() and not autonomy.allows("calendar")
        with pytest.raises(ValueError):
            autonomy.resume(OWNER)
        assert autonomy.kill(OWNER)["paused"]
        assert not autonomy.resume(OWNER)["standing"]


def test_confirmation_must_be_a_whole_word(app, monkeypatch):
    from operator_ai import autonomy
    from fastapi import HTTPException

    _, tid = owner(app)
    with tenancy.use(tid):
        monkeypatch.setattr(autonomy, "verify_owner", lambda *_: True)
        with pytest.raises(HTTPException) as error:
            autonomy.api_save({"standing": True, "confirm": "ALLOWED"}, OWNER)
        assert error.value.status_code == 403 and not autonomy.get()["standing"]


def test_damaged_map_is_safe_in_rules_api(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        settings.put("office_tool_rules", "invalid")
        settings.put(automation.KEY, {"research": "invalid"})
        assert automation.mode("research") == "ask"
    result = c.get("/api/office/rules")
    assert result.status_code == 503 and "paused" in result.json()["detail"]
