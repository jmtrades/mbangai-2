"""Package 58: ecommerce catalogue, truthful checkout and recovery (typed model; nothing is ever sent, fed, published or charged here).

What this module is: a pure data model that stripe_pay.py (payment links / invoices), sites.py (page previews) and
meta_ads.py (creatives / audiences) can consume LATER. There is no network, no DB and no provider call. Every proposal
it produces carries outgoing=True and approval_required=True with empty approval/receipt/readback fields, an
idempotency key and a cost-control block; a person approves it in a separate step and the provider's readback is the
only thing that ever fills `receipt` / `readback`.

Teaching basis (internal provenance: if_this_then_that 121-137, email_matrix 114/117/222-249): a store with many
add-to-carts but few sales can (a) fix order-form clarity (support options, FAQ, shipping times, mobile), (b) run
dynamic product retargeting from a REAL catalogue feed to people who viewed / carted and did not buy, and (c) send
contextual complementary-product follow-ups to actual buyers (desk buyer -> monitor arm). What the source also lists
as conversion "tricks" (digital table rush pop-ups, invented social-proof counters, trust icons for their own sake,
a 4.7-star claim) is only ever truthful when the underlying number is real, so the validator here rejects any
discount, stock counter, urgency line, review/rating, address, trust badge, unboxing claim or extra charge that the
manifest cannot back. A page view is never an order; a buyer never gets an abandoned-cart prompt; a refund, a
cancellation, withdrawn consent or an unknown payment state suppresses every future step.

Provider status: `unverified` until a readback record from the provider's own catalogue/feed capability exists.
A payment link or a static creative is NOT catalogue/feed support and never upgrades the status.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass, field, asdict, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

TEACHING_BASIS = ("if_this_then_that:121-137", "email_matrix:114,117,222-249")
DEMO_LABEL = "DEMO"

PROVIDER_STATUSES = ("supported", "unsupported", "unverified")
AVAILABILITY = ("in_stock", "out_of_stock", "preorder", "unknown")
EVENT_KINDS = ("viewed", "add_to_cart", "checkout", "purchased", "refund")
ORDER_KINDS = ("purchased",)                      # the ONLY event that means an order; viewed/add_to_cart/checkout never do
PAYMENT_STATES = ("paid", "pending", "failed", "unknown", "refunded", "not_applicable")
PROPOSAL_KINDS = ("recovery", "product_ad", "complementary")
RECURRENCES = ("", "weekly", "monthly", "yearly")
ZERO_DECIMAL = ("JPY", "KRW", "VND", "CLP", "ISK", "UGX")      # currencies without minor units
ORDER_STATES = ("initiated", "paid", "settled", "failed", "canceled", "refunded")
CHANNELS = ("email", "sms", "ads", "chat")

# Time windows (relative to `now`): a recovery/product-ad step may only be drafted for an event that is at least
# `min_delay` old (a person who carted a minute ago is still shopping) and at most `max_age` old (stale intent).
WINDOWS = {
    "viewed": (timedelta(hours=1), timedelta(days=7)),
    "add_to_cart": (timedelta(hours=1), timedelta(days=3)),
    "checkout": (timedelta(hours=1), timedelta(days=2)),
}
COMPLEMENT_WINDOW = (timedelta(days=3), timedelta(days=45))   # first days are customer education, no premature upsell
DEDUPE_WINDOW = timedelta(minutes=10)                          # same member/kind/product/variant inside this = one event
SIG_LEN = 40


class EcommerceError(ValueError):
    """Fail-closed error: the caller gets a reason, never a half-built proposal."""


def _d(x: Any) -> Decimal:
    if isinstance(x, Decimal):
        return x
    try:
        return Decimal(str(x))
    except (InvalidOperation, ValueError, TypeError) as e:
        raise EcommerceError(f"not a money amount: {x!r}") from e


def _utc(ts: Optional[datetime] = None) -> datetime:
    ts = ts or datetime.now(timezone.utc)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _digest(obj: Any) -> str:
    return hashlib.sha256(_canon(obj).encode()).hexdigest()


def _sig(key: str, payload: dict) -> str:
    return hmac.new(str(key).encode(), _canon(payload).encode(), hashlib.sha256).hexdigest()[:SIG_LEN]


# ----------------------------------------------------------------------------------------------------------------------
# Catalogue manifest
# ----------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ImageRef:
    """A real image the store actually owns or licenses. `license` is mandatory: no license, no image in a draft."""
    url: str
    license: str
    alt: str = ""
    source: str = "store"                         # store | supplier | customer_consented | third_party_licensed


@dataclass(frozen=True)
class Variant:
    variant_id: str                               # the PROVIDER's native variant id, never invented
    price: Decimal
    currency: str
    availability: str = "unknown"
    stock_qty: Optional[int] = None               # None = the provider did not say; never shown as a number
    sku: str = ""
    title: str = ""
    price_version: int = 1                        # bumps whenever the provider's price changes; a disclosure binds to it
    recurrence: str = ""                          # "" (one-off) | "weekly" | "monthly" | "yearly"

    def __post_init__(self):
        if self.recurrence not in RECURRENCES:
            raise EcommerceError(f"variant {self.variant_id}: unknown recurrence {self.recurrence!r}")
        if self.availability not in AVAILABILITY:
            raise EcommerceError(f"variant {self.variant_id}: unknown availability {self.availability!r}")
        if not re.fullmatch(r"[A-Za-z]{3}", self.currency or ""):
            raise EcommerceError(f"variant {self.variant_id}: currency must be a 3-letter code")
        if _d(self.price) < 0:
            raise EcommerceError(f"variant {self.variant_id}: negative price")
        if self.stock_qty is not None and int(self.stock_qty) < 0:
            raise EcommerceError(f"variant {self.variant_id}: negative stock")

    @property
    def in_stock(self) -> bool:
        return self.availability == "in_stock" and (self.stock_qty is None or int(self.stock_qty) > 0)


@dataclass(frozen=True)
class Product:
    product_id: str                               # the PROVIDER's native product id
    title: str
    variants: tuple[Variant, ...]
    images: tuple[ImageRef, ...] = ()
    category: str = ""
    url: str = ""
    complements: tuple[str, ...] = ()             # native product ids the store says go with this one (desk -> monitor arm)
    unboxing_video: Optional[ImageRef] = None     # a real licensed video reference; absent = no unboxing claim allowed

    def __post_init__(self):
        if not self.variants:
            raise EcommerceError(f"product {self.product_id}: no variants")
        for im in self.images:
            if not (im.license or "").strip():
                raise EcommerceError(f"product {self.product_id}: image {im.url} has no license")

    def variant(self, variant_id: str) -> Optional[Variant]:
        return next((v for v in self.variants if v.variant_id == variant_id), None)


@dataclass(frozen=True)
class Terms:
    """Shipping / tax / returns as the store actually states them. Anything not here cannot appear in a draft."""
    shipping: str = ""
    shipping_days: Optional[tuple[int, int]] = None
    free_shipping_threshold: Optional[Decimal] = None
    tax: str = ""
    returns: str = ""
    extra_charges: tuple[str, ...] = ()           # every charge the customer can see at checkout; nothing else may be mentioned
    support_email: str = ""
    support_phone: str = ""
    address: str = ""                             # a REAL business address, or empty (then no address may be shown)
    faq: tuple[tuple[str, str], ...] = ()
    # Checkout truth (addendum 12): the numbers a customer sees BEFORE committing. None = the store did not say (then checkout cannot commit).
    shipping_fee: Optional[Decimal] = None        # flat shipping in the variant currency; 0 for free; None = unknown
    no_shipping: bool = False                     # digital / service: nothing ships
    tax_inclusive: Optional[bool] = None          # True: prices include tax; False: tax_rate is added; None = unknown
    tax_rate: Optional[Decimal] = None            # e.g. Decimal("0.20") when tax_inclusive is False
    fees: tuple[tuple[str, Decimal], ...] = ()    # every named fee with its exact amount (shown before commitment)
    cancellation: str = ""                        # cancellation terms (required for a recurring price)
    contract_version: str = ""                    # the terms/contract version the customer agrees to


@dataclass(frozen=True)
class Offer:
    """A real, store-configured discount. Drafts may only mention a discount that matches one of these."""
    code: str
    percent_off: Optional[int] = None
    amount_off: Optional[Decimal] = None
    currency: str = ""
    expires_at: Optional[datetime] = None


@dataclass(frozen=True)
class ReviewSource:
    """A verified review aggregate (provider readback), e.g. 4.7/5 over 1,214 reviews. Absent = no rating claims."""
    provider: str
    average: Decimal
    count: int
    fetched_at: datetime


@dataclass(frozen=True)
class AcceptanceData:
    """Source list 121-137 turned into acceptance DATA, not a green-button colour: each is a checked fact or None (unknown)."""
    support_email_shown: Optional[bool] = None
    support_phone_shown: Optional[bool] = None
    faq_present: Optional[bool] = None
    shipping_times_clear: Optional[bool] = None
    mobile_keyboard_types_ok: Optional[bool] = None
    accessibility_checked: Optional[bool] = None
    error_recovery_tested: Optional[bool] = None
    chat_is_consensual: Optional[bool] = None

    def gaps(self) -> list[str]:
        return [k for k, v in asdict(self).items() if v is not True]


@dataclass(frozen=True)
class ProviderReadback:
    """What the provider's own catalogue/feed API answered. Without one of these, provider_status stays `unverified`."""
    provider: str
    catalog_id: str
    feed_supported: bool
    fetched_at: datetime
    feed_id: str = ""
    note: str = ""


@dataclass(frozen=True)
class CatalogManifest:
    tenant_id: str
    account_id: str
    store_id: str
    catalog_id: str
    provider: str                                 # shopify | woocommerce | stripe | custom ...
    products: tuple[Product, ...]
    terms: Terms = field(default_factory=Terms)
    offers: tuple[Offer, ...] = ()
    reviews: Optional[ReviewSource] = None
    acceptance: AcceptanceData = field(default_factory=AcceptanceData)
    readback: Optional[ProviderReadback] = None
    version: int = 1
    demo: bool = False
    label: str = ""

    def __post_init__(self):
        for k in ("tenant_id", "account_id", "store_id", "catalog_id", "provider"):
            if not str(getattr(self, k) or "").strip():
                raise EcommerceError(f"manifest: {k} is required")
        if self.demo and DEMO_LABEL not in (self.label or ""):
            object.__setattr__(self, "label", f"{DEMO_LABEL} {self.label}".strip())
        ids = [p.product_id for p in self.products]
        if len(ids) != len(set(ids)):
            raise EcommerceError("manifest: duplicate product ids")

    @property
    def provider_status(self) -> str:
        """supported/unsupported ONLY from a readback bound to this provider + catalogue; otherwise unverified."""
        rb = self.readback
        if rb is None or rb.provider != self.provider or rb.catalog_id != self.catalog_id:
            return "unverified"
        return "supported" if rb.feed_supported else "unsupported"

    @property
    def scope(self) -> dict:
        return {"tenant_id": self.tenant_id, "account_id": self.account_id, "store_id": self.store_id, "catalog_id": self.catalog_id}

    def product(self, product_id: str) -> Optional[Product]:
        return next((p for p in self.products if p.product_id == product_id), None)

    def catalog_hash(self) -> str:
        body = {"scope": self.scope, "provider": self.provider, "version": self.version,
                "products": [asdict(p) for p in self.products], "terms": asdict(self.terms), "offers": [asdict(o) for o in self.offers]}
        return _digest(body)

    def summary(self) -> dict:
        return {**self.scope, "provider": self.provider, "provider_status": self.provider_status, "version": self.version,
                "catalog_hash": self.catalog_hash(), "products": len(self.products), "demo": self.demo, "label": self.label,
                "acceptance_gaps": self.acceptance.gaps(), "teaching_basis": list(TEACHING_BASIS)}


# ----------------------------------------------------------------------------------------------------------------------
# Signed native events
# ----------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class StoreEvent:
    event_id: str                                 # the provider's native event/order/line id
    kind: str
    member_id: str
    product_id: str
    variant_id: str
    price: Decimal
    currency: str
    at: datetime
    tenant_id: str
    account_id: str
    store_id: str
    catalog_id: str
    catalog_hash: str
    payment_state: str = "not_applicable"
    payment_ref: str = ""
    order_ref: str = ""
    signature: str = ""

    def payload(self) -> dict:
        d = asdict(self)
        d.pop("signature", None)
        d["at"] = _utc(self.at).isoformat()
        d["price"] = str(_d(self.price))
        return d

    @property
    def is_order(self) -> bool:
        return self.kind in ORDER_KINDS and self.payment_state == "paid"


def bind_event(manifest: CatalogManifest, key: str, *, event_id: str, kind: str, member_id: str, product_id: str,
               variant_id: str, price: Any, currency: str, at: datetime, payment_state: str = "not_applicable",
               payment_ref: str = "", order_ref: str = "") -> StoreEvent:
    """Bind a native event to this tenant/account/store/catalogue + catalogue hash and sign it. Purchases need a payment
    state; a `viewed`/`add_to_cart`/`checkout` is never an order whatever its fields say."""
    if kind not in EVENT_KINDS:
        raise EcommerceError(f"unknown event kind {kind!r}")
    if payment_state not in PAYMENT_STATES:
        raise EcommerceError(f"unknown payment state {payment_state!r}")
    if kind == "purchased" and payment_state == "not_applicable":
        payment_state = "unknown"                 # a purchase without a payment readback is NOT a paid order
    if kind == "refund":
        payment_state = "refunded"
    ev = StoreEvent(event_id=str(event_id), kind=kind, member_id=str(member_id), product_id=str(product_id), variant_id=str(variant_id),
                    price=_d(price), currency=str(currency).upper(), at=_utc(at), payment_state=payment_state, payment_ref=payment_ref,
                    order_ref=order_ref, catalog_hash=manifest.catalog_hash(), **manifest.scope)
    return replace(ev, signature=_sig(key, ev.payload()))


def verify_event(manifest: CatalogManifest, event: StoreEvent, key: str, member_id: Optional[str] = None) -> list[str]:
    """Reasons the event may NOT be used for this manifest/member. Empty list = verified. Fails closed on any mismatch."""
    reasons: list[str] = []
    if not event.signature or not hmac.compare_digest(event.signature, _sig(key, event.payload())):
        reasons.append("signature_mismatch")
    for k, v in manifest.scope.items():
        if getattr(event, k) != v:
            reasons.append(f"{k}_mismatch")
    if member_id is not None and event.member_id != str(member_id):
        reasons.append("member_mismatch")
    if event.catalog_hash != manifest.catalog_hash():
        reasons.append("catalog_hash_mismatch")   # the catalogue changed since the event: price/availability may be stale
    p = manifest.product(event.product_id)
    if p is None:
        reasons.append("unknown_product")
    else:
        v = p.variant(event.variant_id)
        if v is None:
            reasons.append("variant_mismatch")
        else:
            if _d(v.price) != _d(event.price) or v.currency.upper() != event.currency.upper():
                reasons.append("stale_price")
    return reasons


class EventLedger:
    """In-memory, per-manifest ledger of verified events with dedupe by native id and by (member, kind, product, variant) window."""

    def __init__(self, manifest: CatalogManifest, key: str):
        self.manifest = manifest
        self._key = key
        self.events: list[StoreEvent] = []
        self.rejected: list[dict] = []

    def ingest(self, event: StoreEvent, now: Optional[datetime] = None) -> dict:
        reasons = verify_event(self.manifest, event, self._key)
        if any(e.event_id == event.event_id for e in self.events):
            reasons.append("duplicate_event_id")
        for e in self.events:
            if (e.member_id, e.kind, e.product_id, e.variant_id) == (event.member_id, event.kind, event.product_id, event.variant_id) \
                    and abs(_utc(e.at) - _utc(event.at)) <= DEDUPE_WINDOW and e.event_id != event.event_id:
                reasons.append("duplicate_within_window")
                break
        if reasons:
            rec = {"accepted": False, "event_id": event.event_id, "reasons": sorted(set(reasons))}
            self.rejected.append(rec)
            return rec
        self.events.append(event)
        return {"accepted": True, "event_id": event.event_id, "is_order": event.is_order, "reasons": []}

    def for_member(self, member_id: str) -> list[StoreEvent]:
        return [e for e in self.events if e.member_id == str(member_id)]

    def purchases(self, member_id: str) -> list[StoreEvent]:
        return [e for e in self.for_member(member_id) if e.is_order]

    def refunds(self, member_id: str) -> list[StoreEvent]:
        return [e for e in self.for_member(member_id) if e.kind == "refund"]

    def unknown_payments(self, member_id: str) -> list[StoreEvent]:
        return [e for e in self.for_member(member_id) if e.kind == "purchased" and e.payment_state in ("unknown", "pending")]


# ----------------------------------------------------------------------------------------------------------------------
# Member state (consent / cancellation / permissions)
# ----------------------------------------------------------------------------------------------------------------------
@dataclass
class MemberState:
    member_id: str
    consent: dict = field(default_factory=dict)       # channel -> bool; absent = no consent
    cancelled: bool = False                           # the member (or owner) cancelled the sequence / unsubscribed
    exclusions: tuple[str, ...] = ()                  # product ids or categories never to propose to this member

    def permits(self, channel: str) -> bool:
        return bool(self.consent.get(channel)) and not self.cancelled


# ----------------------------------------------------------------------------------------------------------------------
# Proposals (never sent here)
# ----------------------------------------------------------------------------------------------------------------------
def _idem(manifest: CatalogManifest, kind: str, member_id: str, product_id: str, variant_id: str, channel: str) -> str:
    return _digest({**manifest.scope, "catalog_hash": manifest.catalog_hash(), "kind": kind, "member": member_id,
                    "product": product_id, "variant": variant_id, "channel": channel})[:32]


def _proposal(manifest: CatalogManifest, kind: str, member_id: str, product: Product, variant: Variant, channel: str,
              trigger: StoreEvent, steps: list[dict], basis: str) -> dict:
    return {
        "kind": kind, "channel": channel, "member_id": member_id, **manifest.scope, "catalog_hash": manifest.catalog_hash(),
        "catalog_version": manifest.version, "provider_status": manifest.provider_status,
        "product": {"product_id": product.product_id, "title": product.title, "variant_id": variant.variant_id, "price": str(_d(variant.price)),
                    "currency": variant.currency, "availability": variant.availability, "url": product.url,
                    "images": [asdict(i) for i in product.images]},
        "terms": asdict(manifest.terms), "trigger_event_id": trigger.event_id, "trigger_kind": trigger.kind, "basis": basis,
        "steps": steps, "status": "draft", "cancelled": False,
        # approval / receipt / readback / idempotency / cost control: the same shape on EVERY proposal
        "outgoing": True, "approval_required": True, "approved_by": None, "approved_at": None,
        "receipt": None, "readback": None, "idempotency_key": _idem(manifest, kind, member_id, product.product_id, variant.variant_id, channel),
        "cost_control": {"max_steps": len(steps), "max_sends_per_member_per_day": 1, "budget_minor": 0, "currency": variant.currency,
                         "stop_on": ["purchased", "refund", "cancelled", "consent_withdrawn", "catalog_hash_changed"]},
        "demo": manifest.demo, "label": manifest.label, "teaching_basis": list(TEACHING_BASIS),
    }


def _suppressed(reason: str, **extra) -> dict:
    return {"proposal": None, "suppressed": True, "reason": reason, **extra}


def recovery_proposal(manifest: CatalogManifest, ledger: EventLedger, member: MemberState, channel: str, key: str,
                      now: Optional[datetime] = None, kind: str = "recovery") -> dict:
    """Draft an abandoned-cart recovery (`recovery`) or a dynamic product-retargeting draft (`product_ad`) for ONE eligible
    non-buyer. Returns {"proposal": {...}} or {"proposal": None, "suppressed": True, "reason": ...}. Never a send."""
    now = _utc(now)
    if kind not in ("recovery", "product_ad"):
        raise EcommerceError(f"recovery kind must be recovery|product_ad, not {kind!r}")
    if channel not in CHANNELS:
        raise EcommerceError(f"unknown channel {channel!r}")
    if ledger.manifest is not manifest and ledger.manifest.scope != manifest.scope:
        return _suppressed("ledger_scope_mismatch")
    if member.cancelled:
        return _suppressed("cancelled")
    if not member.permits(channel):
        return _suppressed("consent_withdrawn_or_absent", channel=channel)
    mine = ledger.for_member(member.member_id)
    if ledger.refunds(member.member_id):
        return _suppressed("refund_on_record")               # a refunded customer is not a recovery target
    if ledger.unknown_payments(member.member_id):
        return _suppressed("payment_state_unknown")          # may have bought: never nudge until the provider says
    intents = [e for e in mine if e.kind in ("viewed", "add_to_cart", "checkout")]
    if kind == "recovery":
        intents = [e for e in intents if e.kind in ("add_to_cart", "checkout")]   # a page view is never an abandoned cart
    if not intents:
        return _suppressed("no_eligible_intent_event")
    trigger = max(intents, key=lambda e: _utc(e.at))
    bought = [e for e in ledger.purchases(member.member_id) if e.product_id == trigger.product_id or _utc(e.at) >= _utc(trigger.at)]
    if bought:
        return _suppressed("buyer", purchased_event_id=bought[-1].event_id)      # buyers NEVER get abandoned-cart prompts
    lo, hi = WINDOWS[trigger.kind]
    age = now - _utc(trigger.at)
    if age < lo:
        return _suppressed("too_soon", wait_seconds=int((lo - age).total_seconds()))
    if age > hi:
        return _suppressed("stale_intent")
    bad = verify_event(manifest, trigger, key, member.member_id)
    if bad:
        return _suppressed("event_not_verified", reasons=bad)
    product = manifest.product(trigger.product_id); variant = product.variant(trigger.variant_id)
    if not variant.in_stock:
        return _suppressed("out_of_stock", availability=variant.availability)
    if product.product_id in member.exclusions or (product.category and product.category in member.exclusions):
        return _suppressed("excluded")
    if kind == "product_ad" and manifest.provider_status != "supported":
        return _suppressed("provider_feed_not_verified", provider_status=manifest.provider_status)
    steps = [{"n": 1, "after": "now", "intent": "remind: the exact item, its real price and the store's actual shipping/returns terms; link back", "status": "pending"},
             {"n": 2, "after": "24h", "intent": "help: FAQ answer / support contact for the likely objection; no invented discount", "status": "pending"}]
    basis = "if_this_then_that:125-126 dynamic retargeting of viewed/carted non-buyers; email_matrix:117 gentle nudge"
    return {"proposal": _proposal(manifest, kind, member.member_id, product, variant, channel, trigger, steps, basis), "suppressed": False, "reason": None}


def complementary_proposal(manifest: CatalogManifest, ledger: EventLedger, member: MemberState, channel: str, key: str,
                           now: Optional[datetime] = None) -> dict:
    """Separate post-purchase proposal: a REAL in-stock complement of something the member actually bought (paid readback),
    only through a channel the member permitted, minus exclusions. Never for non-buyers; never after a refund."""
    now = _utc(now)
    if channel not in CHANNELS:
        raise EcommerceError(f"unknown channel {channel!r}")
    if member.cancelled:
        return _suppressed("cancelled")
    if not member.permits(channel):
        return _suppressed("consent_withdrawn_or_absent", channel=channel)
    if ledger.refunds(member.member_id):
        return _suppressed("refund_on_record")
    paid = [e for e in ledger.purchases(member.member_id) if not verify_event(manifest, e, key, member.member_id)]
    if not paid:
        return _suppressed("no_verified_purchase")
    trigger = max(paid, key=lambda e: _utc(e.at))
    age = now - _utc(trigger.at)
    if age < COMPLEMENT_WINDOW[0]:
        return _suppressed("too_soon_customer_education", wait_seconds=int((COMPLEMENT_WINDOW[0] - age).total_seconds()))
    if age > COMPLEMENT_WINDOW[1]:
        return _suppressed("window_passed")
    bought_ids = {e.product_id for e in ledger.purchases(member.member_id)}
    base = manifest.product(trigger.product_id)
    for cid in base.complements:
        comp = manifest.product(cid)
        if comp is None or cid in bought_ids or cid in member.exclusions or (comp.category and comp.category in member.exclusions):
            continue
        variant = next((v for v in comp.variants if v.in_stock), None)
        if variant is None:
            continue                                                 # no real inventory: not proposed
        steps = [{"n": 1, "after": "now", "intent": f"contextual: how {comp.title} works with the {base.title} the member bought; real price/terms only", "status": "pending"}]
        basis = "email_matrix:114 past-purchase recommendation; 222-249 contextual complement after purchase"
        p = _proposal(manifest, "complementary", member.member_id, comp, variant, channel, trigger, steps, basis)
        p["bought_product_id"] = base.product_id
        return {"proposal": p, "suppressed": False, "reason": None}
    return _suppressed("no_in_stock_complement")


# ----------------------------------------------------------------------------------------------------------------------
# Sequence control: cancellation / purchase stops future steps; idempotent proposal store
# ----------------------------------------------------------------------------------------------------------------------
def stop_sequence(proposal: dict, reason: str) -> dict:
    """Mark every pending step cancelled. Used on cancellation, purchase, refund, withdrawn consent or catalogue change."""
    p = dict(proposal); p["steps"] = [dict(s) for s in proposal.get("steps", [])]
    for s in p["steps"]:
        if s.get("status") == "pending":
            s["status"] = "cancelled"; s["stopped_because"] = reason
    p["cancelled"] = True; p["status"] = "stopped"; p["stop_reason"] = reason
    return p


def next_step(proposal: dict) -> Optional[dict]:
    if proposal.get("cancelled") or proposal.get("status") == "stopped":
        return None
    return next((s for s in proposal.get("steps", []) if s.get("status") == "pending"), None)


def apply_event_to_proposal(proposal: dict, event: StoreEvent) -> dict:
    """A later verified purchase or refund by the same member for the same product stops the recovery sequence."""
    if event.member_id != proposal.get("member_id"):
        return proposal
    if event.kind == "refund" or (event.is_order and event.product_id == proposal["product"]["product_id"]):
        return stop_sequence(proposal, event.kind)
    return proposal


class ProposalStore:
    """Idempotent: the same (scope, catalog hash, kind, member, product, variant, channel) is one proposal, not two."""

    def __init__(self):
        self._by_key: dict[str, dict] = {}

    def put(self, proposal: dict) -> tuple[dict, bool]:
        k = proposal["idempotency_key"]
        if k in self._by_key:
            return self._by_key[k], False
        self._by_key[k] = proposal
        return proposal, True

    def get(self, key: str) -> Optional[dict]:
        return self._by_key.get(key)

    def __len__(self):
        return len(self._by_key)


def record_receipt(proposal: dict, approved_by: str, readback: dict) -> dict:
    """The ONLY way receipt/readback get filled: a person approved and the provider answered. Still no send happens here."""
    if not approved_by:
        raise EcommerceError("approval requires a named approver")
    if not isinstance(readback, dict) or not readback.get("provider") or not readback.get("id"):
        raise EcommerceError("readback must be the provider's own record with an id")
    p = dict(proposal)
    p["approved_by"] = approved_by; p["approved_at"] = _utc().isoformat()
    p["readback"] = dict(readback); p["receipt"] = {"provider": readback["provider"], "id": readback["id"], "source": "provider_readback"}
    p["status"] = "approved_with_readback"
    return p


# ----------------------------------------------------------------------------------------------------------------------
# Copy validator: nothing the manifest cannot back
# ----------------------------------------------------------------------------------------------------------------------
_DISCOUNT = re.compile(r"(\d{1,2})\s*%\s*off|\b(discount|coupon|promo code|voucher|save \S+%|\$\d+ off|£\d+ off|€\d+ off)\b", re.I)
_STOCK = re.compile(r"\bonly\s+(\d+)\s+(left|remaining|in stock)\b|\b(\d+)\s+(left in stock|units left|items left)\b|\b(almost|nearly) (gone|sold out)\b|\bselling fast\b|\blow stock\b", re.I)
_URGENCY = re.compile(r"\b(hurry|last chance|ends (tonight|today|soon|at midnight)|limited time|don'?t miss( out)?|act now|final hours|"
                      r"today only|before it'?s gone|while (stocks?|supplies) last|\d+ (people|others) (are )?(viewing|buying|bought)|"
                      r"just (bought|purchased)|flash sale)\b", re.I)
_REVIEW = re.compile(r"\b(\d(\.\d)?\s*(/|out of)\s*5|\d(\.\d)?\s*stars?|★|reviews?|rated|testimonial|customers? (love|say)|rating)\b", re.I)
_ADDRESS = re.compile(r"\b\d{1,5}\s+[A-Z][a-z]+\s+(Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Boulevard|Blvd|Drive|Dr|Way)\b|\b(our (office|address|showroom|warehouse) (is|at|in))\b", re.I)
_BADGE = re.compile(r"\b(trusted by|as seen (on|in)|money[- ]back guarantee|100% (secure|safe|guaranteed)|verified (seller|merchant|store)|"
                    r"(norton|mcafee|ssl|pci) (secured|certified|badge)|award[- ]winning|#1 (rated|seller|best)|best[- ]?seller)\b", re.I)
_UNBOXING = re.compile(r"\b(unbox(ing|ed)?|influencer (video|review)|watch (customers|people) open)\b", re.I)
_CHARGE = re.compile(r"\b(handling|processing|service|convenience|booking|admin|restocking) fee\b|\bplus (fees|tax(es)?|shipping)\b|\bsurcharge\b", re.I)
_SHIPPING_CLAIM = re.compile(r"\bfree shipping\b|\b(ships?|delivery|delivered|arrives?) (in|within) (\d+)[-–]?(\d+)? ?(business |working )?days?\b", re.I)


def validate_copy(text: str, manifest: CatalogManifest, product: Optional[Product] = None, now: Optional[datetime] = None) -> dict:
    """Reject fabricated discounts, stock counters, urgency, reviews/ratings, addresses, trust badges, unboxing claims and
    hidden charges; also shipping promises the terms do not state. Returns {"ok": bool, "violations": [...]}."""
    now = _utc(now); t = text or ""; v: list[dict] = []
    terms = manifest.terms

    for m in _DISCOUNT.finditer(t):
        pct = m.group(1)
        real = [o for o in manifest.offers if (o.expires_at is None or _utc(o.expires_at) > now)
                and (pct is None or (o.percent_off is not None and int(o.percent_off) == int(pct)))]
        if not real:
            v.append({"rule": "fabricated_discount", "text": m.group(0)})

    for m in _STOCK.finditer(t):
        n = m.group(1) or m.group(3)
        qty = None
        if product is not None:
            known = [vv.stock_qty for vv in product.variants if vv.stock_qty is not None]
            qty = sum(known) if known else None
        if n is None or qty is None or int(n) != int(qty):
            v.append({"rule": "fabricated_stock_counter", "text": m.group(0), "real_stock": qty})

    for m in _URGENCY.finditer(t):
        v.append({"rule": "fabricated_urgency", "text": m.group(0)})

    for m in _REVIEW.finditer(t):
        ok = False
        if manifest.reviews is not None:
            num = re.search(r"\d(\.\d)?", m.group(0))
            ok = num is None or _d(num.group(0)) == _d(manifest.reviews.average)
        if not ok:
            v.append({"rule": "unverified_review_claim", "text": m.group(0)})

    for m in _ADDRESS.finditer(t):
        if not terms.address or terms.address.lower() not in t.lower():
            v.append({"rule": "fabricated_address", "text": m.group(0)})

    for m in _BADGE.finditer(t):
        v.append({"rule": "fabricated_trust_badge", "text": m.group(0)})

    for m in _UNBOXING.finditer(t):
        if product is None or product.unboxing_video is None or not (product.unboxing_video.license or "").strip():
            v.append({"rule": "unbacked_unboxing_claim", "text": m.group(0)})

    for m in _CHARGE.finditer(t):
        if not any(m.group(0).lower() in c.lower() or c.lower() in m.group(0).lower() for c in terms.extra_charges):
            v.append({"rule": "hidden_charge", "text": m.group(0)})

    for m in _SHIPPING_CLAIM.finditer(t):
        s = m.group(0).lower()
        if s.startswith("free shipping"):
            if terms.free_shipping_threshold is None and "free" not in (terms.shipping or "").lower():
                v.append({"rule": "unbacked_shipping_claim", "text": m.group(0)})
        else:
            lo, hi = m.group(3), m.group(4)
            if terms.shipping_days is None or int(lo) < terms.shipping_days[0] or int(hi or lo) > terms.shipping_days[1]:
                v.append({"rule": "unbacked_shipping_claim", "text": m.group(0), "real_days": terms.shipping_days})

    return {"ok": not v, "violations": v}


def checkout_clarity(manifest: CatalogManifest) -> dict:
    """The order-form best practices from the source as a checklist of FACTS the store can back (not a colour recommendation)."""
    t = manifest.terms; a = manifest.acceptance
    items = {
        "support_email": bool(t.support_email), "support_phone": bool(t.support_phone), "faq": bool(t.faq),
        "shipping_terms": bool(t.shipping), "shipping_times": t.shipping_days is not None, "returns_terms": bool(t.returns),
        "tax_terms": bool(t.tax), "address_real": bool(t.address), "mobile_keyboard_types": a.mobile_keyboard_types_ok is True,
        "accessibility": a.accessibility_checked is True, "error_recovery": a.error_recovery_tested is True, "chat_consensual": a.chat_is_consensual is True,
    }
    return {"items": items, "missing": [k for k, ok in items.items() if not ok],
            "not_recommended": ["invented social-proof pop-ups", "stock counters without real stock", "trust icons without a real certification",
                                "urgency timers", "reviews the provider has not verified"]}


# ----------------------------------------------------------------------------------------------------------------------
# Checkout truth: what the customer sees before committing, exact money, and order states that never confuse
# "payment initiated" or "thank-you page reached" with paid, or paid with settled cash.
# ----------------------------------------------------------------------------------------------------------------------
from decimal import ROUND_HALF_UP


def _exp(currency: str) -> int:
    return 0 if currency.upper() in ZERO_DECIMAL else 2


def to_minor(amount: Any, currency: str) -> int:
    """Exact integer minor units (pence/cents), rounding half-up at the currency's precision. Never a float."""
    q = Decimal(1).scaleb(-_exp(currency))
    return int((_d(amount).quantize(q, rounding=ROUND_HALF_UP)).scaleb(_exp(currency)))


def fmt_minor(minor: int, currency: str) -> str:
    e = _exp(currency)
    return f"{currency.upper()} {Decimal(minor).scaleb(-e):,.{e}f}"


def checkout_disclosure(manifest: CatalogManifest, product_id: str, variant_id: str, qty: int = 1) -> dict:
    """Everything shown before the customer commits: the actual price/currency and price version, quantity, shipping, tax, every fee, the total in
    exact minor units, recurrence + cancellation terms, refund/returns terms and the contract version. `can_commit` is False (with `missing`)
    whenever any of these is unknown or the variant is not actually available in that quantity; stock numbers, reviews, badges and timers are
    never part of a disclosure. `disclosure_hash` binds the order to exactly what was shown."""
    p = manifest.product(product_id)
    if p is None:
        raise EcommerceError(f"unknown product {product_id!r}")
    v = p.variant(variant_id)
    if v is None:
        raise EcommerceError(f"unknown variant {variant_id!r}")
    qty = int(qty)
    if qty < 1:
        raise EcommerceError("quantity must be at least 1")
    t = manifest.terms; cur = v.currency.upper(); missing: list[str] = []; blocked: list[str] = []
    if v.availability == "preorder":
        pass
    elif v.availability != "in_stock":
        blocked.append(f"not available ({v.availability})")
    elif v.stock_qty is not None and int(v.stock_qty) < qty:
        blocked.append("not enough real stock for that quantity")
    unit = to_minor(v.price, cur); sub = unit * qty
    if t.no_shipping:
        ship = 0
    elif t.shipping_fee is None:
        ship = None; missing.append("shipping cost")
    else:
        ship = to_minor(t.shipping_fee, cur)
        if t.free_shipping_threshold is not None and sub >= to_minor(t.free_shipping_threshold, cur):
            ship = 0
    fees = [(name, to_minor(amt, cur)) for name, amt in t.fees]
    if t.tax_inclusive is True:
        tax = 0; tax_line = "included in the prices shown"
    elif t.tax_inclusive is False and t.tax_rate is not None:
        base = sub + (ship or 0) + sum(a for _, a in fees)
        tax = int((Decimal(base) * _d(t.tax_rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP)); tax_line = f"{_d(t.tax_rate) * 100:.4g}% added"
    else:
        tax = None; tax_line = ""; missing.append("tax treatment")
    if not (t.returns or "").strip():
        missing.append("refund / returns terms")
    if v.recurrence and not (t.cancellation or "").strip():
        missing.append("cancellation terms for a recurring price")
    if not (t.contract_version or "").strip():
        missing.append("contract / terms version")
    total = None if (ship is None or tax is None) else sub + ship + tax + sum(a for _, a in fees)
    body = {"scope": manifest.scope, "catalog_hash": manifest.catalog_hash(), "product_id": product_id, "variant_id": variant_id,
            "price_version": v.price_version, "qty": qty, "currency": cur, "unit_minor": unit, "subtotal_minor": sub, "shipping_minor": ship,
            "fees_minor": fees, "tax_minor": tax, "total_minor": total, "recurrence": v.recurrence, "cancellation": t.cancellation,
            "returns": t.returns, "contract_version": t.contract_version}
    return {**body, "tax_line": tax_line, "preorder": v.availability == "preorder", "title": p.title, "variant_title": v.title,
            "display": {"unit": fmt_minor(unit, cur), "total": fmt_minor(total, cur) if total is not None else None,
                        "recurring": (f"{fmt_minor(total, cur)} every {v.recurrence[:-2] if v.recurrence.endswith('ly') else v.recurrence}"
                                      if v.recurrence and total is not None else "")},
            "missing": missing, "blocked": blocked, "can_commit": not missing and not blocked, "disclosure_hash": _digest(body),
            "never_shown": ["stock counters", "unverified reviews/ratings", "trust badges", "value stacks", "countdown timers"]}


@dataclass
class Order:
    """One checkout, bound to the disclosure the customer saw. States: initiated -> paid -> settled; failed / canceled / refunded are exits.
    A thank-you page, a redirect or a client-side 'success' never changes the state: only verified provider readbacks do."""
    order_id: str
    member_id: str
    disclosure: dict
    state: str = "initiated"
    history: list = field(default_factory=list)
    entitlement: str = "none"                     # none | active | revoked
    communications: str = "active"                # active | suppressed (no recovery/upsell after a refund or cancellation)

    def _go(self, to: str, why: str, **ev):
        if to not in ORDER_STATES:
            raise EcommerceError(f"unknown order state {to}")
        self.history.append({"from": self.state, "to": to, "why": why, **ev}); self.state = to

    def apply(self, signal: dict) -> dict:
        """signal kinds: thank_you_page / redirect / client_success (ignored: not evidence), payment_readback, payment_failed, payout_readback,
        refund_readback, cancel. Readbacks must be verified and match the disclosed total, currency and disclosure hash."""
        k = (signal or {}).get("kind"); d = self.disclosure
        if k in ("thank_you_page", "redirect", "client_success", "payment_initiated"):
            return {"state": self.state, "changed": False, "why": f"{k} is not payment evidence"}
        if k == "cancel":
            if self.state in ("initiated",):
                self._go("canceled", "canceled before payment"); self.communications = "suppressed"; return {"state": self.state, "changed": True}
            return {"state": self.state, "changed": False, "why": "a paid order is refunded, not canceled"}
        if k == "payment_failed" and self.state == "initiated":
            self._go("failed", "provider reported failure"); return {"state": self.state, "changed": True}
        if signal.get("verified") is not True:
            return {"state": self.state, "changed": False, "why": "unverified signal"}
        if k == "payment_readback":
            if self.state != "initiated":
                return {"state": self.state, "changed": False, "why": f"already {self.state}"}
            if (int(signal.get("amount_minor", -1)) != d.get("total_minor") or str(signal.get("currency", "")).upper() != d.get("currency")
                    or signal.get("disclosure_hash") != d.get("disclosure_hash")):
                return {"state": self.state, "changed": False, "why": "readback does not match the disclosed total / currency / terms: held for review"}
            self._go("paid", "verified payment readback", payment_id=signal.get("payment_id")); self.entitlement = "active"
            return {"state": self.state, "changed": True}
        if k == "payout_readback":
            if self.state != "paid":
                return {"state": self.state, "changed": False, "why": "settlement needs a paid order"}
            self._go("settled", "verified payout readback", payout_id=signal.get("payout_id")); return {"state": self.state, "changed": True}
        if k == "refund_readback":
            if self.state not in ("paid", "settled"):
                return {"state": self.state, "changed": False, "why": "nothing was paid"}
            self._go("refunded", "verified refund readback", refund_id=signal.get("refund_id"))
            self.entitlement = "revoked"; self.communications = "suppressed"
            return {"state": self.state, "changed": True}
        return {"state": self.state, "changed": False, "why": f"unknown signal {k!r}"}

    @property
    def counts_as_revenue(self) -> bool:
        return self.state in ("paid", "settled")

    @property
    def cash_settled(self) -> bool:
        return self.state == "settled"


def reconcile_refund(order: Order, proposals: Iterable[dict]) -> dict:
    """After a verified refund: entitlement revoked, every pending recovery/upsell step for that member stopped."""
    if order.state != "refunded":
        raise EcommerceError("reconcile_refund needs a refunded order")
    stopped = [stop_sequence(p, "refund") for p in proposals if p.get("member_id") == order.member_id]
    return {"order_id": order.order_id, "entitlement": order.entitlement, "communications": order.communications, "stopped_proposals": len(stopped)}


# ----------------------------------------------------------------------------------------------------------------------
# DEMO fixtures (labelled; provider status unverified; nothing real)
# ----------------------------------------------------------------------------------------------------------------------
def demo_manifest(tenant_id: str = "demo-tenant", account_id: str = "demo-account", store_id: str = "demo-store") -> CatalogManifest:
    img = lambda n: ImageRef(url=f"https://demo.invalid/img/{n}.jpg", license="DEMO fixture, not a real asset", alt=f"DEMO {n}")
    desk = Product(product_id="demo_prod_desk", title="DEMO Standing Desk", category="desks", url="https://demo.invalid/p/desk",
                   variants=(Variant("demo_var_desk_120", Decimal("499.00"), "GBP", "in_stock", 12, "DEMO-DESK-120", "120cm"),
                             Variant("demo_var_desk_160", Decimal("599.00"), "GBP", "out_of_stock", 0, "DEMO-DESK-160", "160cm")),
                   images=(img("desk"),), complements=("demo_prod_arm", "demo_prod_chair"))
    arm = Product(product_id="demo_prod_arm", title="DEMO Monitor Arm", category="accessories", url="https://demo.invalid/p/arm",
                  variants=(Variant("demo_var_arm", Decimal("89.00"), "GBP", "in_stock", 40, "DEMO-ARM", "single"),), images=(img("arm"),))
    chair = Product(product_id="demo_prod_chair", title="DEMO Office Chair", category="chairs", url="https://demo.invalid/p/chair",
                    variants=(Variant("demo_var_chair", Decimal("349.00"), "GBP", "out_of_stock", 0, "DEMO-CHAIR", "standard"),), images=(img("chair"),))
    terms = Terms(shipping="Tracked courier, GBP 9.95 (DEMO)", shipping_days=(3, 5), tax="Prices include VAT (DEMO)", returns="30-day returns (DEMO)",
                  support_email="support@demo.invalid", support_phone="+44 000 0000 (DEMO)", faq=(("Can I return it?", "Yes, within 30 days (DEMO)."),))
    return CatalogManifest(tenant_id=tenant_id, account_id=account_id, store_id=store_id, catalog_id="demo-catalog-1", provider="shopify",
                           products=(desk, arm, chair), terms=terms, version=1, demo=True, label="DEMO store fixture")


__all__ = [
    "TEACHING_BASIS", "DEMO_LABEL", "PROVIDER_STATUSES", "AVAILABILITY", "EVENT_KINDS", "ORDER_KINDS", "PAYMENT_STATES", "CHANNELS", "WINDOWS",
    "COMPLEMENT_WINDOW", "DEDUPE_WINDOW", "EcommerceError", "ImageRef", "Variant", "Product", "Terms", "Offer", "ReviewSource", "AcceptanceData",
    "ProviderReadback", "CatalogManifest", "StoreEvent", "bind_event", "verify_event", "EventLedger", "MemberState", "recovery_proposal",
    "complementary_proposal", "stop_sequence", "next_step", "apply_event_to_proposal", "ProposalStore", "record_receipt", "validate_copy",
    "checkout_clarity", "demo_manifest", "RECURRENCES", "ORDER_STATES", "to_minor", "fmt_minor", "checkout_disclosure", "Order", "reconcile_refund",
]
