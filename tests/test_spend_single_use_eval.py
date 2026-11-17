"""One-shot eval approval (CLAUDE_PROMPT_P4.md step 1): a record bound to the verified pricing table, a hard $0.80 total, ONE run,
expiring 48 h after it is written. Offline only: fake key, temp data dir, temp pricing copy (tests/_spend_fixture.py); nothing is sent."""
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

from operator_ai import ai_ledger as L
from operator_ai import config, llm
from tests import _spend_fixture as F

ROOT = Path(__file__).resolve().parents[1]
PURPOSE, TENANT, MEMBER = "eval-visual", "owner", "eval-visual"


def _iso(t): return t.isoformat(timespec="seconds")


def _approvals(per_call=0.80):
    m = config.LLM_MODEL
    return [{"id": "eval1-T-eval-visual", "tenant": TENANT, "member": MEMBER, "purpose": PURPOSE, "provider": "xai", "model": m,
             "max_cost_usd": per_call, "max_total_usd": 0.80},
            {"id": "eval1-T-probe", "tenant": TENANT, "member": MEMBER, "purpose": "probe", "provider": "xai", "model": m,
             "max_cost_usd": 0.01, "max_total_usd": 0.01}]


def _record(tmp_path, monkeypatch, per_call=0.80, **over):
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    kw = dict(approved_at=_iso(now), expires_at=_iso(now + dt.timedelta(hours=48)), max_total_usd=0.80, single_use_run=True, cap_usd=5.0)
    kw.update(over)
    return F.write_activation(tmp_path, monkeypatch, approvals=_approvals(per_call), **kw)


@pytest.fixture
def eval_ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    F.verified_supplier(monkeypatch)
    _record(tmp_path, monkeypatch)
    assert L.activation()["state"] == "ACTIVE", L.activation()["reasons"]
    return tmp_path


def _spend(run, est, actual=None, purpose=PURPOSE):
    with L.binding(purpose=purpose, tenant=TENANT, member=MEMBER, run=run):
        rid = L.reserve("chat", est)   # llm passes 'chat'/'vision'; the eval binding's purpose wins
    if actual is not None: L.commit(rid, actual)
    return rid


# ---------------------------------------------------------------- $0.80 hard total
def test_spend_above_080_is_refused(eval_ledger):
    _spend("run-A", 0.50, 0.50)
    _spend("run-A", 0.29, 0.29)
    with pytest.raises(L.LedgerOverCap) as ei:
        _spend("run-A", 0.02)
    assert ei.value.code in ("over_record_total", "over_approval")
    # one single call above the total is refused before anything is reserved
    with pytest.raises(L.LedgerOverCap):
        _spend("run-A", 0.81)
    s = L.summary()
    assert abs(s["committed_usd"] - 0.79) < 1e-9 and s["reserved_usd"] == 0


def test_record_total_counts_every_approval_in_the_record(eval_ledger):
    """The probe approval has its own $0.01, but the record's $0.80 bounds the eval + probe together."""
    _spend("run-A", 0.01, 0.01, purpose="probe")
    _spend("run-A", 0.78, 0.78)
    with pytest.raises(L.LedgerOverCap) as ei:
        _spend("run-A", 0.02)
    assert ei.value.code == "over_record_total", ei.value.reason
    assert "0.80" in ei.value.reason


def test_open_and_unknown_reservations_count_against_the_total(eval_ledger):
    rid = _spend("run-A", 0.60)
    L.unknown(rid, "timeout after send")
    with pytest.raises(L.LedgerOverCap):
        _spend("run-A", 0.25)


# ---------------------------------------------------------------- single use
def test_second_run_is_refused(eval_ledger):
    _spend("run-A", 0.10, 0.08)
    with pytest.raises(L.LedgerHeld) as ei:
        _spend("run-B", 0.01)
    assert ei.value.code == "single_use_spent" and "run-A" in ei.value.reason
    assert L.block_reason(purpose=PURPOSE, tenant=TENANT, member=MEMBER, run="run-B") is not None
    _spend("run-A", 0.10, 0.10)   # the run that holds the approval may continue up to the total
    assert L.block_reason(purpose=PURPOSE, tenant=TENANT, member=MEMBER, run="run-A") is None


def test_an_open_reservation_of_another_run_also_blocks(eval_ledger):
    _spend("run-A", 0.10)   # in flight, not settled
    with pytest.raises(L.LedgerHeld, match="single-use"):
        _spend("run-B", 0.01)


def test_a_run_whose_calls_were_all_released_never_spent(eval_ledger):
    rid = _spend("run-A", 0.10)
    L.release(rid, "HTTP 429: rejected before processing, not billed")
    _spend("run-B", 0.10, 0.10)


def test_a_call_without_a_run_id_is_refused(eval_ledger):
    with L.binding(purpose=PURPOSE, tenant=TENANT, member=MEMBER):
        with pytest.raises(L.LedgerHeld) as ei:
            L.reserve("chat", 0.01)
    assert ei.value.code == "no_run"


def test_member_chat_stays_closed(eval_ledger):
    with pytest.raises(L.LedgerHeld) as ei:
        L.reserve("chat", 0.01, tenant="t-123", member="someone")
    assert ei.value.code == "no_approval"


# ---------------------------------------------------------------- expiry
def test_expired_record_is_refused(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    F.verified_supplier(monkeypatch)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    _record(tmp_path, monkeypatch, approved_at=_iso(now - dt.timedelta(hours=49)), expires_at=_iso(now - dt.timedelta(hours=1)))
    act = L.activation()
    assert act["state"] == "HELD" and any("expired" in r for r in act["reasons"]), act["reasons"]
    with pytest.raises(L.LedgerHeld) as ei:
        _spend("run-A", 0.01)
    assert ei.value.code == "not_activated" and "expired" in ei.value.reason


def test_expiry_is_checked_at_call_time(eval_ledger, monkeypatch):
    real = L._limit_problems
    monkeypatch.setattr(L, "_limit_problems", lambda rec, now=None: real(rec, dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=49)))
    with pytest.raises(L.LedgerHeld, match="expired"):
        _spend("run-A", 0.01)


@pytest.mark.parametrize("over,needle", [
    ({"expires_at": "not-a-time"}, "not an ISO-8601"),
    ({"expires_at": None}, "must carry expires_at"),
    ({"approved_at": None}, "must carry approved_at"),
    ({"single_use_run": "yes"}, "must be true"),
    ({"max_total_usd": 6.0}, "exceeds the record's cap_usd"),
])
def test_malformed_limits_hold(tmp_path, monkeypatch, over, needle):
    F.setup(tmp_path, monkeypatch, activate=False)
    _record(tmp_path, monkeypatch, **over)
    act = L.activation()
    assert act["state"] == "HELD" and any(needle in r for r in act["reasons"]), act["reasons"]


def test_single_use_record_cannot_outlive_48h(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    _record(tmp_path, monkeypatch, approved_at=_iso(now), expires_at=_iso(now + dt.timedelta(hours=72)))
    act = L.activation()
    assert act["state"] == "HELD" and any("at most 48 h" in r for r in act["reasons"]), act["reasons"]


# ---------------------------------------------------------------- pricing binding
def test_changed_pricing_table_invalidates_it(eval_ledger):
    p = Path(os.environ["OPERATOR_AI_PRICING_FILE"])
    p.write_bytes(p.read_bytes() + b"\n")   # any byte change, even whitespace
    act = L.activation()
    assert act["state"] == "HELD" and any(r.startswith("pricing_sha256") for r in act["reasons"]), act["reasons"]
    with pytest.raises(L.LedgerHeld) as ei:
        _spend("run-A", 0.01)
    assert ei.value.code == "not_activated"


# ---------------------------------------------------------------- scripts/ai_activate.py --single-use
def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def test_ai_activate_single_use_writes_a_bound_one_shot_record(tmp_path, monkeypatch, capsys):
    data = F.setup(tmp_path, monkeypatch, activate=False)
    F.verified_supplier(monkeypatch)
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(tmp_path / "pricing.test.json"))   # restored by monkeypatch afterwards
    monkeypatch.setenv("OPERATOR_AI_LEDGER_ACTIVATION", str(tmp_path / "none.json"))
    monkeypatch.delenv("OPERATOR_VISION_MODEL", raising=False)
    act_mod = _load(ROOT / "scripts" / "ai_activate.py", "ai_activate_t")
    with pytest.raises(SystemExit, match="explicit --cap"):
        act_mod.main(["--approver", "Junior", "--single-use"])
    rc = act_mod.main(["--approver", "Junior", "--single-use", "--cap", "0.80", "--expires-hours", "48"])
    out = capsys.readouterr().out
    assert rc == 0, out
    rec = json.loads((data / "ai_activation" / "activation.json").read_text(encoding="utf-8"))
    shipped = L.PRICING_FILE.read_bytes()
    assert rec["pricing_sha256"] == hashlib.sha256(shipped).hexdigest(), "must bind the SHIPPED verified table, byte for byte"
    assert (data / "ai_activation" / "pricing.json").read_bytes() == shipped
    assert rec["pricing_version"] == json.loads(shipped)["version"]
    assert rec["max_total_usd"] == 0.80 and rec["single_use_run"] is True and rec["cap_usd"] <= 5.0
    t0, t1 = dt.datetime.fromisoformat(rec["approved_at"]), dt.datetime.fromisoformat(rec["expires_at"])
    assert t1 - t0 == dt.timedelta(hours=48)
    assert {a["purpose"] for a in rec["approvals"]} == {"eval-visual", "probe"}
    assert all(a["member"] == "eval-visual" and a["tenant"] == "owner" for a in rec["approvals"])
    assert "run_visual_eval.py --run" in out and "dry run: ACTIVE" in out
    # the record it wrote spends for one run only
    _spend("visual-1", 0.20, 0.20)
    with pytest.raises(L.LedgerHeld, match="single-use"):
        _spend("visual-2", 0.01)
    # writing again keeps the previous record as a backup instead of silently dropping it
    act_mod.main(["--approver", "Junior", "--single-use", "--cap", "0.80"])
    assert list((data / "ai_activation").glob("activation.*.bak.json"))


def test_ai_activate_refuses_too_long_expiry_and_app_purposes(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(tmp_path / "pricing.test.json"))
    monkeypatch.setenv("OPERATOR_AI_LEDGER_ACTIVATION", str(tmp_path / "none.json"))
    act_mod = _load(ROOT / "scripts" / "ai_activate.py", "ai_activate_t2")
    with pytest.raises(SystemExit, match="expires-hours"):
        act_mod.main(["--approver", "J", "--single-use", "--cap", "0.80", "--expires-hours", "72"])
    with pytest.raises(SystemExit, match="--purpose"):
        act_mod.main(["--approver", "J", "--single-use", "--cap", "0.80", "--purpose", "chat"])


# ---------------------------------------------------------------- the visual eval binds itself and refuses up front
def test_visual_eval_refuses_a_second_run_before_any_call(eval_ledger, monkeypatch, tmp_path):
    ve = _load(ROOT / "evals" / "visual" / "run_visual_eval.py", "run_visual_eval_t")
    assert (ve.EVAL_PURPOSE, ve.EVAL_TENANT, ve.EVAL_MEMBER) == (PURPOSE, TENANT, MEMBER)
    assert ve.preflight("visual-1") is None
    _spend("visual-1", 0.20, 0.20)
    called = []
    monkeypatch.setattr(ve, "_run", lambda *a, **k: called.append(1) or {"rows": [], "bars": {}})
    res = ve.run("Junior", str(tmp_path / "out.json"), run_id="visual-2")
    assert res["refused"].startswith("AI spend blocked") and "single-use" in res["refused"] and not called
