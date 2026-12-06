"""Billing v2 B2: one append-only credit ledger with lots (per workspace database).

- credit_ledger is the source of truth. Rows are only ever INSERTed (no UPDATE/DELETE anywhere; tests/test_ledger_v2.py greps the code
  base for it). Corrections are new rows. Every row carries an entry_id (UNIQUE): a duplicate write is a no-op returning the original.
- credit_lots holds every grant (allowance, rollover, topup, welcome, comp, promo, overdraft) with what's left and when it expires.
  Every debit consumes lots in spend order inside ONE SQLite IMMEDIATE transaction (safe across threads and processes):
      rollover -> allowance -> top-up-like lots (topup, welcome, comp, promo) by oldest expiry first.
  A lot's remaining is bookkeeping (UPDATE on credit_lots is fine); the ledger row for each movement is the record.
- credit_wallet stays as a cached balance (allowance_left = rollover + allowance lots, topup_left = everything else), refreshed from
  the lots in the same transaction as every movement.
- Invariant (verify_ledger): wallet cache == sum of lot remaining == sum of v2 ledger amounts (rows with price_book_version set;
  rows written by the v1 path before migration are history only). No lot below zero except the overdraft lot.
"""
import contextlib, hashlib, json, secrets, time
from . import db

ALLOWANCE_SOURCES = ("rollover", "allowance")
SOURCES = ("allowance", "rollover", "topup", "welcome", "comp", "promo", "overdraft", "launch")   # launch: L-41 owner grant
_PRIORITY = {"rollover": 0, "allowance": 1, "launch": 1.5, "welcome": 2, "comp": 2, "promo": 2, "topup": 2, "overdraft": 9}
_ready = set()


def init():
    p = str(db.path())
    if p in _ready: return
    db.x("""CREATE TABLE IF NOT EXISTS credit_lots(lot_id TEXT PRIMARY KEY, source TEXT, granted REAL, remaining REAL, expires_at REAL,
            order_id TEXT, created REAL, cycle_start REAL)""")
    for col in ("entry_id TEXT", "lot_id TEXT", "price_book_version TEXT", "action TEXT", "hold_id TEXT", "provider_cost_usd REAL",
                "stripe_object TEXT", "tenant_id TEXT", "actor TEXT", "reason TEXT"):
        try: db.x(f"ALTER TABLE credit_ledger ADD COLUMN {col}")
        except Exception: pass
    for col in ("parts TEXT", "action TEXT", "job_id TEXT", "est_qty REAL", "settled REAL", "provider_cost_usd REAL"):
        try: db.x(f"ALTER TABLE credit_holds ADD COLUMN {col}")
        except Exception: pass
    for col in ("interval TEXT", "term_end REAL", "billing_state TEXT", "price_book_version TEXT", "sub_id TEXT", "sub_status TEXT",
                "sub_customer TEXT", "frozen INTEGER DEFAULT 0"):
        try: db.x(f"ALTER TABLE credit_wallet ADD COLUMN {col}")
        except Exception: pass
    db.x("CREATE UNIQUE INDEX IF NOT EXISTS credit_ledger_entry ON credit_ledger(entry_id)")
    db.x("CREATE INDEX IF NOT EXISTS credit_lots_open ON credit_lots(remaining, expires_at)")
    _ready.add(p)


def entry_id(*parts):
    """Deterministic idempotency key, e.g. entry_id(tenant, action, job_id, step)."""
    return "e_" + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]


@contextlib.contextmanager
def txn():
    """One IMMEDIATE transaction on a fresh connection (the pattern credits.debit/reserve use)."""
    with db._lock:
        c = db.conn(); c.isolation_level = None
        try:
            c.execute("BEGIN IMMEDIATE"); yield c; c.execute("COMMIT")
        except BaseException:
            try: c.execute("ROLLBACK")
            except Exception: pass
            raise
        finally: c.close()


def _version():
    from . import price_book
    return price_book.current()["version"]


def _tenant():
    from . import tenancy
    return (tenancy.current() or {}).get("id") or "owner"


def _user():
    from . import usage
    return usage.user()


def _dup(c, eid):
    if not eid: return None
    r = c.execute("SELECT amount, kind, lot_id FROM credit_ledger WHERE entry_id=?", (eid,)).fetchone()
    return dict(r) if r else None


def _row(c, eid, kind, amount, lot, *, bucket=None, ref="", detail="", action=None, hold_id=None, provider_cost_usd=None,
         stripe_object=None, actor=None, reason="", now=None):
    src = lot["source"] if lot else ""
    c.execute("INSERT INTO credit_ledger(ts,kind,amount,bucket,username,ref,detail,entry_id,lot_id,price_book_version,action,hold_id,"
              "provider_cost_usd,stripe_object,tenant_id,actor,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (now or time.time(), kind, round(float(amount), 4), bucket or ("allowance" if src in ALLOWANCE_SOURCES else "topup"),
               _user(), str(ref)[:120], str(detail)[:200], eid, lot["lot_id"] if lot else None, _version(), action, hold_id,
               provider_cost_usd, stripe_object, _tenant(), actor or _user(), str(reason)[:200]))


def refresh_cache(c, now=None):
    """Wallet cache = sums of ALL lots (an expired lot is zeroed by expire_lots, which every wallet read runs first)."""
    now = now or time.time()
    r = c.execute("SELECT COALESCE(SUM(CASE WHEN source IN ('rollover','allowance') THEN remaining END),0) a, "
                  "COALESCE(SUM(CASE WHEN source NOT IN ('rollover','allowance') THEN remaining END),0) t FROM credit_lots").fetchone()
    c.execute("UPDATE credit_wallet SET allowance_left=?, topup_left=?, updated=? WHERE id=1", (round(r["a"], 4), round(r["t"], 4), now))


def grant(c, source, amount, expires_at, eid, *, kind="grant", reason="", order_id=None, actor=None, stripe_object=None, now=None,
          cycle_start=None):
    """New lot + its ledger row (+amount). Idempotent on eid. Returns the lot id (or the original one on a duplicate)."""
    if source not in SOURCES: raise ValueError(f"unknown lot source {source}")
    d = _dup(c, eid)
    if d: return d["lot_id"]
    now = now or time.time(); lot = {"lot_id": "lot_" + secrets.token_hex(8), "source": source}
    c.execute("INSERT INTO credit_lots(lot_id,source,granted,remaining,expires_at,order_id,created,cycle_start) VALUES(?,?,?,?,?,?,?,?)",
              (lot["lot_id"], source, round(float(amount), 4), round(float(amount), 4), expires_at, order_id, now, cycle_start))
    _row(c, eid, kind, amount, lot, ref=order_id or source, detail=reason, actor=actor, stripe_object=stripe_object, reason=reason, now=now)
    refresh_cache(c, now); return lot["lot_id"]


def _open_lots(c, now, sources=None):
    rows = [dict(r) for r in c.execute("SELECT * FROM credit_lots WHERE remaining>0.00001 AND (expires_at IS NULL OR expires_at>?)", (now,)).fetchall()]
    if sources: rows = [r for r in rows if r["source"] in sources]
    rows.sort(key=lambda r: (_PRIORITY.get(r["source"], 5), r["expires_at"] or 9e18, r["created"]))
    return rows


def available(c, now=None):
    return round(sum(r["remaining"] for r in _open_lots(c, now or time.time())), 4)


def consume(c, amount, eid, *, kind="debit", cap=False, action=None, hold_id=None, detail="", provider_cost_usd=None, now=None,
            sources=None, reason=""):
    """Take `amount` from the lots in spend order: one ledger row per lot touched (entry ids eid, eid#1, ...). cap=True takes what's
    there (post-paid metering never goes below zero); cap=False takes nothing and returns None when the balance is short.
    Returns {"taken", "parts": [[lot_id, amount], ...], "duplicate"}."""
    now = now or time.time()
    d = _dup(c, eid)
    if d:
        rows = c.execute("SELECT lot_id, amount FROM credit_ledger WHERE entry_id=? OR entry_id LIKE ?", (eid, eid + "#%")).fetchall()
        return {"taken": round(-sum(r["amount"] for r in rows), 4), "parts": [[r["lot_id"], -r["amount"]] for r in rows], "duplicate": True}
    amount = round(float(amount), 4); lots = _open_lots(c, now, sources); have = sum(l["remaining"] for l in lots)
    if amount <= 0: return {"taken": 0.0, "parts": [], "duplicate": False}
    owed = c.execute("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE source='overdraft' AND remaining<0").fetchone()["s"]
    if have + owed < amount - 1e-9 and not cap: return None          # an open overdraft (refund after spend) pauses paid actions
    if cap: have = max(0.0, min(have, have + owed)) if owed < 0 else have
    left = min(amount, have); parts = []
    for i, l in enumerate(lots):
        if left <= 1e-9: break
        take = round(min(l["remaining"], left), 4)
        c.execute("UPDATE credit_lots SET remaining=remaining-? WHERE lot_id=?", (take, l["lot_id"]))
        _row(c, eid if not parts else f"{eid}#{len(parts)}", kind, -take, l, ref=action or kind, detail=detail, action=action,
             hold_id=hold_id, provider_cost_usd=provider_cost_usd if not parts else None, now=now, reason=reason)
        parts.append([l["lot_id"], take]); left = round(left - take, 4)
    if not parts:   # nothing to take (capped debit on an empty wallet): still record the attempt once, for the history
        _row(c, eid, kind, 0, None, bucket="allowance", ref=action or kind, detail=(detail + f" (Not charged: balance was empty, {amount:g} credits)").strip(),
             action=action, hold_id=hold_id, provider_cost_usd=provider_cost_usd, now=now, reason=reason)
    elif amount - sum(p[1] for p in parts) > 1e-9:
        # mark the shortfall on the history (amount 0: no money moves)
        _row(c, f"{eid}#short", kind, 0, None, bucket="allowance", ref=action or kind,
             detail=f"Not charged: balance was empty, {round(amount - sum(p[1] for p in parts), 4):g} credits", action=action, hold_id=hold_id, now=now)
    refresh_cache(c, now)
    return {"taken": round(sum(p[1] for p in parts), 4), "parts": parts, "duplicate": False}


def restore(c, parts, eid, *, kind="release", hold_id=None, detail="", provider_cost_usd=None, now=None, reason=""):
    """Give credits back to the lots they came from (reverse spend order). Idempotent on eid."""
    now = now or time.time()
    if _dup(c, eid): return 0.0
    back = 0.0; first = True
    for i, (lot_id, amt) in enumerate(reversed(parts or [])):
        if amt <= 0: continue
        l = c.execute("SELECT * FROM credit_lots WHERE lot_id=?", (lot_id,)).fetchone()
        if not l: continue
        c.execute("UPDATE credit_lots SET remaining=remaining+? WHERE lot_id=?", (amt, lot_id))
        _row(c, eid if first else f"{eid}#{i}", kind, amt, dict(l), detail=detail, hold_id=hold_id,
             provider_cost_usd=provider_cost_usd if first else None, now=now, reason=reason)
        first = False; back += amt
    if first:   # nothing went back (e.g. settle at exactly the hold): keep one row so the settle/provider cost is on record
        _row(c, eid, kind, 0, None, bucket="allowance", detail=detail, hold_id=hold_id, provider_cost_usd=provider_cost_usd, now=now, reason=reason)
    refresh_cache(c, now); return round(back, 4)


def split_parts(parts, keep):
    """Split hold parts into (kept, returned): the first `keep` credits (in spend order) stay spent, the rest go back."""
    kept, ret, left = [], [], round(float(keep), 4)
    for lot_id, amt in parts or []:
        k = round(min(amt, max(0.0, left)), 4); left = round(left - k, 4)
        if k > 0: kept.append([lot_id, k])
        if amt - k > 1e-9: ret.append([lot_id, round(amt - k, 4)])
    return kept, ret


def expire_lots(c, now=None):
    """Write an 'expire' row for every lot past its expiry that still has credits, and zero it. Returns credits expired."""
    now = now or time.time(); n = 0.0
    for l in [dict(r) for r in c.execute("SELECT * FROM credit_lots WHERE remaining>0.00001 AND expires_at IS NOT NULL AND expires_at<=?", (now,)).fetchall()]:
        why = {"allowance": "unused monthly allowance", "rollover": "rolled-over credits not used within one cycle",
               "topup": "top-up credits expire 12 months after purchase", "welcome": "welcome credits expire after 30 days"}.get(l["source"], f"{l['source']} credits expired")
        c.execute("UPDATE credit_lots SET remaining=0 WHERE lot_id=?", (l["lot_id"],))
        # t972u: credits released back to a lot that had already expired (a hold made before the cycle end, released after it) expire
        # again; the second expire row needs its own entry id, or the UNIQUE index made every later wallet read fail for that workspace.
        eid, k = entry_id("expire", l["lot_id"], l["expires_at"]), 1
        while _dup(c, eid): eid, k = entry_id("expire", l["lot_id"], l["expires_at"], k), k + 1
        _row(c, eid, "expire", -l["remaining"], l, detail=why, actor="system", now=now, reason=why)
        n += l["remaining"]
    if n: refresh_cache(c, now)
    return round(n, 4)


def overdraft(c, amount, eid, *, reason="", now=None, stripe_object=None):
    """Credits already spent that must come back (refund/dispute after spend): a negative overdraft lot. Paid actions pause until a
    top-up covers it (spend order puts the overdraft last, and available() only counts positive lots)."""
    if _dup(c, eid): return None
    now = now or time.time(); lot = {"lot_id": "lot_" + secrets.token_hex(8), "source": "overdraft"}
    c.execute("INSERT INTO credit_lots(lot_id,source,granted,remaining,expires_at,order_id,created) VALUES(?,?,?,?,?,?,?)",
              (lot["lot_id"], "overdraft", -abs(amount), -abs(amount), None, None, now))
    _row(c, eid, "overdraft", -abs(amount), lot, detail=reason, reason=reason, stripe_object=stripe_object, now=now)
    refresh_cache(c, now); return lot["lot_id"]


def settle_overdraft(c, now=None):
    """A new top-up pays off an open overdraft first (both rows on the ledger, sum unchanged)."""
    now = now or time.time()
    for o in [dict(r) for r in c.execute("SELECT * FROM credit_lots WHERE source='overdraft' AND remaining<0").fetchall()]:
        need = -o["remaining"]; eid = entry_id("od-pay", o["lot_id"], now)
        r = consume(c, need, eid, kind="overdraft_paid", cap=True, now=now, sources=("rollover", "allowance", "topup", "welcome", "comp", "promo"),
                    reason="pays off the overdraft from a refund/dispute")
        got = (r or {}).get("taken", 0)
        if got > 0:
            c.execute("UPDATE credit_lots SET remaining=remaining+? WHERE lot_id=?", (got, o["lot_id"]))
            _row(c, eid + "#od", "overdraft_paid", got, o, detail="overdraft reduced", now=now)
    refresh_cache(c, now)


def verify_ledger():
    """True when wallet cache == sum of lot remaining == sum of v2 ledger amounts, and no lot (except overdraft) is negative.
    Returns {"ok", "wallet", "lots", "ledger", "negative_lots"}."""
    init()
    w = db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True) or {"allowance_left": 0, "topup_left": 0}
    lots = db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots", one=True)["s"]
    led = db.q("SELECT COALESCE(SUM(amount),0) s FROM credit_ledger WHERE price_book_version IS NOT NULL", one=True)["s"]
    neg = [r["lot_id"] for r in db.q("SELECT lot_id FROM credit_lots WHERE remaining<-0.00001 AND source<>'overdraft'") or []]
    wal = (w["allowance_left"] or 0) + (w["topup_left"] or 0)
    ok = abs(wal - lots) < 0.01 and abs(lots - led) < 0.01 and not neg
    return {"ok": ok, "wallet": round(wal, 4), "lots": round(lots, 4), "ledger": round(led, 4), "negative_lots": neg}


def lots_view(now=None):
    init(); now = now or time.time()
    return [{"lot_id": r["lot_id"], "source": r["source"], "granted": r["granted"], "remaining": round(r["remaining"], 2),
             "expires_at": r["expires_at"]} for r in db.q("SELECT * FROM credit_lots WHERE remaining<>0 AND (expires_at IS NULL OR expires_at>?) "
                                                          "ORDER BY created", (now,)) or []]


# ---------------------------------------------------------------- billing v1 -> v2 (B14)
def migrate_plan(c, now=None):
    """What converting this workspace's billing-v1 wallet into lots would do, or None when there is nothing to convert
    (no wallet, already migrated, or the wallet already has lots). Read-only."""
    w = c.execute("SELECT * FROM credit_wallet WHERE id=1").fetchone()
    if not w: return None
    if c.execute("SELECT 1 FROM credit_ledger WHERE kind='migrate' LIMIT 1").fetchone(): return None
    if c.execute("SELECT 1 FROM credit_lots LIMIT 1").fetchone(): return None
    w = dict(w); now = now or time.time()
    try:
        from . import price_book
        days = int(price_book.current().get("topup_expiry_days") or 365)
    except Exception:
        days = 365
    holds = [dict(h) for h in c.execute("SELECT * FROM credit_holds WHERE status='held' AND (parts IS NULL OR parts='')").fetchall()]
    legacy = c.execute("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM credit_ledger WHERE price_book_version IS NULL").fetchone()
    return {"plan": w["plan"], "allowance": round(float(w["allowance_left"] or 0), 4), "allowance_expires": w["cycle_end"],
            "topup": round(float(w["topup_left"] or 0), 4), "topup_expires": round(now + days * 86400, 3),
            "legacy_holds": [{"id": h["id"], "amount": h["amount"], "from_allow": h["from_allow"], "from_topup": h["from_topup"]} for h in holds],
            "legacy_ledger_rows": legacy["n"], "price_book_version": _version()}


def migrate_wallet(c, tid, now=None):
    """Convert a billing-v1 wallet into lots inside the caller's transaction. Balances are preserved exactly: the allowance left
    becomes an allowance lot expiring at the cycle end, the top-up left a top-up lot expiring 12 months from now. Legacy holds
    (their credits already taken) get parts against the new lots, so a release gives them back and a commit keeps them spent.
    Old ledger rows are NOT rewritten (the ledger is append-only); one 'migrate' row records the conversion. Idempotent."""
    now = now or time.time(); p = migrate_plan(c, now)
    if not p: return None
    a_lot = grant(c, "allowance", p["allowance"], p["allowance_expires"], entry_id(tid, "migrate", "allowance"), kind="migrate_lot",
                  actor="system", reason="billing v1 allowance left", now=now)
    t_lot = grant(c, "topup", p["topup"], p["topup_expires"], entry_id(tid, "migrate", "topup"), kind="migrate_lot",
                  actor="system", reason="billing v1 top-up left", now=now)
    for h in p["legacy_holds"]:
        parts = [[x, round(float(v or 0), 4)] for x, v in ((a_lot, h["from_allow"]), (t_lot, h["from_topup"])) if float(v or 0) > 0]
        c.execute("UPDATE credit_holds SET parts=?, action=COALESCE(action, kind) WHERE id=?", (json.dumps(parts), h["id"]))
    _row(c, entry_id(tid, "migrate"), "migrate", 0, None, bucket="allowance", detail=json.dumps({k: v for k, v in p.items() if k != "legacy_holds"})[:200],
         actor="system", reason="billing v1 -> v2", now=now)
    c.execute("UPDATE credit_wallet SET price_book_version=?, interval=COALESCE(interval,'m') WHERE id=1", (p["price_book_version"],))
    refresh_cache(c, now); return p
