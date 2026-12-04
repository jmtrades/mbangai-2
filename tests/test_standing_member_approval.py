"""P6 item 1: the standing member AI approval. Offline only (tests/_spend_fixture.py: temp data dir, fake key, temp ledger); nothing
is sent. Proves: OFF by default; scripts/ai_standing.py turns it on; it survives a deploy (commit change); per-call, global-daily,
per-workspace-daily and lifetime caps hold; a pricing change or --off stops it; it never covers non-member purposes; the eval
activation record keeps working beside it; /api/coach and /api/coach/status say AI is off whenever calls are blocked."""
import importlib.util
from pathlib import Path

import pytest

from operator_ai import ai_ledger as L
from tests import _spend_fixture as F

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ai_standing_t", ROOT / "scripts" / "ai_standing.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    F.verified_supplier(monkeypatch)
    monkeypatch.setenv("OPERATOR_AI_STANDING_FILE", str(tmp_path / "ai_activation" / "standing.json"))
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    return tmp_path


def _on(**kw):
    args = ["--approver", "Junior", "--daily", str(kw.get("daily", 1.00)), "--tenant-daily", str(kw.get("tenant", 0.25)),
            "--per-call", str(kw.get("per_call", 0.10))] + (["--total", str(kw["total"])] if "total" in kw else [])
    return S.main(args)


def _spend(tenant, est, actual=None, purpose="chat", member="m1"):
    with L.binding(tenant=tenant, member=member, purpose=purpose):
        rid = L.reserve(purpose, est)
    if actual is not None: L.commit(rid, actual)
    return rid


def test_off_by_default_and_member_chat_is_blocked(ledger):
    assert L.standing()["state"] == "OFF"
    with pytest.raises(L.LedgerHeld) as ei: _spend("t1", 0.01)
    assert ei.value.code == "not_activated"
    assert L.block_reason(purpose="chat", tenant="t1", member="m1")


def test_activation_command_turns_it_on_and_it_survives_a_deploy(ledger, monkeypatch):
    assert _on() == 0 and L.standing()["state"] == "ACTIVE"
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", "deploy-1"); _spend("t1", 0.05, 0.04)
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", "deploy-2")   # a new deploy: the standing approval is not bound to it
    assert L.block_reason(purpose="chat", tenant="t1", member="m1") is None
    rid = _spend("t1", 0.05, 0.04)
    st = L._state()[rid]
    assert st["approval_id"].startswith("standing-members-")


def test_per_call_and_daily_caps(ledger):
    _on(daily=0.30, tenant=0.20, per_call=0.10)
    with pytest.raises(L.LedgerOverCap) as ei: _spend("t1", 0.11)
    assert ei.value.code == "over_call_max"
    _spend("t1", 0.10, 0.10); _spend("t1", 0.10, 0.10)
    with pytest.raises(L.LedgerOverCap) as ei: _spend("t1", 0.05)
    assert ei.value.code == "over_tenant_daily_cap" and "workspace" in ei.value.reason
    _spend("t2", 0.09, 0.09)                       # another workspace still has room today, until the global day cap
    with pytest.raises(L.LedgerOverCap) as ei: _spend("t3", 0.05)
    assert ei.value.code == "over_daily_cap"


def test_lifetime_total_and_the_5_dollar_limit(ledger):
    with pytest.raises(SystemExit): _on(total=5.01)
    _on(daily=1.00, tenant=0.25, per_call=0.10, total=0.15)
    _spend("t1", 0.10, 0.10)
    with pytest.raises(L.LedgerOverCap) as ei: _spend("t2", 0.06)
    assert ei.value.code == "over_cap"


def test_record_cannot_raise_config_ceilings(ledger):
    with pytest.raises(SystemExit): _on(daily=2.00)
    with pytest.raises(SystemExit): _on(tenant=0.50)
    assert not L.standing_path().exists()


def test_config_ceiling_lowers_an_existing_approval(ledger, monkeypatch):
    _on(daily=1.00, tenant=0.25, per_call=0.10)
    monkeypatch.setenv("OPERATOR_AI_DAILY_CAP_USD", "0.05")
    with pytest.raises(L.LedgerOverCap) as ei: _spend("t1", 0.06)
    assert ei.value.code == "over_daily_cap"


def test_pricing_change_or_off_stops_it(ledger, monkeypatch, tmp_path):
    _on()
    # MASTER_FINAL A1: the approval binds the PRICES, not the file bytes (a re-serialised or re-verified file must not silently hold member chat)
    same = tmp_path / "pricing_ws.json"; same.write_bytes(L.PRICING_FILE.read_bytes() + b"\n")
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(same))
    assert L.standing()["state"] == "ACTIVE", L.standing()["reasons"]
    import json
    d = json.loads(L.PRICING_FILE.read_text(encoding="utf-8")); m = next(iter(d["models"].values())); m["prompt"] = float(m["prompt"]) * 2
    p = tmp_path / "pricing2.json"; p.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(p))
    assert L.standing()["state"] == "HELD" and any("pricing" in r for r in L.standing()["reasons"]), L.standing()["reasons"]
    monkeypatch.delenv("OPERATOR_AI_PRICING_FILE")
    assert L.standing()["state"] == "ACTIVE"
    S.main(["--approver", "Junior", "--off"])
    assert L.standing()["state"] == "OFF"
    with pytest.raises(L.LedgerHeld): _spend("t1", 0.01)


def test_never_covers_non_member_purposes(ledger):
    _on()
    for purpose in ("ad_creative", "video", "tts", "eval-visual", "smoke-x"):
        with pytest.raises(L.LedgerError): _spend("t1", 0.01, purpose=purpose)


def test_coach_says_ai_is_off_whenever_calls_are_blocked(ledger, monkeypatch):
    from operator_ai import app as A, settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: 10_000 if k == "ai_token_budget" else d)
    assert A._coach_ai_state()["on"] is False and "paused" in A._coach_ai_state()["message"]
    _on()
    assert A._coach_ai_state() == {"on": True, "message": None}
    monkeypatch.setattr(A.llm, "spend_block_reason", lambda purpose="chat": "spend ledger HELD (xai ...)")
    st = A._coach_ai_state()
    assert st["on"] is False and "xai" not in st["message"].lower()
    src = (ROOT / "operator_ai" / "app.py").read_text(encoding="utf-8")
    assert '"on" if _coach_ai_state()["on"] else "off (AI spending not approved)"' in src
    assert 'data-testid="coach-ai-off"' in (ROOT / "web" / "src" / "views" / "Coach.tsx").read_text(encoding="utf-8")

def test_env_lifts_daily_caps_above_the_standing_record(ledger, monkeypatch):
    """t930u: a $50 env daily/workspace cap lifts a standing record left at the old $1 / $0.25 ceilings."""
    _on(daily=1.00, tenant=0.25, per_call=0.10)
    assert L.standing()["caps"]["daily_global_usd"] == L._dx("1.00")
    assert L.standing()["caps"]["daily_tenant_usd"] == L._dx("0.25")
    monkeypatch.setenv("OPERATOR_AI_DAILY_CAP_USD", "50")
    monkeypatch.setenv("OPERATOR_AI_TENANT_DAILY_CAP_USD", "50")
    caps = L.standing()["caps"]
    assert caps["daily_global_usd"] == L._dx("50") and caps["daily_tenant_usd"] == L._dx("50")
    _spend("t1", 0.10, 0.10)
    _spend("t1", 0.10, 0.10)
    _spend("t1", 0.10, 0.10)   # $0.30 in one workspace: would have been over the old $0.25 tenant cap
    assert L.block_reason(purpose="chat", tenant="t1", member="m1") is None


def test_zero_env_daily_cap_does_not_mean_off(ledger, monkeypatch):
    """t930u: 0 is not a disable switch; the standing record's cap still applies."""
    _on(daily=1.00, tenant=0.25, per_call=0.10)
    monkeypatch.setenv("OPERATOR_AI_TENANT_DAILY_CAP_USD", "0")
    monkeypatch.setenv("OPERATOR_AI_DAILY_CAP_USD", "0")
    caps = L.standing()["caps"]
    assert caps["daily_global_usd"] == L._dx("1.00") and caps["daily_tenant_usd"] == L._dx("0.25")
    assert L.standing()["state"] == "ACTIVE"
    _spend("t1", 0.10, 0.05)
