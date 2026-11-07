"""Stripe payment links and invoices with a restricted key (form-encoded REST, Bearer auth, Idempotency-Key per action).
Ungated: create a product+price and a payment link (nobody is charged until they choose to pay), read recent payments.
Gated ("send"): create, finalise and email an invoice to a customer."""
import re, time
from .. import connections, exec_hub as hub

B = "https://api.stripe.com/v1"
F = connections.F
EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
SYM = {"£": "gbp", "$": "usd", "€": "eur"}
ZERO_DEC = {"jpy", "krw", "vnd"}

def _t(c):
    h = hub.Http("stripe_pay", "live"); j = h.req("GET", f"{B}/balance", headers=_hd(c, h)); return True, f"key valid ({'live' if j.get('livemode') else 'test'} mode)"

connections.CONN.setdefault("stripe_pay", dict(
    label="Stripe (payment links + invoices)", rows=[], login="Stripe account owner or admin",
    how="Developers > API keys > Create restricted key with WRITE on Products, Prices, Payment Links, Customers, Invoices and READ on Charges. "
        "Start with a TEST mode key (rk_test_...). Payment links are created straight away; invoices are only emailed after your tap.",
    fields=[F("secret_key", "Restricted key (rk_test_... or rk_live_...)"), F("default_currency", "Default currency (gbp, usd, eur)", False, False),
            F("account_id", "Connected account id (acct_..., filled in by Connect with Stripe)", False, False)], test=_t))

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

def practice(method, url, body):
    p = url.replace(B, "")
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
    "payment_link": {"gate": "write", "owner_only": True, "validate": _check_link, "run": run_link,
                     "describe": lambda p: f"Create a Stripe payment link for '{p.get('name')}' at {hub.fmt_money(p.get('amount'), p.get('currency', ''))}" + (f"/{p['interval']}" if p.get("interval") else "")},
    "invoice": {"gate": "send", "owner_only": True, "validate": _check_invoice, "run": run_invoice, "readback": readback_invoice,
                "describe": lambda p: f"Email a Stripe invoice to {p.get('email')} for {hub.fmt_money(p.get('amount'), p.get('currency', ''))} ({p.get('description') or 'Services'}), due in {p.get('days_due') or 7} days"},
    "payments": {"gate": None, "run": run_payments, "describe": lambda p: f"Read the state of invoice {p['invoice_id']} from Stripe" if p.get("invoice_id") else "Read the last 15 payments and invoice states"},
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
        if a["status"] != "done": X.action_card(turn, a, user); turn.say((a.get("error") or {}).get("message") or "Couldn't read payments."); return {"tool": "stripe_payments", "final": True}
        rows = a["result"]["rows"]
        X.table_card(turn, "stripe_pay", "Recent Stripe payments", [["when", "When"], ["amount", "Amount"], ["status", "Status"], ["who", "Customer"], ["what", "For"]], rows, X.mode_line("stripe_pay"))
        ok = [r for r in rows if r["status"] == "succeeded"]
        turn.step(sid, label=f"{len(rows)} recent payments", status="done"); turn.say(f"{len(ok)} successful payment(s) of the last {len(rows)}. {X.mode_line('stripe_pay')}")
        return {"tool": "stripe_payments", "final": True}

    def fast(t, tid, user):
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if R_LINK.search(t) and AMT.search(t): return go("stripe_link")
        if R_INV.search(t) and EMAIL.search(t) and AMT.search(t): return go("stripe_invoice")
        if R_PAY.search(t) and re.search(r"\b(?:stripe|payments|charges)\b", t, re.I): return go("stripe_payments")
    X.add_area_chat({"stripe_link": t_link, "stripe_invoice": t_invoice, "stripe_payments": t_pay}, "Stripe", fast,
                    "- stripe_link: create a Stripe payment link for a product at a price. stripe_invoice: email a Stripe invoice to someone (one-tap). stripe_payments: recent payments. args: none")
