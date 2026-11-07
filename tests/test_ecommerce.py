"""Package 58: ecommerce catalogue manifest, signed native events, truthful recovery/complementary proposals, copy validator.
Controlled/offline: DEMO fixtures only; nothing is sent, fed, published or charged. Proposals always carry outgoing + approval_required."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from dataclasses import replace
import pytest

from operator_ai import ecommerce as E

KEY = "DEMO-signing-key-not-a-secret"
T0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)
H = timedelta(hours=1); D = timedelta(days=1)


def _ev(m, kind, member="m1", product="demo_prod_desk", variant="demo_var_desk_120", price="499.00", at=T0, eid=None, **kw):
    return E.bind_event(m, KEY, event_id=eid or f"{kind}-{member}-{at.isoformat()}", kind=kind, member_id=member, product_id=product,
                        variant_id=variant, price=price, currency="GBP", at=at, **kw)


def _member(member="m1", **kw):
    return E.MemberState(member_id=member, consent={"email": True, "ads": True}, **kw)


def test_manifest_is_typed_labelled_demo_and_unverified_until_readback():
    m = E.demo_manifest()
    s = m.summary()
    assert m.demo and m.label.startswith(E.DEMO_LABEL) and s["label"].startswith("DEMO")
    assert m.provider_status == "unverified" and s["provider_status"] == "unverified"   # no readback -> never claimed supported
    assert len(s["catalog_hash"]) == 64 and s["catalog_hash"] == m.catalog_hash()
    assert all(i.license for p in m.products for i in p.images)
    # a readback bound to ANOTHER catalogue/provider does not upgrade the status
    rb_other = E.ProviderReadback(provider="shopify", catalog_id="someone-elses", feed_supported=True, fetched_at=T0)
    assert replace(m, readback=rb_other).provider_status == "unverified"
    rb_no = E.ProviderReadback(provider="shopify", catalog_id=m.catalog_id, feed_supported=False, fetched_at=T0)
    assert replace(m, readback=rb_no).provider_status == "unsupported"
    rb_yes = E.ProviderReadback(provider="shopify", catalog_id=m.catalog_id, feed_supported=True, fetched_at=T0, feed_id="feed_1")
    assert replace(m, readback=rb_yes).provider_status == "supported"
    # the hash changes when a price changes (stale-price detection depends on it)
    desk = m.product("demo_prod_desk")
    v2 = replace(desk.variants[0], price=Decimal("479.00"))
    m2 = replace(m, products=(replace(desk, variants=(v2,) + desk.variants[1:]),) + m.products[1:], version=2)
    assert m2.catalog_hash() != m.catalog_hash()


def test_manifest_rejects_unlicensed_images_and_bad_values():
    with pytest.raises(E.EcommerceError):
        E.Product(product_id="p", title="x", variants=(E.Variant("v", Decimal("1"), "GBP", "in_stock"),), images=(E.ImageRef(url="u", license=""),))
    with pytest.raises(E.EcommerceError):
        E.Variant("v", Decimal("1"), "GBP", "plenty")
    with pytest.raises(E.EcommerceError):
        E.Variant("v", Decimal("-1"), "GBP", "in_stock")
    with pytest.raises(E.EcommerceError):
        E.CatalogManifest(tenant_id="", account_id="a", store_id="s", catalog_id="c", provider="shopify", products=())


def test_page_view_is_never_an_order_and_purchase_needs_paid_readback():
    m = E.demo_manifest()
    assert not _ev(m, "viewed").is_order and not _ev(m, "add_to_cart").is_order and not _ev(m, "checkout").is_order
    assert not _ev(m, "checkout", payment_state="paid").is_order            # a checkout step with a 'paid' flag is still not an order
    bare = _ev(m, "purchased")
    assert bare.payment_state == "unknown" and not bare.is_order            # purchase without payment readback is NOT paid
    assert _ev(m, "purchased", payment_state="paid", payment_ref="pi_demo").is_order
    assert _ev(m, "refund").payment_state == "refunded"
    with pytest.raises(E.EcommerceError):
        _ev(m, "wishlist")


def test_cross_member_store_catalog_mismatch_fails_closed():
    m = E.demo_manifest()
    other_store = E.demo_manifest(store_id="other-store")
    other_tenant = E.demo_manifest(tenant_id="other-tenant")
    ev = _ev(m, "add_to_cart")
    assert E.verify_event(m, ev, KEY, "m1") == []
    assert "member_mismatch" in E.verify_event(m, ev, KEY, "m2")
    assert "store_id_mismatch" in E.verify_event(other_store, ev, KEY)
    assert "tenant_id_mismatch" in E.verify_event(other_tenant, ev, KEY)
    foreign = replace(ev, catalog_id="other-catalog")                         # catalogue id swapped after signing
    r = E.verify_event(m, foreign, KEY)
    assert "catalog_id_mismatch" in r and "signature_mismatch" in r
    # a ledger for another store never accepts the event; a proposal from a mismatched ledger is suppressed
    led = E.EventLedger(other_store, KEY)
    assert led.ingest(ev)["accepted"] is False
    assert E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)["reason"] == "ledger_scope_mismatch"


def test_signature_tamper_stale_price_variant_mismatch_suppress():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY)
    good = _ev(m, "add_to_cart")
    tampered = replace(good, price=Decimal("1.00"))                           # price changed after signing
    assert "signature_mismatch" in E.verify_event(m, tampered, KEY)
    assert led.ingest(tampered)["accepted"] is False
    wrong_key = E.bind_event(m, "other-key", event_id="x", kind="add_to_cart", member_id="m1", product_id="demo_prod_desk",
                             variant_id="demo_var_desk_120", price="499.00", currency="GBP", at=T0)
    assert led.ingest(wrong_key)["reasons"] == ["signature_mismatch"]
    stale = _ev(m, "add_to_cart", price="449.00", eid="stale")                 # signed correctly but not the catalogue's price
    assert "stale_price" in E.verify_event(m, stale, KEY) and led.ingest(stale)["accepted"] is False
    bad_variant = _ev(m, "add_to_cart", variant="demo_var_arm", eid="bv")      # variant from another product
    assert "variant_mismatch" in E.verify_event(m, bad_variant, KEY)
    unknown = _ev(m, "add_to_cart", product="nope", variant="v", eid="up")
    assert "unknown_product" in E.verify_event(m, unknown, KEY)
    # an event bound to catalogue v1 is stale against v2 (hash drift) -> suppressed, not drafted with an old price
    assert led.ingest(good)["accepted"]
    desk = m.product("demo_prod_desk")
    m2 = replace(m, products=(replace(desk, variants=(replace(desk.variants[0], price=Decimal("479.00")),) + desk.variants[1:]),) + m.products[1:], version=2)
    led2 = E.EventLedger(m2, KEY)
    rej = led2.ingest(good)
    assert rej["accepted"] is False and {"catalog_hash_mismatch", "stale_price"} <= set(rej["reasons"])
    r = E.recovery_proposal(m2, led2, _member(), "email", KEY, now=T0 + 2 * H)
    assert r["suppressed"] and r["reason"] == "no_eligible_intent_event"


def test_duplicate_event_dedupe_by_id_and_window():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY)
    a = _ev(m, "add_to_cart", eid="evt_1")
    assert led.ingest(a)["accepted"]
    assert led.ingest(a)["reasons"] == ["duplicate_event_id"]
    again = _ev(m, "add_to_cart", eid="evt_2", at=T0 + timedelta(minutes=3))   # same member/product/variant 3 min later = replay
    assert led.ingest(again)["reasons"] == ["duplicate_within_window"]
    later = _ev(m, "add_to_cart", eid="evt_3", at=T0 + H)                      # a genuinely new cart an hour later is a new event
    assert led.ingest(later)["accepted"] and len(led.events) == 2


def test_recovery_only_for_eligible_non_buyer_within_window():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY)
    led.ingest(_ev(m, "add_to_cart"))
    too_soon = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + timedelta(minutes=10))
    assert too_soon["suppressed"] and too_soon["reason"] == "too_soon"
    r = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)
    p = r["proposal"]
    assert not r["suppressed"] and p["kind"] == "recovery" and p["member_id"] == "m1"
    assert p["outgoing"] is True and p["approval_required"] is True and p["approved_by"] is None
    assert p["receipt"] is None and p["readback"] is None and len(p["idempotency_key"]) == 32
    assert p["cost_control"]["max_steps"] == 2 and "purchased" in p["cost_control"]["stop_on"]
    assert p["product"]["price"] == "499.00" and p["product"]["currency"] == "GBP" and p["product"]["images"][0]["license"]
    assert p["demo"] is True and p["label"].startswith("DEMO") and p["provider_status"] == "unverified"
    assert p["terms"]["shipping_days"] == [3, 5] or p["terms"]["shipping_days"] == (3, 5)
    stale = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 10 * D)
    assert stale["reason"] == "stale_intent"


def test_page_view_alone_never_yields_abandoned_cart_recovery():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY)
    led.ingest(_ev(m, "viewed"))
    r = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)
    assert r["suppressed"] and r["reason"] == "no_eligible_intent_event"
    # a product-ad (dynamic retargeting) from a view needs a VERIFIED feed; unverified provider -> suppressed, never "supported"
    ad = E.recovery_proposal(m, led, _member(), "ads", KEY, now=T0 + 2 * H, kind="product_ad")
    assert ad["reason"] == "provider_feed_not_verified" and ad["provider_status"] == "unverified"
    rb = E.ProviderReadback(provider="shopify", catalog_id=m.catalog_id, feed_supported=True, fetched_at=T0, feed_id="feed_1")
    m_ok = replace(m, readback=rb); led2 = E.EventLedger(m_ok, KEY); led2.ingest(_ev(m_ok, "viewed"))
    ad2 = E.recovery_proposal(m_ok, led2, _member(), "ads", KEY, now=T0 + 2 * H, kind="product_ad")
    assert ad2["proposal"]["kind"] == "product_ad" and ad2["proposal"]["provider_status"] == "supported" and ad2["proposal"]["approval_required"] is True


def test_buyer_never_gets_abandoned_cart_prompt():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY)
    led.ingest(_ev(m, "add_to_cart"))
    led.ingest(_ev(m, "purchased", at=T0 + timedelta(minutes=20), payment_state="paid", payment_ref="pi_demo", eid="order_1"))
    r = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)
    assert r["suppressed"] and r["reason"] == "buyer" and r["purchased_event_id"] == "order_1"
    # bought a different product AFTER the cart: still a buyer in this session, no nudge
    led2 = E.EventLedger(m, KEY); led2.ingest(_ev(m, "add_to_cart"))
    led2.ingest(_ev(m, "purchased", product="demo_prod_arm", variant="demo_var_arm", price="89.00", at=T0 + H, payment_state="paid", eid="o2"))
    assert E.recovery_proposal(m, led2, _member(), "email", KEY, now=T0 + 2 * H)["reason"] == "buyer"


def test_unknown_payment_refund_out_of_stock_consent_cancel_exclusion_suppress():
    m = E.demo_manifest()
    led = E.EventLedger(m, KEY); led.ingest(_ev(m, "add_to_cart"))
    led.ingest(_ev(m, "purchased", at=T0 + timedelta(minutes=30), eid="unk"))             # payment state unknown
    assert E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)["reason"] == "payment_state_unknown"
    led = E.EventLedger(m, KEY); led.ingest(_ev(m, "add_to_cart"))
    led.ingest(_ev(m, "refund", at=T0 + timedelta(minutes=30), eid="rf"))
    assert E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)["reason"] == "refund_on_record"
    led = E.EventLedger(m, KEY); led.ingest(_ev(m, "add_to_cart", variant="demo_var_desk_160", price="599.00"))   # out of stock variant
    assert E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)["reason"] == "out_of_stock"
    led = E.EventLedger(m, KEY); led.ingest(_ev(m, "add_to_cart"))
    withdrawn = E.MemberState(member_id="m1", consent={"email": False})
    assert E.recovery_proposal(m, led, withdrawn, "email", KEY, now=T0 + 2 * H)["reason"] == "consent_withdrawn_or_absent"
    sms_only = E.MemberState(member_id="m1", consent={"sms": True})
    assert E.recovery_proposal(m, led, sms_only, "email", KEY, now=T0 + 2 * H)["reason"] == "consent_withdrawn_or_absent"
    assert E.recovery_proposal(m, led, _member(cancelled=True), "email", KEY, now=T0 + 2 * H)["reason"] == "cancelled"
    assert E.recovery_proposal(m, led, _member(exclusions=("desks",)), "email", KEY, now=T0 + 2 * H)["reason"] == "excluded"
    # another member's cart never leaks into this member's proposal
    assert E.recovery_proposal(m, led, _member("m2"), "email", KEY, now=T0 + 2 * H)["reason"] == "no_eligible_intent_event"


def test_cancellation_and_later_purchase_stop_future_steps():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY); led.ingest(_ev(m, "add_to_cart"))
    p = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)["proposal"]
    assert E.next_step(p)["n"] == 1
    stopped = E.stop_sequence(p, "member_cancelled")
    assert E.next_step(stopped) is None and stopped["cancelled"] and all(s["status"] == "cancelled" for s in stopped["steps"])
    assert E.next_step(p)["n"] == 1                                               # original untouched (pure)
    paid = _ev(m, "purchased", at=T0 + 3 * H, payment_state="paid", eid="o9")
    after = E.apply_event_to_proposal(p, paid)
    assert E.next_step(after) is None and after["stop_reason"] == "purchased"
    other = E.apply_event_to_proposal(p, _ev(m, "purchased", member="m2", at=T0 + 3 * H, payment_state="paid", eid="o10"))
    assert E.next_step(other)["n"] == 1                                           # someone else's purchase does not touch m1's sequence
    assert E.next_step(E.apply_event_to_proposal(p, _ev(m, "refund", at=T0 + 3 * H, eid="r1"))) is None


def test_idempotency_and_receipt_only_from_readback():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY); led.ingest(_ev(m, "add_to_cart"))
    store = E.ProposalStore()
    p1 = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 2 * H)["proposal"]
    p2 = E.recovery_proposal(m, led, _member(), "email", KEY, now=T0 + 3 * H)["proposal"]
    assert p1["idempotency_key"] == p2["idempotency_key"]
    _, new1 = store.put(p1); kept, new2 = store.put(p2)
    assert new1 and not new2 and kept is p1 and len(store) == 1
    p_sms = E.recovery_proposal(m, led, E.MemberState("m1", consent={"sms": True}), "sms", KEY, now=T0 + 2 * H)["proposal"]
    assert p_sms["idempotency_key"] != p1["idempotency_key"] and store.put(p_sms)[1]
    with pytest.raises(E.EcommerceError):
        E.record_receipt(p1, "", {"provider": "demo", "id": "x"})
    with pytest.raises(E.EcommerceError):
        E.record_receipt(p1, "owner", {"note": "I sent it"})                      # a claim is not a readback
    done = E.record_receipt(p1, "owner", {"provider": "DEMO-esp", "id": "msg_demo_1", "status": "queued"})
    assert done["receipt"] == {"provider": "DEMO-esp", "id": "msg_demo_1", "source": "provider_readback"} and done["approved_by"] == "owner"
    assert p1["receipt"] is None                                                  # input not mutated


def test_complementary_requires_verified_purchase_inventory_permission_exclusions():
    m = E.demo_manifest(); led = E.EventLedger(m, KEY)
    led.ingest(_ev(m, "add_to_cart"))
    assert E.complementary_proposal(m, led, _member(), "email", KEY, now=T0 + 5 * D)["reason"] == "no_verified_purchase"
    led.ingest(_ev(m, "purchased", at=T0 + H, payment_state="paid", payment_ref="pi_1", eid="o1"))
    early = E.complementary_proposal(m, led, _member(), "email", KEY, now=T0 + H + D)
    assert early["reason"] == "too_soon_customer_education"                         # first days: education, no upsell
    r = E.complementary_proposal(m, led, _member(), "email", KEY, now=T0 + 5 * D)
    p = r["proposal"]
    assert p["kind"] == "complementary" and p["product"]["product_id"] == "demo_prod_arm"   # chair complement is out of stock -> skipped
    assert p["bought_product_id"] == "demo_prod_desk" and p["outgoing"] and p["approval_required"] and p["receipt"] is None
    assert E.complementary_proposal(m, led, E.MemberState("m1", consent={"email": True}, exclusions=("accessories",)), "email", KEY, now=T0 + 5 * D)["reason"] == "no_in_stock_complement"
    assert E.complementary_proposal(m, led, E.MemberState("m1", consent={"email": False}), "email", KEY, now=T0 + 5 * D)["reason"] == "consent_withdrawn_or_absent"
    assert E.complementary_proposal(m, led, _member(cancelled=True), "email", KEY, now=T0 + 5 * D)["reason"] == "cancelled"
    assert E.complementary_proposal(m, led, _member(), "email", KEY, now=T0 + 60 * D)["reason"] == "window_passed"
    led.ingest(_ev(m, "refund", at=T0 + 2 * D, eid="rf1"))
    assert E.complementary_proposal(m, led, _member(), "email", KEY, now=T0 + 5 * D)["reason"] == "refund_on_record"
    # already bought the complement -> not proposed again
    led2 = E.EventLedger(m, KEY)
    led2.ingest(_ev(m, "purchased", at=T0, payment_state="paid", eid="o1"))
    led2.ingest(_ev(m, "purchased", product="demo_prod_arm", variant="demo_var_arm", price="89.00", at=T0 + H, payment_state="paid", eid="o2"))
    assert E.complementary_proposal(m, led2, _member(), "email", KEY, now=T0 + 5 * D)["reason"] == "no_in_stock_complement"


def test_validator_rejects_fabricated_urgency_reviews_discounts_stock_badges_charges():
    m = E.demo_manifest(); desk = m.product("demo_prod_desk")
    bad = ("Hurry, only 3 left in stock! Get 20% off today only. Rated 4.9 stars by 2,000 reviews. Trusted by 50,000 customers, "
           "money-back guarantee. Watch the unboxing video. Visit our showroom at 12 Demo Street. Plus a small handling fee.")
    r = E.validate_copy(bad, m, desk)
    rules = {v["rule"] for v in r["violations"]}
    assert not r["ok"]
    assert {"fabricated_urgency", "fabricated_stock_counter", "fabricated_discount", "unverified_review_claim", "fabricated_trust_badge",
            "unbacked_unboxing_claim", "fabricated_address", "hidden_charge"} <= rules
    ok = ("You left the DEMO Standing Desk (120cm) at GBP 499.00 in your basket. Tracked courier delivery arrives in 3-5 days; "
          "30-day returns. Questions? Email support@demo.invalid.")
    assert E.validate_copy(ok, m, desk) == {"ok": True, "violations": []}
    # truthful numbers pass when the manifest backs them
    assert E.validate_copy("Only 12 left in stock", m, desk)["ok"] is True       # desk's known stock across variants is 12 + 0 = 12
    assert E.validate_copy("Only 3 left in stock", m, desk)["ok"] is False
    assert E.validate_copy("Only 40 left", m, m.product("demo_prod_chair"))["ok"] is False   # chair stock is 0, not 40
    with_offer = replace(m, offers=(E.Offer(code="DEMO10", percent_off=10),))
    assert E.validate_copy("Use DEMO10 for 10% off", with_offer, desk)["ok"] is True
    assert E.validate_copy("Use DEMO10 for 25% off", with_offer, desk)["ok"] is False
    expired = replace(m, offers=(E.Offer(code="OLD", percent_off=10, expires_at=T0 - D),))
    assert E.validate_copy("10% off", expired, desk, now=T0)["ok"] is False
    with_reviews = replace(m, reviews=E.ReviewSource(provider="DEMO-reviews", average=Decimal("4.7"), count=1214, fetched_at=T0))
    assert E.validate_copy("Customers rate it 4.7 out of 5", with_reviews, desk)["ok"] is True
    assert E.validate_copy("Customers rate it 5 out of 5", with_reviews, desk)["ok"] is False
    assert E.validate_copy("Ships in 1-2 days", m, desk)["ok"] is False and E.validate_copy("Free shipping", m, desk)["ok"] is False
    assert E.validate_copy("Arrives in 3-5 business days", m, desk)["ok"] is True
    with_addr = replace(m, terms=replace(m.terms, address="12 Demo Street, Demo Town (DEMO)"))
    assert E.validate_copy("Visit our showroom at 12 Demo Street, Demo Town (DEMO)", with_addr, desk)["ok"] is True
    vid = replace(desk, unboxing_video=E.ImageRef(url="https://demo.invalid/v/unbox.mp4", license="DEMO licensed from customer"))
    assert E.validate_copy("Watch the unboxing video", m, vid)["ok"] is True
    with_fee = replace(m, terms=replace(m.terms, extra_charges=("GBP 9.95 handling fee shown at checkout",)))
    assert E.validate_copy("Plus a handling fee of GBP 9.95", with_fee, desk)["ok"] is True
    # digital-table-rush style social proof is urgency, never truthful copy
    assert {"fabricated_urgency"} <= {v["rule"] for v in E.validate_copy("14 people are viewing this right now", m, desk)["violations"]}


def test_checkout_clarity_is_acceptance_data_not_button_colour():
    m = E.demo_manifest()
    c = E.checkout_clarity(m)
    assert c["items"]["support_email"] and c["items"]["faq"] and c["items"]["shipping_times"]
    assert "mobile_keyboard_types" in c["missing"] and "accessibility" in c["missing"] and "address_real" in c["missing"]
    assert "urgency timers" in c["not_recommended"] and "colour" not in " ".join(c["items"])
    assert set(m.acceptance.gaps()) >= {"mobile_keyboard_types_ok", "accessibility_checked", "chat_is_consensual"}
    done = replace(m, acceptance=E.AcceptanceData(True, True, True, True, True, True, True, True))
    assert done.acceptance.gaps() == [] and E.checkout_clarity(done)["missing"] == ["address_real"]
