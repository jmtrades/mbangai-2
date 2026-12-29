"""Billing v2 B2: one append-only ledger with lots. Spend order, expiry at boundaries, 50% rollover once (monthly and annual),
idempotent replay of every write, verify_ledger catches tampering, and nothing in the code base UPDATEs/DELETEs credit_ledger.
DEMO client workspaces; no network, no Stripe."""
import pathlib, re, time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, price_book

PW = "correct-horse-battery-1"
DAY = 86400


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"lv{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Ledger Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        yield t


def _lots():
    return {r["lot_id"]: dict(r) for r in db.q("SELECT * FROM credit_lots") or []}


def _grant(source, amount, expires_at, now=None):
    with L.txn() as c: return L.grant(c, source, amount, expires_at, L.entry_id("t", source, amount, expires_at, uuid.uuid4().hex), now=now)


def test_new_wallet_is_free_plan_with_an_allowance_lot(ws):
    w = credits._wallet()
    assert w["plan"] == "free" and w["allowance_left"] == 30_000 and w["topup_left"] == 0
    lot = list(_lots().values()); assert len(lot) == 1 and lot[0]["source"] == "allowance" and lot[0]["expires_at"] == w["cycle_end"]
    assert L.verify_ledger()["ok"]


def test_spend_order_rollover_then_allowance_then_oldest_topup(ws):
    w = credits._wallet(); now = time.time()
    roll = _grant("rollover", 100, w["cycle_end"]); late = _grant("topup", 300, now + 300 * DAY); early = _grant("topup", 200, now + 30 * DAY)
    credits.debit("media_render", 1)                  # warm-up: legacy kind outside an action = fallback price, from the rollover lot
    first = credits.cost("media_render", 1); assert _lots()[roll]["remaining"] == 100 - first
    with L.txn() as c: r = L.consume(c, 100 - first + 30_000 + 150, "spend-1")
    lots = _lots()
    assert lots[roll]["remaining"] == 0 and lots[early]["remaining"] == 50 and lots[late]["remaining"] == 300
    assert [x[0] for x in r["parts"]][0] == roll and r["parts"][-1][0] == early
    assert all(x["remaining"] == 0 for x in lots.values() if x["source"] == "allowance")
    assert L.verify_ledger()["ok"]


def test_lot_expiry_at_the_boundary(ws):
    credits._wallet(); now = time.time(); lid = _grant("topup", 250, now + 10 * DAY)
    credits._wallet(now + 10 * DAY - 1); assert _lots()[lid]["remaining"] == 250
    credits._wallet(now + 10 * DAY); assert _lots()[lid]["remaining"] == 0
    assert db.q("SELECT 1 FROM credit_ledger WHERE kind='expire' AND lot_id=? AND amount=-250", (lid,), one=True)
    assert L.verify_ledger()["ok"]


def test_rollover_capped_at_50_pct_and_only_once(ws):
    credits.set_plan("starter")                                        # 12,000 a month
    w = credits._wallet(); credits.debit("media_render", 1)            # spend a little; ~11,9xx unused this cycle
    end1 = w["cycle_end"]; w2 = credits._wallet(end1 + 5)
    roll = [x for x in _lots().values() if x["source"] == "rollover" and x["remaining"] > 0]
    assert len(roll) == 1 and roll[0]["granted"] == 6000 and roll[0]["expires_at"] == w2["cycle_end"]   # 50% of 12,000, not of the unused
    assert w2["allowance_left"] == 6000 + 12000
    w3 = credits._wallet(w2["cycle_end"] + 5)                          # next cycle: last cycle's rollover expires, it never rolls again
    rolls = sorted((x for x in _lots().values() if x["source"] == "rollover"), key=lambda x: x["created"])
    assert rolls[0]["remaining"] == 0 and rolls[-1]["granted"] == 6000 and w3["allowance_left"] == 6000 + 12000
    assert L.verify_ledger()["ok"]


def test_free_plan_never_rolls_over(ws):
    w = credits._wallet(); w2 = credits._wallet(w["cycle_end"] + 5)
    assert not [x for x in _lots().values() if x["source"] == "rollover"] and w2["allowance_left"] == 30_000


def test_annual_plan_accumulates_monthly_then_caps_at_renewal(ws):
    credits.set_plan("starter"); credits._wallet(); now = time.time()
    start = now - 60; end = start + 365 * DAY
    inv = {"id": "in_test_annual_1", "customer": "cus_test", "lines": {"data": [{"period": {"start": start, "end": end}}]}}
    with db.use(db.DB): pass
    r = credits._v2_renew(inv, "sub_test_annual", "starter", start, end)
    assert r["annual"] and credits._wallet()["interval"] == "y"
    w = credits._wallet(now + 65 * DAY)                                 # two more monthly grants, nothing expired yet
    live = [x for x in _lots().values() if x["source"] == "allowance" and x["remaining"] > 0]
    assert len(live) == 3 and all(x["expires_at"] == end for x in live) and w["allowance_left"] == 36000
    inv2 = {"id": "in_test_annual_2", "customer": "cus_test", "lines": {"data": [{"period": {"start": end, "end": end + 365 * DAY}}]}}
    credits._v2_renew(inv2, "sub_test_annual", "starter", end, end + 365 * DAY)
    roll = [x for x in _lots().values() if x["source"] == "rollover" and x["remaining"] > 0]
    assert len(roll) == 1 and roll[0]["granted"] == 6000                # 50% of ONE month's allowance, once, at the annual renewal
    assert L.verify_ledger()["ok"]


def test_every_write_is_idempotent_on_replay(ws):
    credits._wallet(); now = time.time()
    with L.txn() as c:
        a = L.grant(c, "comp", 40, now + DAY, "same-grant"); b = L.grant(c, "comp", 40, now + DAY, "same-grant")
        r1 = L.consume(c, 30, "same-debit"); r2 = L.consume(c, 30, "same-debit")
        L.restore(c, r1["parts"], "same-restore"); L.restore(c, r1["parts"], "same-restore")
    assert a == b and r2["duplicate"] and r2["taken"] == r1["taken"] == 30
    assert db.q("SELECT COUNT(*) n FROM credit_ledger WHERE entry_id IN ('same-grant','same-debit','same-restore')", one=True)["n"] == 3
    oid = "co_" + uuid.uuid4().hex[:8]
    db.x("INSERT INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,username,created) VALUES(?,?,?,?,?,?,?,?,?)",
         (oid, "pack_1k", 1000, 1900, "usd", "setup", "created", "boss", now))
    credits.fulfil(oid); credits.fulfil(oid)
    assert len([x for x in _lots().values() if x["order_id"] == oid]) == 1
    assert L.verify_ledger()["ok"]


def test_holds_reserve_release_and_commit_keep_the_invariant(ws):
    credits.set_plan("growth"); credits._wallet()
    h = credits.reserve_action("video_4k", 5, job_id="job-1"); assert credits.reserve_action("video_4k", 5, job_id="job-1") == h   # same job: same hold
    assert credits._wallet()["allowance_left"] == 40000 - 2250
    assert credits.release(h) == 2250 and credits._wallet()["allowance_left"] == 40000
    h2 = credits.reserve_action("video_4k", 5, job_id="job-2"); assert credits.commit(h2) == 2250 and credits.commit(h2) == 0
    assert credits._wallet()["allowance_left"] == 40000 - 2250 and L.verify_ledger()["ok"]


def test_verify_ledger_detects_tampering(ws):
    credits._wallet(); credits.debit("media_render", 1); assert L.verify_ledger()["ok"]
    lid = next(iter(_lots())); db.x("UPDATE credit_lots SET remaining=remaining+5 WHERE lot_id=?", (lid,))
    v = L.verify_ledger(); assert not v["ok"] and v["lots"] - v["ledger"] == 5


def test_nothing_updates_or_deletes_the_ledger():
    root = pathlib.Path(__file__).resolve().parent.parent
    bad = []
    for p in list((root / "operator_ai").rglob("*.py")) + list((root / "scripts").rglob("*.py")):
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"(UPDATE|DELETE\s+FROM)\s+credit_ledger\b", line, re.I): bad.append(f"{p.name}:{i}")
    assert not bad, f"credit_ledger is append-only: {bad}"
