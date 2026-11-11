"""Viktor parity (c): allowance rollover is an owner switch, OFF by default; when on, one month of rollover, FIFO, top-ups never expire."""
from operator_ai import tenancy, db, usage, credits
from tests.test_api_exec import app  # noqa: F401
from tests.test_credits import owner, clean_cfg  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

import pytest

@pytest.fixture(autouse=True)
def _billing_v1(monkeypatch):
    """These tests cover the v1 (cost-plus) credits path that production keeps until billing_v2_enabled is set on the box."""
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")

def test_rollover_off_by_default_and_one_month_fifo_when_on(app, boss):
    assert credits.config()["rollover_months"] == 0
    c, tid = owner(app)
    with tenancy.use(tid):
        usage.record("media_render", 100); credits.grant(50, "owner-edge", "TEST goodwill")      # 600 spent of 5000
        w = credits._wallet(); credits._wallet(w["cycle_end"] + 5)
        b = credits.balance(); assert b["allowance_left"] == 5000 and b["topup_left"] == 50          # default: nothing rolls, top-ups stay
    assert boss.post("/api/owner/credits/config", json={"rollover_months": 5}).status_code == 400
    assert boss.post("/api/owner/credits/config", json={"rollover_months": 1}).status_code == 200
    c2, tid2 = owner(app)
    with tenancy.use(tid2):
        usage.record("media_render", 100)                                  # 4400 left of 5000
        w = credits._wallet(); credits._wallet(w["cycle_end"] + 5)
        b = credits.balance(); assert b["allowance_left"] == 9400               # 5000 fresh + 4400 rolled
        assert db.q("SELECT 1 FROM credit_ledger WHERE kind='rollover'", one=True)
        usage.record("media_render", 100)                                  # 600 spent: comes out of the rolled credits first
        w = credits._wallet(); credits._wallet(w["cycle_end"] + 5)
        b = credits.balance(); assert b["allowance_left"] == 10000              # 5000 fresh + 5000 rolled; 3800 old rolled expired
        e = db.q("SELECT amount FROM credit_ledger WHERE kind='expire' ORDER BY id DESC LIMIT 1", one=True)
        assert round(-e["amount"]) == 3800
