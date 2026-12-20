"""Only approved cuts may consume render resources. Empty input must not start work."""
from copy import deepcopy

import pytest
from fastapi import HTTPException

from operator_ai import api_v3, api_video, call_review, credits, footage_ads as FA, video_ads as VA


@pytest.fixture
def batch(monkeypatch, tmp_path):
    variants = [
        dict(key=k, status=status, file=f"{k}.mp4", thumb=f"{k}.jpg", aspect="9:16", plan=k, duration=15)
        for k, status in (("chosen", "queued"), ("optional", "not_selected"), ("prior", "failed"))
    ]
    package = dict(id="demo", user="demo", status="rendering", variants=variants, source={}, src="DEMO.mp4",
                   finish={}, holds=[dict(id="first", ads=["prior"], settled=1), dict(id="new", ads=["chosen"])])
    edits, payments = [], []
    monkeypatch.setattr(VA, "get", lambda *_: deepcopy(package))
    monkeypatch.setattr(VA, "_pdir", lambda *_: tmp_path)
    monkeypatch.setattr(VA, "_save", lambda p: package.update(deepcopy(p)))
    monkeypatch.setattr(VA, "render", lambda src, info, plan, *a, **k: edits.append(plan))
    monkeypatch.setattr(FA, "finish", lambda *_: {"parts": [], "duration": 15})
    monkeypatch.setattr(VA, "thumbnail", lambda *a, **k: None)
    monkeypatch.setattr(VA, "verify_artifact", lambda *_: {"ok": True})
    monkeypatch.setattr(credits, "settle", lambda hid, count, **k: payments.append((hid, count)))
    monkeypatch.setattr(credits, "release", lambda *a, **k: pytest.fail("Unexpected release"))
    return package, edits, payments


def test_render_one_approved_cut_then_a_separate_retry(batch):
    package, edits, payments = batch
    result = VA.render_all("demo", "demo")
    assert edits == ["chosen"] and payments == [("new", 1)]
    assert [v["status"] for v in result["variants"]] == ["done", "not_selected", "failed"]
    assert {v["key"] for v in FA._todo(result)} == {"optional", "prior"}
    assert VA.public(result)["total"] == 2
    assert [v["key"] for v in VA.public(result)["variants"]] == ["chosen", "prior"]
    package["holds"].append(dict(id="retry", ads=["prior"]))
    package["variants"][2]["status"] = "queued"
    package["status"] = "rendering"
    result = VA.render_all("demo", "demo")
    assert edits == ["chosen", "prior"] and payments == [("new", 1), ("retry", 1)]
    assert result["status"] == "done" and VA.public(result)["done"] == 2
    assert [v["key"] for v in FA._todo(result)] == ["optional"]
    VA.render_all("demo", "demo")
    assert edits == ["chosen", "prior"] and len(payments) == 2


def test_stale_queued_cut_from_previous_selection_cannot_render(batch):
    package, edits, payments = batch
    package["variants"][2]["status"] = "queued"
    VA.render_all("demo", "demo")
    assert edits == ["chosen"] and payments == [("new", 1)]


@pytest.mark.parametrize("state", ["awaiting_confirm", "cancelled", "failed_refunded", "done", "failed", "partial"])
def test_delayed_worker_cannot_start_inactive_package(batch, state):
    package, edits, payments = batch
    package["status"] = state
    before = deepcopy(package)
    VA.render_all("demo", "demo")
    VA.render_all("demo", "demo", only=["chosen"])
    assert package == before and edits == payments == []


def test_empty_selection_is_never_the_whole_batch(batch):
    package, edits, payments = batch
    before = deepcopy(package)
    assert FA._todo(package, []) == []
    VA.render_all("demo", "demo", only=[])
    assert package == before and edits == payments == []


@pytest.mark.parametrize("only", [[], "chosen", True, [1], [None], [""], [{}], None])
def test_invalid_selection_refused_before_start(monkeypatch, only):
    monkeypatch.setattr(FA, "start", lambda *_: pytest.fail("Invalid selection started a render"))
    with pytest.raises(HTTPException) as exc:
        api_video.pkg_render("demo", {"only": only}, {"username": "demo"})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("payload", [{}, {"consent_id": 123}, {"transcript": "   "}, {"file_name": "DEMO.mp4"}])
def test_empty_review_has_no_call_to_process(monkeypatch, payload):
    monkeypatch.setattr(call_review, "review", lambda *a, **k: pytest.fail("Empty request reached call review"))
    with pytest.raises(HTTPException) as exc:
        api_v3.call_review_api(payload, {"role": "owner", "username": "demo"})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("balance", [{}, {"balance": None}, {"balance": 100, "reserved": 80}, {"available": "nan"}])
def test_unavailable_balance_is_not_zero_in_the_edit_card(monkeypatch, batch, balance):
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "balance", lambda: balance)
    monkeypatch.setattr(credits, "cost", lambda action, qty: qty * 40)
    quote = FA.quote(batch[0], ["chosen"])
    assert quote["credits"] == 40
    assert quote["balance"] is None and quote["balance_after"] is None


def test_edit_quote_uses_the_same_rounding_as_confirmation(monkeypatch, batch):
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "balance", lambda: {"available": 55})
    monkeypatch.setattr(credits, "cost", lambda action, qty: {1: 11, 2: 21}[qty])
    quote = FA.quote(batch[0], ["chosen", "optional"])
    assert quote["per_ad"] == 11 and quote["credits"] == 21 and quote["balance_after"] == 34


def test_quote_outage_never_offers_a_free_edit(monkeypatch, batch):
    from operator_ai import cost_confirm
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "cost", lambda *_: float("nan"))
    with pytest.raises(cost_confirm.PriceUnavailable):
        FA.quote(batch[0])


def test_chat_stops_before_the_card_on_unavailable_price(monkeypatch, tmp_path, batch):
    from operator_ai import agent_video, cost_confirm, uploads
    from tests.test_video_ads_chat import T
    pkg, edits, payments = batch
    pkg.update(hooks=[], words=0, speech_secs=0, kind="silent")
    monkeypatch.setattr(uploads, "file_path", lambda *_: tmp_path / "DEMO.mp4")
    monkeypatch.setattr(VA, "create", lambda *a, **k: deepcopy(pkg))
    monkeypatch.setattr(VA, "analyse", lambda p, *a, **k: p)
    monkeypatch.setattr(agent_video, "_profile", lambda *_: {})
    monkeypatch.setattr(FA, "defaults", lambda *_: {})

    def outage(*_):
        raise cost_confirm.PriceUnavailable("DEMO private diagnostic")

    monkeypatch.setattr(FA, "quote", outage)
    turn = T("Cut this clip into ads")
    result = agent_video._prepare_clip(turn, "edit", {"id": "demo"}, {"username": "demo"})
    assert result["status"] == "price_unavailable" and pkg["status"] == "failed"
    assert "Nothing was charged" in turn.said[0] and "diagnostic" not in str(turn.said)
    assert not turn.cards("video_ads") and edits == payments == []
