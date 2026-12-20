"""Only the platform owner can request a scoped, cost-free provider check."""

import json
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from operator_ai import (
    connections,
    db,
    higgsfield,
    higgsfield_tariff,
    owner_checks as checks,
    test_accounts as accounts,
    commas_billing as billing,
    media_providers,
)
from operator_ai.live import ghl_http
from tests.test_commas_delivery import subscription
from tests.test_owner_command import app, boss, owner  # noqa: F401

ROUTE = "/api/owner/launch/checks"
ADMIN = {"role": "owner", "demo": False}


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "fixture")
    with db.use(db.DB):
        db.x("DROP TABLE IF EXISTS owner_service_checks")
    yield
    with db.use(db.DB):
        db.x("DROP TABLE IF EXISTS owner_service_checks")


def test_member_admin_guest_and_preview_do_not_contact_providers(app, monkeypatch):
    monkeypatch.setattr(checks, "_run", lambda _: pytest.fail("unauthorized check"))
    member, _ = owner(app)
    for client in (TestClient(app), member):
        assert client.get(ROUTE).status_code in (401, 403, 404)
        assert client.post(
            ROUTE, json={"check": "delivery", "confirm": True}
        ).status_code in (401, 403, 404)
    for user in (dict(ADMIN, demo=True), dict(ADMIN, role="coach"), {}):
        with pytest.raises(HTTPException) as error:
            checks.run(user, {"check": "usage"})
        assert error.value.status_code == 403


def test_owner_read_is_inert_and_results_are_revision_scoped(boss, monkeypatch):
    seen = []
    monkeypatch.setattr(
        checks, "_run", lambda kind: seen.append(kind) or "usage_verified"
    )
    assert boss.get(ROUTE).json() == {} and not seen
    for body in (
        {"check": "other"},
        {"check": "usage", "url": "https://invalid.invalid"},
        {"check": "delivery"},
        {"check": "delivery", "confirm": "true"},
    ):
        assert boss.post(ROUTE, json=body).status_code == 422
    assert not seen
    response = boss.post(ROUTE, json={"check": "usage"})
    assert response.status_code == 200
    assert response.json()["usage"]["state"] == "usage_verified"
    assert boss.get(ROUTE).json() == response.json()
    assert seen == ["usage"]
    monkeypatch.setenv("RENDER_GIT_COMMIT", "next")
    assert boss.get(ROUTE).json() == {}


def test_signed_confirmation_rechecks_existing_destination(boss, monkeypatch):
    monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", "commas")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    for name in ("OPERATOR_COMMAS_API_KEY", "OPERATOR_COMMAS_WEBHOOK_SECRET"):
        monkeypatch.setenv(name, secrets.token_hex(24))
    calls = []

    def request(method, path, **kwargs):
        calls.append((method, path))
        if method == "GET":
            return [subscription()]
        assert kwargs["json"] == {"event_type": "payment.succeeded"}
        return {
            "event_sent": True,
            "response_status": 200,
            "response_body": json.dumps({"ok": True, "result": "ignored"}),
        }

    monkeypatch.setattr(billing, "_api", request)
    assert (
        boss.post(ROUTE, json={"check": "checkout"}).json()["checkout"]["state"]
        == "registered"
    )
    assert calls == [("GET", "webhook-subscriptions")]
    answer = boss.post(ROUTE, json={"check": "delivery", "confirm": True})
    assert answer.json()["delivery"]["state"] == "signed_test_verified"
    assert calls == [("GET", "webhook-subscriptions")] * 2 + [
        ("POST", "webhook-subscriptions/104/test")
    ]
    with pytest.raises(HTTPException) as error:
        checks.run(ADMIN, {"check": "delivery", "confirm": True})
    assert error.value.status_code == 429 and len(calls) == 3


@pytest.mark.parametrize("exception", [True, False])
def test_no_error_or_value_echoed(exception, monkeypatch):
    marker = secrets.token_hex(20)

    def provider(kind):
        if exception:
            raise ValueError(marker)
        return marker

    monkeypatch.setattr(checks, "_run", provider)
    result = checks.run(ADMIN, {"check": "crm"})
    assert result["crm"]["state"] == ("check_failed" if exception else "unverified")
    assert marker not in json.dumps(result)
    assert marker not in json.dumps(checks.results(ADMIN))


def test_concurrent_check_and_interrupted_run(monkeypatch):
    started, finish = threading.Event(), threading.Event()

    def wait_once(kind):
        started.set()
        assert finish.wait(8)
        return "usage_verified"

    monkeypatch.setattr(checks, "_run", wait_once)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(checks.run, ADMIN, {"check": "usage"})
        assert started.wait(5)
        try:
            assert checks.results(ADMIN)["usage"]["state"] == "running"
            with pytest.raises(HTTPException) as e:
                checks.run(ADMIN, {"check": "usage"})
            assert e.value.status_code == 429
            db.x("UPDATE owner_service_checks SET started=started-120")
            assert checks.results(ADMIN)["usage"]["state"] == "timed_out"
            monkeypatch.setattr(checks, "_run", lambda kind: "forbidden")
            checks.run(ADMIN, {"check": "usage"})
        finally:
            finish.set()
        assert future.result()["usage"]["state"] == "forbidden"
    db.x("UPDATE owner_service_checks SET finished=finished-1000")
    assert checks.results(ADMIN)["usage"]["stale"]


def test_selected_sandbox_never_borrows_primary_or_production_tokens(monkeypatch):
    monkeypatch.setenv(accounts.GHL_LOCATION, "demoFirst")
    monkeypatch.setenv(accounts.GHL_ALLOWLIST, "demoSecond")
    monkeypatch.setenv("OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID", "demoSecond")
    monkeypatch.setenv("GHL_LOCATION_ID", next(iter(accounts.GHL_NEVER)))
    monkeypatch.setenv("GHL_PRIVATE_INTEGRATION_TOKEN", secrets.token_hex(16))
    monkeypatch.setenv(
        "OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN", secrets.token_hex(16)
    )
    monkeypatch.setattr(connections, "has", lambda _: False)
    calls = []
    bound = secrets.token_hex(16)

    def read(method, path, **options):
        assert method == "GET" and path == "/locations/demoSecond"
        assert options["location_id"] == "demoSecond" and options["token"] == bound
        calls.append(method)
        return SimpleNamespace(
            status_code=200, json=lambda: {"location": {"id": "demoSecond"}}
        )

    monkeypatch.setattr(ghl_http, "request", read)
    assert checks._crm() == "sandbox_unbound" and not calls
    monkeypatch.setattr(connections, "has", lambda _: True)
    monkeypatch.setattr(
        connections,
        "get",
        lambda _: {"location_id": "demoSecond", "private_token": bound},
    )
    assert checks._crm() == "read_verified" and calls == ["GET"]
    monkeypatch.setenv(
        "OPERATOR_TEST_GHL_PREFERRED_LOCATION_ID", next(iter(accounts.GHL_NEVER))
    )
    assert checks._crm() == "sandbox_not_selected" and calls == ["GET"]
    monkeypatch.setattr(accounts, "in_scope", lambda: False)
    assert checks._crm() == "scope_mismatch" and calls == ["GET"]


@pytest.mark.parametrize(
    "kind,sound,quote,state",
    [
        ("video", "off", "0.3570", "catalog_verified"),
        ("sound", "on", "0.5355", "over_approved_price"),
        ("sound", "on", "0.48", "catalog_verified"),
    ],
)
def test_exact_media_configuration_without_spend(
    monkeypatch, kind, sound, quote, state
):
    # Retain the historical 48-cent reservation regression cases. New
    # current-profile tests cover the higher speech reservation separately.
    from operator_ai import media_approval as approval
    cap = approval.record()
    cap["models"]["higgsfield:" + higgsfield_tariff.PATH + "#presenter"].update(est_usd=0.48, max_cost_usd=0.50)
    monkeypatch.setattr(approval, "record", lambda: cap)
    from decimal import Decimal

    monkeypatch.setattr(higgsfield, "enabled", lambda: True)
    monkeypatch.setattr(media_providers, "_hdr", lambda *_: {})
    monkeypatch.setattr(
        media_providers, "submit", lambda *a, **k: pytest.fail("paid call")
    )

    def probe(method, url, **kw):
        assert method == "POST" and url.endswith("/estimate" + higgsfield_tariff.PATH)
        assert kw["json"]["sound"] == sound and kw["json"]["duration"] == 5
        return SimpleNamespace(status_code=200, json=lambda: {"summary": "unpriced"})

    monkeypatch.setattr(higgsfield, "_http", probe)
    monkeypatch.setattr(higgsfield_tariff, "live", lambda path, body: Decimal(quote))
    assert checks._run(kind) == state


@pytest.mark.parametrize(
    "amount,reason",
    [
        ("0.5355", "quote_exceeded"),
        ("0.49", "quote_exceeded"),
        ("unknown", "quote_unavailable"),
    ],
)
def test_presenter_checks_actual_cost_before_reserving_or_rendering(
    monkeypatch, amount, reason
):
    # Retain the historical 48-cent reservation regression cases. New
    # current-profile tests cover the higher speech reservation separately.
    from operator_ai import media_approval as approval
    cap = approval.record()
    cap["models"]["higgsfield:" + higgsfield_tariff.PATH + "#presenter"].update(est_usd=0.48, max_cost_usd=0.50)
    monkeypatch.setattr(approval, "record", lambda: cap)
    from operator_ai import creative_jobs, credits, media_approval

    calls = []
    monkeypatch.setattr(media_providers, "_hdr", lambda *_: {})
    monkeypatch.setattr(
        credits, "reserve_action", lambda *a, **k: pytest.fail("reserved credits")
    )
    monkeypatch.setattr(higgsfield_tariff, "live", lambda *a: None)

    def estimate(method, url, **kw):
        assert (
            url.endswith("/estimate" + higgsfield_tariff.PATH)
            and kw["json"]["sound"] == "on"
        )
        calls.append(method)
        return SimpleNamespace(status_code=200, json=lambda: {"usd": amount})

    monkeypatch.setattr(higgsfield, "_http", estimate)
    with pytest.raises(media_providers.SpendBlocked) as e:
        media_providers.submit(
            "video",
            {**media_approval.params("ugc"), "aspect_ratio": "9:16"},
            "DEMO spoken line",
            "DEMO",
            credit=("media_render", 1),
            purpose="ugc",
            ledger_model="higgsfield:" + higgsfield_tariff.PATH + "#presenter",
        )
    assert calls == ["POST"] and e.value.code == reason
    assert (
        creative_jobs._ledger_reason(reason) == reason
        and reason in creative_jobs.INHOUSE_WHY
    )


def test_presenter_affordable_exact_quote(monkeypatch):
    monkeypatch.setattr(
        higgsfield,
        "_http",
        lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {"usd": "0.48"}),
    )
    media_providers._check_presenter_price(
        higgsfield_tariff.PATH,
        {"sound": "on", "duration": 5},
        "higgsfield:" + higgsfield_tariff.PATH + "#presenter",
        {},
    )


@pytest.mark.parametrize("kind,wait", [("checkout", 10), ("delivery", 60)])
def test_ui_retry_deadline_preserves_fractions(monkeypatch, kind, wait):
    clock = SimpleNamespace(now=1000.92)
    monkeypatch.setattr(checks, "time", SimpleNamespace(time=lambda: clock.now))
    monkeypatch.setattr(checks, "_run", lambda k: "forbidden")
    payload = {"check": kind}
    if kind == "delivery":
        payload["confirm"] = True
    first = checks.run(ADMIN, payload)[kind]
    assert first["retry_at"] == 1000.92 + wait
    clock.now = 1000.5 + wait
    with pytest.raises(HTTPException) as error:
        checks.run(ADMIN, payload)
    assert error.value.status_code == 429
    clock.now = first["retry_at"]
    assert checks.run(ADMIN, payload)[kind]["retry_at"] == clock.now + wait
