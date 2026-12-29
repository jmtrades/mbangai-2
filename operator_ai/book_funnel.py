"""Book funnel: low-ticket book -> high-ticket ascension (Package 29, teaching basis S21: sops/book_funnel.txt).

Three pieces, all deterministic and offline:

  creative_brief(member)   the creative brief from book_funnel.txt 30-90, applied to THIS member when it is applicable (they have a
                           book and a real high-ticket offer behind it): context-matched scenes from the member's OWN asset files
                           (never the source's SaaS desk / Stripe dashboard defaults), truthful physical vs digital delivery wording,
                           5-10 image ad specs each in 1:1 and 4:5, 10 mobile headlines, 10 primary texts split short (2-4 lines) /
                           mid (5-7) / long (8-12), one sentence per line. Proof lines come only from member proof with evidence.
                           The source's embedded AI prompt ("don't default to safe, compliant... no disclaimers") is NOT followed:
                           platform policy and honest disclosure win, as the same SOP says at line 42.
  BookOrder                real fulfilment states. Physical: ordered -> paid -> shipped -> delivered. Digital: ordered -> paid ->
                           digital_delivered. Each step needs evidence (payment readback, carrier + tracking, carrier delivery readback,
                           access readback). cancelled / refunded are exits.
  ascension_proposal()     the high-ticket next step is proposed ONLY after the book was delivered, only with the member's real offer
                           (name, price, terms, next step) and only to a buyer who agreed to be contacted. Refunded -> nothing.

Every outward item is a draft with outgoing=True and approval_required=True. Nothing is published, sent or charged here."""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Optional

from . import sop_ledger as SL
from .challenge import copy_violations, _draft, EVIDENCE

TEACHING_BASIS = "S21"
SOURCE = "sops/book_funnel.txt"
FORMATS = ("1:1", "4:5")
HEADLINE_MAX = 40          # mobile-optimised: fits one line in most feed placements
LENGTHS = {"short": (2, 4), "mid": (5, 7), "long": (8, 12)}
TEXT_MIX = ("short", "short", "short", "short", "mid", "mid", "mid", "long", "long", "long")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
SOURCE_SCENES = re.compile(r"\b(?:stripe dashboard|saas app|founder desk)\b", re.I)
DEAL_RX = re.compile(r"free\s*(?:\+|plus|and)\s*shipping|just pay (?:for )?shipping|\bdeal\b|\bgimmick\b|\bbargain\b|\bsteal\b", re.I)
PHYSICAL_ONLY = re.compile(r"\b(?:physical copy|we(?:'ll| will)? (?:ship|mail)|shipped|mailing you|in the mail|hardcover|paperback)\b", re.I)
DOWNLOAD_RX = re.compile(r"\bdownload(?: now)?\b|\bpdf\b", re.I)
UNVERIFIED = re.compile(r"\b\d+\s*-?\s*(?:and\s+\d+\s*-?\s*)?figures?\b|\bbest[- ]?sell\w*\b|\b#\s?1\b|\bnumber one\b|\bmillions? of (?:readers|copies)\b", re.I)

def _clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", (s or "").strip())
    if len(s) <= n: return s
    cut = s[:n + 1].rsplit(" ", 1)[0]
    return cut[:n].rstrip(" ,;:-")

def applicability(member: dict) -> dict:
    """Is the book brief applicable? Needs a book (physical or digital) and a real high-ticket offer behind it."""
    m = dict(member or {}); book, offer = m.get("book") or {}, m.get("offer") or {}
    missing = []
    if not book.get("title"): missing.append("the book's title")
    if book.get("format") not in ("physical", "digital"): missing.append("whether the book is physical or digital")
    if not offer.get("name") or not offer.get("price"): missing.append("the real high-ticket offer the book leads to (name and price)")
    ok, src = SL.applies("book_funnel", {"has_book": bool(book.get("title")), "offer": offer.get("name"),
                                         "has_sales_team": m.get("has_sales_follow_up"), "price": offer.get("price")})
    return {"applicable": not missing, "missing": missing, "source_context": [r for r in src if not r.startswith("adaptation")]}

def _delivery_line(book: dict) -> Optional[str]:
    if book.get("format") == "physical":
        f = book.get("fulfilment") or {}
        return "We ship the physical copy to you." if f.get("provider") and f.get("ships_to") else None
    d = (book.get("delivery") or "").strip()
    return f"You get the digital edition by {d}." if d else None

def _proof_lines(member: dict) -> list[str]:
    return [p["claim"].strip().rstrip(".") + "." for p in member.get("proof") or [] if (p.get("claim") or "").strip() and p.get("evidence")]

def headlines(member: dict) -> list[str]:
    a, b = member.get("audience") or {}, member.get("book") or {}
    who, outcome, title = _clip(a.get("who_short") or a.get("who") or "", 30), _clip(a.get("outcome_short") or a.get("outcome") or "", 36), _clip(b.get("title") or "", 30)
    pain = _clip(a.get("pain_short") or "", 30)      # only an owner-written short pain line reads as a headline
    bare = re.sub(r"^(?:a|an|the)\s+", "", outcome, flags=re.I)
    cands = [outcome.upper(), f"FOR {who.upper()}", "GET YOUR COPY", f"{title.upper()}", f"THE {bare.upper()} PLAYBOOK",
             f"STOP {pain.upper()}" if pain else "", f"{who.upper()}: READ THIS", f"THE PLAN FOR {who.upper()}",
             f"{outcome.upper()}, STEP BY STEP", f"WHY {who.upper()} STALL", f"FROM {pain.upper()} TO A PLAN" if pain else "",
             f"{title.upper()} FOR {who.upper()}", "SEE THE PLAN", "BUILD IT WITH A BLUEPRINT"]
    out = []
    for c in cands:
        c = re.sub(r"\s+", " ", c).strip(" :,")
        if c and len(c) <= HEADLINE_MAX and c not in out and not DEAL_RX.search(c): out.append(c)
    return out[:10]

def _texts(member: dict) -> list[dict]:
    a, b = member.get("audience") or {}, member.get("book") or {}
    who, pain, outcome, title = a.get("who") or "", (a.get("pain") or "").rstrip("."), (a.get("outcome") or "").rstrip("."), b.get("title") or "the book"
    from .sentence_copy import phrase
    who, outcome = phrase(who), phrase(outcome)
    belief = (a.get("belief_error") or "").rstrip(".")
    deliver = _delivery_line(b)
    proof = _proof_lines(member)
    cta = "Get your copy."
    pool = {
        "short": [[f"Most {who} stay stuck because {pain}.", f"{title} shows the plan.", cta],
                  [f"If {pain}, start here.", f"{title} lays out the plan for {outcome}.", cta],
                  [f"{outcome[:1].upper() + outcome[1:]} is a plan, not luck.", f"{title} is that plan.", cta],
                  [f"Written for {who}.", f"{title}: the plan for {outcome}.", deliver or "", cta]],
        "mid": [[f"This is for {who} who {pain}.", f"The mistake: {belief or 'guessing instead of following a plan'}.",
                 f"{title} corrects it.", f"It is a working plan for {outcome}, not theory.", deliver or "It explains the steps in order.", cta],
                [f"Most {who} work hard and still {pain}.", "Effort is not the problem.", f"{belief[:1].upper() + belief[1:] if belief else 'The missing piece is the plan'}.",
                 f"{title} gives you the plan for {outcome}.", deliver or "Read it in a weekend.", cta],
                [f"Here is what {who} get wrong.", f"{belief[:1].upper() + belief[1:] if belief else 'They guess instead of planning'}.", f"That is why they {pain}.",
                 f"{title} shows the order to do things in.", *(proof[:1] or ["It is the plan we use with our own clients."]), cta]],
        "long": [[f"Life can be hard for {who}.", f"Most {who} {pain}.", f"The reason: {belief or 'they build without a blueprint'}.",
                  f"{title} is the correction.", f"It lays out the plan for {outcome}, step by step.", *proof[:2],
                  deliver or "It is written to be used, not just read.", "Taking the right step is judgment, not extra hours.",
                  "See the plan.", cta],
                 [f"The market tells {who} to do more.", "More is rarely the answer.", f"Most {who} stall because {pain}.",
                  f"{title} explains why, and what to do instead.", f"It is built around one outcome: {outcome}.", *proof[:1],
                  deliver or "Everything is in order, start to finish.", "Read it, then act on one chapter at a time.", cta],
                 [f"A note for {who}.", f"You have probably tried to fix it by working harder.", f"But {belief or 'the problem is the plan, not the effort'}.",
                  f"{title} gives you that plan.", f"The goal is {outcome}.", *proof[:1], deliver or "It is short enough to finish this week.",
                  "Smart action beats more action.", "Start with the first chapter.", cta]],
    }
    out = []
    for kind in ("short", "mid", "long"):
        lo, hi = LENGTHS[kind]
        need = TEXT_MIX.count(kind)
        for lines in pool[kind][:need]:
            lines = [l for l in lines if l and l.strip()]
            while len(lines) < lo: lines.insert(-1, deliver or "It is written to be used, not just read.")
            lines = lines[:hi - 1] + [cta] if len(lines) > hi else lines
            out.append({"length": kind, "lines": lines, "text": "\n".join(lines)})
    return out

def check_copy(text: str, book_format: str) -> list[str]:
    """Problems with one piece of book-funnel copy for this delivery format."""
    probs = [f"prohibited: {v}" for v in copy_violations(text)]
    if DEAL_RX.search(text or ""): probs.append("deal / free+shipping / gimmick framing")
    if book_format == "digital" and PHYSICAL_ONLY.search(text or ""): probs.append("physical-delivery claim on a digital book")
    if book_format == "physical" and DOWNLOAD_RX.search(text or ""): probs.append("download wording on a physical book")
    if UNVERIFIED.search(text or ""): probs.append("unverified status/scale claim")
    return probs

def creative_brief(member: dict) -> dict:
    """The applicable creative brief, or what is missing. Drafts only; nothing is published."""
    m = dict(member or {})
    app = applicability(m)
    if not app["applicable"]:
        return {"applicable": False, "state": "needs_input", "missing": app["missing"], "source_context": app["source_context"],
                "note": "The book creative brief applies only to a member with a book and a real high-ticket offer behind it."}
    book = m["book"]
    missing, problems = [], []
    if _delivery_line(book) is None:
        missing.append("how the book reaches the buyer (physical: fulfilment provider and countries shipped to; digital: delivery method)")
    a = m.get("audience") or {}
    for k in ("who", "pain", "outcome"):
        if not (a.get(k) or "").strip(): missing.append(f"audience {k} in your words")
    assets = []
    for x in m.get("context_assets") or []:
        p = Path(str(x.get("path") or ""))
        scene = (x.get("scene") or "").strip()
        if p.suffix.lower() in IMAGE_EXT and p.is_file() and p.stat().st_size > 0 and scene and not SOURCE_SCENES.search(scene):
            assets.append({"id": x.get("id") or p.stem, "path": str(p), "scene": scene})
        else:
            problems.append(f"asset {x.get('id') or x.get('path')!r} skipped: needs a real image file of your buyer's own context (not the source's SaaS scenes)")
    if len(assets) < 5: missing.append(f"{5 - len(assets)} more real context images (5-10 needed, one per image ad)")
    if missing:
        return {"applicable": True, "state": "needs_input", "missing": missing, "problems": problems}
    n = min(len(assets), 10)
    hl = headlines(m)
    if len(hl) < 10: return {"applicable": True, "state": "needs_input", "missing": ["shorter audience/outcome phrasing (who_short / outcome_short) so 10 headlines fit mobile"], "headlines": hl}
    texts = _texts(m)
    ads = [_draft("image_ad", asset=assets[i]["id"], path=assets[i]["path"], scene=assets[i]["scene"], formats=list(FORMATS),
                  headline=hl[i % len(hl)], book_as_trophy=True, buttons=False,
                  delivery=book["format"]) for i in range(n)]
    for t in texts:
        lo, hi = LENGTHS[t["length"]]
        if not lo <= len(t["lines"]) <= hi: problems.append(f"{t['length']} text has {len(t['lines'])} lines (needs {lo}-{hi})")
        problems += [f"{t['length']} text: {x}" for x in check_copy(t["text"], book["format"])]
    for h in hl: problems += [f"headline '{h}': {x}" for x in check_copy(h, book["format"])]
    state = "blocked" if problems else "ready_for_review"
    return {"applicable": True, "state": state, "problems": problems, "evidence": EVIDENCE,
            "deliverables": {"image_ads": ads, "headlines": [_draft("headline", text=h) for h in hl],
                             "primary_texts": [_draft("primary_text", length=t["length"], text=t["text"]) for t in texts]},
            "counts": {"image_ads": n, "formats_per_ad": len(FORMATS), "headlines": len(hl), "primary_texts": len(texts),
                       "by_length": {k: TEXT_MIX.count(k) for k in LENGTHS}},
            "policy": "Platform ad policy and honest disclosure apply. The source's AI prompt asking for non-compliant, disclaimer-free output is not followed.",
            "outgoing": True, "approval_required": True}

# ================================================================================================================ fulfilment
FLOW = {"physical": ("ordered", "paid", "shipped", "delivered"), "digital": ("ordered", "paid", "digital_delivered")}
DELIVERED = ("delivered", "digital_delivered")

class FulfilmentError(ValueError):
    pass

class BookOrder:
    """One book order with evidence-backed state changes. Nothing here charges, ships or emails."""

    def __init__(self, order_id: str, buyer: str, book_format: str, amount_minor: int, currency: str, *, contact_consent=False):
        if book_format not in FLOW: raise FulfilmentError("format must be physical or digital")
        self.order_id, self.buyer, self.format = order_id, buyer, book_format
        self.amount_minor, self.currency, self.contact_consent = int(amount_minor), currency.lower(), bool(contact_consent)
        self.state, self.history = "ordered", [("ordered", time.time(), {})]

    def _next(self) -> Optional[str]:
        f = FLOW[self.format]
        i = f.index(self.state) if self.state in f else -1
        return f[i + 1] if 0 <= i < len(f) - 1 else None

    def advance(self, to: str, evidence: dict) -> str:
        ev = dict(evidence or {})
        if self.state in ("cancelled", "refunded"): raise FulfilmentError(f"order is {self.state}")
        if to != self._next(): raise FulfilmentError(f"{self.state} -> {to} is not a valid {self.format} step (next: {self._next()})")
        if to == "paid":
            rb = ev.get("payment_readback") or {}
            if not (rb.get("id") and rb.get("status") == "succeeded" and int(rb.get("amount_minor", -1)) == self.amount_minor
                    and str(rb.get("currency", "")).lower() == self.currency):
                raise FulfilmentError("paid needs the provider's payment readback (id, succeeded, matching amount and currency)")
        elif to == "shipped":
            if not (ev.get("carrier") and ev.get("tracking")): raise FulfilmentError("shipped needs a carrier and tracking number")
        elif to == "delivered":
            rb = ev.get("carrier_readback") or {}
            shipped = next(h[2] for h in self.history if h[0] == "shipped")
            if not (rb.get("status") == "delivered" and rb.get("tracking") == shipped.get("tracking")):
                raise FulfilmentError("delivered needs the carrier's delivered readback for this tracking number")
        elif to == "digital_delivered":
            rb = ev.get("access_readback") or {}
            if not (rb.get("event") in ("download", "portal_open", "email_delivered") and rb.get("at") and rb.get("order_id") == self.order_id):
                raise FulfilmentError("digital delivery needs an access readback for this order (download / portal open / delivery receipt)")
        self.state = to; self.history.append((to, time.time(), ev))
        return to

    def cancel(self, reason=""):
        if self.state in ("shipped", "delivered", "digital_delivered"): raise FulfilmentError("already sent: use a refund, not a cancellation")
        self.state = "cancelled"; self.history.append(("cancelled", time.time(), {"reason": reason}))

    def refund(self, refund_readback: dict):
        rb = dict(refund_readback or {})
        if self.state not in ("paid", "shipped", "delivered", "digital_delivered"): raise FulfilmentError("nothing paid to refund")
        if rb.get("status") != "succeeded" or not rb.get("id"): raise FulfilmentError("refund needs the provider's refund readback")
        self.state = "refunded"; self.history.append(("refunded", time.time(), rb))

    @property
    def delivered(self) -> bool: return self.state in DELIVERED

def ascension_proposal(order: BookOrder, offer: dict) -> dict:
    """The high-ticket next step, proposed only after real delivery, with the member's real offer, to a consenting buyer."""
    o = dict(offer or {})
    reasons = []
    if order.state == "refunded": return {"state": "refused", "reasons": ["Book refunded: no ascension offer."]}
    if order.state == "cancelled": return {"state": "refused", "reasons": ["Order cancelled: no ascension offer."]}
    if not order.delivered: reasons.append(f"Book not delivered yet (state: {order.state}); the next step waits for delivery.")
    if not order.contact_consent: reasons.append("Buyer has not agreed to be contacted about other offers.")
    missing = [k for k in ("name", "price", "terms", "next_step") if not o.get(k)]
    if missing: reasons.append("Your real offer is missing: " + ", ".join(missing) + " (nothing is invented).")
    if reasons: return {"state": "blocked" if order.state not in DELIVERED or not order.contact_consent else "needs_input", "reasons": reasons}
    body = f"Hope {('the book' if order.format == 'physical' else 'the digital edition')} arrived well. If you want help putting it into practice, {o['name']} is our programme ({o['price']}; {o['terms']}). Next step: {o['next_step']}."
    probs = copy_violations(body)
    if probs: return {"state": "refused", "reasons": [f"prohibited: {', '.join(probs)}"]}
    return {"state": "ready_for_review", "proposal": _draft("ascension_offer", buyer=order.buyer, order_id=order.order_id, offer=o["name"], body=body)}
