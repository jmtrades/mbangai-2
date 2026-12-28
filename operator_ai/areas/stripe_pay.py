"""Stripe payment links and invoices with a restricted key (form-encoded REST, Bearer auth, Idempotency-Key per action).
Ungated: create a product+price and a payment link (nobody is charged until they choose to pay), read recent payments.
Gated ("send"): create, finalise and email an invoice to a customer; refund a charge for an owner-approved refund case (refund_executor.py)."""
from .. import plurals as _pl
import re, time
from .. import connections, exec_hub as hub

B = "https://api.stripe.com/v1"
F = connections.F
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
SYM = {"£": "gbp", "$": "usd", "€": "eur"}
ZERO_DEC = {"jpy", "krw", "vnd"}

def _t(c):
    h = hub.Http("stripe_pay", "live"); j = h.req("GET", f"{B}/balance", headers=_hd(c, h))
    if not connections.stripe_balance(j): return False, "Stripe did not confirm the balance."
    return True, f"key valid ({'live' if j.get('livemode') else 'test'} mode)"

connections.CONN.setdefault("stripe_pay", dict(
    label="Stripe (payment links + invoices)", rows=[], login="Stripe account owner or admin",
    how="In Stripe, open Developers > API keys > Create restricted key and name it MBang AI. Start with a test-mode key (it starts with rk_test_). "
        "Set these permissions so I can set things up and act for you: Write on Products, Prices, Payment Links, Customers, Invoices "
        "(Invoice Items are included) and Refunds; Read on Balance, Charges and PaymentIntents. Leave everything else as None. "
        "Every payment link, invoice and refund is shown to you first and only goes ahead after you approve it. "
        "Paste the key below; it is stored encrypted and never shown again.",
    fields=[F("secret_key", "Restricted key (rk_test_... or rk_live_...)"), F("default_currency", "Default currency (gbp, usd, eur)", False, False),
            F("account_id", "Account id (acct_..., optional)", False, False)], test=_t))

def _hd(c, h, idem=None):
    if h.mode != "live": return {}
    # Connect with Stripe (OAuth): the platform key acts for the connected account via Stripe-Account (Stripe's documented way; the
    # OAuth access_token is deprecated). A pasted restricted key has no account_id and is used directly.
    return {"Authorization": f"Bearer {c.get('secret_key')}", **({"Stripe-Account": c["account_id"]} if c.get("account_id") else {}),
            **({"Idempotency-Key": idem} if idem else {})}

def api(h, ctx, method, path, data=None, params=None, idem=None):
    return h.req(method, B + path, headers=_hd(ctx["conn"], h, idem and f"{ctx.get('action') or 'x'}-{idem}"), data=data, params=params) or {}

def minor(amount, cur): return int(round(float(amount) * (1 if cur in ZERO_DEC else 100)))
def money(amount_minor, cur): return f"{cur.upper()} {amount_minor / (1 if cur in ZERO_DEC else 100):,.2f}"

def _check(p):
    cur = (p.get("currency") or "").lower()
    if not re.fullmatch(r"[a-z]{3}", cur): raise hub.ExError("Which currency? (gbp, usd, eur...)", "Say e.g. '£497'.", "invalid")
    try: amt = float(p.get("amount"))
    except (TypeError, ValueError): raise hub.ExError("The amount isn't a number.", "Say e.g. '£497'.", "invalid")
    if not (0.5 <= amt <= 100000): raise hub.ExError(f"{amt} is outside the 0.50 to 100,000 range I'll create without a closer look.", "Create it in the Stripe dashboard instead.", "invalid")
    return cur, minor(amt, cur)

def run_link(h, p, ctx):
    cur, amt = _check(p); name = (p.get("name") or "").strip()[:120]
    if not name: raise hub.ExError("What's the product called?", "e.g. 'payment link for Coaching Call at £150'.", "invalid")
    d = {"currency": cur, "unit_amount": amt, "product_data[name]": name}
    if p.get("interval") in ("month", "year", "week"): d["recurring[interval]"] = p["interval"]
    price = api(h, ctx, "POST", "/prices", d, idem="price")
    link = api(h, ctx, "POST", "/payment_links", {"line_items[0][price]": price.get("id"), "line_items[0][quantity]": 1}, idem="link")
    return {"url": link.get("url"), "price_id": price.get("id"), "link_id": link.get("id"), "amount": money(amt, cur) + (f"/{p['interval']}" if d.get("recurring[interval]") else ""), "name": name}

def run_invoice(h, p, ctx):
    cur, amt = _check(p)
    if not EMAIL.fullmatch(p.get("email") or ""): raise hub.ExError("The invoice needs the customer's email.", "Add it and ask again.", "invalid")
    found = api(h, ctx, "GET", "/customers", params={"email": p["email"], "limit": 1}).get("data") or []
    cid = found[0]["id"] if found else api(h, ctx, "POST", "/customers", {"email": p["email"], **({"name": p["customer_name"]} if p.get("customer_name") else {})}, idem="cust").get("id")
    inv = api(h, ctx, "POST", "/invoices", {"customer": cid, "collection_method": "send_invoice", "days_until_due": int(p.get("days_due") or 7), "currency": cur,
                                             "auto_advance": "false", "description": "Sent with help from an AI assistant."}, idem="inv")
    api(h, ctx, "POST", "/invoiceitems", {"customer": cid, "invoice": inv.get("id"), "amount": amt, "currency": cur, "description": (p.get("description") or "Services")[:200]}, idem="item")
    fin = api(h, ctx, "POST", f"/invoices/{inv.get('id')}/finalize", {}, idem="fin")
    snt = api(h, ctx, "POST", f"/invoices/{inv.get('id')}/send", {}, idem="send")
    # The state is what Stripe answered, never assumed: a sent invoice is "sent" (Stripe status open). "paid"/"settled" only ever come from readback.
    return {"invoice_id": inv.get("id"), "url": fin.get("hosted_invoice_url"), "amount": money(amt, cur), "to": p["email"], "due_days": int(p.get("days_due") or 7),
            "state": invoice_state(snt if isinstance(snt, dict) and snt.get("status") else {"status": "open"}), "receipt": "provider" if inv.get("id") and not str(inv.get("id")).startswith("practice_") else ("practice" if inv.get("id") else "none")}

def invoice_state(inv, charge=None):
    """Stripe's invoice status -> what the owner needs to know. sent = emailed, unpaid (open); paid = Stripe marked it paid;
    settled = paid AND the charge behind it succeeded and was not refunded (only knowable from a charge readback)."""
    st = (inv or {}).get("status")
    if st == "open": return "sent"
    if st == "paid":
        if charge and charge.get("status") == "succeeded" and not charge.get("refunded"): return "settled"
        return "paid"
    return st or "unknown"

def readback_invoice(h, p, ctx, row):
    """Reconcile an invoice whose send never answered: GET only. Finds the invoice Stripe has for this customer email + amount + currency
    created since the action was proposed; None when Stripe shows nothing (nothing is created or sent here)."""
    cur, amt = _check(p); since = int(float(row.get("created") or 0)) - 60
    cands = api(h, ctx, "GET", "/invoices", params={"limit": 20, "created[gte]": since}).get("data") or []
    for inv in cands:
        if (inv.get("customer_email") or "").lower() != (p.get("email") or "").lower(): continue
        if (inv.get("currency") or "").lower() != cur or int(inv.get("amount_due") or inv.get("total") or -1) != amt: continue
        if inv.get("status") not in ("open", "paid"): continue   # a draft was never sent; void/uncollectible are not the sent invoice
        ch = None
        if inv.get("status") == "paid" and inv.get("charge"):
            ch = api(h, ctx, "GET", f"/charges/{inv['charge']}")
        return {"invoice_id": inv.get("id"), "url": inv.get("hosted_invoice_url"), "amount": money(amt, cur), "to": p["email"], "due_days": int(p.get("days_due") or 7),
                "state": invoice_state(inv, ch), "receipt": "provider"}
    return None

def _inv_row(h, ctx, inv):
    """One invoice as the owner sees it; 'settled' needs the charge behind a paid invoice read back too (never inferred from 'paid')."""
    ch = api(h, ctx, "GET", f"/charges/{inv['charge']}") if inv.get("status") == "paid" and inv.get("charge") else None
    return {"invoice_id": inv.get("id"), "state": invoice_state(inv, ch), "amount": money(int(inv.get("amount_due") or inv.get("total") or 0), (inv.get("currency") or "usd")),
            "to": inv.get("customer_email") or "", "paid_at": (inv.get("status_transitions") or {}).get("paid_at"), "url": inv.get("hosted_invoice_url")}

def run_payments(h, p, ctx):
    """Cash readback (GET only): the last 15 charges, plus invoice states (sent / paid / settled / void) read from Stripe. With
    {"invoice_id": ...} it reads that one invoice; otherwise the 15 most recent. A 'paid' answer only ever comes from here."""
    rows = []
    for c in api(h, ctx, "GET", "/charges", params={"limit": 15}).get("data") or []:
        rows.append({"when": time.strftime("%d %b %H:%M", time.gmtime(c.get("created") or 0)), "amount": money(int(c.get("amount") or 0), (c.get("currency") or "usd")),
                     "status": "refunded" if c.get("refunded") else c.get("status"), "who": (c.get("billing_details") or {}).get("email") or c.get("receipt_email") or "", "what": c.get("description") or ""})
    iid = str(p.get("invoice_id") or "")
    if iid:
        if not re.fullmatch(r"[A-Za-z0-9_]{3,80}", iid): raise hub.ExError("Which invoice? I need its Stripe id.", "e.g. 'in_1ABC...'.", "invalid")
        invs = [api(h, ctx, "GET", f"/invoices/{iid}")]
    else: invs = api(h, ctx, "GET", "/invoices", params={"limit": 15}).get("data") or []
    return {"rows": rows, "invoices": [_inv_row(h, ctx, i) for i in invs if isinstance(i, dict) and i.get("id")]}

# ------------------------------------------------------------------ refunds
def _check_refund(p):
    if not p.get("case_id") or not re.fullmatch(r"[a-f0-9]{24}", str(p.get("idempotency_key") or "")):
        raise hub.ExError("A refund runs only from an approved refund case.", "Approve the case first.", "invalid")
    if not re.fullmatch(r"ch_[A-Za-z0-9_]{1,120}", str(p.get("charge_ref") or "")):
        raise hub.ExError("That case doesn't point at a Stripe charge id (ch_...), so I can't refund it from here.", "Refund it in Stripe and record the receipt.", "invalid")
    a = p.get("amount_minor")
    if not isinstance(a, int) or isinstance(a, bool) or a <= 0: raise hub.ExError("The approved refund amount isn't valid.", "Send the case back for a new proposal.", "invalid")
    if not re.fullmatch(r"[a-z]{3}", str(p.get("currency") or "")): raise hub.ExError("The case has no valid currency.", "Fix the charge record first.", "invalid")

def _our_refund(h, ctx, p):
    """A refund Stripe already holds for this case and approval. Read before every POST, because Stripe forgets idempotency keys after a while."""
    rows = api(h, ctx, "GET", "/refunds", params={"charge": p["charge_ref"], "limit": 100}).get("data") or []
    for r in rows:
        md = r.get("metadata") or {}
        if md.get("case_id") == p["case_id"] and md.get("refund_key") == p["idempotency_key"]: return r
    return None

def _refund_result(h, r, charge, replayed=False):
    rid = str(r.get("id") or "")
    mode = None if h.mode != "live" else ("live" if (charge or {}).get("livemode") is True else ("test" if (charge or {}).get("livemode") is False else None))
    return {"refund": {"id": rid, "object": "refund", "status": r.get("status"), "amount": r.get("amount"), "currency": r.get("currency"), "charge": r.get("charge")},
            "refund_id": rid, "amount": money(int(r.get("amount") or 0), (r.get("currency") or "usd").lower()), "state": r.get("status"),
            "receipt": "practice" if rid.startswith("practice_") else "provider", "provider_mode": mode, "replayed": replayed}

def run_refund(h, p, ctx):
    """Check the charge, return any refund Stripe already holds for this approval, otherwise create one and read it back. The Idempotency-Key is
    the case's own stable key, not this action's, so a later action for the same approval gets Stripe's first answer and never a second refund."""
    _check_refund(p)
    charge, cur, amt = p["charge_ref"], p["currency"], p["amount_minor"]
    ch = api(h, ctx, "GET", f"/charges/{charge}")
    held = _our_refund(h, ctx, p)
    if held: return _refund_result(h, held, ch, replayed=True)
    if h.mode == "live":
        if ch.get("id") != charge: raise hub.ExError("Stripe didn't return that charge on this account.", "Check the case's charge and the connected account.", "not_found")
        if ch.get("disputed"): raise hub.ExError("This charge is disputed, so no refund was attempted.", "Resolve the dispute in Stripe first.", "refund_disputed")
        if ch.get("status") != "succeeded": raise hub.ExError(f"This charge is '{ch.get('status')}', not paid, so no refund was attempted.", "Check it in Stripe.", "refund_not_paid")
        if (ch.get("currency") or "").lower() != cur: raise hub.ExError("The charge's currency differs from the approved refund, so nothing was attempted.", "Send the case back for a new proposal.", "refund_mismatch")
        left = int(ch.get("amount") or 0) - int(ch.get("amount_refunded") or 0)
        if amt > left: raise hub.ExError(f"Only {money(max(left, 0), cur)} of this charge is left to refund, so nothing was attempted.", "Check it in Stripe and send the case back.", "refund_exceeds")
    r = h.req("POST", f"{B}/refunds", headers=_hd(ctx["conn"], h, p["idempotency_key"]),
              data={"charge": charge, "amount": amt, "metadata[case_id]": p["case_id"], "metadata[refund_key]": p["idempotency_key"]}) or {}
    if not r.get("id"): raise hub.ExError("Stripe answered without a refund id, so it's unknown whether this went through.", "Check Stripe before trying again.", "unknown")
    if h.mode == "live":
        try:   # a failed read here must not turn a created refund into a failed action: the POST's answer is itself the provider's object
            rb = api(h, ctx, "GET", f"/refunds/{r['id']}")
            if rb.get("id") == r["id"]: r = rb
        except hub.ExError: pass
    return _refund_result(h, r, ch)

def readback_refund(h, p, ctx, row):
    """Reconcile a refund whose create never answered: GET only. None when Stripe shows no refund for this case and approval."""
    held = _our_refund(h, ctx, p)
    if not held: return None
    try: ch = api(h, ctx, "GET", f"/charges/{p['charge_ref']}")
    except hub.ExError: ch = None
    return _refund_result(h, held, ch)

def _shown(h, ctx, path, oid, what):
    """Phase H read-back: one GET by id. Separate from `readback_*` above, which reconcile an action whose write never answered."""
    oid = str(oid or ""); j = api(h, ctx, "GET", f"{path}/{oid}") if oid else {}
    if not oid or str(j.get("id") or "") != oid: raise hub.ExError(f"Stripe doesn't show that {what}.", "Check it in your Stripe dashboard.", "not_found")
    return j

def verify_link(h, p, res, ctx):
    """Phase H: read the payment link back from Stripe before chat says it was created."""
    return {"link": _shown(h, ctx, "/payment_links", res.get("link_id"), "payment link").get("url") or res.get("url")}

def verify_invoice(h, p, res, ctx):
    """Phase H: read the invoice back from Stripe before chat says it was sent; a draft was never finalised or emailed."""
    inv = _shown(h, ctx, "/invoices", res.get("invoice_id"), "invoice")
    if inv.get("status") == "draft": raise hub.ExError("Stripe still shows that invoice as a draft.", "Check it in your Stripe dashboard.", "not_found")
    return {"link": inv.get("hosted_invoice_url") or res.get("url")}

def verify_refund(h, p, res, ctx):
    """Phase H: read the refund back from Stripe before chat says it was made."""
    _shown(h, ctx, "/refunds", res.get("refund_id"), "refund"); return {}

def practice(method, url, body):
    p = url.replace(B, "")
    if p == "/refunds":
        if method == "GET": return {"data": []}
        return {"id": hub.fake_id("re"), "object": "refund", "status": "succeeded", "amount": int(body.get("amount") or 0), "charge": body.get("charge"), "currency": "gbp"}
    if p.startswith("/charges/") and method == "GET":
        return {"id": p.split("/")[2], "status": "succeeded", "disputed": False, "amount_refunded": 0}
    if p == "/prices": return {"id": f"{hub.fake_id('price')}"}
    if p == "/payment_links": return {"id": hub.fake_id("plink"), "url": "https://buy.stripe.com/practice-only"}
    if p == "/customers": return {"data": []} if method == "GET" else {"id": hub.fake_id("cus")}
    if p == "/invoices": return {"id": hub.fake_id("in")} if method == "POST" else {"data": []}
    if p.startswith("/invoices/") and method == "GET": return {"id": p.split("/")[2], "status": "open", "currency": "gbp", "amount_due": 0}
    if p.endswith("/finalize"): return {"hosted_invoice_url": "https://invoice.stripe.com/practice-only"}
    if p.endswith("/send"): return {"status": "open"}
    if p == "/charges":
        return {"data": [{"created": time.time() - 3600, "amount": 49700, "currency": "gbp", "status": "succeeded", "billing_details": {"email": "demo.buyer@example.com"}, "description": "Demo: Coaching call"},
                         {"created": time.time() - 90000, "amount": 15000, "currency": "gbp", "status": "succeeded", "refunded": True, "billing_details": {"email": "demo.two@example.com"}, "description": "Demo: Audit"}]}
    return {}

def _check_link(p):
    _check(p)
    if not (p.get("name") or "").strip(): raise hub.ExError("What's the product called?", "e.g. 'payment link for Coaching Call at £150'.", "invalid")

def _check_invoice(p):
    _check(p)
    if not EMAIL.fullmatch(p.get("email") or ""): raise hub.ExError("The invoice needs the customer's email.", "Add it and ask again.", "invalid")

# Package 17/41: a payment link is a live write to the Stripe account (a product + price + public link exist afterwards), so on the live
# account it waits for the owner's tap like every other outgoing write; in labelled PRACTICE it runs at once on the simulator. Money ops are owner-only live.
hub.area("stripe_pay", "Stripe", "stripe_pay", {
    "payment_link": {"gate": "write", "owner_only": True, "validate": _check_link, "run": run_link, "verify": verify_link,
                     "describe": lambda p: f"Create a Stripe payment link for '{p.get('name')}' at {hub.fmt_money(p.get('amount'), p.get('currency', ''))}" + (f"/{p['interval']}" if p.get("interval") else "")},
    "invoice": {"gate": "send", "owner_only": True, "validate": _check_invoice, "run": run_invoice, "readback": readback_invoice, "verify": verify_invoice,
                "describe": lambda p: f"Email a Stripe invoice to {p.get('email')} for {hub.fmt_money(p.get('amount'), p.get('currency', ''))} ({p.get('description') or 'Services'}), due in {p.get('days_due') or 7} days"},
    "refund": {"gate": "spend", "owner_only": True, "validate": _check_refund, "run": run_refund, "readback": readback_refund, "verify": verify_refund,
               "money": lambda p: (p.get("amount_minor") or 0) / (1 if str(p.get("currency") or "") in ZERO_DEC else 100),
               "describe": lambda p: f"Refund {money(int(p.get('amount_minor') or 0), str(p.get('currency') or 'usd'))} on Stripe charge {p.get('charge_ref')} (approved case {p.get('case_id')})"},
    "payments": {"gate": None, "run": run_payments,"describe": lambda p: f"Read the state of invoice {p['invoice_id']} from Stripe" if p.get("invoice_id") else "Read the last 15 payments and invoice states"},
}, practice, live_note="Use a TEST mode key (rk_test_) first: links and invoices then can't take real money.", test=_t)

# ------------------------------------------------------------------ chat
AMT = re.compile(r"([£$€])\s?(\d[\d,]*(?:\.\d{1,2})?)|(\d[\d,]*(?:\.\d{1,2})?)\s?(gbp|usd|eur|pounds?|dollars?|euros?)\b", re.I)
WORD_CUR = {"pound": "gbp", "pounds": "gbp", "dollar": "usd", "dollars": "usd", "euro": "eur", "euros": "eur"}
def parse_amount(text, default_cur=None):
    m = AMT.search(text or "")
    if not m: return None, None
    if m.group(1): return float(m.group(2).replace(",", "")), SYM[m.group(1)]
    c = m.group(4).lower(); return float(m.group(3).replace(",", "")), WORD_CUR.get(c, c)

def chat(X):
    R_LINK = re.compile(r"\b(?:payment|checkout|stripe|buy)\s+links?\b", re.I)
    R_INV = re.compile(r"\binvoice\b", re.I)
    R_PAY = re.compile(r"\b(?:show|list|check|see|what are|any)\b[^?!\n]{0,30}\b(?:recent |latest |stripe )*(?:payments|charges|sales)\b|\bwho(?:'s| has)? paid\b", re.I)

    def t_link(turn, sid, c, user):
        if not X._owner_only_live(turn, sid, user, "stripe_pay", "Creating payment links"): return {"tool": "stripe_link", "final": True}
        amt, cur = parse_amount(turn.user_text)
        m = re.search(r"\bfor\s+(?:my\s+|the\s+|a\s+|an\s+)?['\"]?(.{2,60}?)['\"]?\s+(?:at|for|priced|costing|@)\s+[£$€\d]", turn.user_text, re.I)
        name = m.group(1).strip() if m else ""
        if not name:   # "payment link for £97 called Strategy Session" / "… named …"
            m2 = re.search(r"\b(?:called|named|titled|for)\s+['\"]?([A-Za-z][^'\"?!.\n£$€]{1,60}?)['\"]?\s*(?:$|[.?!,]|\b(?:at|for|priced|costing)\b)", turn.user_text, re.I)
            name = m2.group(1).strip() if m2 else ""
        if not (amt and name): turn.say("Tell me the product and price, e.g. 'make a payment link for Coaching Call at £150' (add 'a month' for a subscription)."); return {"tool": "stripe_link", "final": True}
        iv = (re.search(r"\b(?:a|per|/|each)\s?(month|year|week)\b|\b(monthly|yearly|weekly)\b", turn.user_text, re.I) or [None])
        interval = None
        if iv[0]: g = (iv.group(1) or iv.group(2)).lower(); interval = {"monthly": "month", "yearly": "year", "weekly": "week"}.get(g, g)
        a = X.propose_and_report(turn, sid, user, "stripe_pay", "payment_link", {"name": name, "amount": amt, "currency": cur, **({"interval": interval} if interval else {})}, "Stripe payment link",
                                 lambda a: f"Payment link for {a['result']['name']} at {a['result']['amount']}: {a['result']['url']}. Nobody is charged until they choose to pay. {X.mode_line('stripe_pay')}")
        if a["status"] == "done": turn.step(sid, label=f"Payment link: {a['result']['name']} {a['result']['amount']}", status="done")
        return {"tool": "stripe_link", "status": a["status"], "final": True}

    def t_invoice(turn, sid, c, user):
        if not X._owner_only_live(turn, sid, user, "stripe_pay", "Sending invoices"): return {"tool": "stripe_invoice", "final": True}
        amt, cur = parse_amount(turn.user_text); em = EMAIL.findall(turn.user_text)
        if not (amt and em): turn.say("Say who and how much, e.g. 'invoice sam@example.com £500 for March coaching'."); return {"tool": "stripe_invoice", "final": True}
        m = re.search(r"\bfor\s+(?![£$€\d])(.{3,80}?)(?:[.?!]|,|\s+due\b|$)", turn.user_text, re.I)
        dd = re.search(r"\bdue (?:in )?(\d{1,2}) days?\b", turn.user_text, re.I)
        a = X.propose_and_report(turn, sid, user, "stripe_pay", "invoice", {"email": em[0], "amount": amt, "currency": cur, "description": m.group(1).strip() if m else "Services",
                                 "days_due": int(dd.group(1)) if dd else 7}, "Stripe invoice", lambda a: f"Invoice emailed under your standing permission. {X.mode_line('stripe_pay')}")
        return {"tool": "stripe_invoice", "status": a["status"], "final": True}

    def t_pay(turn, sid, c, user):
        a = hub.propose("stripe_pay", "payments", {}, user, turn.tid)
        if a["status"] != "done": turn.say((a.get("error") or {}).get("message") or "Couldn't read payments."); return {"tool": "stripe_payments", "final": True}
        rows = a["result"]["rows"]
        X.table_card(turn, "stripe_pay", "Recent Stripe payments", [["when", "When"], ["amount", "Amount"], ["status", "Status"], ["who", "Customer"], ["what", "For"]], rows, X.mode_line("stripe_pay"))
        ok = [r for r in rows if r["status"] == "succeeded"]
        turn.step(sid, label=f"{len(rows)} recent payments", status="done"); turn.say(f"{_pl.n(len(ok), 'successful payment')} of the last {len(rows)}. {X.mode_line('stripe_pay')}")
        return {"tool": "stripe_payments", "final": True}

    def fast(t, tid, user):
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if R_LINK.search(t) and AMT.search(t): return go("stripe_link")
        if R_INV.search(t) and EMAIL.search(t) and AMT.search(t): return go("stripe_invoice")
        from .. import turn_honesty
        if len(turn_honesty.live_sources(t)) > 1: return None
        if R_PAY.search(t) and re.search(r"\b(?:stripe|payments|charges)\b", t, re.I): return go("stripe_payments")
    X.add_area_chat({"stripe_link": t_link, "stripe_invoice": t_invoice, "stripe_payments": t_pay}, "Stripe", fast,
                    "- stripe_link: create a Stripe payment link for a product at a price. stripe_invoice: email a Stripe invoice to someone (one-tap). stripe_payments: recent payments. args: none")
