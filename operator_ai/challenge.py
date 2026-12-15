"""Challenge funnel lifecycle manifest (Package 29, teaching basis S21: sops/challenge_funnel.txt, transcript sa6w7xe1m6).

A challenge here is a CONDITIONAL multi-day event lifecycle, not a renamed webinar. build_manifest() turns the member's own facts
and plan into an input/output/event-state manifest whose stages are:

  fit            fit / resource / cash gate: the plan's needs (ad budget, cash for the burn window, team roles, prep weeks,
                 reachable audience, offer price) are compared with what the member actually disclosed. A plan the member cannot
                 carry is REFUSED with reasons and capability-first alternatives; nothing downstream is planned for it.
  topic          validated topic: a paid/promised mini-outcome that is a fraction of the main offer, with owner-supplied demand
                 evidence. Gambling / crypto / income-guarantee topics are refused.
  pricing        promotion / price schedule for paid, free or hybrid (free general + paid VIP) tickets, two-day, three-day or
                 extended (5-9 day) formats. Prices only go up; an early-bird extension must be announced with a reason before the
                 phase ends; a countdown is never reset or per-visitor.
  registration   registration + payment -> ticket entitlement, through ChallengeLedger: a verified provider readback is required, and
                 payment -> access is idempotent under concurrent workers and crashes via an atomic sqlite claim with a lease.
  reminders      approved-reminder DRAFTS (queued, never sent): DST-safe via booking_state helpers, recipient-timezone wording,
                 reschedule supersedes old drafts, past-due drafts are skipped (no catch-up blast), buyers never get non-buyer
                 offer reminders, cancelled / refunded / revoked people get nothing.
  roles          rehearsed human roles: owner-supplied names with consent only; no source-example people, no impersonation,
                 no planted attendees / AI questions / shills.
  days           day-specific plan: day 1 delivers the promised mini-outcome + feasible homework, day 2 reviews the homework and
                 any pitch is transparent (disclosed, Q&A, back to content), the last day may repitch but must still fulfil.
                 Beginner vs advanced members get different homework caps and scaffolding.
  resources      workbook / resources / homework per day: real downloadable files must exist (missing -> BLOCKED), fillable fields
                 are labelled, workbook formulas are recomputed and must match the worked examples.
  rooms          general / VIP / buyer / premium rooms: entitlement-checked on every entry (unqualified denied, revoked removed);
                 room links are re-verified against the current entitlement, so a revoked link stops working.
  offers         main / deposit / balance / OTO / downsell: a 2k deposit on a 10k offer is 2k collected + 8k receivable, never
                 10k settled. Downsells only to people who declined the main offer.
  replay         replay / recording access with an owner-set expiry; live vs recorded sessions disclosed honestly.
  support        support / refund hooks: refund_triage (scope "customer_event") is the only refund path; a reconciled refund
                 removes access.
  analysis       cohort analysis: unique attendance per day, pitch retention, take rates, refunds, full-cost ROI through
                 cohort_economics, OBSERVATION kept separate from labelled PROJECTION.
  source_notes   known source formula / price discrepancies, flagged and corrected openly (never copied as fact).

Everything that would reach a person or spend money is a draft/proposal carrying outgoing=True and approval_required=True.
Nothing in this module sends, charges, refunds, publishes or calls a provider. Evidence level for all of it: CONTROLLED."""
from __future__ import annotations
from . import plurals as _pl

import ast
import contextlib
import datetime as dt
import hashlib
import hmac
import json
import operator
import re
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from . import booking_state as BS
from . import cohort_economics as CE
from . import meaning_guard as MG
from . import refund_triage as RT
from . import sop_ledger as SL
from . import webinar_system as WS
from . import webinarrun as WR

TEACHING_BASIS = "S21"
SOURCE = "sops/challenge_funnel.txt"
EVIDENCE = "CONTROLLED"
UNKNOWN = "unknown"

STAGE_STATES = ("ready_for_review", "needs_input", "blocked", "refused", "not_started")
FORMATS = {"two_day": (2, 2), "three_day": (3, 3), "extended": (5, 9)}   # name -> (min days, max days)
PRICING = ("paid", "free", "hybrid")
ROOMS = ("general", "vip", "buyer", "premium")
ROOM_REQUIRES = {"general": ("ticket_general", "ticket_vip"), "vip": ("ticket_vip",), "buyer": ("main_offer",), "premium": ("premium_offer",)}
TICKETS = ("ticket_general", "ticket_vip")
REMOVED = ("cancelled", "refunded", "revoked")
CORE_ROLES = ("host", "tech", "support", "content")      # source: tech, ads, support, content, MC/host (ads only when ads run)
SOURCE_EXAMPLE_PEOPLE = re.compile(r"\b(Josh\s+Troy|Lloyd|Dan\s+Martell)\b", re.I)   # the SOP's supporting-character examples
FAKE_ROLE = re.compile(r"\b(?:planted|plant|fake|seed(?:ed)?|shill|stooge|ai[- ]?(?:attendee|questioner|question|persona)|bot|sock ?puppet|actor)\b", re.I)

BANNED_TOPIC = re.compile(r"\b(?:gambl\w*|betting|casino|sports?bet\w*|crypto\w*|bitcoin|altcoins?|memecoins?|nft\w*|forex\s+signals?|day[- ]?trad\w*|"
                          r"get[- ]rich|guaranteed\s+(?:income|returns?|profits?|results?)|passive\s+income\s+guarantee\w*)\b", re.I)
BANNED_COPY = [
    ("guarantee", re.compile(r"\bguarantee[sd]?\b[^.\n]{0,50}(?:\b(?:income|results?|revenue|profits?|returns?|earn\w*|money|make)\b|[$£€]\s?\d)|"
                             r"\b(?:income|results?|revenue|profits?|returns?|earnings?)\b[^.\n]{0,30}\bguarantee[sd]?\b", re.I)),
    ("gambling_crypto", re.compile(r"\b(?:gambl\w*|betting|casino|crypto\w*|bitcoin|forex\s+signals?)\b", re.I)),
    ("fake_counter", WR.COUNTER_RX),
    ("countdown_reset", re.compile(r"\b(?:timer|countdown|clock)\b[^.\n]{0,30}\b(?:reset|restart)\w*|\bresets?\b[^.\n]{0,20}\b(?:timer|countdown)\b", re.I)),
    ("planted", re.compile(r"\bplanted\b|\bfake\s+(?:attendees?|questions?|buyers?|testimonials?)\b", re.I)),
    ("show_rate_promise", re.compile(r"\b70\s?%\s+(?:show|attend)\w*\b[^.\n]{0,30}\b(?:guarantee\w*|will|expect)\b|\bwill\s+get\s+(?:a\s+)?70\s?%", re.I)),
]

def _draft(kind: str, **body) -> dict:
    """Every outward item is a draft/proposal. Nothing here is sent, charged or published."""
    d = {"kind": kind, "outgoing": True, "approval_required": True, "status": "draft", "evidence": EVIDENCE}
    d.update(body)
    return d

def _stage(state: str, reasons=None, **out) -> dict:
    assert state in STAGE_STATES, state
    s = {"state": state, "reasons": list(reasons or [])}
    s.update(out)
    return s

def _num(v) -> Optional[float]:
    if v is None or v == "" or isinstance(v, bool): return None
    try: return float(str(v).replace(",", "").replace("$", "").replace("£", "").replace("€", "").strip())
    except ValueError: return None

def _money(cur: str, x: float) -> str:
    return f"{cur} {x:,.0f}" if float(x).is_integer() else f"{cur} {x:,.2f}"

def _utc(v) -> dt.datetime:
    if isinstance(v, dt.datetime):
        return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(dt.timezone.utc)

def copy_violations(text: str) -> list[str]:
    """Names of the prohibited patterns found in a draft (guarantees, gambling/crypto, fake counters, countdown resets, planted
    attendees, a promised 70% show rate)."""
    t = text or ""
    return [name for name, rx in BANNED_COPY if rx.search(t)]

# ================================================================================================================ fit gate
def fit_gate(member: dict, plan: dict) -> dict:
    """Compare what the plan NEEDS with what the member DISCLOSED. Returns a stage dict with decision proceed/refuse/needs_input.
    A source figure ($200K+ ad budget, 70% show rate, a $10K offer) is context, never the member's plan or a spend approval."""
    m, p = dict(member or {}), dict(plan or {})
    cur = (m.get("currency") or "USD").upper()
    reasons, cautions, missing, alts = [], [], [], []
    refuse = False
    price = _num(m.get("offer_price"))
    fmt = p.get("format")
    if fmt not in FORMATS: missing.append(f"format: one of {', '.join(FORMATS)}")
    if p.get("pricing") not in PRICING: missing.append(f"pricing: one of {', '.join(PRICING)}")
    # offer price
    if price is None: missing.append("main offer price (the challenge exists to sell it)")
    elif price < 3000:
        refuse = True
        reasons.append(f"Main offer {_money(cur, price)} is under 3,000: the source says the work of a challenge rarely pays for offers this size; a simpler funnel fits.")
        alts.append("Use a simpler funnel for this offer (call funnel, VSL or a single webinar) and revisit a challenge when there is a 5K+ offer.")
    elif price < 5000:
        if fmt != "two_day":
            refuse = True
            reasons.append(f"Main offer {_money(cur, price)} is in the 3K-5K band the source leaves undefined; only a two-day format is suggested there, not {fmt}.")
            alts.append("Re-plan as a two-day challenge, or keep using the current funnel.")
        else:
            cautions.append("3K-5K is a grey zone in the source; treat results as unknown until measured.")
    elif fmt == "extended" and price < 25000:
        cautions.append(f"Extended (5-9 day) formats are described for 25K+ offers; {_money(cur, price)} may not justify the production load.")
    # budget and cash
    need_ads = _num(p.get("ad_budget")) or 0.0
    have_ads, cash = _num(m.get("promo_budget")), _num(m.get("cash_reserve"))
    if need_ads > 0:
        if have_ads is None: missing.append("advertising budget you can commit for the whole promotion")
        elif have_ads < need_ads:
            refuse = True
            reasons.append(f"The plan needs {_money(cur, need_ads)} of advertising; you said you can commit {_money(cur, have_ads)}.")
            alts.append("Shrink the plan to what you can fund, or build the budget first; a high-budget challenge is not recommended on less.")
        if cash is None: missing.append("cash you can hold through the 6-8 week burn window (ads go out before revenue comes in)")
        elif cash < need_ads:
            refuse = True
            reasons.append(f"Cash on hand {_money(cur, cash)} does not cover the {_money(cur, need_ads)} spent before the event pays back; ticket sales may not cover ads.")
            alts.append("Do not borrow or apply for credit to fund a challenge; build reserves or choose a lower-cost funnel.")
        if need_ads < 200000:
            cautions.append("This plan is below the source's 200K+ advertising scale: the source case-study numbers do not transfer and are not a forecast.")
    # team roles
    roles = {str(r).strip().lower() for r in (m.get("team_roles") or []) if str(r).strip()}
    needed = list(CORE_ROLES) + (["ads"] if need_ads > 0 else []) + (["sales"] if p.get("sales_calls", True) else [])
    gaps = [r for r in needed if r not in roles]
    if m.get("team_roles") is None: missing.append("who covers each role (host, tech, support, content, ads, sales)")
    elif gaps:
        refuse = True
        reasons.append("Missing people for: " + ", ".join(gaps) + ". The source is explicit that a challenge cannot be run alone.")
        alts.append("Fill these roles with real, named people first (hire, contract or reassign).")
    # preparation time
    weeks = _num(m.get("prep_weeks_available"))
    if weeks is None: missing.append("weeks available to prepare")
    elif weeks < 6:
        refuse = True
        reasons.append(f"{weeks:g} weeks of preparation is less than the 6-8 weeks the source describes for content, ads, tech and rehearsal.")
        alts.append("Schedule the challenge later so there are at least 6 weeks to prepare.")
    # reachable audience
    target = _num(p.get("target_registrations"))
    cpr, aud = _num(m.get("cost_per_registration")), _num(m.get("audience_size"))
    if target:
        if need_ads <= 0 and aud is not None and aud < target:
            refuse = True
            reasons.append(f"With no ad budget the plan relies on your audience of {aud:,.0f}, smaller than the {target:,.0f} registrations it targets.")
        if need_ads > 0 and cpr is not None and cpr * target > need_ads:
            refuse = True
            reasons.append(f"At your measured {_money(cur, cpr)} per registration, {target:,.0f} registrations cost {_money(cur, cpr * target)}, more than the plan's {_money(cur, need_ads)}.")
        if need_ads > 0 and cpr is None:
            cautions.append("No measured cost per registration: registration volume is a projection, not an observation.")
    # source exclusions (soft)
    if m.get("has_converting_sales_team") and m.get("sales_education_heavy") is False:
        cautions.append("Your sales team already converts leads without heavy education: the source says stick with what works rather than add a challenge.")
    if m.get("regulated"):
        cautions.append("Regulated sector: claims and results are restricted, which the source says makes challenges much harder.")
    ok, src = SL.applies("challenge_funnel", {"price": price, "monthly_budget": (have_ads / 2.5) if have_ads else None,
                                              "team": sorted(roles) if roles else None, "regulated": m.get("regulated"),
                                              "currency": cur})
    decision = "refuse" if refuse else ("needs_input" if missing else "proceed")
    state = {"refuse": "refused", "needs_input": "needs_input", "proceed": "ready_for_review"}[decision]
    return _stage(state, reasons, decision=decision, cautions=cautions, missing=missing, alternatives=alts,
                  source_context=[r for r in src if not r.startswith("adaptation")], spend_approved=False,
                  note="A plan or a source figure is never permission to spend; any ad spend needs its own approval.")

# ================================================================================================================ topic
def validate_topic(topic: dict) -> dict:
    t = dict(topic or {})
    reasons, missing = [], []
    name, mini, link = (t.get("name") or "").strip(), (t.get("mini_outcome") or "").strip(), (t.get("main_offer_link") or "").strip()
    blob = " ".join([name, mini, link, str(t.get("promise") or "")])
    if BANNED_TOPIC.search(blob):
        return _stage("refused", ["Gambling, crypto/trading and income-guarantee topics are refused for challenges."])
    v = copy_violations(blob)
    if v: return _stage("refused", [f"Topic copy contains prohibited claims: {', '.join(v)}."])
    if not name: missing.append("topic name")
    if not mini: missing.append("the concrete mini-outcome people get from the challenge itself (a fraction of the main thing)")
    if not link: missing.append("how the mini-outcome leads to the main offer")
    ev = [e for e in (t.get("demand_evidence") or []) if (_num((e or {}).get("count")) or 0) > 0 and (e or {}).get("source")]
    if not ev: missing.append("demand evidence from your own data (survey answers, buyer questions, past sales, waitlist) with a count and source")
    if missing: return _stage("needs_input", reasons, missing=missing)
    return _stage("ready_for_review", [f"Validated by {_pl.n(len(ev), 'owner-supplied evidence item')}."], topic=name, mini_outcome=mini, evidence=ev)

# ================================================================================================================ pricing
def _d(s) -> dt.date: return s if isinstance(s, dt.date) else dt.date.fromisoformat(str(s))

def price_schedule(plan: dict, event_start: str) -> dict:
    """Validate the ticket price phases. phases: [{tier, name, price, start, end}] (dates inclusive start, exclusive end)."""
    p = dict(plan or {})
    pricing, phases = p.get("pricing"), list(p.get("phases") or [])
    cur = (p.get("currency") or "USD").upper()
    reasons, flags = [], []
    if pricing not in PRICING: return _stage("needs_input", [f"pricing must be one of {PRICING}"])
    if p.get("per_visitor_timer"):
        return _stage("refused", ["Per-visitor or evergreen countdowns are false urgency: a deadline must be the same real date for everyone."])
    ev = _d(event_start)
    tiers: dict[str, list] = {}
    for ph in phases: tiers.setdefault(ph.get("tier") or "general", []).append(ph)
    if pricing == "free":
        if any((_num(ph.get("price")) or 0) > 0 for ph in phases):
            return _stage("refused", ["A free challenge cannot carry a ticket price; use hybrid if VIP is paid."])
        tiers = {"general": [{"tier": "general", "name": "free", "price": 0, "start": p.get("promo_start") or str(ev), "end": str(ev)}]}
        flags.append("Free challenges: the source reports much lower show rates (30-40%) and suggests modelling as low as 10-15%; use your own data.")
    elif pricing == "hybrid":
        if any((_num(ph.get("price")) or 0) > 0 for ph in tiers.get("general", [])):
            return _stage("refused", ["Hybrid means free general access and paid VIP; general phases must be free."])
        if not any((_num(ph.get("price")) or 0) > 0 for ph in tiers.get("vip", [])):
            return _stage("needs_input", ["Hybrid needs at least one paid VIP phase."])
    elif not phases:
        return _stage("needs_input", ["A paid challenge needs its price phases (early bird, regular, final)."])
    for tier, lst in tiers.items():
        lst.sort(key=lambda x: _d(x["start"]))
        for a, b in zip(lst, lst[1:]):
            if _d(a["end"]) > _d(b["start"]): return _stage("refused", [f"{tier}: phases '{a['name']}' and '{b['name']}' overlap."])
            if _d(a["end"]) < _d(b["start"]): reasons.append(f"{tier}: gap between '{a['name']}' and '{b['name']}' (no price on sale then).")
            if (_num(b["price"]) or 0) < (_num(a["price"]) or 0):
                return _stage("refused", [f"{tier}: '{b['name']}' is cheaper than the earlier '{a['name']}'. Prices only go up; a later cut would undercut earlier buyers."])
        if lst and _d(lst[-1]["end"]) > ev: return _stage("refused", [f"{tier}: sales phase '{lst[-1]['name']}' runs past the event start."])
    first = min((_d(ph["start"]) for lst in tiers.values() for ph in lst), default=ev)
    weeks = (ev - first).days / 7
    if pricing != "free" and not 6 <= weeks <= 8:
        flags.append(f"Promotion runs {weeks:.1f} weeks; the source describes 6-8 weeks (and its own early-bird week windows disagree, see source_notes).")
    out = {t: [{"name": ph["name"], "price": _money(cur, _num(ph.get("price")) or 0), "start": str(ph["start"]), "end": str(ph["end"])} for ph in lst] for t, lst in tiers.items()}
    return _stage("ready_for_review", reasons, schedule=out, flags=flags, promo_weeks=round(weeks, 1))

def extend_phase(plan: dict, tier: str, name: str, new_end: str, reason: str, now) -> dict:
    """An early-bird extension is allowed only while the phase is still running, with a real reason that is announced to everyone.
    Re-opening an ended price (a countdown reset) is refused. Returns the updated plan plus an announcement DRAFT."""
    today = _d(now) if not isinstance(now, dt.datetime) else now.date()
    phases = [dict(x) for x in (plan or {}).get("phases") or []]
    tgt = next((x for x in phases if (x.get("tier") or "general") == tier and x.get("name") == name), None)
    if not tgt: raise ValueError(f"no phase {tier}/{name}")
    if not (reason or "").strip(): return {"ok": False, "refused": "An extension needs a genuine reason stated to everyone (not a silent timer change)."}
    if today >= _d(tgt["end"]): return {"ok": False, "refused": f"'{name}' already ended on {tgt['end']}; re-opening it would be a countdown reset."}
    if _d(new_end) <= _d(tgt["end"]): return {"ok": False, "refused": "An extension must move the end later."}
    nxt = [x for x in phases if (x.get("tier") or "general") == tier and _d(x["start"]) >= _d(tgt["end"]) and x is not tgt]
    for x in nxt:
        if _d(x["start"]) < _d(new_end):
            if _d(x["end"]) <= _d(new_end): return {"ok": False, "refused": f"The extension would swallow '{x['name']}'; re-plan the schedule instead."}
            x["start"] = str(new_end)
    old_end = tgt["end"]; tgt["end"] = str(new_end)
    newplan = dict(plan); newplan["phases"] = phases
    newplan["extensions"] = list((plan or {}).get("extensions") or []) + [{"tier": tier, "phase": name, "from": str(old_end), "to": str(new_end), "reason": reason, "at": str(today)}]
    ann = _draft("price_extension_announcement", to="all registrants and the public sales page",
                 body=f"We are extending the {name} price until {new_end} because {reason.strip().rstrip('.')}. The same date applies to everyone.")
    return {"ok": True, "plan": newplan, "announcement": ann}

# ================================================================================================================ ledger
class ChallengeLedger:
    """Registrations, verified payments, ticket/offer entitlements, room membership and reminder drafts for ONE challenge.

    Backed by one sqlite file so several worker processes/threads can share it. payment -> access goes through an atomic claim:
    BEGIN IMMEDIATE + a claim row with a lease. A worker that crashes after claiming leaves the claim to expire; the next worker
    re-claims and finishes. The entitlement row is UNIQUE on its source payment, so the grant happens exactly once."""

    SCHEMA = [
        "CREATE TABLE IF NOT EXISTS registrations(person TEXT PRIMARY KEY, tz TEXT, tier TEXT, consent INTEGER, stage TEXT, created REAL)",
        """CREATE TABLE IF NOT EXISTS payments(payment_id TEXT PRIMARY KEY, person TEXT, product TEXT, kind TEXT, amount_minor INTEGER,
           currency TEXT, verified INTEGER, readback TEXT, created REAL)""",
        """CREATE TABLE IF NOT EXISTS claims(payment_id TEXT PRIMARY KEY, worker TEXT, state TEXT, lease_until REAL, attempts INTEGER,
           updated REAL)""",
        """CREATE TABLE IF NOT EXISTS entitlements(id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT, product TEXT, status TEXT,
           source TEXT UNIQUE, granted_by TEXT, granted_at REAL, updated REAL, UNIQUE(person, product))""",
        "CREATE TABLE IF NOT EXISTS grants_log(id INTEGER PRIMARY KEY AUTOINCREMENT, payment_id TEXT, worker TEXT, at REAL)",
        """CREATE TABLE IF NOT EXISTS reminders(id TEXT PRIMARY KEY, person TEXT, kind TEXT, day INTEGER, version INTEGER,
           send_at TEXT, status TEXT, body TEXT, created REAL)""",
        "CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)",
        "CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, event TEXT, detail TEXT)",
    ]

    def __init__(self, path, event_id: str, offer: Optional[dict] = None):
        self.path, self.event_id = str(path), str(event_id)
        self.offer = dict(offer or {})
        with self._tx() as c:
            for s in self.SCHEMA: c.execute(s)
            if not c.execute("SELECT v FROM meta WHERE k='link_key'").fetchone():
                c.execute("INSERT INTO meta VALUES('link_key', ?)", (secrets.token_hex(16),))

    # -------------------------------------------------- plumbing
    def _conn(self):
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA busy_timeout=30000")
        return c

    @contextlib.contextmanager
    def _tx(self):
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(Exception): c.execute("ROLLBACK")
            raise
        finally:
            c.close()

    def _q(self, sql, args=()):
        c = self._conn()
        try: return [dict(r) for r in c.execute(sql, args).fetchall()]
        finally: c.close()

    def _log(self, c, event, detail=""):
        c.execute("INSERT INTO events(at,event,detail) VALUES(?,?,?)", (time.time(), event, json.dumps(detail, default=str)))

    # -------------------------------------------------- registration + payment
    def register(self, person: str, tz: str, *, tier="general", consent=True, stage=None, free=False):
        """Record a registration (consent to event messages required). A free/hybrid-general registration grants the general ticket
        directly; paid tickets wait for a verified payment."""
        if not consent: raise ValueError("A registration needs consent to event messages; none recorded, nothing stored.")
        BS.zone(tz)   # unknown zone raises
        with self._tx() as c:
            c.execute("INSERT OR REPLACE INTO registrations VALUES(?,?,?,?,?,?)", (person, tz, tier, 1, stage, time.time()))
            if free:
                c.execute("INSERT OR IGNORE INTO entitlements(person,product,status,source,granted_by,granted_at,updated) VALUES(?,?,?,?,?,?,?)",
                          (person, "ticket_general", "active", f"free:{person}", "registration", time.time(), time.time()))
            self._log(c, "registered", {"person": person, "tier": tier, "free": free})
        return self.registration(person)

    def registration(self, person):
        r = self._q("SELECT * FROM registrations WHERE person=?", (person,))
        return r[0] if r else None

    def record_payment(self, payment_id: str, person: str, product: str, amount_minor: int, currency: str, readback: Optional[dict], kind="full"):
        """Store a payment notification. It is VERIFIED only when the provider readback matches id, status, amount and currency;
        an unverified payment never grants access."""
        rb = dict(readback or {})
        verified = (rb.get("id") == payment_id and rb.get("status") == "succeeded" and int(rb.get("amount_minor", -1)) == int(amount_minor)
                    and str(rb.get("currency", "")).lower() == str(currency).lower())
        with self._tx() as c:
            c.execute("INSERT OR IGNORE INTO payments VALUES(?,?,?,?,?,?,?,?,?)",
                      (payment_id, person, product, kind, int(amount_minor), currency.lower(), int(verified), json.dumps(rb), time.time()))
        return {"payment_id": payment_id, "verified": verified}

    def process_payment(self, payment_id: str, worker: str, *, now: Optional[float] = None, lease_s: float = 30.0, _crash=None) -> dict:
        """payment -> entitlement, exactly once across concurrent workers and crashes.
        Returns {"state": granted | already_granted | claimed_by_other | unverified | unknown_payment | balance_applied |
        duplicate_needs_review}."""
        now = time.time() if now is None else now
        with self._tx() as c:
            p = c.execute("SELECT * FROM payments WHERE payment_id=?", (payment_id,)).fetchone()
            if not p: return {"state": "unknown_payment", "granted": False}
            if not p["verified"]: return {"state": "unverified", "granted": False}
            cl = c.execute("SELECT * FROM claims WHERE payment_id=?", (payment_id,)).fetchone()
            if cl and cl["state"] == "done": return {"state": "already_granted", "granted": False}
            if cl and cl["state"] == "claimed" and cl["lease_until"] > now and cl["worker"] != worker:
                return {"state": "claimed_by_other", "granted": False}
            c.execute("INSERT OR REPLACE INTO claims VALUES(?,?,?,?,?,?)",
                      (payment_id, worker, "claimed", now + lease_s, (cl["attempts"] if cl else 0) + 1, now))
        if _crash: _crash()                      # test hook: a worker dying between claim and grant
        with self._tx() as c:
            cl = c.execute("SELECT * FROM claims WHERE payment_id=?", (payment_id,)).fetchone()
            if cl["state"] == "done": return {"state": "already_granted", "granted": False}
            if cl["worker"] != worker: return {"state": "claimed_by_other", "granted": False}
            p = c.execute("SELECT * FROM payments WHERE payment_id=?", (payment_id,)).fetchone()
            state = "granted"
            existing = c.execute("SELECT * FROM entitlements WHERE person=? AND product=?", (p["person"], p["product"])).fetchone()
            if p["kind"] == "balance":
                state = "balance_applied" if existing and existing["status"] == "active" else "duplicate_needs_review"
            elif existing:
                state = "duplicate_needs_review" if existing["status"] == "active" else "needs_review_after_removal"
            else:
                c.execute("INSERT INTO entitlements(person,product,status,source,granted_by,granted_at,updated) VALUES(?,?,?,?,?,?,?)",
                          (p["person"], p["product"], "active", payment_id, worker, now, now))
                c.execute("INSERT INTO grants_log(payment_id,worker,at) VALUES(?,?,?)", (payment_id, worker, now))
            c.execute("UPDATE claims SET state='done', updated=? WHERE payment_id=?", (now, payment_id))
            self._log(c, state, {"payment": payment_id, "worker": worker})
            if state == "granted" and p["product"] == "main_offer":
                c.execute("UPDATE reminders SET status='cancelled_post_purchase' WHERE person=? AND kind='offer_followup' AND status='draft'", (p["person"],))
        return {"state": state, "granted": state == "granted"}

    def grants_for(self, payment_id):
        return self._q("SELECT * FROM grants_log WHERE payment_id=?", (payment_id,))

    def entitlements(self, person=None, active_only=False):
        sql, a = "SELECT * FROM entitlements WHERE 1=1", []
        if person: sql += " AND person=?"; a.append(person)
        if active_only: sql += " AND status='active'"
        return self._q(sql, a)

    def has(self, person, product) -> bool:
        return any(e["product"] == product for e in self.entitlements(person, active_only=True))

    def revoke(self, person: str, status: str, products=None, reason="") -> dict:
        """cancelled / refunded / revoked: access is removed from every room that depended on it and the person's pending drafts stop.
        A refunded TICKET removes the person from every room; a refunded main offer removes buyer/premium rooms only."""
        if status not in REMOVED: raise ValueError(f"status must be one of {REMOVED}")
        before = {r for r in ROOMS if self.can_enter(person, r)[0]}
        with self._tx() as c:
            rows = c.execute("SELECT * FROM entitlements WHERE person=? AND status='active'", (person,)).fetchall()
            prods = [r["product"] for r in rows if products is None or r["product"] in products]
            if any(p in TICKETS for p in prods):
                prods = [r["product"] for r in rows]          # no ticket, no event: everything goes
            for pr in prods:
                c.execute("UPDATE entitlements SET status=?, updated=? WHERE person=? AND product=?", (status, time.time(), person, pr))
            if prods:
                kinds = None if any(p in TICKETS for p in prods) else ("offer_followup", "buyer_onboarding")
                if kinds is None:
                    c.execute("UPDATE reminders SET status=? WHERE person=? AND status='draft'", (f"stopped_{status}", person))
                else:
                    c.execute(f"UPDATE reminders SET status=? WHERE person=? AND status='draft' AND kind IN ({','.join('?' * len(kinds))})",
                              (f"stopped_{status}", person, *kinds))
            self._log(c, "removed", {"person": person, "status": status, "products": prods, "reason": reason})
        after = {r for r in ROOMS if self.can_enter(person, r)[0]}
        return {"person": person, "status": status, "products": prods, "removed_from_rooms": sorted(before - after)}

    # -------------------------------------------------- rooms
    def can_enter(self, person: str, room: str) -> tuple[bool, str]:
        if room not in ROOMS: return False, f"unknown room {room!r}"
        if not self.registration(person): return False, "not registered"
        act = {e["product"] for e in self.entitlements(person, active_only=True)}
        if not act & set(TICKETS):
            gone = [e for e in self.entitlements(person) if e["product"] in TICKETS and e["status"] in REMOVED]
            return False, (f"ticket {gone[0]['status']}" if gone else "no active ticket")
        need = ROOM_REQUIRES[room]
        if act & set(need): return True, "entitled"
        removed = [e for e in self.entitlements(person) if e["product"] in need and e["status"] in REMOVED]
        return False, (f"{removed[0]['product']} {removed[0]['status']}" if removed else f"needs one of: {', '.join(need)}")

    def roster(self, room: str) -> list[str]:
        return sorted(r["person"] for r in self._q("SELECT person FROM registrations") if self.can_enter(r["person"], room)[0])

    def _key(self) -> bytes:
        return self._q("SELECT v FROM meta WHERE k='link_key'")[0]["v"].encode()

    def room_link(self, person: str, room: str) -> Optional[str]:
        """An opaque per-person room token, issued only to an entitled person."""
        ok, _ = self.can_enter(person, room)
        if not ok: return None
        raw = f"{self.event_id}|{room}|{person}"
        sig = hmac.new(self._key(), raw.encode(), hashlib.sha256).hexdigest()[:24]
        return f"{room}.{hashlib.sha256(person.encode()).hexdigest()[:12]}.{sig}"

    def verify_link(self, token: str, person: str) -> tuple[bool, str]:
        """Checks the signature AND the person's CURRENT entitlement, so a link issued before a refund stops working."""
        try: room, _, sig = token.split(".")
        except (ValueError, AttributeError): return False, "malformed"
        good = hmac.new(self._key(), f"{self.event_id}|{room}|{person}".encode(), hashlib.sha256).hexdigest()[:24]
        if not hmac.compare_digest(good, sig): return False, "not this person's link"
        return self.can_enter(person, room)

    # -------------------------------------------------- reminders (drafts only)
    def queue_reminders(self, sessions: list[dict], offsets_min=(1440, 60), *, now, offer_followups: Optional[list[dict]] = None) -> dict:
        """Queue reminder DRAFTS for every person holding an active ticket. sessions: [{day, local, tz, minutes, mode}].
        A wall time that does not exist / happens twice raises booking_state's clarification error (never guessed).
        Past-due reminders are skipped, not caught up."""
        now = _utc(now)
        res = resolve_sessions(sessions)
        if res["state"] != "ready_for_review": return {"queued": 0, "skipped_past_due": 0, "state": res["state"], "reasons": res["reasons"]}
        version = int((self._q("SELECT COALESCE(MAX(version),0) v FROM reminders") or [{"v": 0}])[0]["v"]) + 1
        queued = skipped = 0
        people = [r for r in self._q("SELECT * FROM registrations") if self.can_enter(r["person"], "general")[0]]
        with self._tx() as c:
            for s in res["sessions"]:
                start = _utc(s["start_utc"])
                for r in people:
                    local = start.astimezone(BS.zone(r["tz"]))
                    for off in offsets_min:
                        send = BS.add_minutes(start, -int(off))
                        rid = uuid.uuid4().hex[:12]
                        body = (f"Day {s['day']} starts {local.strftime('%a %d %b %H:%M %Z')} your time "
                                f"({'live' if s['mode'] == 'live' else 'pre-recorded, shown at this time'}).")
                        st = "draft" if send > now else "skipped_past_due"
                        if st == "draft": queued += 1
                        else: skipped += 1
                        c.execute("INSERT INTO reminders VALUES(?,?,?,?,?,?,?,?,?)", (rid, r["person"], "session", s["day"], version, BS.iso_utc(send), st, body, time.time()))
            for f in offer_followups or []:
                send = _utc(f["send_at"])
                for r in people:
                    if self.has(r["person"], "main_offer"): continue          # buyers never get non-buyer follow-ups
                    st = "draft" if send > now else "skipped_past_due"
                    c.execute("INSERT INTO reminders VALUES(?,?,?,?,?,?,?,?,?)", (uuid.uuid4().hex[:12], r["person"], "offer_followup", f.get("day"), version,
                                                                              BS.iso_utc(send), st, f["body"], time.time()))
        return {"queued": queued, "skipped_past_due": skipped, "version": version, "state": "ready_for_review"}

    def reschedule(self, day: int, sessions: list[dict], *, now, offsets_min=(1440, 60)) -> dict:
        """Move a day: its pending session drafts are superseded and new drafts are queued for the new time only."""
        with self._tx() as c:
            n = c.execute("UPDATE reminders SET status='superseded' WHERE kind='session' AND day=? AND status='draft'", (day,)).rowcount
        out = self.queue_reminders([s for s in sessions if s["day"] == day], offsets_min, now=now)
        out["superseded"] = n
        return out

    def reminders(self, status=None, person=None):
        sql, a = "SELECT * FROM reminders WHERE 1=1", []
        if status: sql += " AND status=?"; a.append(status)
        if person: sql += " AND person=?"; a.append(person)
        return self._q(sql + " ORDER BY send_at", a)

    def due_drafts(self, now) -> list[dict]:
        """Drafts due for owner approval at `now`, with eligibility re-checked at that moment (a later purchase or refund wins over
        an older draft). Each item is outgoing and approval-gated; nothing is sent here."""
        now = _utc(now)
        out = []
        for r in self.reminders("draft"):
            if _utc(r["send_at"]) > now: continue
            if not self.can_enter(r["person"], "general")[0]: continue
            if r["kind"] == "offer_followup" and self.has(r["person"], "main_offer"): continue
            out.append(_draft("reminder", id=r["id"], person=r["person"], reminder_kind=r["kind"], day=r["day"], send_at=r["send_at"], body=r["body"]))
        return out

    # -------------------------------------------------- offers
    def offer_position(self) -> dict:
        """Cash collected vs receivable for the main offer. A deposit is collected cash; the balance is a receivable until a verified
        balance payment arrives. Refunded buyers' cash is reported as refunded, not collected."""
        price = int(self.offer.get("price_minor") or 0)
        cur = (self.offer.get("currency") or "usd").lower()
        rows = self._q("SELECT p.* FROM payments p JOIN claims c ON c.payment_id=p.payment_id WHERE p.verified=1 AND c.state='done' AND p.product='main_offer'")
        status = {e["person"]: e["status"] for e in self.entitlements() if e["product"] == "main_offer"}
        collected = refunded = receivable = 0
        buyers = set()
        for r in rows:
            if status.get(r["person"]) == "refunded": refunded += r["amount_minor"]
            else: collected += r["amount_minor"]; buyers.add(r["person"])
        for b in buyers:
            paid = sum(r["amount_minor"] for r in rows if r["person"] == b)
            receivable += max(price - paid, 0)
        return {"currency": cur, "buyers": len(buyers), "collected_minor": collected, "receivable_minor": receivable,
                "refunded_minor": refunded, "settled_in_full": [b for b in sorted(buyers) if sum(r["amount_minor"] for r in rows if r["person"] == b) >= price],
                "note": "receivables are not cash and may not arrive"}

def deposit_split(price, deposit) -> dict:
    """A deposit on an offer: collected now = deposit, receivable = price - deposit. Never reported as the full price settled. Exact Decimal
    arithmetic (no binary floats); `*_minor` carry the same amounts as integer minor units (2 decimals, half-up)."""
    from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
    try: price, deposit = Decimal(str(price)), Decimal(str(deposit))
    except (InvalidOperation, ValueError): raise ValueError("price and deposit must be amounts")
    if not 0 < deposit < price: raise ValueError("deposit must be more than 0 and less than the price")
    mi = lambda d: int((d * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return {"price": price, "collected": deposit, "receivable": price - deposit, "settled": False,
            "price_minor": mi(price), "collected_minor": mi(deposit), "receivable_minor": mi(price) - mi(deposit)}

def offer_stack(offers: dict) -> dict:
    """Validate main / deposit / balance / OTO / downsell. Terms must be stated before payment; a downsell is only for people who
    declined the main offer; an OTO must be congruent (owner-confirmed) and its price disclosed."""
    o = dict(offers or {}); reasons, missing = [], []
    main = o.get("main") or {}
    price = _num(main.get("price"))
    if not main.get("name") or price is None: missing.append("main offer name and price (your real offer)")
    if not (main.get("terms") or "").strip(): missing.append("main offer terms shown before payment (refund window, what is included)")
    dep = o.get("deposit")
    split = None
    if dep and price is not None:
        try: split = deposit_split(price, _num(dep.get("amount")))
        except (ValueError, TypeError) as e: return _stage("refused", [str(e)])
        if not (dep.get("balance_terms") or "").strip(): missing.append("how and when the balance is collected (stated before the deposit is taken)")
        if dep.get("non_refundable") and not dep.get("disclosed_before_payment"): return _stage("refused", ["A non-refundable deposit must be disclosed before payment."])
    for k in ("oto", "downsell"):
        x = o.get(k)
        if not x: continue
        if _num(x.get("price")) is None: missing.append(f"{k} price")
        if k == "oto" and not x.get("congruent"): reasons.append("OTO must be congruent with what they just bought (owner to confirm).")
        if k == "downsell" and x.get("audience") != "declined_main": return _stage("refused", ["A downsell is offered only to people who declined the main offer."])
    if main.get("terms"):
        drafted = (main.get("summary") or "").strip()
        if drafted:
            fixed, rep = MG.preserve(main["terms"], drafted, hold=True)
            if rep["restored"]: reasons.append("The offer summary dropped terms that were put back: " + "; ".join(rep["restored"]))
            main = dict(main); main["summary"] = fixed
    st = "needs_input" if missing else "ready_for_review"
    return _stage(st, reasons, missing=missing, deposit_split=split, main=main,
                  checkout_draft=_draft("offer_checkout", offer=main.get("name"), price=price) if not missing else None)

# ================================================================================================================ sessions / replay
def resolve_sessions(sessions: list[dict]) -> dict:
    """Session wall times -> UTC through booking_state (a DST gap / repeated hour is put back to the owner, never guessed)."""
    out, asks = [], []
    for s in sessions or []:
        try:
            start = BS.parse_start(s["local"], s.get("tz"), s.get("fold"))
        except BS.BookingError as e:
            asks.append({"day": s.get("day"), "question": str(e), "fix": e.fix, "choices": e.choices}); continue
        mode = s.get("mode") or "live"
        if mode not in ("live", "recorded"): asks.append({"day": s.get("day"), "question": "mode must be live or recorded"}); continue
        out.append({"day": s["day"], "start_utc": BS.iso_utc(start), "end_utc": BS.iso_utc(BS.add_minutes(start, int(s.get("minutes") or 120))),
                    "tz": s.get("tz"), "mode": mode,
                    "disclosure": "Live session" if mode == "live" else "Pre-recorded session shown at the scheduled time (not live)"})
    if asks: return _stage("needs_input", [a["question"] for a in asks], asks=asks, sessions=out)
    return _stage("ready_for_review", [], sessions=out)

def disclosure_check(sessions: list[dict], public_copy: str) -> dict:
    """A recorded session must never be advertised as live."""
    res = resolve_sessions(sessions)
    if any(s["mode"] == "recorded" for s in res.get("sessions", [])) and re.search(r"\blive\b", public_copy or "", re.I) \
            and not re.search(r"pre-?recorded|recorded", public_copy or "", re.I):
        return _stage("refused", ["Public copy says 'live' but at least one session is pre-recorded: disclose which parts are recorded."])
    return _stage("ready_for_review", [])

def replay_access(ledger: ChallengeLedger, person: str, sessions: list[dict], policy: dict, now) -> tuple[bool, str]:
    """Replay is open to people holding a qualifying entitlement until event end + replay_hours (owner-set)."""
    res = resolve_sessions(sessions)
    if res["state"] != "ready_for_review": return False, "session times unresolved"
    end = max(_utc(s["end_utc"]) for s in res["sessions"])
    hours = _num((policy or {}).get("replay_hours"))
    if hours is None: return False, "replay window not set by the owner"
    if _utc(now) > end + dt.timedelta(hours=hours): return False, "replay expired"
    for prod in (policy or {}).get("included_with") or ("ticket_vip", "recording"):
        if ledger.has(person, prod): return True, f"included with {prod}"
    return False, "no replay entitlement"

# ================================================================================================================ roles
def check_roles(roles: list[dict], plan: dict) -> dict:
    """Human roles on the day: owner-supplied real names who consented, rehearsed. No source-example people, no impersonation,
    no planted attendees or AI-generated audience questions."""
    reasons, missing, blocked = [], [], False
    have = {}
    for r in roles or []:
        name, kind = (r.get("name") or "").strip(), (r.get("role") or "").strip().lower()
        if FAKE_ROLE.search(kind) or FAKE_ROLE.search(r.get("notes") or ""):
            return _stage("refused", [f"Role '{kind}' is a planted/fake attendee or AI questioner: real questions only. {WS.NO_PLANT}"])
        if not name or r.get("supplied_by") != "owner":
            missing.append(f"{kind or 'role'}: a real person's name supplied by you"); continue
        if SOURCE_EXAMPLE_PEOPLE.search(name) or WS.NAMES.search(name):
            return _stage("refused", [f"'{name}' is a person named in the source material, not your team; no one is presented as them."])
        if not r.get("consented"): missing.append(f"{name}: their consent to appear in this role")
        if not r.get("rehearsed_on"): blocked = True; reasons.append(f"{name} ({kind}) has not rehearsed yet.")
        have[kind] = name
    need = ["host", "tech", "support"] + (["sales"] if (plan or {}).get("sales_calls", True) else [])
    for k in need:
        if k not in have: missing.append(f"{k}: who does this on the day")
    if missing: return _stage("needs_input", reasons, missing=missing)
    if blocked: return _stage("blocked", reasons)
    return _stage("ready_for_review", [], roles=have, audience_questions="Real questions only, relayed by a named moderator.")

# ================================================================================================================ days
STAGE_ADAPT = {
    "beginner": {"homework_max_minutes": 45, "worked_example": True, "glossary": True, "pace": "one step at a time, with a worked example before each exercise"},
    "advanced": {"homework_max_minutes": 120, "worked_example": False, "glossary": False, "pace": "skip the basics; implementation details, edge cases and review of their own numbers"},
}

def stage_adaptation(stage: Optional[str]) -> dict:
    s = (stage or "").lower()
    if s not in STAGE_ADAPT: return {"stage": UNKNOWN, "ask": "Are most attendees beginners or already doing this? It changes homework size and pace."}
    return dict(STAGE_ADAPT[s], stage=s)

def day_plan(fmt: str, days: list[dict], stage: Optional[str]) -> dict:
    """Day-order rules from the source + transcript: day 1 delivers the promised mini-outcome with feasible homework and no pitch;
    day 2 reviews the homework, and any pitch is disclosed, with Q&A, then returns to content; the final day may repitch but must
    still fulfil the mini-outcome. Two-day: day 2 must complete the promised outcome."""
    if fmt not in FORMATS: return _stage("needs_input", [f"format must be one of {', '.join(FORMATS)}"])
    lo, hi = FORMATS[fmt]
    ds = sorted(days or [], key=lambda d: d.get("day", 0))
    if not lo <= len(ds) <= hi or [d.get("day") for d in ds] != list(range(1, len(ds) + 1)):
        return _stage("refused", [f"{fmt} needs days 1..{lo}" + (f"-{hi}" if hi != lo else "") + " in order."])
    ad = stage_adaptation(stage)
    errs = []
    d1 = ds[0]
    if not d1.get("mini_outcome_delivered"): errs.append("Day 1 must deliver the promised mini-outcome people paid/registered for.")
    hw = d1.get("homework") or {}
    if not hw.get("task"): errs.append("Day 1 needs feasible homework.")
    elif ad["stage"] != UNKNOWN and (_num(hw.get("minutes")) or 0) > ad["homework_max_minutes"]:
        errs.append(f"Day 1 homework ({hw.get('minutes')} min) is too big for {ad['stage']} attendees (max {ad['homework_max_minutes']} min).")
    if d1.get("pitch"): errs.append("No pitch on day 1: deliver first.")
    d2 = ds[1]
    if not d2.get("homework_review"): errs.append("Day 2 must review the actual homework.")
    if not d2.get("content"): errs.append("Day 2 must still teach useful content.")
    for d in ds:
        p = d.get("pitch")
        if p and not (p.get("disclosed") and p.get("qa") and p.get("returns_to_content")):
            errs.append(f"Day {d['day']} pitch must be announced as a pitch, include real Q&A and return to the content.")
        if d.get("repitch") and d["day"] < 3: errs.append("A repitch only comes after the main pitch day.")
    last = ds[-1]
    if not last.get("fulfils_mini_outcome"):
        errs.append(f"Day {last['day']} must finish delivering the promised outcome whether or not anyone buys.")
    if errs: return _stage("refused", errs, adaptation=ad)
    st = "needs_input" if ad["stage"] == UNKNOWN else "ready_for_review"
    return _stage(st, [ad["ask"]] if st == "needs_input" else [], adaptation=ad,
                  days=[{"day": d["day"], "pitch": bool(d.get("pitch")), "repitch": bool(d.get("repitch"))} for d in ds])

# ================================================================================================================ resources / workbook
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.USub: operator.neg}
def eval_formula(expr: str, values: dict) -> float:
    """Tiny safe arithmetic evaluator for workbook fields: + - * / and parentheses over named fields. Nothing else runs."""
    def ev(n):
        if isinstance(n, ast.Expression): return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return float(n.value)
        if isinstance(n, ast.Name):
            if n.id not in values: raise KeyError(f"unknown field {n.id}")
            return float(values[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Div) and b == 0: raise ZeroDivisionError("division by zero in workbook formula")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS: return _OPS[type(n.op)](ev(n.operand))
        raise ValueError("only arithmetic on named fields is allowed")
    return ev(ast.parse(expr, mode="eval"))

def check_resources(resources: list[dict], workbook: Optional[dict], days: int) -> dict:
    """Every promised file must exist as a real, non-empty downloadable file (else BLOCKED). Fillable fields need labels and an
    accessible alternative. Workbook formulas are recomputed against each worked example."""
    reasons, blocked, missing = [], False, []
    for d in range(1, days + 1):
        if not any(r.get("day") == d for r in resources or []): missing.append(f"day {d}: workbook page / resource / homework sheet")
    files = []
    for r in resources or []:
        p = Path(str(r.get("path") or ""))
        if not r.get("path") or not p.is_file() or p.stat().st_size == 0:
            blocked = True; reasons.append(f"Day {r.get('day')} '{r.get('title')}': file missing or empty at {r.get('path')!r}.")
            continue
        if p.suffix.lower() == ".pdf" and r.get("fillable"):
            alt = r.get("text_alternative")
            if not alt or not Path(alt).is_file(): blocked = True; reasons.append(f"'{r.get('title')}' is a fillable PDF with no accessible text alternative.")
        files.append({"day": r.get("day"), "title": r.get("title"), "path": str(p), "bytes": p.stat().st_size,
                      "sha256": hashlib.sha256(p.read_bytes()).hexdigest()[:16]})
    calc = []
    if workbook:
        for f in workbook.get("fields") or []:
            if not (f.get("label") or "").strip(): blocked = True; reasons.append(f"Workbook field {f.get('name')!r} has no visible label.")
        for f in [x for x in workbook.get("fields") or [] if x.get("formula")]:
            for ex in workbook.get("examples") or []:
                try:
                    got = eval_formula(f["formula"], ex["inputs"])
                except (KeyError, ZeroDivisionError, ValueError, SyntaxError) as e:
                    blocked = True; reasons.append(f"Workbook formula {f['name']}: {e}"); continue
                want = ex.get("expected", {}).get(f["name"])
                ok = want is not None and abs(got - float(want)) < 0.005
                calc.append({"field": f["name"], "example": ex.get("name"), "computed": round(got, 2), "stated": want, "ok": ok})
                if not ok: blocked = True; reasons.append(f"Workbook '{f['name']}' example '{ex.get('name')}' states {want} but the formula gives {round(got, 2)}.")
    if blocked: return _stage("blocked", reasons, files=files, calculations=calc, missing=missing)
    if missing: return _stage("needs_input", reasons, files=files, calculations=calc, missing=missing)
    return _stage("ready_for_review", reasons, files=files, calculations=calc)

# ================================================================================================================ support / refunds
def refund_case_payload(person: str, charge_ref: str, product: str, *, wants_cancel=True, reason="") -> dict:
    """What a refund request from a challenge buyer hands to refund_triage (scope customer_event). Eligibility comes from the agreed
    terms inside refund_triage, never from this module."""
    return {"scope": "customer_event", "customer_ref": person, "charge_ref": charge_ref, "product_ref": product, "wants_cancel": wants_cancel,
            "reason": reason, "executor_interface": RT.EXECUTOR_INTERFACE, "executed_here": False}

def open_refund_case(user: dict, payload: dict) -> dict:
    """Open the case through refund_triage (role checks, tenant/scope binding and scrubbing live there)."""
    return RT.request(user, payload["scope"], payload["customer_ref"], charge_ref=payload.get("charge_ref"), category="refund",
                      wants_cancel=payload.get("wants_cancel", False), reason=payload.get("reason", ""), product_ref=payload.get("product_ref"))

def apply_refund_outcome(ledger: ChallengeLedger, case: dict, product: str) -> dict:
    """Only a reconciled refund (provider receipt read back) removes access. A cancellation honoured by triage stops renewals but the
    access already paid for is decided by the agreed terms, so it is reported, not removed here."""
    if (case or {}).get("state") == "reconciled":
        return ledger.revoke(case["customer_ref"], "refunded", [product], reason=f"refund case {case.get('id')}")
    return {"person": (case or {}).get("customer_ref"), "removed_from_rooms": [], "note": f"case state {(case or {}).get('state')}: access unchanged"}

# ================================================================================================================ cohort analysis
def _present(rows, person, t):
    return any(r["person"] == person and _utc(r["joined_at"]) <= t <= _utc(r["left_at"]) for r in rows)

def analyse_cohort(attendance: list[dict], pitch: Optional[dict], ledger: Optional[ChallengeLedger], costs: Optional[dict],
                   projection: Optional[dict] = None, *, window_days=30) -> dict:
    """OBSERVED metrics from records only (missing records -> 'unknown', never 0), PROJECTION kept apart and labelled.
    attendance: [{person, day, joined_at, left_at}]; pitch: {day, start, end}; costs: {currency, ad_cost, cogs, fees, fixed_opex}."""
    obs: dict[str, Any] = {}
    days = sorted({a["day"] for a in attendance or []})
    uniq = {d: len({a["person"] for a in attendance if a["day"] == d}) for d in days}
    obs["unique_attendance_by_day"] = uniq or UNKNOWN
    obs["day_over_day_retention_pct"] = {f"{a}->{b}": round(100 * uniq[b] / uniq[a], 1) for a, b in zip(days, days[1:]) if uniq[a]} or UNKNOWN
    if pitch and attendance:
        rows = [a for a in attendance if a["day"] == pitch["day"]]
        people = {a["person"] for a in rows}
        at_start = {p for p in people if _present(rows, p, _utc(pitch["start"]))}
        at_end = {p for p in at_start if _present(rows, p, _utc(pitch["end"]))}
        obs["pitch_start_count"], obs["pitch_end_count"] = len(at_start), len(at_end)
        obs["pitch_retention_pct"] = round(100 * len(at_end) / len(at_start), 1) if at_start else UNKNOWN
    else:
        obs["pitch_retention_pct"] = UNKNOWN; at_start = set()
    if ledger is not None:
        ents = ledger.entitlements()
        buyers = {e["person"] for e in ents if e["product"] == "main_offer"}
        refunded = {e["person"] for e in ents if e["product"] == "main_offer" and e["status"] == "refunded"}
        ticket_buyers = {e["person"] for e in ents if e["product"] in TICKETS and not str(e["source"]).startswith("free:")}
        oto = {e["person"] for e in ents if e["product"].startswith("oto")}
        obs["main_offer_buyers"] = len(buyers)
        obs["take_rate_of_pitch_attendees_pct"] = round(100 * len(buyers & at_start) / len(at_start), 1) if at_start else UNKNOWN
        obs["oto_take_rate_of_ticket_buyers_pct"] = round(100 * len(oto & ticket_buyers) / len(ticket_buyers), 1) if ticket_buyers else UNKNOWN
        obs["refund_rate_pct"] = round(100 * len(refunded) / len(buyers), 1) if buyers else UNKNOWN
        pos = ledger.offer_position()
        ticket_cash = sum(r["amount_minor"] for r in ledger._q("SELECT p.* FROM payments p JOIN claims c ON c.payment_id=p.payment_id WHERE p.verified=1 AND c.state='done' AND p.product!='main_offer'"))
        obs["cash"] = {"collected_minor": pos["collected_minor"] + ticket_cash, "receivable_minor": pos["receivable_minor"], "refunded_minor": pos["refunded_minor"]}
    if costs and ledger is not None:
        c = obs["cash"]
        m = CE.CohortModel(cohort_id="challenge", currency=costs.get("currency") or "USD", window_days=window_days,
                           ad_cost=costs.get("ad_cost", 0), settled_cash=(c["collected_minor"] + c["refunded_minor"]) / 100.0,
                           receivables=c["receivable_minor"] / 100.0, refunds=c["refunded_minor"] / 100.0,
                           cogs=costs.get("cogs", 0), fees=costs.get("fees", 0), fixed_opex=costs.get("fixed_opex", 0))
        cm = CE.cohort_metrics(m)
        total = cm["total_costs"]
        cm["full_cost_roi_pct"] = round(100 * cm["net_margin"] / total, 1) if total else UNKNOWN
        obs["economics"] = cm
    else:
        obs["economics"] = UNKNOWN
    out = {"observed": obs, "observed_label": "observation: computed only from recorded attendance, verified payments and refunds"}
    if projection:
        out["projection"] = dict(projection, label="projection: assumptions, not observed", inputs_are_assumptions=True)
    return out

def commission_change(old_pct, new_pct, base) -> dict:
    """20% -> 10% is a 10 percentage-point drop at the stated base (a 50% relative cut of the commission), not '10% more profit'."""
    old_pct, new_pct, base = float(old_pct), float(new_pct), float(base)
    return {"points_change": new_pct - old_pct, "relative_change_pct": round(100 * (new_pct - old_pct) / old_pct, 1) if old_pct else UNKNOWN,
            "commission_before": base * old_pct / 100, "commission_after": base * new_pct / 100, "amount_change": base * (new_pct - old_pct) / 100}

# ================================================================================================================ source notes
def source_notes() -> list[dict]:
    """Known formula / price / timing discrepancies in the challenge SOP, corrected openly. The source is never rewritten."""
    aov = round(554800 / 6000, 2)
    return [
        {"id": "front_end_revenue", "status": "source_error", "lines": [336, 346], "text": "Ticket revenue is $554,800 at one line and '~$600,000' at another for the same event.",
         "treatment": "Quote $554,800 as the stated figure; ~$600K is rounding at best."},
        {"id": "aov_vs_revenue", "status": "source_error", "lines": [336, 337, 339],
         "text": f"$554,800 / 6,000+ registrations = ${aov} per registration, below the stated $100-$200 AOV.",
         "treatment": "The stated AOV range does not reconcile with the stated totals; never reuse it as a model input."},
        {"id": "early_bird_weeks", "status": "conflict", "lines": [386, 394, 1028, 1050],
         "text": "Early bird runs weeks 1-4 (386/394), weeks 1-6 (1028) and weeks 2-4 after a week-1 super early bird (1050).",
         "treatment": "The member sets real dates; no single source window is 'the rule'."},
        {"id": "extended_early_bird_weeks", "status": "conflict", "lines": [387, 402, 1060, 1132],
         "text": "Extended early bird is weeks 5-6 (387/402/1132) and weeks 6-7 (1060).", "treatment": "Member dates; announce any extension honestly."},
        {"id": "super_early_bird_price", "status": "conflict", "lines": [1041, 1118], "text": "Super early bird is $79 (1041) and $49-$69 (1118).",
         "treatment": "Illustrative ranges, not a price list."},
        {"id": "unlimited_ad_spend", "status": "unsupported_claim", "lines": [356],
         "text": "'Profitable on the front end' is said to mean essentially unlimited ad spend.",
         "treatment": "Refused: break-even on tickets is not unlimited cash; capacity, refunds, cash cycle and approvals still bound spend."},
        {"id": "show_rate", "status": "unsupported_claim", "lines": [338, 583], "text": "70% show rate is one paid case and a generic claim.",
         "treatment": "Never promised; use the member's measured show rate or label it a projection."},
        {"id": "deposit", "status": "clarification", "lines": [348, 349, 350], "text": "$10,000 offer with a $2,000 deposit and a call to collect $8,000.",
         "treatment": "2K collected + 8K receivable, not 10K settled (see deposit_split)."},
        {"id": "ad_budget", "status": "uncertain", "lines": [289, 310], "text": "$200K-$500K vs $200K+.", "treatment": "Source scale context only; never spend approval."},
    ]

# ================================================================================================================ manifest
def build_manifest(member: dict, plan: dict, *, ledger: Optional[ChallengeLedger] = None, now=None) -> dict:
    """The full input/output/event-state manifest. A refused fit gate stops everything downstream (not_started)."""
    plan = dict(plan or {})
    stages: dict[str, dict] = {}
    stages["fit"] = fit_gate(member, plan)
    later = ("topic", "pricing", "registration", "reminders", "roles", "days", "resources", "rooms", "offers", "replay", "support", "analysis")
    if stages["fit"]["state"] == "refused":
        for k in later: stages[k] = _stage("not_started", ["Fit gate refused: no challenge is planned for this member."])
    else:
        fmt = plan.get("format")
        stages["topic"] = validate_topic(plan.get("topic"))
        stages["pricing"] = price_schedule(plan, plan.get("event_start") or str(dt.date.today())) if plan.get("event_start") else _stage("needs_input", ["event start date"])
        stages["registration"] = _stage("ready_for_review" if ledger else "needs_input", [] if ledger else ["no ledger bound"],
                                        rule="verified provider readback -> atomic claim -> one entitlement per payment")
        sess = resolve_sessions(plan.get("sessions") or [])
        if not plan.get("sessions"): sess = _stage("needs_input", ["session dates/times"])
        stages["reminders"] = _stage(sess["state"], sess["reasons"], sessions=sess.get("sessions"), offsets_min=plan.get("reminder_offsets_min") or [1440, 60],
                                     rule="drafts only; buyers excluded from non-buyer follow-ups; removed people excluded; past-due skipped")
        stages["roles"] = check_roles(plan.get("roles") or [], plan)
        stages["days"] = day_plan(fmt, plan.get("days") or [], (member or {}).get("audience_stage"))
        nd = len(plan.get("days") or [])
        stages["resources"] = check_resources(plan.get("resources") or [], plan.get("workbook"), nd) if nd else _stage("needs_input", ["day plan first"])
        stages["rooms"] = _stage("ready_for_review", [], rules={k: list(v) for k, v in ROOM_REQUIRES.items()}, removed_statuses=list(REMOVED))
        stages["offers"] = offer_stack(plan.get("offers") or {})
        rp = plan.get("replay") or {}
        stages["replay"] = _stage("ready_for_review" if _num(rp.get("replay_hours")) is not None else "needs_input",
                                  [] if _num(rp.get("replay_hours")) is not None else ["how long replays stay open"], policy=rp,
                                  disclosure=disclosure_check(plan.get("sessions") or [], plan.get("public_copy") or "")["state"])
        if stages["replay"]["disclosure"] == "refused":
            stages["replay"] = _stage("refused", ["Recorded sessions advertised as live."], policy=rp)
        stages["support"] = _stage("ready_for_review" if plan.get("refund_terms") else "needs_input",
                                   [] if plan.get("refund_terms") else ["refund terms customers agree to before paying"],
                                   hook="refund_triage customer_event", interface=RT.EXECUTOR_INTERFACE)
        stages["analysis"] = _stage("ready_for_review", [], observed="computed after the event from records only", projection="labelled assumptions only")
    order = ["refused", "blocked", "needs_input", "not_started", "ready_for_review"]
    overall = next(s for s in order if any(v["state"] == s for v in stages.values())) if stages else "needs_input"
    if overall == "not_started": overall = "ready_for_review"
    return {"kind": "challenge_manifest", "teaching_basis": TEACHING_BASIS, "evidence": EVIDENCE, "overall": overall, "stages": stages,
            "source_notes": source_notes(), "spend_approved": False, "outgoing": True, "approval_required": True,
            "note": "Every outward item is a draft for the owner's approval. No send, charge, refund, publish or ad spend happens here."}
