"""Addendum 12 / Package 58: checkout truth. Exact money (integer minor units, Decimal, half-up), every price component shown before commitment
(price/currency/price version, shipping, tax, named fees, recurrence + cancellation, refund terms, contract version), real availability gates,
and order states where a thank-you page / payment initiation is never paid and paid is never settled. Two businesses (DEMO desk store in GBP,
DEMO bookkeeping subscription in USD), two tenants' manifests; offline, nothing charged."""
from dataclasses import replace
from decimal import Decimal
import pytest
from operator_ai import ecommerce as E

def _store():
    m = E.demo_manifest(tenant_id="t-desks", account_id="acct-desks")
    t = replace(m.terms, shipping_fee=Decimal("9.95"), free_shipping_threshold=Decimal("1000"), tax_inclusive=True, contract_version="desk-terms-2026-11")
    return replace(m, terms=t)

def _saas():
    v = E.Variant("demo_var_books_m", Decimal("29.99"), "USD", "in_stock", None, "DEMO-BOOKS-M", "Monthly close", price_version=3, recurrence="monthly")
    p = E.Product(product_id="demo_prod_books", title="DEMO Café bookkeeping", variants=(v,))
    terms = E.Terms(no_shipping=True, tax_inclusive=False, tax_rate=Decimal("0.0825"), fees=(("payment processing fee", Decimal("0.30")),),
                    returns="Refund within 14 days of the first charge (DEMO)", contract_version="books-msa-v3")
    return E.CatalogManifest(tenant_id="t-books", account_id="acct-books", store_id="s-books", catalog_id="c-books", provider="stripe", products=(p,),
                             terms=terms, demo=True, label="DEMO bookkeeping")

def test_physical_store_disclosure_exact_minor_units():
    d = E.checkout_disclosure(_store(), "demo_prod_desk", "demo_var_desk_120", qty=2)
    assert d["can_commit"] and d["missing"] == [] and d["blocked"] == []
    assert (d["unit_minor"], d["subtotal_minor"], d["shipping_minor"], d["tax_minor"], d["total_minor"]) == (49900, 99800, 995, 0, 100795)
    assert d["display"]["total"] == "GBP 1,007.95" and d["tax_line"] == "included in the prices shown" and d["contract_version"] == "desk-terms-2026-11"
    assert d["returns"] and d["price_version"] == 1 and "stock" not in str({k: v for k, v in d.items() if k != "never_shown"}).lower()
    # free shipping only when the real threshold is met
    assert E.checkout_disclosure(_store(), "demo_prod_desk", "demo_var_desk_120", qty=3)["shipping_minor"] == 0
    # real availability decides: out of stock / not enough stock cannot commit
    assert not E.checkout_disclosure(_store(), "demo_prod_desk", "demo_var_desk_160")["can_commit"]
    over = E.checkout_disclosure(_store(), "demo_prod_desk", "demo_var_desk_120", qty=13); assert not over["can_commit"] and over["blocked"]

def test_unknown_terms_block_commitment():
    d = E.checkout_disclosure(E.demo_manifest(), "demo_prod_desk", "demo_var_desk_120")
    assert not d["can_commit"] and {"shipping cost", "tax treatment", "contract / terms version"} <= set(d["missing"]) and d["total_minor"] is None

def test_subscription_disclosure_recurrence_tax_fee_and_cancellation():
    m = _saas()
    d = E.checkout_disclosure(m, "demo_prod_books", "demo_var_books_m")
    assert "cancellation terms for a recurring price" in d["missing"] and not d["can_commit"]          # recurring price without cancel terms
    m2 = replace(m, terms=replace(m.terms, cancellation="Cancel any time before the next monthly charge (DEMO)"))
    d = E.checkout_disclosure(m2, "demo_prod_books", "demo_var_books_m")
    # 29.99 + 0.30 fee = 3029 cents; 8.25% tax = 249.89 -> 250 (half-up); total 3279
    assert d["can_commit"] and (d["subtotal_minor"], d["fees_minor"], d["tax_minor"], d["total_minor"]) == (2999, [("payment processing fee", 30)], 250, 3279)
    assert d["display"]["recurring"] == "USD 32.79 every month" and d["price_version"] == 3 and d["shipping_minor"] == 0
    assert E.to_minor("0.1", "USD") + E.to_minor("0.2", "USD") == E.to_minor("0.3", "USD") == 30 and E.to_minor("1999", "JPY") == 1999

def test_order_states_thank_you_is_not_payment_paid_is_not_settled_refund_reconciles():
    d = E.checkout_disclosure(_store(), "demo_prod_desk", "demo_var_desk_120", qty=2)
    o = E.Order("ord-1", "member-a", d)
    for k in ("thank_you_page", "redirect", "client_success", "payment_initiated"):
        assert o.apply({"kind": k, "verified": True})["changed"] is False and o.state == "initiated" and not o.counts_as_revenue
    assert o.apply({"kind": "payment_readback", "verified": False, "amount_minor": 100795, "currency": "GBP", "disclosure_hash": d["disclosure_hash"]})["changed"] is False
    bad = o.apply({"kind": "payment_readback", "verified": True, "amount_minor": 99800, "currency": "GBP", "disclosure_hash": d["disclosure_hash"]})
    assert not bad["changed"] and "does not match" in bad["why"]
    assert o.apply({"kind": "payout_readback", "verified": True, "payout_id": "po"})["changed"] is False     # nothing paid yet
    assert o.apply({"kind": "payment_readback", "verified": True, "amount_minor": 100795, "currency": "GBP", "disclosure_hash": d["disclosure_hash"], "payment_id": "pi_1"})["state"] == "paid"
    assert o.counts_as_revenue and not o.cash_settled and o.entitlement == "active"
    assert o.apply({"kind": "payout_readback", "verified": True, "payout_id": "po_1"})["state"] == "settled" and o.cash_settled
    rec = {"member_id": "member-a", "steps": [{"n": 1, "status": "pending"}]}; other = {"member_id": "member-b", "steps": [{"n": 1, "status": "pending"}]}
    with pytest.raises(E.EcommerceError): E.reconcile_refund(o, [rec])
    assert o.apply({"kind": "refund_readback", "verified": True, "refund_id": "re_1"})["state"] == "refunded"
    r = E.reconcile_refund(o, [rec, other])
    assert r == {"order_id": "ord-1", "entitlement": "revoked", "communications": "suppressed", "stopped_proposals": 1}
    # a changed disclosure (new price version) does not match an old payment
    c = E.Order("ord-2", "member-b", E.checkout_disclosure(_saas_cancel(), "demo_prod_books", "demo_var_books_m"))
    assert c.apply({"kind": "cancel"})["state"] == "canceled" and c.communications == "suppressed"

def _saas_cancel():
    m = _saas(); return replace(m, terms=replace(m.terms, cancellation="Cancel any time (DEMO)"))

def test_disclosure_hash_binds_price_version():
    m = _saas_cancel(); d1 = E.checkout_disclosure(m, "demo_prod_books", "demo_var_books_m")
    v2 = replace(m.products[0].variants[0], price=Decimal("34.99"), price_version=4)
    m2 = replace(m, products=(replace(m.products[0], variants=(v2,)),))
    d2 = E.checkout_disclosure(m2, "demo_prod_books", "demo_var_books_m")
    assert d1["disclosure_hash"] != d2["disclosure_hash"] and d2["price_version"] == 4
    o = E.Order("ord-3", "member-c", d2)
    stale = o.apply({"kind": "payment_readback", "verified": True, "amount_minor": d1["total_minor"], "currency": "USD", "disclosure_hash": d1["disclosure_hash"]})
    assert not stale["changed"] and o.state == "initiated"
    with pytest.raises(E.EcommerceError): E.Variant("v", Decimal("1"), "USD", recurrence="fortnightly-ish")
