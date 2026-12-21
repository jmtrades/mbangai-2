"""Real tenant wallets for the two read paths used on every Settings visit."""
import time
import pytest

from operator_ai import credits, credit_lots, db
from tests.test_holds_settle import ws  # noqa: F401


def test_reads_never_take_a_write_lock_and_match_the_wallet(ws, monkeypatch):
    credits.grant(23.5)
    initial = credits.balance()
    hold = credits.reserve_action("image", 1, job_id="DEMO-graphic")
    assert hold
    reserved = db.q("SELECT amount FROM credit_holds WHERE id=?", (hold,), one=True)["amount"]
    before = credits._wallet()
    with monkeypatch.context() as patch:
        patch.setattr(credit_lots, "txn", lambda: pytest.fail("display opened a write transaction"))
        patch.setattr(credits, "_STATE_CACHE", {})
        assert credits.state() == ""
        for _ in range(3):
            assert credits.limit_balance()["balance"] == initial["balance"]
            statement = credits.balance()
            assert statement["balance"] == initial["balance"]
            assert statement["reserved"] == reserved > 0
            assert statement["available"] == initial["available"] - reserved
        assert db.q("SELECT * FROM credit_wallet WHERE id=1", one=True) == before
    assert credits.release(hold) == reserved
    assert credits.balance()["reserved"] == 0
    assert credit_lots.verify_ledger()["ok"]


def test_settings_settles_an_expired_lot_once(ws):
    before = credits.limit_balance()["balance"]
    credits.grant(11)
    assert credits.limit_balance()["balance"] == before + 11
    db.x("UPDATE credit_lots SET expires_at=? WHERE remaining=11", (time.time() - 1,))
    for _ in range(2):
        assert credits.limit_balance()["balance"] == before
    assert len(db.q("SELECT id FROM credit_ledger WHERE kind='expire' AND amount=-11")) == 1
    assert credit_lots.verify_ledger()["ok"]


def test_read_after_expired_hold_releases_it_once(ws):
    initial = credits.balance()
    hold = credits.reserve_action("image", 1, job_id="DEMO-stalled")
    db.x("UPDATE credit_holds SET ts=? WHERE id=?", (time.time() - credits.HOLD_TTL - 1, hold))
    assert credits.limit_balance()["balance"] == initial["balance"]
    assert credits.balance()["available"] == initial["available"]
    assert db.q("SELECT status FROM credit_holds WHERE id=?", (hold,), one=True)["status"] == "released"
    assert credits.release(hold) == 0
    assert credit_lots.verify_ledger()["ok"]


@pytest.mark.parametrize("column", ["allowance_left", "topup_left"])
def test_display_repairs_disagreement_with_lots(ws, column):
    initial = credits.limit_balance()
    db.x(f"UPDATE credit_wallet SET {column}={column}+25000")
    assert credits.limit_balance() == initial
    assert credit_lots.verify_ledger()["ok"]


def test_due_cycle_uses_normal_renewal(ws):
    old = credits.balance()
    db.x("UPDATE credit_wallet SET cycle_end=?, sub_id=NULL", (time.time() - 10,))
    current = credits.balance()
    assert current["cycle_start"] > old["cycle_start"]
    assert current["cycle_end"] > time.time()
    assert credits.balance()["cycle_start"] == current["cycle_start"]
    assert credit_lots.verify_ledger()["ok"]


def test_read_does_not_block_on_another_workers_uncommitted_change(ws, monkeypatch):
    current = credits.limit_balance()
    independent = db.conn()
    try:
        independent.execute("BEGIN IMMEDIATE")
        independent.execute("UPDATE credit_wallet SET allowance_left=0")
        monkeypatch.setattr(credit_lots, "txn", lambda: pytest.fail("display tried to acquire the other worker's lock"))
        assert credits.limit_balance() == current
    finally:
        independent.rollback()
        independent.close()


def test_banner_distinguishes_reserved_credits_from_spendable_ones(ws, monkeypatch):
    hold = credits.reserve_action("image", 1, job_id="DEMO-portrait")
    monkeypatch.setattr(credits, "_STATE_CACHE", {})
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    credits.grant(-credits.balance()["available"])
    assert credits.limit_balance()["balance"] > 0
    assert credits.state() == "out"
    assert credits.release(hold) > 0
    assert credits.state() == "low"
    assert credit_lots.verify_ledger()["ok"]
