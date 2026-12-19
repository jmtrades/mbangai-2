"""Payment recovery, revision locks, exact media pricing and speech boundaries."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import time
from types import SimpleNamespace

import pytest

from operator_ai import (
    commas_billing as C,
    higgsfield as hf,
    higgsfield_tariff as tariff,
    release_proof as proof,
    voice,
)
from tests.test_commas_billing import app, merchant, owner, buy, iso, wallet, START  # noqa: F401


def test_recover_lost_callback_and_exclude_cross_plan(app, merchant, monkeypatch):
    c, tid = owner(app)
    item, body = buy(c, merchant)
    assert c.post(START, json={"item": "yearly"}).status_code == 409
    assert len(merchant) == 1
    now = time.time()
    with C._store() as con:
        con.execute(
            "UPDATE commas_orders SET created=? WHERE tenant=?", (now - 100, tid)
        )
    calls = []

    def api(method, path, **kw):
        assert method == "GET" and path.startswith(f"checkout-sessions/{item}/")
        calls.append(path)
        if path.endswith("/transactions"):
            return {
                "transactions": [
                    {
                        "id": 432,
                        "product": {"id": item},
                        "amount": 297,
                        "refunds": [],
                        "transaction_date": iso(now),
                    }
                ]
            }
        return {
            "subscriptions": [
                {"subscription_status": "active", "next_renewal_date": iso(now + 86400)}
            ]
        }

    monkeypatch.setattr(C, "_api", api)
    assert C.recover_pending() == 1
    assert C.recover_pending() == 0
    assert len(calls) == 2 and wallet(tid)["plan"] == "membership"
    with C._store() as con:
        con.execute(
            "UPDATE commas_orders SET applied=0,last_check=0 WHERE tenant=?", (tid,)
        )
    assert C.recover_pending() == 1
    assert len(calls) == 2
    with C._store() as con:
        con.execute(
            "UPDATE commas_orders SET paid_until=1,last_check=0,applied=0 WHERE tenant=?",
            (tid,),
        )
        con.execute(
            "INSERT INTO commas_events(id,ref,kind) VALUES(?,?,?)",
            ("rev", body["metadata"]["mbang_order"], "refund.created"),
        )
    assert C.recover_pending() == 0 and len(calls) == 2


def test_proof_lock_is_scoped_to_exact_release(monkeypatch, tmp_path):
    sha = "b" * 40
    monkeypatch.setattr(proof.config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(proof.tenancy, "current", lambda: None)
    monkeypatch.setenv("RENDER_GIT_COMMIT", sha)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", proof.ORIGIN)
    monkeypatch.delenv("OPERATOR_LAUNCH_CHECK_SHA", raising=False)
    assert not proof.authorized(sha)
    monkeypatch.setenv("OPERATOR_LAUNCH_CHECK_SHA", sha)
    assert proof.authorized(sha)
    assert not proof.authorized("c" * 40)
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert sum(pool.map(lambda _: proof.once(sha, "video"), range(100))) == 1
    monkeypatch.setattr(proof.tenancy, "current", lambda: "other")
    assert not proof.authorized(sha)


@pytest.mark.parametrize(
    "sku,price,interval", [("monthly", 29700, 30), ("yearly", 249700, 365)]
)
def test_proof_checkout_deletes_only_own_session(monkeypatch, sku, price, interval):
    monkeypatch.setattr(C, "mode", lambda: "production")
    monkeypatch.setattr(C, "ready", lambda: True)
    monkeypatch.setattr(C, "connection_check", lambda: {"ok": True})
    state, removed = {}, []

    def api(method, path, **kw):
        if method == "POST":
            assert path == "checkout-sessions"
            state.update(kw["json"])
            assert (
                state["amount_cents"] == price
                and state["subscription"]["frequency_days"] == interval
            )
            return {
                "id": "test",
                "payment_link": "https://www.fanbasis.com/agency-checkout/shop/test",
                "checkout_session_id": 22,
            }
        if path == "checkout-sessions/test":
            if method == "DELETE":
                removed.append(1)
                return {}
            return state if own else {"metadata": {"mbang_order": "another"}}
        assert method == "GET"
        return {path.split("/")[-1]: []}

    monkeypatch.setattr(C, "_api", api)
    own = False
    assert proof.checkout(sku) == "reference_unconfirmed" and not removed
    own = True
    assert proof.checkout(sku) == "verified" and removed == [1]


def test_exact_catalog_and_no_ambiguous_fallback(monkeypatch):
    option = {
        "unit": "second",
        "currency": "USD",
        "amount": "0.0714",
        "configuration": {
            "resolution": None,
            "duration_seconds": 1,
            "batch_size": None,
            "sound": "off",
        },
    }
    row = {
        "slug": tariff.PATH[1:],
        "availability_state": "available",
        "duration_schema": {"minimum": 3, "maximum": 15},
        "pricing": {"options": [option]},
    }
    page = {"results": [{"model_slug": "kling-3-0", "modes": [row]}]}
    path, body = hf._sample_request("video")
    monkeypatch.setattr(
        tariff.requests,
        "get",
        lambda *a, **kw: SimpleNamespace(status_code=200, json=lambda: page),
    )
    assert hf._live_price({"credits": "1"}, path, body) == (Decimal("0.357"), "catalog")
    assert hf._live_price({"price_usd": "0.31"}, path, body) == (
        Decimal("0.31"),
        "account",
    )
    for bad in (
        {"currency": "GBP", "amount": 1},
        {"error": "failure"},
        {"price_usd": "0.31", "total_usd": "0.30"},
        {},
        None,
    ):
        with pytest.raises(ValueError):
            hf._live_price(bad, path, body)
    assert not tariff.live(path, {**body, "sound": "on"})
    assert not tariff.live(path, {**body, "resolution": "4k"})
    assert not tariff.live(path, {**body, "duration": 10})
    option["currency"] = "EUR"
    assert not tariff.live(path, body)


def test_speech_rejects_invalid_durations():
    for bad in (-1, 0, 1000, "NaN", None):
        with pytest.raises(voice.VoiceError):
            voice._transcript(
                SimpleNamespace(json=lambda bad=bad: {"duration": bad, "text": "hi"})
            )
    assert (
        voice.speakable("**CRM** [book now](https://example.org)") == "C R M book now"
    )


def test_chat_voice_preflight_respects_separate_prices(monkeypatch):
    from operator_ai import ai_ledger

    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(voice, "_usage", lambda: {})
    monkeypatch.setattr(
        ai_ledger, "pricing_verified", lambda model, unit: model == voice.STT_MODEL
    )
    checks = []
    monkeypatch.setattr(
        ai_ledger, "check", lambda cost, purpose, **kw: checks.append(kw["model"])
    )
    assert voice.status()["transcription"]
    assert not voice.status()["playback"]
    assert checks == [voice.STT_MODEL] * 2
    monkeypatch.setattr(voice, "_usage", lambda: {"stt_s": voice.STT_DAILY_S})
    assert not voice.status()["transcription"]
    assert checks == [voice.STT_MODEL] * 2


def test_diagnostic_webhook_is_signed_and_cannot_be_a_payment(
    app, merchant, monkeypatch
):
    from fastapi.testclient import TestClient
    from tests.test_commas_billing import HOOK
    import json

    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")

    def send(url, headers, data, allow_redirects, timeout):
        assert url == proof.ORIGIN + HOOK and allow_redirects is False
        assert list(json.loads(data)) == ["mbang_diagnostic"]
        return TestClient(app).post(HOOK, headers=headers, content=data)

    monkeypatch.setattr(proof.requests, "post", send)
    assert proof.ingress() == "self_signed_ignored"
    assert merchant == []


def test_incomplete_checkout_is_recovered_only_with_matching_reference(monkeypatch):
    monkeypatch.setattr(C, "mode", lambda: "production")
    body = {"type":"subscription","amount_cents":29700,"subscription":{"frequency_days":30}}
    data = {**body, "id":"demo", "payment_link":"https://www.fanbasis.com/agency-checkout/shop/demo",
            "checkout_session_id":22, "metadata":{"mbang_order":"DEMO"}}
    monkeypatch.setattr(C, "_api", lambda method, path: data)
    assert C.valid_session(C.confirm_session({"id":"demo"}, "DEMO", body))
    assert not C.valid_session(C.confirm_session({"id":"demo"}, "OTHER", body))
    assert not C.valid_session(C.confirm_session({"id":"demo"}, "DEMO", {**body,"amount_cents":1}))
    data["payment_link"] = "https://demo.invalid/agency-checkout/shop/demo"
    assert not C.valid_session(C.confirm_session({"id":"demo"}, "DEMO", body))
    assert C.session_issue(data) == "unexpected_host"


def test_invalid_link_still_cleans_only_our_demonstration_session(monkeypatch):
    monkeypatch.setattr(C, "mode", lambda: "production")
    monkeypatch.setattr(C, "ready", lambda: True)
    monkeypatch.setattr(C, "connection_check", lambda: {"ok":True})
    issued, removed, checked = {}, [], []
    def api(method, path, **opts):
        if method == "POST":
            issued.update(opts["json"], id="demo", payment_link="https://demo.invalid/", checkout_session_id=3)
            return issued
        if method == "DELETE":
            assert checked == ["transactions", "subscriptions"]
            removed.append(path)
            return {}
        if path.endswith(("/transactions", "/subscriptions")):
            name = path.split("/")[-1]
            checked.append(name)
            return {name: []}
        return issued
    monkeypatch.setattr(C, "_api", api)
    assert proof.checkout("monthly") == "unexpected_host"
    assert removed == ["checkout-sessions/demo"]
