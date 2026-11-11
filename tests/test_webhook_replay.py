"""Billing v2 test plan item 2: a fixed set of TEST events applied once, five times each, and in shuffled orders ends in the same final
state (wallet, live lots, ledger total, collected revenue). Plus item 7: audit rows, queue items and logs carry no secret-looking strings.
DEMO client workspaces; setup mode (no Stripe key); no network."""
import hashlib, json, random, re, sqlite3, time, uuid
from pathlib import Path
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, config

PW = "correct-horse-battery-1"
DAY = 86400
T0 = 1_900_000_000


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", raising=False)
    with db.use(db.DB): db.init()


def _events(tid, order):
    sub = {"id": f"sub_rp_{tid}", "customer": f"cus_rp_{tid}", "status": "active", "metadata": {"tenant": tid, "plan": "growth"},
           "items": {"data": [{"current_period_start": T0, "current_period_end": T0 + 30 * DAY}]}}
    inv = {"id": f"in_rp_{tid}", "customer": f"cus_rp_{tid}", "subscription": f"sub_rp_{tid}", "amount_paid": 29700, "tax": 0, "currency": "usd",
           "metadata": {"tenant": tid, "plan": "growth"}, "subscription_details": {"metadata": {"tenant": tid, "plan": "growth"}},
           "lines": {"data": [{"period": {"start": T0, "end": T0 + 30 * DAY}, "price": {"id": "price_x"}}]}}
    cs = {"id": f"cs_rp_{tid}", "payment_status": "paid", "payment_intent": f"pi_rp_{tid}", "amount_total": 1900, "currency": "usd",
          "metadata": {"credit_order": order, "tenant": tid}}
    ev = lambda n, typ, obj: {"id": f"evt_rp_{n}_{tid}", "type": typ, "created": T0 + n, "data": {"object": obj}}
    return [ev(1, "customer.subscription.created", sub), ev(2, "invoice.paid", inv), ev(3, "checkout.session.completed", cs),
            ev(4, "customer.subscription.updated", {**sub, "metadata": {"tenant": tid, "plan": "growth"}})]


def _state(tid):
    with tenancy.use(tenancy.get(tid)):
        w = db.q("SELECT plan, allowance_left, topup_left, billing_state, frozen, sub_id FROM credit_wallet WHERE id=1", one=True)
        # live lots and the ledger total are order-independent; the ledger history (which rows) legitimately depends on arrival order
        lots = sorted((l["source"], round(l["remaining"], 4)) for l in db.q("SELECT * FROM credit_lots WHERE remaining>0.00001"))
        led = round(db.q("SELECT COALESCE(SUM(amount),0) s FROM credit_ledger", one=True)["s"], 4)
        assert L.verify_ledger()["ok"]
        assert w["allowance_left"] == 40000 and w["topup_left"] == 1000, dict(w)   # no rollover bonus on the first invoice
    with db.use(db.DB):
        rev = sorted((r["kind"], r["net_minor"]) for r in db.q("SELECT kind, net_minor FROM billing_revenue WHERE tenant=?", (tid,)))
    blob = json.dumps({"w": {k: w[k] for k in ("plan", "allowance_left", "topup_left", "billing_state", "frozen")}, "lots": lots, "led": led, "rev": rev},
                      sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def _run(events_for, times=1, shuffle_seed=None):
    tid = f"rp{uuid.uuid4().hex[:8]}"
    tenancy.provision(tid, "Replay Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(tenancy.get(tid)):
        order = credits.checkout("pack_1k", "boss", "https://x.test")["order"]
    evs = events_for(tid, order) * times
    if shuffle_seed is not None: random.Random(shuffle_seed).shuffle(evs)
    for e in evs: credits.on_stripe_event(json.loads(json.dumps(e)))
    return _state(tid)


def test_once_five_times_and_shuffled_give_the_same_final_state():
    once = _run(_events)
    assert _run(_events, times=5) == once
    for seed in (1, 2, 3, 7, 11):
        assert _run(_events, times=2, shuffle_seed=seed) == once, seed


SECRET = re.compile(r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{8,}|whsec_[A-Za-z0-9]{8,}|pk_live_[A-Za-z0-9]{8,}|Bearer\s+sk_|\bKey [A-Za-z0-9]{16,}")


def test_no_secrets_in_audit_queue_or_logs():
    """Scans the platform DB, every workspace DB the suite created, and the log files under DATA_DIR."""
    hits = []
    dbs = [Path(db.DB)] + [tenancy.db_path(t) for t in (tenancy.reg_exec("SELECT * FROM tenants", ()) or [])]
    for p in dbs:
        if not Path(p).exists(): continue
        try:
            c = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
            for tbl, cols in (("audit", "action, target, detail"), ("queue", "subject, body, meta")):
                try:
                    for row in c.execute(f"SELECT {cols} FROM {tbl}"):
                        s = " ".join(str(x) for x in row)
                        if SECRET.search(s): hits.append((str(p), tbl, SECRET.search(s).group(0)[:12] + "..."))
                except sqlite3.Error:
                    pass
            c.close()
        except sqlite3.Error:
            pass
    for f in Path(config.DATA_DIR).rglob("*.log"):
        try:
            if SECRET.search(f.read_text(encoding="utf-8", errors="ignore")): hits.append((str(f), "log", "match"))
        except OSError:
            pass
    assert not hits, hits[:10]
