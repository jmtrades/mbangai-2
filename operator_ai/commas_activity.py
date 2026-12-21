"""Owner-only checkout progress from local records. No sync, grants or provider requests."""
from contextlib import closing
from pathlib import Path
import sqlite3
import time

from . import commas_billing, config, db, tenancy


def _read(path, sql, args, deadline):
    if path.is_symlink() or time.monotonic() >= deadline:
        raise sqlite3.OperationalError("Unavailable")
    with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=0.08)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        return conn.execute(sql, args).fetchall()


def _workspace(order, root, deadline):
    tid = order["tenant"]
    name = "Workspace unavailable"
    wallet = "not_checked"
    if not tenancy.ID_RX.fullmatch(tid or "") or root.is_symlink():
        return name, "unavailable"
    try:
        tenant, = _read(root / "registry.db", """
            SELECT name FROM tenants WHERE id=? AND kind='client' AND status='active' AND legacy=0
        """, (tid,), deadline)
        name = str(tenant["name"] or "Workspace")[:80]
        if order["state"] != "applied":
            return name, wallet
        if (root / tid).is_symlink():
            return name, "unavailable"
        w, = _read(root / tid / "tenant.db", """
            SELECT plan, interval, term_end, allowance FROM credit_wallet WHERE id=1
        """, (), deadline)
        period = ("y", order["paid_until"]) if order["sku"] == "yearly" else ("m", None)
        if w["plan"] != "membership" or w["allowance"] != 50000:
            wallet = "plan_mismatch"
        elif (w["interval"], w["term_end"]) != period:
            wallet = "term_mismatch"
        else:
            wallet = "matched"
    except (sqlite3.Error, ValueError, OSError):
        wallet = "unavailable"
    return name, wallet


def recent():
    env = commas_billing.mode()
    if env not in commas_billing.BASES:
        return {"mode": "unconfigured", "rows": []}
    now, deadline = time.time(), time.monotonic() + 2
    root = Path(config.DATA_DIR) / "tenants"
    # A short read from the central store. Only inspect the current paid
    # order per workspace. Never compare a replaced plan to today's wallet.
    records = _read(Path(db.DB), """
        SELECT tenant, sku, created, paid_until, closed,
          CASE WHEN EXISTS(SELECT 1 FROM commas_events e WHERE e.ref=o.ref AND e.result='refunded') THEN 'reversed'
               WHEN EXISTS(SELECT 1 FROM commas_events e WHERE e.ref=o.ref AND e.result='review') THEN 'review'
               WHEN paid IS NULL AND item IS NULL THEN 'no_session'
               WHEN paid IS NULL THEN 'not_confirmed'
               WHEN paid_until<=? THEN 'ended'
               WHEN applied<>1 THEN 'not_applied'
               ELSE 'applied' END AS state,
          EXISTS(SELECT 1 FROM commas_events e WHERE e.ref=o.ref AND e.result='paid') AS paid_event
        FROM commas_orders o WHERE env=? AND kind='membership' AND sku IN ('monthly','yearly')
        ORDER BY created DESC, paid_until DESC, rowid DESC LIMIT 12
    """, (now, env), deadline)
    seen = set()
    rows = []
    for order in records:
        data = dict(order)
        if data["state"] in ("applied", "not_applied"):
            if data["tenant"] in seen:
                data["state"] = "superseded"
            seen.add(data["tenant"])
        name, wallet = _workspace(data, root, deadline)
        rows.append({"workspace": name, "sku": data["sku"], "created": data["created"],
                     "state": data["state"], "paid_event": bool(data["paid_event"]),
                     "wallet": wallet, "until": data["paid_until"] or None, "closed": bool(data["closed"])})
    return {"mode": env, "rows": rows, "as_of": now}
