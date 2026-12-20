"""No paid providers. Only fictional actions behind the local cost dialog."""
import asyncio

import pytest

from operator_ai import cost_confirm, credits


@pytest.fixture
def priced(monkeypatch):
    monkeypatch.setattr(credits, "require", lambda *args, **kwargs: None)
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "cost", lambda action, qty: 250)
    monkeypatch.setattr(credits, "balance", lambda: {"available": 300})
    monkeypatch.setattr(credits, "paid_open", lambda: False)


@pytest.mark.parametrize("value", ["inf", "Infinity", "1e999", "-1", "NaN", "no", "249", None])
def test_only_a_valid_amount_can_confirm_a_price(priced, value):
    token = cost_confirm.set_header(value)
    try:
        with pytest.raises(cost_confirm.ConfirmCost) as raised:
            cost_confirm.require("DEMO")
        assert raised.value.body()["credits"] == 250
    finally:
        cost_confirm.reset(token)


@pytest.mark.parametrize("price", [None, float("inf"), float("nan"), -1, False, "missing"])
def test_invalid_price_does_not_mean_free(priced, monkeypatch, price):
    monkeypatch.setattr(credits, "cost", lambda action, qty: price)
    token = cost_confirm.set_header("250")
    try:
        with pytest.raises(cost_confirm.PriceUnavailable):
            cost_confirm.require("DEMO")
    finally:
        cost_confirm.reset(token)


def test_missing_quote_never_runs_the_build_or_exposes_the_error(priced, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from operator_ai.app import _CostHeader, _price_unavailable

    ran = []

    def unavailable(*args, **kwargs):
        raise RuntimeError("DEMO private supplier information")

    monkeypatch.setattr(credits, "cost", unavailable)
    demo = FastAPI()
    demo.add_middleware(_CostHeader)
    demo.add_exception_handler(cost_confirm.PriceUnavailable, _price_unavailable)

    @demo.post("/demo")
    def build():
        cost_confirm.require("DEMO")
        ran.append(True)

    with TestClient(demo) as client:
        res = client.post("/demo", headers={"X-Confirm-Credits": "250"})
        assert res.status_code == 503
        assert res.json()["code"] == "price_unavailable"
        assert "supplier" not in res.text and "DEMO" not in res.text
        assert ran == []


def test_concurrent_cost_headers_are_isolated_even_after_cancellation(priced):
    from operator_ai.app import _CostHeader

    async def runner():
        started = asyncio.Event()
        release = asyncio.Event()

        async def inner(scope, receive, send):
            if scope["path"] == "/first":
                started.set()
                assert cost_confirm.require("DEMO") == 250
                await release.wait()
            else:
                with pytest.raises(cost_confirm.ConfirmCost):
                    cost_confirm.require("DEMO")

        stack = _CostHeader(inner)
        approved = (b"x-confirm-credits", b"250")
        task = asyncio.create_task(stack({"type": "http", "path": "/first", "headers": [approved]}, None, None))
        await asyncio.wait_for(started.wait(), timeout=10)
        try:
            for headers in ([], [approved, approved], [approved, (b"x-confirm-credits", b"0")]):
                await stack({"type": "http", "path": "/second", "headers": headers}, None, None)
                assert cost_confirm._CONFIRMED.get() is None
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(runner())


def test_valid_free_and_small_costs_still_work(priced, monkeypatch):
    for amount in (0, 43.5):
        monkeypatch.setattr(credits, "cost", lambda action, qty, value=amount: value)
        assert cost_confirm.require("DEMO") == amount


@pytest.mark.parametrize("wallet", [None, {}, {"available": None}, {"balance": 500, "reserved": 120},
                                    {"available": "unknown"}, {"balance": float("inf")}])
def test_unknown_wallet_is_not_a_top_up_request(priced, monkeypatch, wallet):
    from operator_ai import chat_quote
    monkeypatch.setattr(credits, "balance", lambda: wallet)
    monkeypatch.setattr(chat_quote, "quote", lambda text: {"web": True, "credits_max": 250})
    token = cost_confirm.set_header(250)
    try:
        with pytest.raises(cost_confirm.PriceUnavailable):
            cost_confirm.require("DEMO")
        with pytest.raises(cost_confirm.PriceUnavailable):
            chat_quote.confirm_web("DEMO")
    finally:
        cost_confirm.reset(token)


def test_previous_confirmation_cannot_spend_reserved_funds(priced, monkeypatch):
    monkeypatch.setattr(credits, "balance", lambda: {"available": 210, "balance": 500, "reserved": 290})
    token = cost_confirm.set_header(250)
    try:
        with pytest.raises(cost_confirm.ConfirmCost) as raised:
            cost_confirm.require("DEMO")
        assert raised.value.body()["short"] is True
        assert raised.value.body()["balance"] == 210
    finally:
        cost_confirm.reset(token)


def test_unavailable_chat_price_stops_paid_turn_but_allows_stop(priced, monkeypatch):
    from operator_ai import chat_quote, control_intent

    def unavailable(_):
        raise RuntimeError("DEMO pricing unavailable")

    monkeypatch.setattr(chat_quote, "quote", unavailable)
    with pytest.raises(cost_confirm.PriceUnavailable):
        chat_quote.confirm_web("Research the latest DEMO accounting industry news today")
    # Bare STOP is a free opt-out, not a command to stop every job. Check
    # both paths while the quote provider raises, even with an empty balance.
    assert control_intent.parse("stop") is None
    assert control_intent.is_control("stop")
    assert chat_quote.confirm_web("stop") is None
    assert control_intent.parse("emergency stop")["kill"]
    assert chat_quote.confirm_web("emergency stop") is None


@pytest.mark.parametrize("action", ["funnel_build", "webinar_build"])
@pytest.mark.parametrize("header", [None, "invalid", 249, 250, 300])
def test_only_a_confirmed_shortfall_can_park_an_unbilled_build(priced, monkeypatch, action, header):
    from operator_ai import paused_builds
    parked = []
    monkeypatch.setattr(credits, "balance", lambda: {"balance": 400, "available": 100, "reserved": 300})
    monkeypatch.setattr(paused_builds, "billed_build", lambda *a, **k: pytest.fail("Reserved funds cannot be spent"))
    monkeypatch.setattr(paused_builds, "pause", lambda *a, **k: parked.append((a, k)) or {"id": "demo"})
    args = (action, {"username": "demo"}, {"offer": "DEMO workshop"})
    token = cost_confirm.set_header(header)
    try:
        if header in (250, 300):
            with pytest.raises(paused_builds.BuildPaused) as raised:
                cost_confirm.confirmed_build(*args, what="Build a page", thread_id=12, extra={"demo": True})
            assert raised.value.row["id"] == "demo"
            assert parked == [((*args, 12, {"demo": True}), {"need": 250})]
        else:
            with pytest.raises(cost_confirm.ConfirmCost):
                cost_confirm.confirmed_build(*args, what="Build a page")
            assert parked == []
    finally:
        cost_confirm.reset(token)
