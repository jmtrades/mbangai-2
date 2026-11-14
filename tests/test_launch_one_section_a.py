"""Launch ONE: A-3 portal closed, A-5 guardrail check needs a login + headers on 3xx/4xx, A-13 member channel wording,
A-14 coach runs per workspace (3rd -> 429 + Retry-After)."""
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from operator_ai import app as A, api_v3 as V3, tenancy
from tests.test_phase1b_footage import env, T, OWNER   # noqa: F401


@pytest.fixture
def c(): return TestClient(A.app)


def test_portal_closed_for_members(env, monkeypatch):
    from operator_ai import api_credits as AC
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    class Rq: headers = {"host": "127.0.0.1"}
    assert tenancy.is_client()
    with pytest.raises(HTTPException) as e: AC.billing_portal(Rq(), {"username": "boss"})
    assert e.value.status_code == 403 and "open soon" in e.value.detail


def test_guardrail_check_needs_login_and_errors_carry_headers(c):
    assert c.post("/api/guardrail/check", json={"text": "hello"}).status_code in (401, 403)
    for r in (c.get("/no-such-page-xyz", headers={"accept": "text/html"}), c.get("/app", follow_redirects=False),
              c.get("/pricing", headers={"host": "mbang-ai.onrender.com"}, follow_redirects=False)):
        assert r.status_code >= 300
        for h in ("content-security-policy", "x-frame-options", "referrer-policy", "permissions-policy"): assert h in r.headers, (r.status_code, h)


def test_member_channel_wording():
    out = V3._member_channels({"whatsapp": {"transport": "not_connected", "go_live": "needs a WhatsApp Cloud API number + token, the live_whatsapp_enabled switch", "reasons": ["x"]},
                               "sms": {"transport": "not_connected", "go_live": "needs an SMS provider"}, "voice": {"provider": "not_connected", "go_live": "needs a voice provider"},
                               "telegram": {"transport": "live", "go_live": "needs a Telegram bot token"}})
    assert out["whatsapp"]["go_live"] == "Not connected yet. Connect WhatsApp in Settings → Connections." and out["whatsapp"]["reasons"] == [out["whatsapp"]["go_live"]]
    assert out["sms"]["go_live"] == "Coming soon." and out["voice"]["coming_soon"] and out["telegram"]["go_live"] == ""
    blob = " ".join(str(v) for r in out.values() for v in r.values())   # values only (keys like "provider" are fine)
    for bad in ("live_", "switch", "Cloud API", "token", "provider"): assert bad not in blob, bad


def test_third_coach_run_on_one_workspace_is_429(monkeypatch):
    monkeypatch.setattr(A, "COACH_PER_WS", 2)
    a, b = A._coach_slot(), A._coach_slot()
    with pytest.raises(HTTPException) as e: A._coach_slot()
    assert e.value.status_code == 429 and e.value.headers["Retry-After"] == "5" and e.value.detail == A.COACH_BUSY
    a(); a()   # idempotent: one release frees one slot only
    rel = A._coach_slot()
    with pytest.raises(HTTPException): A._coach_slot()
    b(); rel()


def test_webinar_card_defaults_every_nested_optional():
    import pathlib
    s = (pathlib.Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "WebinarRunCard.tsx").read_text(encoding="utf-8")
    body = s[s.index("function safeWebinar"):s.index("export function WebinarRunCard")]
    for k in ("qa:", "hard_fails", "fixes", "stats:", "todo:", "log:", "slides:", "modes:", "event:", "pages:"): assert k in body, k
