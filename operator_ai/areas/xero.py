"""Xero through OAuth 2.0 + PKCE (oauth_connect PROV["xero"]). Granular scopes (Xero rejects the legacy umbrella
accounting.transactions for apps created on or after 2 March 2026); OPERATOR_XERO_SCOPES overrides.
Connect reads GET api.xero.com/connections: one organisation -> tenant_id is filled in; several -> the card lists them and the member
pastes the one to use. Every Accounting API call carries Xero-tenant-id.
  create_contact          add a contact (write gate)
  create_invoice          a sales invoice, draft unless "authorise" is set (write gate; not emailed)
  email_invoice           Xero emails an authorised invoice to the contact (send gate)
  record_payment          record a payment received against an invoice (write gate: bookkeeping, no money moves)
  create_bank_transaction record money spent or received on a bank account (write gate)
Writes carry an Idempotency-Key from the approval. Practice never calls out."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.xero.com/api.xro/2.0"
UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def _tenant(ctx):
    t = str(ctx["conn"].get("tenant_id") or "").strip() if ctx["mode"] == "live" else "00000000-0000-0000-0000-000000000001"
    if not re.fullmatch(UUID, t): raise hub.ExError("Pick which Xero organisation to use.", "Paste its tenant id on the Xero card.", "setup")
    return t


def _H(h, ctx, write=False):
    if ctx["mode"] != "live": return {}
    hd = {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Xero-tenant-id": _tenant(ctx), "Accept": "application/json", "Content-Type": "application/json"}
    if write: hd["Idempotency-Key"] = f"mbang-{h.action or 'x'}-{len(h.calls)}"
    return hd


def _uuid(p, key, label):
    v = str(p.get(key) or "").strip()
    if not re.fullmatch(UUID, v): raise hub.ExError(f"Give the Xero {label} id.", "", "invalid")
    return v


def _amt(p, key="amount"):
    try: v = round(float(p.get(key)), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the amount as a number.", "", "invalid")
    if not 0.01 <= v <= 1000000: raise hub.ExError("The amount must be between 0.01 and 1,000,000.", "", "invalid")
    return v


def _code(p, key, label):
    v = str(p.get(key) or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,10}", v): raise hub.ExError(f"Give the Xero {label} account code.", "It's on the Chart of Accounts.", "invalid")
    return v


def _date(p, key):
    v = str(p.get(key) or "").strip()
    if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v): raise hub.ExError("Give dates as YYYY-MM-DD.", "", "invalid")
    return v or None


def _t(c):
    t = str(c.get("tenant_id") or "")
    if not re.fullmatch(UUID, t): return (False, "Pick the Xero organisation (paste its tenant id)")
    j = hub.Http("xero", "live").req("GET", f"{API}/Organisation", headers={"Authorization": f"Bearer {c['token']}", "Xero-tenant-id": t, "Accept": "application/json"}) or {}
    o = (j.get("Organisations") or [{}])[0]
    return (True, f"Xero organisation {o.get('Name')} connected") if o.get("Name") else (False, "Xero didn't confirm that organisation")


connections.CONN.setdefault("xero", dict(label="Xero", rows=[], login="Your Xero login (adviser or standard user with invoicing)",
    how="Press Connect and allow MBang AI. If you have several organisations, paste the tenant id of the one to use.",
    fields=[F("token", "Access token (filled in by Connect)"), F("tenant_id", "Organisation (tenant) id", secret=False)], test=_t))


def _one(j, key):
    return (j.get(key) or [{}])[0]


def run_contact(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("Give the contact's name.", "", "invalid")
    c = {"Name": name[:255]}
    if p.get("email"):
        e = str(p["email"]).strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e): raise hub.ExError("Give a valid email address.", "", "invalid")
        c["EmailAddress"] = e
    j = h.req("POST", f"{API}/Contacts", headers=_H(h, ctx, True), json_body={"Contacts": [c]}) or {}
    return {"contact_id": _one(j, "Contacts").get("ContactID"), "name": name}


def run_invoice(h, p, ctx):
    inv = {"Type": "ACCREC", "Contact": {"ContactID": _uuid(p, "contact_id", "contact")}, "Status": "AUTHORISED" if p.get("authorise") else "DRAFT",
           "LineItems": [{"Description": str(p.get("description") or "Services")[:4000], "Quantity": 1, "UnitAmount": _amt(p), "AccountCode": _code(p, "account_code", "sales")}]}
    for k, x in (("Date", _date(p, "date")), ("DueDate", _date(p, "due_date"))):
        if x: inv[k] = x
    if p.get("currency"): inv["CurrencyCode"] = str(p["currency"]).upper()[:3]
    j = h.req("POST", f"{API}/Invoices", headers=_H(h, ctx, True), json_body={"Invoices": [inv]}) or {}
    o = _one(j, "Invoices")
    return {"invoice_id": o.get("InvoiceID"), "number": o.get("InvoiceNumber"), "status": o.get("Status"), "total": o.get("Total")}


def run_email(h, p, ctx):
    iid = _uuid(p, "invoice_id", "invoice")
    h.req("POST", f"{API}/Invoices/{iid}/Email", headers=_H(h, ctx, True), json_body={})
    return {"invoice_id": iid, "emailed": True}


def run_payment(h, p, ctx):
    body = {"Invoice": {"InvoiceID": _uuid(p, "invoice_id", "invoice")}, "Account": {"Code": _code(p, "account_code", "bank")}, "Amount": _amt(p)}
    if _date(p, "date"): body["Date"] = p["date"]
    j = h.req("PUT", f"{API}/Payments", headers=_H(h, ctx, True), json_body=body) or {}
    return {"payment_id": _one(j, "Payments").get("PaymentID"), "amount": body["Amount"]}


def run_bank(h, p, ctx):
    kind = str(p.get("type") or "SPEND").upper()
    if kind not in ("SPEND", "RECEIVE"): raise hub.ExError("Type must be SPEND or RECEIVE.", "", "invalid")
    bt = {"Type": kind, "Contact": {"ContactID": _uuid(p, "contact_id", "contact")}, "BankAccount": {"Code": _code(p, "bank_account_code", "bank")},
          "LineItems": [{"Description": str(p.get("description") or "")[:4000] or kind.title(), "Quantity": 1, "UnitAmount": _amt(p), "AccountCode": _code(p, "account_code", "expense/income")}]}
    if _date(p, "date"): bt["Date"] = p["date"]
    j = h.req("PUT", f"{API}/BankTransactions", headers=_H(h, ctx, True), json_body={"BankTransactions": [bt]}) or {}
    return {"bank_transaction_id": _one(j, "BankTransactions").get("BankTransactionID"), "type": kind}


def _verify(path, key, idf, res_key, what):
    """Phase H read-back: one GET by id in the same organisation; Xero answers a one-item list under `key`."""
    def v(h, p, res, ctx):
        oid = str(res.get(res_key) or "")
        o = _one(h.req("GET", f"{API}/{path}/{oid}", headers=_H(h, ctx)) or {}, key) if oid else {}
        if not oid or str(o.get(idf) or "").lower() != oid.lower(): raise hub.ExError(f"Xero doesn't show that {what}.", "Check it in Xero.", "not_found")
        return {}
    v.__doc__ = f"Phase H: read the {what} back from Xero before chat says it was recorded."
    return v


verify_contact = _verify("Contacts", "Contacts", "ContactID", "contact_id", "contact")
verify_invoice = _verify("Invoices", "Invoices", "InvoiceID", "invoice_id", "invoice")
verify_payment = _verify("Payments", "Payments", "PaymentID", "payment_id", "payment")
verify_bank = _verify("BankTransactions", "BankTransactions", "BankTransactionID", "bank_transaction_id", "bank transaction")


def practice(method, url, body):
    z ="00000000-0000-0000-0000-0000000000"
    if url.endswith("/Contacts"): return {"Contacts": [{"ContactID": z + "0a"}]}
    if url.endswith("/Invoices"): return {"Invoices": [{"InvoiceID": z + "0b", "InvoiceNumber": "INV-0001", "Status": (body.get("Invoices") or [{}])[0].get("Status"), "Total": 0}]}
    if url.endswith("/Payments"): return {"Payments": [{"PaymentID": z + "0c"}]}
    if url.endswith("/BankTransactions"): return {"BankTransactions": [{"BankTransactionID": z + "0d"}]}
    return {}


hub.area("xero", "Xero", "xero", {
    "create_contact": {"gate": "write", "run": run_contact, "verify": verify_contact, "describe": lambda p: f"Add Xero contact {p.get('name')}"},
    "create_invoice": {"gate": "write", "run": run_invoice, "verify": verify_invoice, "describe": lambda p: f"Create {'an authorised' if p.get('authorise') else 'a draft'} Xero invoice for {p.get('amount')} (not emailed)"},
    "email_invoice": {"gate": "send", "run": run_email, "no_verify": "Xero has no read that shows an invoice email went out; reading the invoice would only show it exists.", "describe": lambda p: f"Have Xero email invoice {p.get('invoice_id')} to the contact"},
    "record_payment": {"gate": "write", "run": run_payment, "verify": verify_payment, "describe": lambda p: f"Record a {p.get('amount')} payment on Xero invoice {p.get('invoice_id')}"},
    "create_bank_transaction": {"gate": "write", "run": run_bank, "verify": verify_bank, "describe": lambda p: f"Record a Xero bank {str(p.get('type') or 'SPEND').lower()} of {p.get('amount')}"},
}, practice, live_note="Every change waits for your approval. Invoices are drafts unless you ask to authorise them.", test=_t)
