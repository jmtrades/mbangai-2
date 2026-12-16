"""QuickBooks Online through Intuit OAuth (oauth_connect PROV["quickbooks"], scope com.intuit.quickbooks.accounting).
Connect stores the access token and the company's realm id (Intuit returns realmId with the code). API host follows
OPERATOR_QUICKBOOKS_MODE: sandbox-quickbooks.api.intuit.com by default, quickbooks.api.intuit.com when live. One collected app id/secret
pair is used for both; a dedicated production app may be needed at go-live (Intuit issues separate development/production keys).
  create_customer   add a customer (write gate)
  create_item       add a service item with its income account (write gate)
  create_invoice    an invoice for a customer (write gate; not emailed)
  send_invoice      email an invoice to the customer (send gate)
  record_payment    record a payment received against an invoice (write gate: bookkeeping, no money moves)
  create_expense    record an expense (write gate)
Every write passes Intuit's requestid (from the approval) so a retry is answered with the first result. Practice never calls out."""
import re
from .. import connections, exec_hub as hub, oauth_connect

F = connections.F
MINOR = "75"


def live_mode(): return (oauth_connect.env("OPERATOR_QUICKBOOKS_MODE") or "sandbox").strip().lower() == "live"
def host(): return "https://quickbooks.api.intuit.com" if live_mode() else "https://sandbox-quickbooks.api.intuit.com"


def _realm(ctx):
    r = str(ctx["conn"].get("realm_id") or "").strip() if ctx["mode"] == "live" else "9130000000000000"
    if not r.isdigit(): raise hub.ExError("QuickBooks didn't say which company this is.", "Press Connect again.", "setup")
    return r


def _base(ctx): return f"{host()}/v3/company/{_realm(ctx)}"


def _H(ctx):
    if ctx["mode"] != "live": return {}
    return {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Accept": "application/json", "Content-Type": "application/json"}


def _q(h, write=True):
    q = {"minorversion": MINOR}
    if write: q["requestid"] = f"mbang-{h.action or 'x'}-{len(h.calls)}"[:50]
    return q


def _amt(p, key="amount"):
    try: v = round(float(p.get(key)), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the amount as a number.", "", "invalid")
    if not 0.01 <= v <= 1000000: raise hub.ExError("The amount must be between 0.01 and 1,000,000.", "", "invalid")
    return v


def _id(p, key, label):
    v = str(p.get(key) or "").strip()
    if not v.isdigit(): raise hub.ExError(f"Give the QuickBooks {label} id (a number).", "", "invalid")
    return v


def _email(p, key="email"):
    e = str(p.get(key) or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e): raise hub.ExError("Give a valid email address.", "", "invalid")
    return e


def _t(c):
    r = str(c.get("realm_id") or "")
    if not r.isdigit(): return (False, "QuickBooks didn't return a company id: press Connect again")
    j = hub.Http("quickbooks", "live").req("GET", f"{host()}/v3/company/{r}/companyinfo/{r}", params={"minorversion": MINOR},
                                           headers={"Authorization": f"Bearer {c['token']}", "Accept": "application/json"}) or {}
    n = (j.get("CompanyInfo") or {}).get("CompanyName")
    return (True, f"QuickBooks company {n} connected ({'live' if live_mode() else 'sandbox'})") if n else (False, "QuickBooks didn't confirm the company")


connections.CONN.setdefault("quickbooks", dict(label="QuickBooks", rows=[], login="Your QuickBooks Online admin login",
    how="Press Connect, sign in to Intuit and pick the company.",
    fields=[F("token", "Access token (filled in by Connect)"), F("realm_id", "Company (realm) id (filled in by Connect)", secret=False)], test=_t))


def _post(h, ctx, path, body, params=None):
    return h.req("POST", f"{_base(ctx)}/{path}", headers=_H(ctx), params=params or _q(h), json_body=body) or {}


def run_customer(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("Give the customer's name.", "", "invalid")
    body = {"DisplayName": name[:100]}
    if p.get("email"): body["PrimaryEmailAddr"] = {"Address": _email(p)}
    j = _post(h, ctx, "customer", body)
    return {"customer_id": (j.get("Customer") or {}).get("Id"), "name": name}


def run_item(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("Give the item a name.", "", "invalid")
    body = {"Name": name[:100], "Type": "Service", "IncomeAccountRef": {"value": _id(p, "income_account_id", "income account")}}
    if p.get("price") not in (None, ""): body["UnitPrice"] = _amt(p, "price")
    j = _post(h, ctx, "item", body)
    return {"item_id": (j.get("Item") or {}).get("Id"), "name": name}


def run_invoice(h, p, ctx):
    body = {"CustomerRef": {"value": _id(p, "customer_id", "customer")},
            "Line": [{"Amount": _amt(p), "DetailType": "SalesItemLineDetail", "Description": str(p.get("description") or "")[:4000],
                      "SalesItemLineDetail": {"ItemRef": {"value": str(p.get("item_id") or "1")}}}]}
    if p.get("due_date"):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(p["due_date"])): raise hub.ExError("Give the due date as YYYY-MM-DD.", "", "invalid")
        body["DueDate"] = p["due_date"]
    if p.get("email"): body["BillEmail"] = {"Address": _email(p)}
    inv = _post(h, ctx, "invoice", body).get("Invoice") or {}
    return {"invoice_id": inv.get("Id"), "number": inv.get("DocNumber"), "total": inv.get("TotalAmt")}


def run_send(h, p, ctx):
    iid = _id(p, "invoice_id", "invoice")
    q = _q(h)
    if p.get("email"): q["sendTo"] = _email(p)
    inv = h.req("POST", f"{_base(ctx)}/invoice/{iid}/send", headers={**_H(ctx), "Content-Type": "application/octet-stream"} if ctx["mode"] == "live" else {},
                params=q) or {}
    inv = inv.get("Invoice") or {}
    return {"invoice_id": iid, "email_status": inv.get("EmailStatus"), "sent_to": (inv.get("BillEmail") or {}).get("Address") or p.get("email")}


def run_payment(h, p, ctx):
    amt = _amt(p)
    body = {"CustomerRef": {"value": _id(p, "customer_id", "customer")}, "TotalAmt": amt,
            "Line": [{"Amount": amt, "LinkedTxn": [{"TxnId": _id(p, "invoice_id", "invoice"), "TxnType": "Invoice"}]}]}
    j = _post(h, ctx, "payment", body)
    return {"payment_id": (j.get("Payment") or {}).get("Id"), "amount": amt}


def run_expense(h, p, ctx):
    amt = _amt(p)
    body = {"PaymentType": str(p.get("payment_type") or "Cash") if p.get("payment_type") in ("Cash", "Check", "CreditCard") else "Cash",
            "AccountRef": {"value": _id(p, "payment_account_id", "bank/card account")},
            "Line": [{"Amount": amt, "DetailType": "AccountBasedExpenseLineDetail", "Description": str(p.get("description") or "")[:4000],
                      "AccountBasedExpenseLineDetail": {"AccountRef": {"value": _id(p, "expense_account_id", "expense account")}}}]}
    j = _post(h, ctx, "purchase", body)
    return {"expense_id": (j.get("Purchase") or {}).get("Id"), "amount": amt}


def _shown(h, ctx, path, key, oid, what):
    """Phase H read-back: one GET by id in the same company; QuickBooks wraps the object under `key`."""
    oid = str(oid or "")
    o = ((h.req("GET", f"{_base(ctx)}/{path}/{oid}", headers=_H(ctx), params=_q(h, False)) or {}).get(key) or {}) if oid else {}
    if not oid or str(o.get("Id") or "") != oid: raise hub.ExError(f"QuickBooks doesn't show that {what}.", "Check it in QuickBooks.", "not_found")
    return o


def _verify(path, key, res_key, what):
    def v(h, p, res, ctx):
        _shown(h, ctx, path, key, res.get(res_key), what); return {}
    v.__doc__ = f"Phase H: read the {what} back from QuickBooks before chat says it was recorded."
    return v


verify_customer = _verify("customer", "Customer", "customer_id", "customer")
verify_item = _verify("item", "Item", "item_id", "item")
verify_invoice = _verify("invoice", "Invoice", "invoice_id", "invoice")
verify_payment = _verify("payment", "Payment", "payment_id", "payment")
verify_expense = _verify("purchase", "Purchase", "expense_id", "expense")


def verify_send(h, p, res, ctx):
    """Phase H: read the invoice back from QuickBooks; after a send its EmailStatus is EmailSent."""
    inv = _shown(h, ctx, "invoice", "Invoice", res.get("invoice_id"), "invoice")
    if inv.get("EmailStatus") not in (None, "EmailSent"): raise hub.ExError("QuickBooks doesn't show that invoice as emailed.", "Check the invoice in QuickBooks before sending it again.", "not_found")
    return {}


def practice(method, url, body):
    for k, key in (("/customer", "Customer"), ("/item", "Item"), ("/payment", "Payment"), ("/purchase", "Purchase")):
        if url.endswith(k): return {key: {"Id": "101"}}
    if url.endswith("/invoice"): return {"Invoice": {"Id": "130", "DocNumber": "1001", "TotalAmt": (body.get("Line") or [{}])[0].get("Amount")}}
    if url.endswith("/send"): return {"Invoice": {"Id": "130", "EmailStatus": "EmailSent"}}
    return {}


hub.area("quickbooks", "QuickBooks", "quickbooks", {
    "create_customer": {"gate": "write", "run": run_customer, "verify": verify_customer, "describe": lambda p: f"Add QuickBooks customer {p.get('name')}"},
    "create_item": {"gate": "write", "run": run_item, "verify": verify_item, "describe": lambda p: f"Add QuickBooks service item {p.get('name')}"},
    "create_invoice": {"gate": "write", "run": run_invoice, "verify": verify_invoice, "describe": lambda p: f"Create a QuickBooks invoice for {p.get('amount')} to customer {p.get('customer_id')} (not emailed)"},
    "send_invoice": {"gate": "send", "run": run_send, "verify": verify_send, "describe": lambda p: f"Email QuickBooks invoice {p.get('invoice_id')}" + (f" to {p.get('email')}" if p.get("email") else "")},
    "record_payment": {"gate": "write", "run": run_payment, "verify": verify_payment, "describe": lambda p: f"Record a {p.get('amount')} payment on QuickBooks invoice {p.get('invoice_id')}"},
    "create_expense": {"gate": "write", "run": run_expense, "verify": verify_expense, "describe": lambda p: f"Record a {p.get('amount')} expense in QuickBooks"},
}, practice, live_note="Sandbox company until the owner switches QuickBooks to live. Customers, items, draft invoices and expenses are created straight away; sending an invoice or recording a payment waits for your approval.", test=_t)
