"""Credits under real concurrency: 6 separate PROCESSES x 4 threads hit one workspace at once. Prepaid reserve never overdraws,
post-paid debit never goes below zero, and a replayed top-up webhook credits exactly once. DEMO test workspace; no network."""
import json, os, sqlite3, subprocess, sys, time
import pytest
from operator_ai import tenancy, db, credits
from tests.test_api_exec import app, owner  # noqa: F401

WORKER = r'''
import sys, threading
from operator_ai import tenancy, credits, usage
tid, mode = sys.argv[1], sys.argv[2]; t = tenancy.get(tid); go = threading.Barrier(4)
def th():
    with tenancy.use(t):
        go.wait()
        for _ in range(4):
            try:
                if mode == "reserve": credits.commit(credits.reserve("media_render", 1, "cc"))
                elif mode == "debit": credits.debit("tokens", 1000, "cc")
                else: credits.fulfil("cc-order")
            except usage.OutOfCredits: pass
ts = [threading.Thread(target=th) for _ in range(4)]; [x.start() for x in ts]; [x.join() for x in ts]
'''

@pytest.fixture(autouse=True)
def _billing_v1(monkeypatch):
    """These tests cover the v1 (cost-plus) credits path that production keeps until billing_v2_enabled is set on the box."""
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")


def _run(tid, mode):
    env = dict(os.environ, PYTHONPATH=os.getcwd())
    ps = [subprocess.Popen([sys.executable, "-c", WORKER, tid, mode], env=env) for _ in range(6)]
    assert all(p.wait(120) == 0 for p in ps)

def test_no_double_spend_no_negative_idempotent_topup(app):
    c, tid = owner(app)
    with tenancy.use(tid): credits.balance(); p = str(db.path())
    def setw(a, t):
        k = sqlite3.connect(p); k.execute("UPDATE credit_wallet SET allowance_left=?, topup_left=?", (a, t)); k.commit(); k.close()
    def left():
        k = sqlite3.connect(p); r = k.execute("SELECT allowance_left + topup_left FROM credit_wallet").fetchone()[0]; k.close(); return r
    setw(100, 0); _run(tid, "reserve"); assert abs(left() - (100 - 6 * 16)) < 1e-9      # 96 attempts at 6 each; only 16 fit
    setw(10, 0); _run(tid, "debit"); assert abs(left()) < 1e-9                           # clamped at zero, never negative
    k = sqlite3.connect(p)
    k.execute("INSERT INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,session_id,username,created) "
              "VALUES('cc-order','pack_1k',1000,1500,'gbp','test','open','','x',?)", (time.time(),)); k.commit(); k.close()
    setw(0, 0); _run(tid, "fulfil"); assert abs(left() - 1000) < 1e-9                    # 96 replays, credited once
    k = sqlite3.connect(p); assert k.execute("SELECT COUNT(*) FROM credit_ledger WHERE ref='cc-order'").fetchone()[0] == 1; k.close()
