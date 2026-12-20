"""Higgsfield pricing verification, provider-check quotes, and ad routing. Offline: no live keys, no provider spend."""
import json
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from operator_ai import ai_ledger as L
from operator_ai import creative_jobs as cj
from operator_ai import higgsfield as hf
from operator_ai import higgsfield_tariff as tariff
from operator_ai import media_approval as MA
from operator_ai import media_providers as M
from tests import _spend_fixture as F

FLARE = "higgsfield:/marketing-studio/image/flare"
SUNBURST = "higgsfield:/marketing-studio/image/sunburst"
VIDEO = "higgsfield:/kling-video/v3.0/std/text-to-video"
PRES = VIDEO + "#presenter"
VENDOR = re.compile(r"higgsfield|kling|gpt[ _-]?image|\bhf\d|openai|anthropic", re.I)
ROOT = Path(__file__).resolve().parents[1]


def _catalog_page():
    return {
        "results": [
            {
                "model_slug": "kling-3-0",
                "modes": [
                    {
                        "slug": "kling-video/v3.0/std/text-to-video",
                        "availability_state": "available",
                        "duration_schema": {"minimum": 3, "maximum": 15},
                        "pricing": {"options": [
                            {"amount": "0.0714", "currency": "USD", "unit": "second",
                             "configuration": {"resolution": None, "duration_seconds": 1, "batch_size": None, "sound": "off"}},
                            {"amount": "0.1071", "currency": "USD", "unit": "second",
                             "configuration": {"resolution": None, "duration_seconds": 1, "batch_size": None, "sound": "on"}},
                        ]},
                    }
                ],
            },
            {
                "model_slug": "marketing-studio-image",
                "modes": [
                    {
                        "slug": "marketing-studio/image/flare",
                        "availability_state": "available",
                        "pricing": {"options": [
                            {"amount": "0.0222", "currency": "USD", "unit": "image",
                             "configuration": {"resolution": "2k", "quality": "high", "aspect_ratio": "9:16"}},
                            {"amount": "0.7219", "currency": "USD", "unit": "image",
                             "configuration": {"resolution": "4k", "quality": "max", "aspect_ratio": "1:1"}},
                        ]},
                    },
                    {
                        "slug": "marketing-studio/image/sunburst",
                        "availability_state": "available",
                        "pricing": {"options": [
                            {"amount": "0.0222", "currency": "USD", "unit": "image",
                             "configuration": {"resolution": "2k", "quality": "high", "aspect_ratio": "9:16"}},
                        ]},
                    },
                ],
            },
        ]
    }


def test_shipped_higgsfield_rows_are_verified_against_the_public_catalog():
    table = json.loads((ROOT / "operator_ai" / "ai_pricing.json").read_text(encoding="utf-8"))
    for key, unit_price in (
        (FLARE, 0.10),
        (SUNBURST, 0.10),
        (VIDEO, 1.6065),
        ("higgsfield:/kling-video/v3.0/std/image-to-video", 1.6065),
        ("higgsfield:/kling-video/v3.0/4k/text-to-video", 1.5755),
        ("higgsfield:/kling-video/v3.0/pro/text-to-video", 0.7215),
        (PRES, 1.6065),
    ):
        row = table["models"][key]
        v = row["verification"]
        assert row["provider"] == "higgsfield" and row["unit"] == "job"
        assert row["per_unit"] == unit_price
        assert v["verified"] is True and v["verified_by"] and v["verified_at"] == "2026-12-20"
        assert v["source"] == "https://dash.higgsfield.ai/api/v2/pricing/models/"
        assert L.price_problem(key, "job") is None


def test_catalog_prices_member_image_and_video_samples(monkeypatch):
    page = _catalog_page()
    monkeypatch.setattr(tariff.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: page))
    image_path, image_body = hf._sample_request("image")
    video_path, video_body = hf._sample_request("video")
    assert image_path == "/marketing-studio/image/flare"
    assert image_body["resolution"] == "2k" and image_body["quality"] == "high"
    assert tariff.live(image_path, image_body) == Decimal("0.0222")
    assert tariff.live("/marketing-studio/image/sunburst", image_body) == Decimal("0.0222")
    assert video_path == tariff.PATH and video_body["duration"] == 5 and video_body["sound"] == "off"
    assert tariff.live(video_path, video_body) == Decimal("0.3570")
    assert tariff.live(video_path, {**video_body, "sound": "on"}) == Decimal("0.5355")
    assert hf._live_price({"credits": "1.2"}, image_path, image_body) == (Decimal("0.0222"), "catalog")
    assert hf._live_price({"credits": "1.2"}, video_path, video_body) == (Decimal("0.3570"), "catalog")
    assert hf._price_usd({"USD": "0.08", "credits": "1.2"}) == Decimal("0.08")


@pytest.mark.parametrize("kind,want", [("image", "catalog_verified"), ("video", "catalog_verified")])
def test_provider_check_falls_back_to_catalog_when_estimate_has_no_usd(monkeypatch, kind, want):
    page = _catalog_page()
    monkeypatch.setattr(hf, "enabled", lambda: True)
    monkeypatch.setattr(hf.MP, "_hdr", lambda *a, **k: {})
    monkeypatch.setattr(tariff.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: page))

    def quote(method, url, **kw):
        assert method == "POST" and "/estimate/" in url and kw["allow_redirects"] is False
        return SimpleNamespace(status_code=200, json=lambda: {"credits": "1.25"})

    monkeypatch.setattr(hf, "_http", quote)
    assert hf.quote_check(kind) == want


def test_provider_check_still_prefers_an_account_usd_quote(monkeypatch):
    monkeypatch.setattr(hf, "enabled", lambda: True)
    monkeypatch.setattr(hf.MP, "_hdr", lambda *a, **k: {})
    monkeypatch.setattr(hf, "_http", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {"usd": "0.04"}))
    assert hf.quote_check("image") == "quote_verified"
    assert hf.quote_check("video") == "quote_verified"


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    return tmp_path


def test_member_image_and_video_reserve_without_verified_disk_prices(ledger, monkeypatch):
    p = L._pricing_path()
    tab = json.loads(p.read_text(encoding="utf-8"))
    for key in (FLARE, SUNBURST, VIDEO):
        tab["models"][key]["verification"] = {"verified": False, "verified_by": None, "verified_at": None, "source": None}
    p.write_text(json.dumps(tab), encoding="utf-8")
    with L.binding(tenant="tM", member="tM", ad="ad-m1"):
        img = L.reserve("image", 0.10, provider="higgsfield", model=FLARE, unit="job")
        vid = L.reserve("video", 0.357, provider="higgsfield", model=VIDEO, unit="job")
    rows = L._state()
    assert rows[img]["approval_id"] == "media-" + MA.record()["id"]
    assert rows[vid]["approval_id"] == "media-" + MA.record()["id"]


def test_production_disk_copy_uses_shipped_verified_higgsfield_rows(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True, verified=[])
    stale = tmp_path / "ai_activation" / "pricing.json"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_bytes(L._pricing_path().read_bytes())
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(stale))
    F.write_activation(tmp_path, monkeypatch)
    monkeypatch.setattr(M, "configured", lambda: True)
    assert L.price_problem(FLARE, "job") is None and L.price_problem(VIDEO, "job") is None
    with L.binding(tenant="owner", member="owner", ad="ad-disk"):
        rid = L.reserve("image", 0.10, provider="higgsfield", model=FLARE, unit="job")
    assert L._state()[rid]["approval_id"] == L.OWNER_HF_APPROVAL


def test_activated_owner_render_needs_verified_prices_then_uses_the_owner_allowance(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True, verified=[])
    monkeypatch.setattr(M, "configured", lambda: True)
    assert L.activation()["state"] == "ACTIVE"
    with L.binding(tenant="owner", member="owner", ad="ad-own-blocked"), pytest.raises(L.LedgerHeld) as blocked:
        L.reserve("image", 0.10, provider="higgsfield", model=FLARE, unit="job")
    assert blocked.value.code == "pricing_unverified"
    F.write_pricing(tmp_path, monkeypatch)   # verified copy, including the Higgsfield rows
    F.write_activation(tmp_path, monkeypatch)
    with L.binding(tenant="owner", member="owner", ad="ad-own"):
        rid = L.reserve("image", 0.10, provider="higgsfield", model=FLARE, unit="job")
    assert L._state()[rid]["approval_id"] == L.OWNER_HF_APPROVAL
    with L.binding(tenant="owner", member="owner", ad="ad-own-v"):
        vid = L.reserve("video", 0.357, provider="higgsfield", model=VIDEO, unit="job")
    assert L._state()[vid]["approval_id"] == L.OWNER_HF_APPROVAL


def test_member_submit_routes_to_approved_endpoints_without_vendor_leak(ledger, monkeypatch):
    from operator_ai import credits as cr
    from operator_ai.live import net
    from operator_ai import usage as um

    monkeypatch.setattr(M, "_hdr", lambda extra=None: {"Authorization": "Key fake:fake", **(extra or {})})
    monkeypatch.setattr(cr, "reserve_action", lambda *a, **k: "h-route")
    monkeypatch.setattr(cr, "release", lambda *a, **k: None)
    monkeypatch.setattr(um, "_check_limit", lambda *a, **k: None)
    monkeypatch.setattr(um, "record", lambda *a, **k: None)
    sent = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: sent.append((m, u, k.get("json"))) or SimpleNamespace(json=lambda: {"request_id": "req-route"}))
    with L.binding(tenant="tR", member="tR", ad="ad-route-i"):
        M.submit("image", {"variant": "flare", "resolution": "2k", "aspect_ratio": "1:1", "quality": "high"}, "an ad", "idem-i",
                 credit=("media_render", 1), purpose="image")
    with L.binding(tenant="tR", member="tR", ad="ad-route-v"):
        M.submit("video", {"mode": "std", "duration": 5, "aspect_ratio": "9:16", "sound": "off"}, "an ad", "idem-v",
                 credit=("media_render", 1), purpose="video")
    assert sent[0][1].endswith("/marketing-studio/image/flare")
    assert sent[1][1].endswith("/kling-video/v3.0/std/text-to-video")
    public = json.dumps([cj.FRIENDLY, cj.MEMBER_BLOCKED, MA.usage("tR")])
    assert not VENDOR.search(public)


def test_member_job_cards_never_name_the_renderer(monkeypatch, tmp_path):
    monkeypatch.setattr(cj.C, "ROOT", tmp_path)
    monkeypatch.setattr(cj.C, "FILES", tmp_path / "files")
    store = {}
    monkeypatch.setattr(cj, "_load", lambda: store)
    monkeypatch.setattr(cj, "_save", lambda d: None)
    monkeypatch.setattr(cj, "_view", lambda: store)
    monkeypatch.setattr(cj, "run", lambda jid: None)
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tP")
    monkeypatch.setattr(MA, "can_start", lambda t: (True, None))
    monkeypatch.setattr(M, "configured", lambda: True)
    image = cj.start("image", "1:1", "my offer", user="boss", fallback=True, pro=True)
    video = cj.start("video", "9:16", "my offer", user="boss", fallback=True, pro=True)
    blob = json.dumps([cj.public(store[image["id"]]), cj.public(store[video["id"]])])
    assert store[image["id"]]["route"] == "member_pro" and store[video["id"]]["route"] == "member_pro"
    assert not VENDOR.search(blob)


def test_presenter_ugc_reserves_the_verified_sound_on_price(ledger, monkeypatch):
    row = MA.model_row(PRES, "ugc")
    assert row and row["params"] == {"mode": "std", "duration": 5, "sound": "on"}
    assert MA.estimate(PRES) == pytest.approx(0.5355)
    with L.binding(tenant="tU", member="tU", ad="ad-ugc1"):
        rid = L.reserve("ugc", 0.5355, provider="higgsfield", model=PRES, unit="job")
    assert L._state()[rid]["approval_id"] == "media-" + MA.record()["id"]
    with L.binding(tenant="tU", member="tU", ad="ad-ugc-hi"), pytest.raises(L.LedgerOverCap) as over:
        L.reserve("ugc", 1.70, provider="higgsfield", model=PRES, unit="job")
    assert over.value.code == "over_call_max"


def test_presenter_submit_uses_std_speech_endpoint_without_vendor_leak(ledger, monkeypatch):
    from operator_ai import credits as cr
    from operator_ai.live import net
    from operator_ai import usage as um

    monkeypatch.setattr(M, "_hdr", lambda extra=None: {"Authorization": "Key fake:fake", **(extra or {})})
    monkeypatch.setattr(cr, "reserve_action", lambda *a, **k: "h-ugc")
    monkeypatch.setattr(cr, "release", lambda *a, **k: None)
    monkeypatch.setattr(um, "_check_limit", lambda *a, **k: None)
    monkeypatch.setattr(um, "record", lambda *a, **k: None)
    # Submit now verifies the account quote before spending. Keep the
    # offline test isolated and exercise the exact speech configuration.
    def estimate(method, url, **kwargs):
        assert method == "POST" and url.endswith("/estimate" + tariff.PATH)
        assert kwargs["json"]["sound"] == "on" and kwargs["json"]["duration"] == 5
        return SimpleNamespace(status_code=200, json=lambda: {"USD": "0.5355"})
    monkeypatch.setattr(hf, "_http", estimate)
    sent = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: sent.append((m, u, k.get("json"))) or SimpleNamespace(json=lambda: {"request_id": "req-ugc"}))
    with L.binding(tenant="tU", member="tU", ad="ad-ugc-sub"):
        sub = M.submit("video", {"mode": "std", "duration": 5, "aspect_ratio": "9:16", "sound": "on"},
                       "A fictional presenter says hello", "idem-ugc", credit=("media_render", 1),
                       purpose="ugc", ledger_model=PRES)
    assert sent[0][1].endswith("/kling-video/v3.0/std/text-to-video")
    assert sent[0][2]["sound"] == "on" and sent[0][2]["duration"] == 5
    assert sub["_cost"] == pytest.approx(0.5355)
    assert L._state()[next(iter(L._state()))]["model"] == PRES


def test_owner_presenter_uses_verified_ugc_price_when_ledger_is_active(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True)
    monkeypatch.setattr(M, "configured", lambda: True)
    with L.binding(tenant="owner", member="owner", ad="ad-own-ugc"):
        rid = L.reserve("ugc", 0.5355, provider="higgsfield", model=PRES, unit="job")
    assert L._state()[rid]["approval_id"] == L.OWNER_HF_APPROVAL


def test_presenter_job_card_never_names_the_renderer(monkeypatch, tmp_path):
    store = {}
    monkeypatch.setattr(cj.C, "ROOT", tmp_path)
    monkeypatch.setattr(cj, "_load", lambda: store)
    monkeypatch.setattr(cj, "_save", lambda d: store.update(d))
    monkeypatch.setattr(cj, "_view", lambda: store)
    monkeypatch.setattr(cj, "run", lambda jid: None)
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tU")
    monkeypatch.setattr(cj, "presenter_consent", lambda tid=None: {"at": "x"})
    monkeypatch.setattr(MA, "can_start", lambda t: (True, None))
    monkeypatch.setattr(M, "configured", lambda: True)
    monkeypatch.setattr(cj, "_platform_owner_view", lambda: False)
    job = cj.start_presenter("Book a free call to see if the plan fits you", "friendly", user="boss")
    public = cj.public(store[job["id"]])
    blob = json.dumps(public)
    assert public["kind"] == "presenter" and public["ai_generated"] is True
    assert store[job["id"]]["route"] == "member_pro"
    assert not VENDOR.search(blob) and "Higgsfield" not in blob and "Kling" not in blob
