"""DEMO-only checks. No network, account, or paid provider is needed."""

import json
import secrets
import time

import pytest
from fastapi.testclient import TestClient

from operator_ai import commas_billing as billing, commas_probe, release_proof
from tests.test_commas_billing import (  # noqa: F401
    app,
    merchant,
    owner,
    buy,
    deliver,
    event,
    wallet,
    START,
    CHECK,
    iso,
)


def subscription():
    return {
        "id": "104",
        "webhook_url": "https://mbangai.com/api/webhooks/commas",
        "event_types": sorted(billing.REQUIRED_EVENTS),
        "is_active": True,
    }


@pytest.fixture
def binding(monkeypatch):
    monkeypatch.setenv("OPERATOR_COMMAS_API_KEY", secrets.token_hex(24))
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")


def test_bound_key_can_verify_without_disclosing_signer(binding, monkeypatch):
    requests = []

    def api(environment, method, path, **kw):
        assert environment == "production"
        requests.append((method, path))
        if method == "GET":
            return [subscription()]
        assert kw["json"] == {"event_type": "payment.succeeded"}
        return {
            "event_sent": True,
            "response_status": "200",
            "response_body": json.dumps({"ok": True, "result": "ignored"}),
        }

    monkeypatch.setattr(billing, "_merchant_request", api)
    assert commas_probe.check() == {"registration": "registered"}
    assert requests == [("GET", "webhook-subscriptions")]
    requests.clear()
    assert commas_probe.check(True) == {
        "registration": "registered",
        "delivery": "signed_test_verified",
    }
    assert requests == [
        ("GET", "webhook-subscriptions"),
        ("POST", "webhook-subscriptions/104/test"),
    ]
    monkeypatch.setenv("OPERATOR_COMMAS_WEBHOOK_SECRET", secrets.token_hex(24))
    assert billing.verify_delivery() == "signed_test_verified"
    requests.clear()
    monkeypatch.setattr(
        billing, "_signer", lambda: {"id": "105", "secret": secrets.token_hex()}
    )
    assert billing.verify_delivery() == "check_webhook_subscription"
    assert [m for m, p in requests] == ["GET"]


@pytest.mark.parametrize(
    "change",
    [
        {"webhook_url": "https://demo.invalid/api/webhooks/commas"},
        {"webhook_url": "https://mbangai.com/api/webhooks/commas?unrelated=1"},
        {"id": "../../elsewhere"},
        {"is_active": False},
        {"event_types": []},
        {"duplicate": True},
    ],
)
def test_no_test_to_wrong_or_incomplete_destination(binding, monkeypatch, change):
    calls = []

    def api(environment, method, path, **kw):
        calls.append(method)
        return [subscription() | change] * (2 if "duplicate" in change else 1)

    monkeypatch.setattr(billing, "_merchant_request", api)
    assert commas_probe.check(True).get("delivery") != "signed_test_verified"
    assert calls == ["GET"]


@pytest.mark.parametrize(
    "reply",
    [
        "OK",
        {"ok": True, "result": "paid"},
        {"ok": 1, "result": "ignored"},
        None,
        [],
    ],
)
def test_http_ok_is_not_enough(reply):
    def send(*args, **kwargs):
        return {"event_sent": True, "response_status": 200, "response_body": reply}

    assert billing.delivery_test(subscription(), send) in (
        "body_unverified",
        "unconfirmed",
    )


def test_test_endpoint_forbidden_is_a_delivery_failure(binding, monkeypatch):
    def api(environment, method, path, **kw):
        if method == "GET":
            return [subscription()]
        raise billing._MerchantError("forbidden")

    monkeypatch.setattr(billing, "_merchant_request", api)
    assert commas_probe.check(True) == {
        "registration": "registered",
        "delivery": "forbidden",
    }


@pytest.mark.parametrize(
    "incomplete",
    [
        {"transactions": [{"id": "DEMO"}]},
        {"subscriptions": [{"id": "DEMO"}]},
        {"transactions": None},
        {"subscriptions": {"unknown": "data"}},
        {"transactions": [], "pagination": {"has_more": True}},
        {"subscriptions": [], "pagination": {"has_more": False, "total_items": 1}},
    ],
)
def test_never_delete_when_activity_or_readback_uncertain(monkeypatch, incomplete):
    monkeypatch.setattr(billing, "mode", lambda: "production")
    monkeypatch.setattr(billing, "ready", lambda: True)
    monkeypatch.setattr(billing, "connection_check", lambda: {"ok": True})
    state = {}

    def api(method, path, **kw):
        if method == "POST":
            state.update(kw["json"])
            return {
                "id": "demo",
                "payment_link": "https://www.fanbasis.com/agency-checkout/shop/demo",
                "checkout_session_id": 22,
            }
        assert method == "GET"
        if path == "checkout-sessions/demo":
            return state
        name = path.rsplit("/", 1)[-1]
        return incomplete if name in incomplete else {name: []}

    monkeypatch.setattr(billing, "_api", api)
    assert release_proof.checkout("monthly") == "lists_unconfirmed"


@pytest.mark.parametrize(
    "sku, price", [("monthly", "$297.00"), ("yearly", "$2,497.00")]
)
def test_plan_survives_authentication_as_a_hint_only(app, merchant, sku, price):
    signed_out = TestClient(app, base_url="https://testserver")
    response = signed_out.get(billing.link(sku))
    assert price in response.text and "Continue to Commas" not in response.text
    assert signed_out.cookies.get(billing.PLAN_HINT) == sku
    attrs = response.headers["set-cookie"].lower()
    for attr in [
        "httponly",
        "secure",
        "path=/membership",
        "samesite=lax",
        "max-age=1200",
    ]:
        assert attr in attrs
    c, tid = owner(app)
    c.cookies.set(billing.PLAN_HINT, sku, path="/membership")
    review = c.get("/membership")
    assert review.status_code == 200 and f"Review {sku}" in review.text
    assert review.text.index(f"Review {sku}") < review.text.index(
        "Choose " + ("yearly" if sku == "monthly" else "monthly")
    )
    assert not merchant and wallet(tid)["plan"] == "free"
    c.cookies.set(billing.PLAN_HINT, "//demo.invalid/", path="/membership")
    assert "demo.invalid" not in c.get("/membership").text
    assert not merchant


def test_ambiguous_submission_blocks_duplicate_attempt_even_after_timeout(
    app, merchant, monkeypatch
):
    c, tid = owner(app)
    calls = []

    def api(method, path, **kw):
        if method == "GET":
            return [
                dict(
                    subscription(),
                    webhook_url=billing.origin() + "/api/webhooks/commas",
                )
            ]
        calls.append(path)
        raise billing._MerchantError("provider_timeout")

    monkeypatch.setattr(billing, "_api", api)
    assert c.post(START, json={"item": "monthly"}).status_code == 502
    with billing._store() as db:
        db.execute(
            "UPDATE commas_orders SET created=? WHERE tenant=?",
            (time.time() - 100, tid),
        )
    for plan in ("monthly", "yearly"):
        assert c.post(START, json={"item": plan}).status_code == 409
    assert calls == ["checkout-sessions"] and wallet(tid)["plan"] == "free"


def test_reconciliation_rejects_partial_transaction_page(app, merchant, monkeypatch):
    c, tid = owner(app)
    item, body = buy(c, merchant)

    def api(method, path, **kw):
        assert method == "GET" and path.endswith("/transactions")
        return {
            "transactions": [
                {
                    "id": 123,
                    "product": {"id": item},
                    "amount": 297,
                    "refunds": [],
                    "transaction_date": iso(time.time()),
                }
            ],
            "pagination": {"current_page": 1, "has_more": True, "total_pages": 2},
        }

    monkeypatch.setattr(billing, "_api", api)
    r = c.post(CHECK, json={"order": body["metadata"]["mbang_order"]})
    assert r.status_code == 200 and not r.json()["confirmed"]
    assert wallet(tid)["plan"] == "free"


def test_replay_does_not_apply_another_workspaces_order(app, merchant):
    a, ta = owner(app)
    b, tb = owner(app)
    first = event(buy(a, merchant))
    second = event(buy(b, merchant))
    assert deliver(app, first) == "paid"
    second["id"] = first["id"]
    assert deliver(app, second) == "review"
    assert wallet(ta)["plan"] == "membership" and wallet(tb)["plan"] == "free"


def test_returned_session_and_redirect_must_be_well_formed(binding, monkeypatch):
    link = "https://www.fanbasis.com/agency-checkout/demo.shop/plan"
    base = {"id": "plan", "payment_link": link, "checkout_session_id": 21}
    assert billing.valid_session(base)
    assert billing.valid_session({**base, "checkout_session_id": "21"})
    for value in (True, {}, ["21"], 0, -1, "DEMO/21"):
        assert not billing.valid_session({**base, "checkout_session_id": value})
    for url in (
        link.replace("demo.shop", ".."),
        link.replace("demo.shop", "shop/path"),
        link.replace("demo.shop", "shop%2Fpath"),
        link + ";other",
        link.replace("shop", "sh\nop"),
        link + "#other",
        link.replace("www.", "wrong."),
    ):
        assert not billing.valid_session({**base, "payment_link": url})
    body = {
        "amount_cents": 29700,
        "type": "subscription",
        "subscription": {"frequency_days": 30},
    }
    remote = {**base, **body, "metadata": {"mbang_order": "DEMO"}}
    monkeypatch.setattr(billing, "_api", lambda *a: remote)
    assert not billing.valid_session(
        billing.confirm_session({"id": "plan", "checkout_session_id": 22}, "DEMO", body)
    )


def test_failed_delivery_holds_both_membership_checks(monkeypatch):
    from operator_ai import media_providers
    from contextlib import nullcontext
    from operator_ai import db

    sha = "a" * 40
    emitted = {}
    monkeypatch.setattr(release_proof, "authorized", lambda revision: revision == sha)
    monkeypatch.setattr(release_proof, "once", lambda *_: True)
    monkeypatch.setattr(db, "use", lambda *_: nullcontext())

    class Ready:
        status_code = 200

        def json(self):
            return {"sha": sha}

    monkeypatch.setattr(release_proof.requests, "get", lambda *a, **k: Ready())
    monkeypatch.setattr(
        release_proof, "emit", lambda _, key, result: emitted.update({key: result})
    )
    monkeypatch.setattr(release_proof, "ingress", lambda: "self_signed_ignored")
    monkeypatch.setattr(release_proof, "webhook", lambda: "unconfirmed")
    monkeypatch.setattr(
        release_proof, "checkout", lambda *_: pytest.fail("checkout attempted")
    )
    monkeypatch.setattr(release_proof, "image_price", lambda _: "disabled")
    monkeypatch.setattr(release_proof, "video", lambda _: "disabled")
    monkeypatch.setattr(release_proof, "voice_roundtrip", lambda: "disabled")
    monkeypatch.setattr(
        media_providers, "submit", lambda *a, **kw: pytest.fail("paid call")
    )
    release_proof.run(sha)
    assert emitted["monthly"] == emitted["yearly"] == "held_until_delivery_verified"
    assert emitted["finished"] == "yes"


def test_readback_forbidden_keeps_reservation_without_logging_link(
    app, merchant, monkeypatch, capsys
):
    c, tid = owner(app)
    path = secrets.token_hex(10)
    calls = []
    prior = billing._api

    def api(method, endpoint, **kw):
        if endpoint == "webhook-subscriptions":
            return prior(method, endpoint, **kw)
        calls.append(method)
        if method == "POST":
            return {"id": path}
        raise billing._MerchantError("forbidden")

    monkeypatch.setattr(billing, "_api", api)
    assert c.post(START, json={"item": "monthly"}).status_code == 502
    logged = capsys.readouterr().out
    assert "commas-checkout readback=forbidden" in logged and path not in logged
    assert c.post(START, json={"item": "monthly"}).status_code == 409
    assert calls == ["POST", "GET"] and wallet(tid)["plan"] == "free"


@pytest.mark.parametrize("width", [390, 1440])
def test_checkout_stops_after_uncertain_result_and_preserves_safe_handoff(
    app, merchant, width
):
    """Exercise the rendered payment page under its CSP, without provider traffic."""
    _assert_safe_handoff(app, merchant, width, embedded=False)


@pytest.mark.parametrize("width", [390, 1440])
def test_embedded_checkout_has_same_uncertain_payment_protection(
    app, merchant, width, monkeypatch
):
    monkeypatch.setenv("OPERATOR_COMMAS_EMBED", "1")
    _assert_safe_handoff(app, merchant, width, embedded=True)


def _assert_safe_handoff(app, merchant, width, embedded):
    from playwright.sync_api import sync_playwright, expect
    from operator_ai import screens

    c, tid = owner(app)
    page = c.get(billing.link("monthly"))
    origin = "https://demo.invalid"
    url = origin + billing.link("monthly")
    handoff = "https://sandbox.commas.net/agency-checkout/demo/Plan7"
    calls, external, errors = [], [], []
    sdk = []

    def respond(route):
        request = route.request
        if embedded and request.url == billing.EMBED_SDK and request.method == "GET":
            # Serve an empty script locally. The SDK is unavailable and no third party is contacted.
            sdk.append(request.url)
            return route.fulfill(content_type="application/javascript", body="")
        if request.url == url and request.method == "GET":
            return route.fulfill(
                content_type="text/html",
                headers={"Content-Security-Policy": page.headers["content-security-policy"]},
                body=page.text,
            )
        if request.url == origin + START and request.method == "POST":
            calls.append(request.post_data_json)
            if status == 0:
                return route.abort("timedout")
            if status == 200:
                return route.fulfill(json={"checkout_url": handoff})
            if status == 202:
                return route.fulfill(json={"checkout_url": "https://unrelated.invalid/"})
            if status == 504:
                return route.fulfill(status=status, body="DEMO temporary error")
            return route.fulfill(status=status, json={"detail": "DEMO internal detail"})
        external.append(request.url)
        return route.fulfill(content_type="text/plain", body="DEMO")

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=screens.CHROME,
            headless=True,
            args=screens.chrome_quiet(offline_proxy=True),
        )
        try:
            tab = browser.new_page(viewport={"width": width, "height": 844})
            tab.route("**/*", respond)
            tab.on("pageerror", lambda err: errors.append(type(err).__name__))
            for status in (502, 409, 0, 504, 401, 403, 202, 200):
                sdk.clear()
                tab.goto(url)
                assert sdk == ([billing.EMBED_SDK] if embedded else [])
                calls.clear()
                tab.locator("#go").evaluate("(button) => {button.click();button.click()}")
                if status == 200:
                    tab.wait_for_url(handoff)
                    assert external == [handoff]
                else:
                    expect(tab.locator("#resume")).to_be_visible()
                    expect(tab.locator("#go")).to_be_hidden()
                    expect(tab.locator("#msg")).to_be_focused()
                    assert tab.locator("#resume").get_attribute("href") == (
                        "/#/signin" if status == 401 else "/membership"
                    )
                    assert not tab.evaluate("document.documentElement.scrollWidth > innerWidth")
                    assert "DEMO internal detail" not in tab.inner_text("body")
                    assert not external
                assert calls == [{"item": "monthly"}] and not errors
            assert not merchant and wallet(tid)["plan"] == "free"
        finally:
            browser.close()
