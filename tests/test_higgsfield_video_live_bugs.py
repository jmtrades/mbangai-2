"""Live Higgsfield video bugs: image-to-video spend binding, sanitized failure logs, Kling 3.0 payload."""
import json
import logging
import re

import pytest

from operator_ai import ai_ledger as L
from operator_ai import creative_jobs as cj
from operator_ai import media_approval as MA
from operator_ai import media_providers as M
from tests import _spend_fixture as F

STD_T2V = "higgsfield:/kling-video/v3.0/std/text-to-video"
STD_I2V = "higgsfield:/kling-video/v3.0/std/image-to-video"
PRO_I2V = "higgsfield:/kling-video/v3.0/pro/image-to-video"
K4_I2V = "higgsfield:/kling-video/v3.0/4k/image-to-video"
PRES_I2V = STD_I2V + "#presenter"
VENDOR = re.compile(r"Higgsfield|Kling|Claude|GPT|Grok|Anthropic|OpenAI|xAI|GHL|Jeremy Haynes", re.I)
SECRET = "kid123:ksecret999"


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    return tmp_path


def _res(tenant, ad, model, purpose="video", est=0.357, member=None):
    with L.binding(tenant=tenant, member=member or tenant, ad=ad):
        return L.reserve(purpose, est, provider="higgsfield", model=model, unit="job")


def test_member_video_approval_covers_std_image_to_video_and_presenter(ledger):
    rid = _res("tI2v", "ad-i2v", STD_I2V, est=0.357)
    assert L._state()[rid]["approval_id"] == "media-" + MA.record()["id"]
    rid2 = _res("tI2v", "ad-i2v-p", PRES_I2V, purpose="ugc", est=0.5355)
    assert L._state()[rid2]["approval_id"] == "media-" + MA.record()["id"]
    with pytest.raises(L.LedgerHeld):
        _res("tI2v", "ad-4k", K4_I2V, est=0.3)
    with pytest.raises(L.LedgerHeld):
        _res("tI2v", "ad-pro", PRO_I2V, est=0.3)
    with pytest.raises(L.LedgerOverCap) as over:
        _res("tI2v", "ad-hi", STD_I2V, est=1.20)
    assert over.value.code == "over_call_max"


def test_owner_approval_covers_image_to_video_modes_without_opening_other_models(ledger, monkeypatch):
    monkeypatch.setattr(M, "configured", lambda: True)
    for model, est in ((STD_T2V, 0.357), (STD_I2V, 0.357), (PRO_I2V, 0.36), (K4_I2V, 0.40),
                       (PRES_I2V, 0.5355)):
        purpose = "ugc" if model.endswith("#presenter") else "video"
        rid = _res("owner", f"ad-{model[-12:]}", model, purpose=purpose, est=est, member="owner")
        assert L._state()[rid]["approval_id"] == L.OWNER_HF_APPROVAL
    with pytest.raises(L.LedgerHeld) as blocked:
        _res("owner", "ad-other", "higgsfield:/kling-video/v3.0-turbo/image-to-video", est=0.3, member="owner")
    assert blocked.value.code in ("no_approval", "not_activated", "pricing_missing", "pricing_unverified")
    with pytest.raises(L.LedgerOverCap) as cap:
        _res("owner", "ad-over", STD_I2V, est=5, member="owner")
    assert cap.value.code == "over_call_max"


def test_kling_payload_matches_official_schema():
    path, body = M.body_for("video", {
        "mode": "std", "duration": 15, "aspect_ratio": "9:16", "sound": "on", "multi_shots": True,
    }, "A ceramic bowl turning in window light")
    assert path.endswith("/kling-video/v3.0/std/text-to-video")
    assert body["duration"] == 15 and type(body["duration"]) is int
    assert body["aspect_ratio"] == "9:16" and body["sound"] == "on" and body["multi_shots"] is True
    assert "image_url" not in body
    i2v_path, i2v = M.body_for("video", {
        "mode": "std", "duration": "15", "aspect_ratio": "9:16", "sound": "on", "multi_shots": True,
        "image_url": "https://cdn.example.com/character.jpg",
    }, "The same presenter turns toward camera")
    assert i2v_path.endswith("/kling-video/v3.0/std/image-to-video")
    assert i2v["image_url"] == "https://cdn.example.com/character.jpg"
    assert i2v["duration"] == 15 and type(i2v["duration"]) is int
    assert "aspect_ratio" not in i2v
    assert i2v["sound"] == "on" and i2v["multi_shots"] is True
    pro_path, _ = M.body_for("video", {
        "mode": "pro", "duration": 10, "aspect_ratio": "9:16", "sound": "on",
        "image_url": "https://cdn.example.com/character.jpg",
    }, "pro i2v")
    k4_path, _ = M.body_for("video", {
        "mode": "4k", "duration": 5, "aspect_ratio": "9:16", "sound": "off",
        "image_url": "https://cdn.example.com/character.jpg",
    }, "4k i2v")
    assert pro_path.endswith("/pro/image-to-video") and k4_path.endswith("/4k/image-to-video")


def test_failed_status_logs_sanitized_upstream_reason_without_member_leak(monkeypatch, tmp_path, caplog):
    from operator_ai.live import net
    import httpx

    monkeypatch.setenv("HIGGSFIELD_API_KEY", "kid:ksecret")
    F.setup(tmp_path, monkeypatch)
    F.verified_supplier(monkeypatch)
    monkeypatch.setattr(cj, "_SLEEP", lambda s: None)
    monkeypatch.setattr(net, "_SLEEP", lambda s: None)
    cj.C.FILES.mkdir(parents=True, exist_ok=True)
    if cj.JOBS.exists():
        cj.JOBS.unlink()

    def handler(req):
        if req.method == "POST":
            return httpx.Response(200, json={"status": "queued", "request_id": "req-fail-1",
                                             "status_url": "https://api.higgsfield.ai/requests/req-fail-1/status"})
        if "/requests/" in str(req.url):
            return httpx.Response(200, json={
                "status": "failed",
                "request_id": "req-fail-1",
                "error": f"Generation failed Authorization: Key {SECRET}",
                "message": "upstream renderer rejected the clip",
                "detail": "quota",
                "failure_reason": "provider_error",
                "code": "hf_failed",
            })
        raise AssertionError("unexpected network call " + str(req.url))

    net.set_transport(httpx.MockTransport(handler))
    caplog.set_level(logging.WARNING)
    job = cj.start("video", "9:16", "a ceramic bowl on a wooden table", sync=True)
    net.set_transport(None)
    logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "creative upstream" in logs or "creative fallback" in logs
    assert "Generation failed" in logs or "status=failed" in logs
    assert "ksecret999" not in logs and SECRET not in logs
    public = json.dumps(cj.public(cj.get(job["id"]) or job))
    member = " ".join(str(job.get(k) or "") for k in ("status", "stage", "message", "error"))
    assert job["status"] == "failed"
    assert not VENDOR.search(member) and not VENDOR.search(public)
    assert "ksecret999" not in member and SECRET not in public
    assert "Higgsfield" not in (job.get("message") or "")
