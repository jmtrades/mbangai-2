"""Fictional orders only. The studio fixture refuses all sockets."""

import json
import subprocess
from types import SimpleNamespace

import httpx
import pytest

from operator_ai import (
    agent,
    ai_ledger,
    cinema_offer,
    commas_billing,
    creative_requests,
)
from operator_ai import (
    creative_jobs as jobs,
    credits,
    db,
    paused_builds,
    price_book,
    usage,
)
from operator_ai.live import net
from tests.test_higgsfield_worker_delivery import member_studio as member_studio
from tests.test_release_123_delivery import run, safe
from tests.test_commas_billing import (
    app as app,
    merchant as merchant,
    buy,
    event,
    deliver,
    owner,
    wallet,
    CHECK,
    START,
)


@pytest.mark.parametrize(
    "sku,units,cents",
    [
        ("workspace_2500", 2500, 1200),
        ("workspace_12500", 12500, 4900),
        ("workspace_37500", 37500, 13500),
    ],
)
def test_one_time_pack(app, merchant, sku, units, cents):
    c, tid = owner(app)
    assert c.post(START, json={"item": sku}).status_code == 403
    assert deliver(app, event(buy(c, merchant, "yearly"))) == "paid"
    before = wallet(tid)
    assert before["allowance"] == 50000
    order = buy(c, merchant, sku)
    buy(c, merchant, sku)
    assert len(merchant) == 2
    assert (
        order[1]["amount_cents"] == cents and order[1]["type"] == "onetime_non_reusable"
    )
    assert "subscription" not in order[1]
    assert wallet(tid)["topup_left"] == before["topup_left"]
    paid = event(order)
    assert deliver(app, paid) == "paid"
    assert deliver(app, paid) == "duplicate"
    status = c.post(CHECK, json={"order": order[1]["metadata"]["mbang_order"]}).json()
    assert status["confirmed"] and status["next_url"] == "/#/credits"
    after = wallet(tid)
    for key in ("allowance_left", "term_end", "interval"):
        assert after[key] == before[key]
    assert after["topup_left"] == before["topup_left"] + units


def test_preserve_existing_prices(monkeypatch):
    monkeypatch.setenv(
        "OPERATOR_COMMAS_ADDONS",
        json.dumps(
            {
                "legacy": dict(kind="credits", units=12500, amount_cents=4500),
                "workspace_2500": dict(kind="video", units=2, amount_cents=1000),
            }
        ),
    )
    catalog = commas_billing.catalog()
    assert "workspace_12500" not in catalog and catalog["legacy"]["cents"] == 4500
    assert catalog["workspace_2500"]["kind"] == "video"
    monkeypatch.setenv("OPERATOR_COMMAS_ADDONS", "invalid")
    assert set(commas_billing.catalog()) == {"monthly", "yearly"}


def setup_member(monkeypatch):
    credits.set_plan("membership")
    flag = price_book.flag
    monkeypatch.setattr(
        price_book,
        "flag",
        lambda name: True if name == "video_4k_enabled" else flag(name),
    )


def test_customer_shortfall_only_offers_eligible_packs(member_studio, monkeypatch):
    setup_member(monkeypatch)
    q = cinema_offer.higgsfield_registry.quote(cinema_offer.PATH, 15)
    monkeypatch.setattr(commas_billing, "ready", lambda: True)
    monkeypatch.setenv(
        "OPERATOR_COMMAS_ADDONS",
        json.dumps({"token": dict(kind="video", units=10, amount_cents=100)}),
    )
    monkeypatch.setattr(
        credits, "balance", lambda: dict(available=10000, balance=15000)
    )
    result = cinema_offer.review(q, q["credits"])
    assert result["status"] == "needs_credits" and result["need_credits"] == 2500
    assert "$12.00" in result["message"] and result["choice"]["buy_url"] == "#/credits"
    assert not db.q("SELECT * FROM credit_holds")
    monkeypatch.setattr(commas_billing, "ready", lambda: False)
    assert "choice" not in cinema_offer.review(q, None)


def test_limits_and_confirm(member_studio, monkeypatch):
    setup_member(monkeypatch)
    user, _ = member_studio
    args = dict(
        user=user["username"], pro=True, defer=True, quality="cinema_4k", seconds=15
    )
    assert cinema_offer.available()
    quote = jobs.start(
        "video", "16:9", "Blue pottery in sunlight", confirmed_credits=1500, **args
    )
    assert quote["status"] == "needs_confirmation" and quote["credit_estimate"] == 12500
    assert "No extra payment" in quote["message"]
    safe(quote)
    for wrong in [
        dict(seconds=10),
        dict(preview=True),
        dict(aspect="9:16"),
        dict(reference_jobs=["not-applicable"]),
    ]:
        with pytest.raises(jobs.NeedBrief):
            jobs.start(
                "video",
                prompt="Pottery at sunrise",
                **dict({"aspect": "16:9", **args}, **wrong),
            )
    monkeypatch.setattr(price_book, "flag", lambda name: False)
    with pytest.raises(jobs.NeedBrief):
        jobs.start(
            "video", "16:9", "Blue bowl at dawn", confirmed_credits=12500, **args
        )
    assert not db.q("SELECT id FROM credit_holds")


@pytest.mark.parametrize(
    "width,height,seconds,audio,ok",
    [
        (3840, 2160, 15, True, True),
        (1920, 1080, 15, True, False),
        (3840, 2160, 5, True, False),
        (3840, 2160, 15, False, False),
    ],
)
def test_premium_delivery_through_ledger(
    member_studio, monkeypatch, tmp_path, width, height, seconds, audio, ok
):
    setup_member(monkeypatch)
    film = tmp_path / "DEMO.mp4"
    tone = (
        "sine=frequency=330:sample_rate=48000"
        if audio
        else "anullsrc=r=48000:cl=stereo"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={width}x{height}:rate=3",
            "-f",
            "lavfi",
            "-i",
            tone,
            "-t",
            str(seconds),
            "-c:a",
            "aac",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-threads",
            "2",
            str(film),
        ],
        check=True,
        timeout=90,
    )
    user, mid = member_studio
    calls = []

    def reply(req):
        if req.url.host == "example.org":
            return httpx.Response(200, content=film.read_bytes())
        if req.method == "POST":
            assert req.url.path == cinema_offer.PATH
            body = json.loads(req.content)
            assert body.pop("prompt") and body == dict(
                generate_audio=True, resolution="4k", duration=15, aspect_ratio="16:9"
            )
            calls.append("submitted")
            return httpx.Response(
                200, json={"request_id": "demo123", "status": "queued"}
            )
        return httpx.Response(
            200,
            json={
                "request_id": "demo123",
                "status": "completed",
                "video": {"url": "https://example.org/demo.mp4"},
            },
        )

    net.set_transport(httpx.MockTransport(reply))
    try:
        with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
            before = credits.balance()["available"]
            order = jobs.start(
                "video",
                "16:9",
                "Cobalt bowl in sunlight",
                user=user["username"],
                pro=True,
                seconds=15,
                quality="cinema_4k",
                confirmed_credits=12500,
                defer=True,
            )
            assert not calls
            result = run(user, mid, order)
            assert (result["status"] == "done") == ok, result.get("message")
            assert 1 <= len(calls) <= 2
            assert credits.balance()["available"] == before - (12500 if ok else 0)
            assert not db.q("SELECT * FROM credit_holds WHERE status='held'")
            assert len(
                db.q("SELECT * FROM credit_holds WHERE status='committed'")
            ) == int(ok)
    finally:
        net.set_transport(None)


def test_chat_cinema_approval(member_studio, monkeypatch):
    setup_member(monkeypatch)
    user, mid = member_studio
    text = "Make a 15 second 4K video ad with sound"
    assert creative_requests.order(text)["cinema_4k"]
    tid = db.q("SELECT thread_id FROM messages WHERE id=?", (mid,), one=True)[
        "thread_id"
    ]
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(usage, "turn_reserve_or_extend", lambda *a: (True, ""))
    monkeypatch.setattr(
        agent,
        "_creative_brief",
        lambda *a: ({"prompt": "Glazed bowl in sunlight"}, None),
    )
    cards = []
    turn = SimpleNamespace(
        tid=tid,
        mid=mid,
        user_text=text,
        emit=cards.append,
        say=lambda *_: None,
        step=lambda *a, **kw: None,
    )
    with ai_ledger.binding(tenant="demo-studio", member=user["username"]):
        plan, _ = agent.plan(text, tid, user)
        (call,) = plan["calls"]
        assert call["tool"] == "creative"
        result = agent.t_creative(turn, "s", call, user)
        assert result["status"] == "awaiting_confirm"
    (card,) = cards
    assert card["credits"] == 12500 and "4K widescreen" in card["what"]
    saved = json.loads(paused_builds.get(card["id"])["answers"])["options"]
    assert (
        saved["quality"] == "cinema_4k"
        and saved["seconds"] == 15
        and saved["aspect"] == "16:9"
    )
    assert not db.q("SELECT * FROM credit_holds")
