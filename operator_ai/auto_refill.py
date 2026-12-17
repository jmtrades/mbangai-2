"""Billing v2 B7: opt-in auto-refill. Off unless the workspace owner switched it on with the exact consent text below (its hash, time
and IP are stored) AND the owner flag auto_refill_enabled is on. After a debit that crosses below the threshold, run(tenant) buys the
chosen pack off-session at most `monthly_cap` times a month (idempotency key ar:{tenant}:{cycle}:{n}). TEST mode only while the live
switch is off; setup mode never charges. succeeded -> a top-up lot; authentication_required -> a pay-link notice through the approval
path (db.enqueue drafts, nothing is sent automatically); two declines in a row -> disabled and the owner is told.
"""
import hashlib, threading, time
from . import db, credits

CONSENT = ("Top up automatically: when my balance drops below {threshold} credits, buy {pack} for {price} using my saved card, "
           "at most {cap} times a month. I can turn this off any time in Billing.")
# QA audit 8 Dec: the legal pages quote the consent without a member's own figures, so they describe it (no unfilled {threshold}/{pack}/{price}/{cap}).
CONSENT_DESCRIBED = ("Top up automatically: when my balance drops below the level I set, buy the pack I chose at its listed price using my saved card, "
                     "up to the monthly limit I set. I can turn this off any time in Billing.")
_locks = {}
_glock = threading.Lock()


def _init():
    db.x("""CREATE TABLE IF NOT EXISTS auto_refill(tenant TEXT PRIMARY KEY, enabled INTEGER, pack_id TEXT, threshold REAL, monthly_cap INTEGER,
            used_this_month INTEGER DEFAULT 0, month TEXT, consent_text_hash TEXT, consent_at REAL, consent_ip TEXT, payment_method TEXT,
            disabled_at REAL, declines INTEGER DEFAULT 0, running INTEGER DEFAULT 0)""")


def _tid():
    from . import tenancy
    return (tenancy.current() or {}).get("id")


def consent_text(pack_id, threshold, cap):
    p = credits.member_packs()[pack_id]
    sym = {"usd": "$", "gbp": "£"}.get(p["currency"], "")
    price = "the pack price shown when card payments open" if p.get("price_pending") else f"{sym}{p['price_minor'] / 100:,.2f}"
    return CONSENT.format(threshold=f"{int(threshold):,}", pack=p["label"], price=price, cap=int(cap))


def get():
    _init(); return db.q("SELECT * FROM auto_refill WHERE tenant=?", (_tid(),), one=True)


def enable(pack_id, threshold, cap, consent_text_shown, ip, payment_method, by):
    """Turn on, only with the exact consent text for these settings."""
    from . import price_book
    _init(); b = price_book.current()["auto_refill"]
    if pack_id not in credits.packs(): raise ValueError("no such pack")
    cap = int(cap)
    if not (1 <= cap <= int(b.get("max_cap", 10))): raise ValueError(f"cap must be 1 to {b.get('max_cap', 10)}")
    if float(threshold) <= 0: raise ValueError("threshold must be more than 0")
    want = consent_text(pack_id, threshold, cap)
    if consent_text_shown != want: raise PermissionError("The consent wording doesn't match; nothing was switched on.")
    if not payment_method: raise ValueError("a saved card is needed")
    db.x("INSERT OR REPLACE INTO auto_refill(tenant,enabled,pack_id,threshold,monthly_cap,used_this_month,month,consent_text_hash,consent_at,"
         "consent_ip,payment_method,disabled_at,declines,running) VALUES(?,1,?,?,?,0,?,?,?,?,?,NULL,0,0)",
         (_tid(), pack_id, float(threshold), cap, time.strftime("%Y-%m"), hashlib.sha256(want.encode()).hexdigest(), time.time(),
          str(ip or "")[:64], payment_method))
    db.audit(by, "auto_refill_enabled", pack_id, f"below {threshold:g}, cap {cap}"); return get()


def disable(by, why="turned off"):
    """Immediate: no run starts after this returns."""
    _init(); db.x("UPDATE auto_refill SET enabled=0, disabled_at=? WHERE tenant=?", (time.time(), _tid()))
    db.audit(by, "auto_refill_disabled", _tid() or "", why); return get()


def crossed(before, after):
    """Called after a debit: True when this debit took the balance across the threshold (from above to below)."""
    a = get()
    return bool(a and a["enabled"] and before >= a["threshold"] > after)


def maybe_schedule(before, after):
    if crossed(before, after):
        from . import tenancy
        t = tenancy.current()
        threading.Thread(target=lambda: _run_in(t), daemon=True, name=f"auto-refill-{_tid()}").start()


def _run_in(t):
    from . import tenancy
    try:
        with tenancy.use(t): run()
    except Exception:
        pass


def _notice(kind, body, ref):
    """Member notice as a DRAFT through the approval path (billing_notices -> db.enqueue), never sent automatically; plus an audit row."""
    db.audit("auto-refill", kind, ref, body[:200])
    try:
        from . import billing_notices
        cat, title = {"auto_refill_sca": ("sca_needed", "Your card needs a quick check"),
                      "auto_refill_off": ("payment_failed", "Automatic top-up turned off"),
                      "auto_refill_receipt": ("auto_refill_receipt", "Automatic top-up done")}[kind]
        billing_notices.notice(cat, ref, title, body)
    except Exception:
        pass


def run(transport=None, now=None):
    """Buy one pack if allowed. One run at a time per workspace; concurrent crossings give one charge."""
    from . import price_book, whop_billing
    if whop_billing.provider() in ("commas", "disabled"):
        return {"skipped": "automatic card charging disabled"}
    tid = _tid()
    with _glock: lk = _locks.setdefault(tid, threading.Lock())
    if not lk.acquire(blocking=False): return {"skipped": "already running"}
    try:
        _init(); a = get(); now = now or time.time(); month = time.strftime("%Y-%m", time.gmtime(now))
        if not a or not a["enabled"]: return {"skipped": "off"}
        if not price_book.flag("auto_refill_enabled"): return {"skipped": "owner switch off"}
        if a["month"] != month: db.x("UPDATE auto_refill SET used_this_month=0, month=? WHERE tenant=?", (month, tid)); a = get()
        w = credits._wallet(); bal = float(w["allowance_left"] or 0) + float(w["topup_left"] or 0)
        if bal >= a["threshold"]: return {"skipped": "above threshold"}
        if a["used_this_month"] >= a["monthly_cap"]: return {"skipped": "monthly cap reached"}
        try:
            from . import billing_view
            billing_view.check_cap(credits.packs()[a["pack_id"]]["price_minor"], now)
        except ValueError:
            return {"skipped": "spend cap"}
        m = credits.stripe_mode()
        if m != "test": return {"skipped": f"payments {m}: nothing charged"}
        n = int(a["used_this_month"]) + 1; key = f"ar:{tid}:{month}:{n}"
        p = credits.packs()[a["pack_id"]]
        oid = "co_ar_" + hashlib.sha256(key.encode()).hexdigest()[:12]
        db.x("INSERT OR IGNORE INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,username,created) VALUES(?,?,?,?,?,?,?,?,?)",
             (oid, a["pack_id"], p["credits"], p["price_minor"], p["currency"], m, "created", "auto-refill", now))
        try:
            pi = credits._stripe("POST", "/payment_intents", {
                "amount": str(p["price_minor"]), "currency": p["currency"], "customer": w.get("sub_customer") or "", "payment_method": a["payment_method"],
                "confirm": "true", "off_session": "true", "metadata[tenant]": tid, "metadata[auto_refill]": "1", "metadata[credit_order]": oid},
                transport, idem=key)
        except RuntimeError:
            pi = {"status": "requires_payment_method", "last_payment_error": {"code": "card_declined"}}
        st = pi.get("status"); code = ((pi.get("last_payment_error") or {}).get("code") or "")
        if st == "succeeded":
            db.x("UPDATE auto_refill SET used_this_month=?, declines=0 WHERE tenant=?", (n, tid))
            db.x("UPDATE credit_orders SET session_id=? WHERE id=?", ("", oid))
            credits.fulfil(oid, payment_intent=pi.get("id") or "", by="auto-refill")
            if pi.get("id"): credits._link("pi:" + pi["id"], tid)
            from . import billing_metrics
            billing_metrics.record("ar_" + (pi.get("id") or oid), tid, "pack", p["price_minor"], 0, p["currency"], now, oid)
            sym = {"usd": "$", "gbp": "£"}.get(p["currency"], "")
            _notice("auto_refill_receipt", f"We added {p['label']} to your credits using your saved card ({sym}{p['price_minor'] / 100:,.2f}). "
                    "You can change or turn off automatic top-up in Billing.", oid)
            return {"charged": True, "order": oid, "n": n, "key": key}
        if st == "requires_action" or code == "authentication_required":
            _notice("auto_refill_sca", f"Your card needs a quick check to finish an automatic top-up of {p['label']}. Open Billing to confirm it.", oid)
            return {"charged": False, "sca": True, "order": oid, "key": key}
        d = int(a["declines"] or 0) + 1
        db.x("UPDATE auto_refill SET declines=? WHERE tenant=?", (d, tid))
        from . import abuse
        abuse.payment_failed(tid)
        if d >= 2:
            disable("auto-refill", "two declines in a row"); _notice("auto_refill_off", "Automatic top-up was turned off after your card was declined twice. You can switch it back on in Billing.", oid)
        return {"charged": False, "declined": True, "declines": d, "key": key}
    finally:
        lk.release()
