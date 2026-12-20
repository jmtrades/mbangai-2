"""Cross-check the delivery path with fictional workspaces and no paid submissions."""
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from operator_ai import (creative_gate, creative_jobs as jobs, higgsfield as hf,
                         higgsfield_tariff as rates, media_providers as media,
                         studio_video as studio, video_long as video)
from tests.test_higgsfield_pricing_routing import _catalog_page


@pytest.mark.parametrize("seconds", range(3, 181))
def test_provider_duration_contract(seconds):
    parts = video.plan(seconds)
    assert all(3 <= value <= 15 for value in parts)
    assert sum(parts) == seconds
    assert len(parts) == video.credits_for(seconds)
    assert video.parse_seconds(f"Make a {seconds}-second explainer") == seconds


def test_mixed_duration():
    assert video.parse_seconds("a 1 minute 30 second ad") == 90
    assert video.parse_seconds("a 2-minute and 12-second ad") == 132
    assert video.parse_seconds("1 minute", "5 second intro") == 60


def test_missing_segment_cannot_turn_into_short_success(tmp_path):
    clip = tmp_path / "1.mp4"
    clip.write_bytes(b"DEMO")
    with pytest.raises(ValueError):
        video.stitch([clip, tmp_path / "missing.mp4"], tmp_path / "output.mp4")
    assert not (tmp_path / "output.mp4").exists()


@pytest.mark.parametrize("mutation", ["quality", "aspect_ratio", "duplicate", "discount", "other_model"])
def test_catalog_must_match_image_request(mutation):
    page = _catalog_page()
    path, body = hf._sample_request("image")
    model = page["results"][1]
    options = model["modes"][0]["pricing"]["options"]
    if mutation == "duplicate":
        options.append(dict(options[0], amount="0.1"))
    elif mutation == "discount":
        options[0]["discount_after_expiry_percentage"] = 50
    elif mutation == "other_model":
        model["availability_state"] = "retired"
    else:
        options[0]["configuration"][mutation] = "low" if mutation == "quality" else "1:1"
    assert rates.match_image(page, path, body) is None


@pytest.mark.parametrize("seconds", [3, 5, 8, 15])
def test_spoken_estimate_must_fit_actual_hold(monkeypatch, seconds):
    cost = Decimal("0.1071") * seconds
    payload = {"price_usd": str(cost)}
    monkeypatch.setattr(hf, "_http", lambda *a, **kw: SimpleNamespace(status_code=200, json=lambda: payload))
    args = rates.PATH, {"duration": seconds, "sound": "on"}, "higgsfield:" + rates.PATH + "#presenter", {}
    media._check_presenter_price(*args)
    payload["price_usd"] = str(cost + Decimal("0.0001"))
    with pytest.raises(media.SpendBlocked) as err:
        media._check_presenter_price(*args)
    assert err.value.code == "quote_exceeded"


@pytest.mark.parametrize("paid,needed", [(True, 3), (True, 5), (False, 4)])
def test_full_studio_draw_returns_once(monkeypatch, paid, needed):
    tid = f"demo-return-{paid}-{needed}"
    monkeypatch.setattr(studio, "is_paid", lambda _: paid)
    assert studio.grant(tid, 5, tid)
    before = studio.balance(tid)
    draw = studio.consume(tid, needed)
    assert studio.balance(tid)["total"] == before["total"] - needed
    assert studio.refund(tid, draw, ref="demo") is True
    assert not studio.refund(tid, draw, ref="demo")
    assert studio.balance(tid) == before


def test_refund_after_rollover_cannot_erase_new_usage(monkeypatch):
    tid = "demo-period-return"
    monkeypatch.setattr(studio, "is_paid", lambda _: True)
    monkeypatch.setattr(studio, "period", lambda now=None: "2099-01")
    assert studio.grant(tid, 2, tid)
    draw = studio.consume(tid, 5)
    monkeypatch.setattr(studio, "period", lambda now=None: "2099-02")
    assert studio.consume(tid)
    assert studio.refund(tid, draw, ref="demo", draw_period="2099-01")
    assert studio.balance(tid)["included_remaining"] == 2
    assert studio.balance(tid)["purchased"] == 2


@pytest.mark.parametrize("fail", ["none", "second", "join", "quality"])
def test_multi_clip_delivery(monkeypatch, tmp_path, fail):
    # Run the real retry loop, job state machine, credit settlement and refund path.
    # No provider request leaves this process.
    jid = "DEMO-video"
    tid = "demo-clip-" + fail
    store = {jid: dict(id=jid, kind="presenter", tenant=tid, route="member_pro",
                       aspect="9:16", brief="A fictional presenter", requested_seconds=16,
                       studio_duration=15, long_form=[16], studio_draw="mixed:2:0")}
    monkeypatch.setattr(studio, "is_paid", lambda _: True)
    assert studio.consume(tid, 2)
    monkeypatch.setattr(jobs.C, "FILES", tmp_path)
    monkeypatch.setattr(jobs, "_load", lambda: store)
    monkeypatch.setattr(jobs, "_save", lambda data: None)
    monkeypatch.setattr(jobs, "_release_failed_slot", lambda *_: None)
    calls, finished = [], []

    def submit(kind, params, prompt, **kw):
        calls.append((params, prompt, kw))
        return {"request_id":str(len(calls)), "_cost":0.8568, "_hold":None if kw.get("prior_hold") else "hold"}

    def poll(*args):
        if fail == "second" and len(calls) == 2:
            return {"status": "timeout"}
        return {"status":"completed"}

    def write(path):
        path.write_bytes(b"DEMO")
        return str(path)

    def join(parts, path):
        assert len(parts) == 2
        if fail == "join":
            raise ValueError("join error")
        write(path)

    def gate(path, *args, **kw):
        assert Path(path).exists()
        ok = not (fail == "quality" and "_long.mp4" in str(path))
        return {"ok":ok, "reasons":[] if ok else ["short"]}

    monkeypatch.setattr(media, "submit", submit)
    monkeypatch.setattr(jobs, "_poll", poll)
    monkeypatch.setattr(media, "output_url", lambda *args: "https://example.test/demo.mp4")
    monkeypatch.setattr(media, "download", lambda url, dest: write(dest))
    monkeypatch.setattr(media, "finish_job", lambda sub, ok, why: finished.append((sub["_hold"], ok)))
    monkeypatch.setattr(creative_gate, "check", gate)
    monkeypatch.setattr(video, "stitch", join)
    jobs._run_hf(jid)
    result = store[jid]
    assert len(calls) == 2
    assert [row[0]["duration"] for row in calls] == [8, 8]
    assert all(row[0]["sound"] == "on" and not row[0]["multi_shots"] for row in calls)
    assert calls[0][1] != calls[1][1]
    assert calls[1][2]["prior_hold"] == "hold"
    assert result["brief"] == "A fictional presenter" and result["segment"] is None
    assert result["status"] == ("done" if fail == "none" else "failed")
    assert [ok for hid,ok in finished if hid] == [fail == "none"]
    assert studio.balance(tid)["included_remaining"] == (1 if fail == "none" else 3)
    assert len(list(tmp_path.glob("*.mp4"))) == int(fail == "none")
