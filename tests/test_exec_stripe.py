"""Stripe: form-encoded shapes, Bearer + Idempotency-Key, link ungated, invoice gated (customer reuse, finalize, send)."""
import json, pytest
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import stripe_pay as SP
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"secret_key": "rk_test_secret"}

def test_payment_link_live_waits_for_tap_then_shapes(net):
    """Package 17/41: a live payment link is a write to the Stripe account, so it waits for the owner's tap (was: ran at once)."""
    net.on("POST", "/v1/prices", {"id": "price_1"}); net.on("POST", "/v1/payment_links", {"id": "plink_1", "url": "https://buy.stripe.com/x"})
    net.on("GET", "/v1/payment_links/plink_1", {"id": "plink_1", "url": "https://buy.stripe.com/x"})   # Phase H: read back before "done"
    t = tenant("stripe_pay", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", {"name": "Coaching Call", "amount": 150, "currency": "gbp"}, OWNER)
        assert a["status"] == "awaiting" and a["summary"]["gate"] == "write" and net.calls == []   # nothing reached Stripe before the tap
        a = hub.decide(a["id"], "approved", OWNER)
    assert a["status"] == "done" and a["result"]["url"] == "https://buy.stripe.com/x" and a["result"]["amount"] == "GBP 150.00"
    assert a["result"]["confirmed"] is True and a["result"]["link"] == "https://buy.stripe.com/x"
    p, l, rb = net.calls   # the two writes, then exactly one read-back
    assert (p["method"], l["method"], rb["method"]) == ("POST", "POST", "GET") and rb["url"] == "https://api.stripe.com/v1/payment_links/plink_1" and "Idempotency-Key" not in rb["headers"]
    assert p["data"] == {"currency": "gbp", "unit_amount": 15000, "product_data[name]": "Coaching Call"} and p["headers"]["Authorization"] == "Bearer rk_test_secret"
    assert p["headers"]["Idempotency-Key"].endswith("-price") and l["data"] == {"line_items[0][price]": "price_1", "line_items[0][quantity]": 1}
    assert "rk_test_secret" not in json.dumps(a)

def test_recurring_and_limits(net):
    net.on("POST", "/v1/prices", {"id": "p"}); net.on("POST", "/v1/payment_links", {"url": "u"}); t = tenant("stripe_pay", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "payment_link", {"name": "Club", "amount": 47, "currency": "usd", "interval": "month"}, OWNER)
        assert a["status"] == "awaiting"; hub.decide(a["id"], "approved", OWNER)     # live write: tap first (was: ran at once)
        bad = hub.propose("stripe_pay", "payment_link", {"name": "Huge", "amount": 250000, "currency": "usd"}, OWNER)
    assert net.calls[0]["data"]["recurring[interval]"] == "month" and bad["status"] == "failed" and bad["error"]["kind"] == "invalid"   # the amount check still refuses before anything is queued

def test_invoice_gated_full_flow_reuses_customer(net):
    net.on("GET", "/v1/customers", {"data": [{"id": "cus_9"}]}); net.on("POST", "/v1/invoices/in_1/finalize", {"hosted_invoice_url": "https://invoice.stripe.com/i/1"})
    net.on("POST", "/v1/invoices/in_1/send", {"id": "in_1"}); net.on("POST", "/v1/invoiceitems", {"id": "ii"}); net.on("POST", "/v1/invoices", {"id": "in_1"})
    net.on("GET", "/v1/invoices/in_1", {"id": "in_1", "status": "open", "hosted_invoice_url": "https://invoice.stripe.com/i/1"})   # Phase H: read back before "done"
    t = tenant("stripe_pay", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("stripe_pay", "invoice", {"email": "sam@example.com", "amount": 500, "currency": "gbp", "description": "March coaching"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["url"] == "https://invoice.stripe.com/i/1"
    assert d["result"]["confirmed"] is True and d["result"]["link"] == "https://invoice.stripe.com/i/1"
    seq = [(c["method"], c["url"].split("/v1")[1]) for c in net.calls]
    assert seq == [("GET", "/customers"), ("POST", "/invoices"), ("POST", "/invoiceitems"), ("POST", "/invoices/in_1/finalize"), ("POST", "/invoices/in_1/send"),
                   ("GET", "/invoices/in_1")]   # the original flow, then one read-back
    assert net.calls[1]["data"]["collection_method"] == "send_invoice" and net.calls[2]["data"]["amount"] == 50000 and net.calls[2]["data"]["invoice"] == "in_1"

def test_card_error_maps_and_coach_cannot_approve(net):
    net.on("POST", "/v1/prices", Resp(401, {"error": {"message": "Invalid API Key provided"}})); t = tenant("stripe_pay", CONN, live=True)
    with tenancy.use(t):
        e = hub.propose("stripe_pay", "payment_link", {"name": "X", "amount": 10, "currency": "gbp"}, OWNER)
        assert e["status"] == "awaiting"; e = hub.decide(e["id"], "approved", OWNER)    # live write: the provider error surfaces after the tap (was: at proposal)
        a = hub.propose("stripe_pay", "invoice", {"email": "s@example.com", "amount": 5, "currency": "gbp"}, COACH)
        assert a["status"] == "failed" and a["error"]["kind"] == "role"   # Package 41: a coach cannot even propose a live money op (was: awaiting)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)
    assert e["status"] == "failed" and e["error"]["kind"] == "auth"

def test_parse_amount():
    assert SP.parse_amount("link for X at £1,497.50") == (1497.5, "gbp") and SP.parse_amount("invoice 300 usd") == (300.0, "usd") and SP.parse_amount("nothing") == (None, None)

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("make a payment link for Coaching Call at £150") == "stripe_link"
    assert tool("invoice sam@example.com £500 for March coaching") == "stripe_invoice"
    assert tool("show my recent stripe payments") == "stripe_payments"
    t = tenant()
    with tenancy.use(t):
        tl = T("make a payment link for Coaching Call at £150 a month"); X.TOOLS["stripe_link"](tl, 1, {}, OWNER)
        assert "Coaching Call" in tl.said[-1] and "GBP 150.00/month" in tl.said[-1]
        al = tl.cards("ex_action")[-1]["action"]   # Package 41: a payment link waits for the tap in practice too (was: created at once)
        assert al["status"] == "awaiting" and "Nothing has been sent or spent yet" in tl.said[-1] and "PRACTICE" in tl.said[-1]
        dl = hub.decide(al["id"], "approved", OWNER); assert dl["status"] == "done" and dl["result"]["url"] == "https://buy.stripe.com/practice-only"
        ti = T("invoice sam@example.com £500 for March coaching, due in 14 days"); X.TOOLS["stripe_invoice"](ti, 1, {}, OWNER)
        a = ti.cards("ex_action")[-1]["action"]; assert a["status"] == "awaiting" and a["payload"]["description"] == "March coaching" and a["payload"]["days_due"] == 14
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done", d["error"]
        tp = T("show my stripe payments"); X.TOOLS["stripe_payments"](tp, 1, {}, OWNER); assert "1 successful" in tp.said[-1]
    assert net.calls == []

def test_link_name_after_price(net):
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    t = tenant()
    with tenancy.use(t):
        tn = T("Make a payment link for £97 called Strategy Session"); X.TOOLS["stripe_link"](tn, 1, {}, OWNER)
        a = tn.cards("ex_action")[-1]["action"]; assert a["payload"]["name"] == "Strategy Session" and a["payload"]["amount"] == 97
