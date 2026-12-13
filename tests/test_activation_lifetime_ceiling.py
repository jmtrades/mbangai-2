"""Activation-path spend ceiling.

TOTAL_CAP_USD stays $40 when OPERATOR_AI_STANDING_LIFETIME_USD is unset. A higher owner value
(70, 500) is the ceiling the gate actually enforces, including after $40 is already committed.
"unlimited" / "none" and OPERATOR_AI_SPEND_CAP_DISABLED=1 turn that ceiling off.
"""
import importlib.util
import time
from pathlib import Path

import pytest

from operator_ai import ai_ledger as L
from operator_ai import config, llm
from tests import _spend_fixture as F

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """Own data dir + verified-in-test pricing copy + an initialised ledger, but NO activation record yet."""
    F.setup(tmp_path, monkeypatch, activate=False)
    monkeypatch.setattr(llm, "_ST", {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0})
    return tmp_path


def _clear(monkeypatch):
    monkeypatch.delenv("OPERATOR_AI_STANDING_LIFETIME_USD", raising=False)
    monkeypatch.delenv("OPERATOR_AI_SPEND_CAP_DISABLED", raising=False)


def _approvals():
    m = config.LLM_MODEL
    return [
        {"id": "apr-chat", "tenant": "*", "member": "*", "purpose": "chat", "provider": "xai",
         "model": m, "max_cost_usd": 40.0, "max_total_usd": 40.0},
        {"id": "apr-probe", "tenant": "*", "member": "*", "purpose": "probe", "provider": "xai",
         "model": m, "max_cost_usd": 1.0, "max_total_usd": 40.0},
    ]


def _fill_forty(monkeypatch):
    F.verified_supplier(monkeypatch)
    rid = L.reserve("chat", 40.0, tenant="owner", member="owner")
    L.commit(rid, 40.0, {"prompt_tokens": 1, "completion_tokens": 1})
    assert L.summary()["committed_usd"] == 40.0


class _Resp:
    status_code = 200
    text = "ok"

    def json(self):
        return {"usage": {"prompt_tokens": 10, "completion_tokens": 4},
                "choices": [{"message": {"content": "ok"}}]}


def _llm_call(monkeypatch):
    """One real llm.chat path (estimate, reserve, fake HTTP, commit). No network."""
    F.llm_reachable(monkeypatch)
    F.verified_supplier(monkeypatch)
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: _Resp())
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    text, _dt = llm.chat("sys", "hi", max_tokens=16)
    assert text == "ok"


def test_unset_env_keeps_the_40_dollar_activation_ceiling(fresh, monkeypatch):
    _clear(monkeypatch)
    assert L.TOTAL_CAP_USD == 40.0
    assert L.activation_cap_ceiling() == L._dx("40")
    assert L.spend_cap_disabled() is False
    F.write_activation(fresh, monkeypatch, approvals=_approvals(), cap_usd=55.0)
    assert L.activation()["state"] == "HELD" and any("cap_usd" in r for r in L.activation()["reasons"])
    F.write_activation(fresh, monkeypatch, approvals=_approvals(), cap_usd=40.0)
    assert L.activation()["state"] == "ACTIVE" and L.activation()["cap_usd"] == 40.0
    _fill_forty(monkeypatch)
    assert L.summary()["remaining_usd"] == 0.0
    with pytest.raises(L.LedgerOverCap, match=r"of 40\.00"):
        L.reserve("probe", 0.0026, tenant="owner", member="owner")


@pytest.mark.parametrize("amount", ["70", "500"])
def test_higher_lifetime_env_lets_an_llm_call_through_after_40_committed(fresh, monkeypatch, amount):
    _clear(monkeypatch)
    monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", amount)
    assert float(L.activation_cap_ceiling()) == float(amount)
    F.write_activation(fresh, monkeypatch, approvals=_approvals(), cap_usd=float(amount) + 10)
    assert L.activation()["state"] == "HELD" and any("cap_usd" in r for r in L.activation()["reasons"])
    F.write_activation(fresh, monkeypatch, approvals=_approvals(), cap_usd=40.0)
    assert L.activation()["state"] == "ACTIVE"
    assert L.activation()["cap_usd"] == float(amount)
    assert L.summary()["cap_usd"] == float(amount)
    _fill_forty(monkeypatch)
    assert L.summary()["remaining_usd"] == float(amount) - 40
    _llm_call(monkeypatch)
    assert L.summary()["committed_usd"] > 40


@pytest.mark.parametrize("how", ["unlimited", "none", "flag"])
def test_disabling_the_ceiling_is_not_clamped_to_40(fresh, monkeypatch, how):
    _clear(monkeypatch)
    if how == "flag":
        monkeypatch.setenv("OPERATOR_AI_SPEND_CAP_DISABLED", "1")
    else:
        monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", how)
        assert L.standing_max_total() == 5.00   # standing's typo guard is unchanged
    assert L.activation_cap_ceiling() is None and L.spend_cap_disabled() is True
    F.write_activation(fresh, monkeypatch, approvals=_approvals(), cap_usd=80.0)
    assert L.activation()["state"] == "ACTIVE"
    assert L.activation()["cap_usd"] > 40
    _fill_forty(monkeypatch)
    rid = L.reserve("probe", 0.0026, tenant="owner", member="owner")
    assert rid
    L.release(rid, "test")


def test_invalid_lifetime_env_does_not_raise_the_40_ceiling(fresh, monkeypatch):
    for bad in ("nonsense", "99999", "0", "-1"):
        monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", bad)
        assert L.activation_cap_ceiling() == L._dx("40"), bad
        assert L.env_lifetime() is None
    F.write_activation(fresh, monkeypatch, approvals=_approvals(), cap_usd=55.0)
    assert L.activation()["state"] == "HELD"


def test_single_use_record_keeps_its_own_total_when_the_env_is_higher(fresh, monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", "70")
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    aps = [{"id": "apr-eval", "tenant": "owner", "member": "eval-visual", "purpose": "eval-visual",
            "provider": "xai", "model": config.LLM_MODEL, "max_cost_usd": 0.25, "max_total_usd": 0.80}]
    F.write_activation(
        fresh, monkeypatch, approvals=aps, cap_usd=5.0,
        approved_at=now.isoformat(timespec="seconds"),
        expires_at=(now + dt.timedelta(hours=24)).isoformat(timespec="seconds"),
        max_total_usd=0.80, single_use_run=True)
    assert L.activation()["state"] == "ACTIVE"
    assert L.activation()["cap_usd"] == 5.0
    assert L._activation_approval_total("0.80", True) == L._dx("0.80")


def test_activate_script_writes_cap_70_when_the_env_is_70(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", "70")
    for k in ("OPERATOR_AI_LEDGER_ACTIVATION", "OPERATOR_AI_PRICING_FILE", "OPERATOR_AI_CANDIDATE_COMMIT"):
        monkeypatch.delenv(k, raising=False)
    spec = importlib.util.spec_from_file_location("ai_activate_ceiling", ROOT / "scripts" / "ai_activate.py")
    s = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s)
    assert s.MAX_CAP == 70.0
    lid = L.init_ledger()["ledger_id"]
    with pytest.raises(SystemExit):
        s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--cap", "71", "--candidate", "t"])
    assert s.main(["--approver", "TEST", "--price-verified-by", "TEST", "--cap", "70", "--candidate", "t",
                   "--expect-ledger", lid]) == 0
    assert L.activation()["state"] == "ACTIVE" and L.summary()["cap_usd"] == 70.0
