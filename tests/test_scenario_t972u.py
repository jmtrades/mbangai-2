"""t972u scenario hunt: regression tests for the bugs the generated-scenario harnesses (qa/scenario_t972u/) found."""
from operator_ai import mbang, agent


def test_bare_everything_is_not_a_whole_cycle_build():
    # "approve everything" / "explain everything you can do" started four paid builds (icp, offer, outreach, ads)
    for t in ("approve everything", "explain everything you can do", "delete everything", "show me everything", "what's everything you've built",
              "Approve everything please", "list everything", "tell me everything about my plan"):
        assert mbang.route_rules(t)[1] != "everything", t
        calls = (agent.plan_rules(t, 0, False) or {}).get("calls") or []
        assert sum(1 for c in calls if c.get("tool") == "build") <= 1, (t, calls)


def test_build_everything_still_orders_the_whole_cycle():
    for t in ("build everything", "Build everything for my client Acme Dental", "set up my whole business from scratch", "do everything for my launch",
              "build me everything i need", "I need everything to launch my offer"):
        assert mbang.route_rules(t)[1] == "everything", t


def test_release_into_an_expired_lot_does_not_break_the_wallet(monkeypatch):
    # ledger fuzz: reserve from a lot, the lot expires, the hold is released (credits go back to the expired lot), and the next wallet
    # read tried to write a second 'expire' row with the same entry id -> IntegrityError on every wallet read from then on.
    import time, uuid
    from operator_ai import tenancy, db, credits, credit_lots as L
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"t972u{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Expiry Co (TEST)", "client", owner_username="boss972", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        w = credits._wallet(); now = time.time()
        with L.txn() as c: lot = L.grant(c, "topup", 100, now + 5, L.entry_id(t, "soon", uuid.uuid4().hex))
        credits.set_plan("free")
        with L.txn() as c: c.execute("UPDATE credit_lots SET remaining=0 WHERE lot_id<>?", (lot,)); L.refresh_cache(c)   # only the short lot is left
        hid = credits.reserve(next(iter(credits.config().get("rates") or {"answer": 1})), 1)
        assert hid
        credits._wallet(now + 10)                       # the lot expires while the hold is open
        assert credits.release(hid) > 0                 # credits go back to the expired lot
        credits._wallet(now + 11)                       # used to raise sqlite3.IntegrityError (UNIQUE credit_ledger.entry_id)
        credits._wallet(now + 12)
        assert db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE lot_id=?", (lot,), one=True)["s"] == 0
        assert len(db.q("SELECT 1 FROM credit_ledger WHERE kind='expire' AND lot_id=?", (lot,)) or []) == 2
