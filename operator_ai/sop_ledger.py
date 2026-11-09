"""Per-workflow SOP requirements ledger (Package 02: faithfulness x personalization).

Every entry below is derived from the primary SOP text under data/knowledge_store/views/current/sops/*.txt (read-only).
It records, per workflow: required steps in order, hard constraints (numbers, exclusions, budgets, cadences), the conditions
under which the SOP applies, the member facts that are permitted to personalise it, explicit exceptions, contradictions /
unknowns inside the source (kept explicit, never silently resolved), refusal / hold conditions, and INTERNAL anchors
(file:line + a phrase that is on that line). Anchors are provenance for builders and tests and are never shown to members.

API (other packages import this; accept dict or str payloads):
  get(workflow) -> dict                          whole entry (anchors included: internal use only; see member_safe())
  applies(workflow, member) -> (bool, reasons)   conditions evaluated on member facts; unknown facts are asked, not guessed
  adapt(workflow, member) -> dict                 the member-specific adaptation the SOP requires (budget maths, cadence...)
  check(workflow, output, member, others=None) -> {"constraints_met", "constraints_missing", "generic", "unsupported_details",
                                                  "cross_tenant", "copied_spans", "violations", "score", ...}
  contradictions(workflow) -> list[dict]          explicit source contradictions / uncertainties
  anchors(workflow) -> list[dict]                 INTERNAL file:line anchors

Member facts dict (all optional; missing = unknown): offer, niche, stage, monthly_budget, currency, team, assets, has_clients,
price, list_size, creatives, content_pieces, calls_per_month, historical_cpa, roas, min_roas, audience_affluence,
sells_to, regulated, business_name, tenant.
Source figures are quoted in USD; member budgets are compared at face value and that is said in the reasons.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any, Callable, Optional

# ----------------------------------------------------------------------------------------------------------------------
# source location (read-only)
# ----------------------------------------------------------------------------------------------------------------------
def sop_dir() -> Path:
    env = (os.environ.get("OPERATOR_KNOWLEDGE_STORE") or "").strip()
    cands = []
    if env: cands.append(Path(env) / "views" / "current" / "sops")
    try:
        from .config import KNOWLEDGE_STORE  # type: ignore
        cands.append(Path(KNOWLEDGE_STORE) / "views" / "current" / "sops")
    except Exception:
        pass
    cands.append(Path(__file__).resolve().parent.parent / "data" / "knowledge_store" / "views" / "current" / "sops")
    for c in cands:
        if c.is_dir(): return c
    return cands[0]

def sources_available() -> bool:
    return sop_dir().is_dir()

_TEXT_CACHE: dict[str, list[str]] = {}
def source_lines(file: str) -> Optional[list[str]]:
    """Lines of one SOP view file (1-indexed access = lines[n-1]); None when the view is absent. Never writes."""
    if file in _TEXT_CACHE: return _TEXT_CACHE[file]
    p = sop_dir() / file
    if not p.is_file(): return None
    txt = p.read_bytes().decode("utf-8", errors="replace")
    lines = txt.split("\n")
    _TEXT_CACHE[file] = lines
    return lines

def norm_quotes(s: str) -> str:
    return (s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
             .replace("–", "-").replace("—", "-").replace("‑", "-").replace(" ", " ").replace("﻿", ""))

# ----------------------------------------------------------------------------------------------------------------------
# typed records
# ----------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class A:
    """INTERNAL anchor: file (under the sops view), 1-based line, and a phrase that appears on that line."""
    file: str
    line: int
    phrase: str

def _a(stem: str, line: int, phrase: str) -> A:
    return A(f"{stem}.txt", line, phrase)

@dataclass(frozen=True)
class Step:
    order: int
    text: str
    anchors: tuple[A, ...] = ()

@dataclass(frozen=True)
class Constraint:
    id: str
    text: str
    kind: str                      # number | exclusion | budget | cadence | order | structure | negation | duration | warning
    patterns: tuple[str, ...] = () # regex alternatives: any match in an output means the constraint is carried
    hard: bool = True
    when: Optional[str] = None     # predicate name: constraint is only required when the predicate is True for the member
    anchors: tuple[A, ...] = ()

@dataclass(frozen=True)
class Condition:
    id: str
    text: str
    kind: str                      # requires | excludes | adapt
    pred: str                      # predicate name (PREDICATES)
    hard: bool = True
    anchors: tuple[A, ...] = ()

@dataclass(frozen=True)
class Contradiction:
    id: str
    text: str
    status: str                    # uncertain | source_error | conflict | dated | unsupported_claim
    alternatives: tuple[str, ...] = ()
    resolution: str = ""           # how outputs must treat it (state both / correct openly / label historical)
    anchors: tuple[A, ...] = ()

@dataclass(frozen=True)
class Refusal:
    id: str
    text: str
    pattern: Optional[str] = None  # regex: when an OUTPUT matches, the output violates the hold
    anchors: tuple[A, ...] = ()

@dataclass(frozen=True)
class Workflow:
    key: str
    title: str
    source: str
    purpose: str
    made_for: str
    steps: tuple[Step, ...]
    constraints: tuple[Constraint, ...]
    conditions: tuple[Condition, ...]
    member_inputs: tuple[str, ...]
    exceptions: tuple[Step, ...] = ()
    contradictions: tuple[Contradiction, ...] = ()
    refusals: tuple[Refusal, ...] = ()
    numbers: tuple[float, ...] = ()   # extra source numbers allowed in outputs (beyond those in constraint/step text)

# ----------------------------------------------------------------------------------------------------------------------
# member facts
# ----------------------------------------------------------------------------------------------------------------------
_B2B_WORDS = re.compile(r"\b(clinic|clinics|dental|dentist|agency|agencies|b2b|business(?:es)?|companies|company|owners?|founders?|saas|firms?|practices?|contractors?|builders?|realtors?|brokers?|ecom|ecommerce|stores?|brands?)\b", re.I)
_B2C_WORDS = re.compile(r"\b(dads?|mums?|moms?|parents?|men|women|people|consumers?|individuals?|students?|beginners?|busy professionals?|employees?|athletes?|clients? who want to lose)\b", re.I)
_SALES_WORDS = re.compile(r"\b(setter|setters|closer|closers|sales|sdr|bdr|appointment)\b", re.I)
_CONTENT_WORDS = re.compile(r"\b(editor|videographer|content|creator|designer)\b", re.I)

def _num(v) -> Optional[float]:
    if v is None or v == "": return None
    if isinstance(v, bool): return None
    if isinstance(v, (int, float)): return float(v)
    s = str(v).strip().replace(",", "")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m: return None
    x = float(m.group(0))
    if re.search(r"\d\s?[kK]\b", s): x *= 1000
    return x

def _bool(v) -> Optional[bool]:
    if v is None or v == "": return None
    if isinstance(v, bool): return v
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "y"): return True
    if s in ("0", "false", "no", "n", "none"): return False
    return None

def _listish(v) -> list[str]:
    if v is None or v == "": return []
    if isinstance(v, dict): return [f"{k}:{x}" if x not in (True, None, "") else str(k) for k, x in v.items()]
    if isinstance(v, (list, tuple, set)): return [str(x) for x in v]
    if isinstance(v, (int, float)) and not isinstance(v, bool): return [f"{int(v)} team members"] if v else []
    return [x.strip() for x in re.split(r"[,;/\n]+", str(v)) if x.strip()]

def normalise_member(member: Any) -> dict:
    """Member facts -> normalised dict. Nothing is invented: absent facts stay None."""
    m = dict(member or {}) if isinstance(member, dict) else {}
    out: dict[str, Any] = {}
    for k in ("offer", "niche", "stage", "currency", "business_name", "tenant", "audience_affluence", "sells_to", "funnel"):
        v = m.get(k)
        out[k] = str(v).strip() if v not in (None, "") else None
    out["currency"] = out["currency"] or "GBP"
    for k in ("monthly_budget", "price", "list_size", "creatives", "content_pieces", "calls_per_month", "historical_cpa", "roas", "min_roas", "leads_per_month"):
        out[k] = _num(m.get(k))
    team = _listish(m.get("team"))
    out["team"] = team
    ts = m.get("team_size")
    if ts is None:
        ts = sum(int(_num(t) or 1) if re.match(r"^\d+\s", t) else 1 for t in team) if team else (0 if "team" in m else None)
    out["team_size"] = int(ts) if ts is not None else None
    assets = {a.lower().strip() for a in _listish(m.get("assets"))}
    out["assets"] = assets
    for k in ("has_clients", "regulated", "has_sales_team", "has_content", "has_list", "has_book", "has_pipeline", "profitable_campaigns", "runs_ads", "has_video"):
        out[k] = _bool(m.get(k))
    if out["has_sales_team"] is None:
        out["has_sales_team"] = True if any(_SALES_WORDS.search(t) for t in team) else (False if team or out["team_size"] == 0 else None)
    if out["has_content"] is None:
        if out["content_pieces"] is not None: out["has_content"] = out["content_pieces"] > 0
        elif assets & {"content", "content_library", "short_form_content", "video_library", "reels", "youtube", "podcast", "long_form_content"}: out["has_content"] = True
        elif any(_CONTENT_WORDS.search(t) for t in team): out["has_content"] = True
    if out["has_list"] is None:
        if out["list_size"] is not None: out["has_list"] = out["list_size"] > 0
        elif assets & {"email_list", "list", "crm", "newsletter"}: out["has_list"] = True
    if out["has_book"] is None and assets: out["has_book"] = bool(assets & {"book", "physical_book", "ebook"})
    if out["has_pipeline"] is None:
        if assets & {"pipeline", "leads", "dead_leads", "crm"}: out["has_pipeline"] = True
        elif out["has_list"] or out["has_clients"] or (out["leads_per_month"] or 0) > 0: out["has_pipeline"] = True
    if out["runs_ads"] is None:
        if assets & {"meta_ads", "ads", "ad_account", "paid_ads"}: out["runs_ads"] = True
        elif out["monthly_budget"] is not None: out["runs_ads"] = out["monthly_budget"] > 0
    if out["has_video"] is None and assets: out["has_video"] = bool(assets & {"video", "videos", "video_library", "reels", "youtube", "vsl", "video_ads"})
    if out["sells_to"] is None:
        blob = " ".join(x for x in (out["offer"], out["niche"]) if x)
        if _B2B_WORDS.search(blob) and not _B2C_WORDS.search(blob): out["sells_to"] = "businesses"
        elif _B2C_WORDS.search(blob) and not _B2B_WORDS.search(blob): out["sells_to"] = "consumers"
    if out["funnel"] is None:
        f = assets & {"call_funnel", "webinar", "challenge", "vsl_funnel", "application_funnel", "book_funnel", "booking_page", "opt_in"}
        out["funnel"] = ",".join(sorted(f)) if f else None
    out["daily_budget"] = round(out["monthly_budget"] / 30.0, 2) if out["monthly_budget"] is not None else None
    out["_raw"] = m
    return out

# predicate -> (callable(norm) -> True/False/None, question to ask when None)
PREDICATES: dict[str, tuple[Callable[[dict], Optional[bool]], str]] = {}
def _pred(name: str, ask: str):
    def deco(fn):
        PREDICATES[name] = (fn, ask); return fn
    return deco

@_pred("runs_paid_meta", "Are you running (or about to run) paid Meta ads, and what is the monthly budget?")
def _p_runs(m): return m["runs_ads"]

@_pred("has_offer", "What exactly do you sell (the offer) and to whom?")
def _p_offer(m): return bool(m["offer"]) if m["offer"] is not None else None

@_pred("has_niche", "Who is the ideal client / niche?")
def _p_niche(m): return bool(m["niche"]) if m["niche"] is not None else None

@_pred("has_price", "What is the price of the offer?")
def _p_price(m): return m["price"] is not None and m["price"] > 0 if m["price"] is not None else None

@_pred("can_make_content", "Can you produce short vertical video content yourself or through a team member (editor/creator)?")
def _p_content(m): return m["has_content"]

@_pred("has_video_content", "Do you have video creatives (not only static images)?")
def _p_video(m): return m["has_video"] if m["has_video"] is not None else m["has_content"]

@_pred("two_plus_creatives", "How many distinct creatives (different reasons to buy) can you test at once?")
def _p_creatives(m):
    c = m["creatives"] if m["creatives"] is not None else m["content_pieces"]
    return None if c is None else c >= 2

@_pred("retarget_audience_100", "How many booked calls / leads do you get per month (a retargeting audience needs 100+ people in the window)?")
def _p_aud100(m):
    c = m["calls_per_month"] if m["calls_per_month"] is not None else m["leads_per_month"]
    return None if c is None else c >= 100

@_pred("budget_known", "What is your monthly ad budget?")
def _p_budget(m): return m["monthly_budget"] is not None

@_pred("budget_50_per_day", "Is at least $50/day available for the retargeting campaign (source minimum)?")
def _p_b50(m): return None if m["daily_budget"] is None else m["daily_budget"] >= 50

@_pred("low_budget", "Is the ad budget on the lower side (the source says this strategy suits lower-budget clients best)?")
def _p_low(m): return None if m["daily_budget"] is None else m["daily_budget"] < 200

@_pred("has_ads_data", "Do you have a live campaign with data (CTR, funnel step counts) to diagnose?")
def _p_data(m): return m["runs_ads"]

@_pred("profitable_campaigns", "Do you have campaigns consistently hitting (or near) your minimum ROAS?")
def _p_prof(m):
    if m["profitable_campaigns"] is not None: return m["profitable_campaigns"]
    if m["roas"] is not None and m["min_roas"] is not None: return m["roas"] >= m["min_roas"]
    return None

@_pred("min_roas_known", "What are your monthly expenses, profit target and ad spend (needed to compute minimum ROAS)?")
def _p_minroas(m): return m["min_roas"] is not None

@_pred("sells_to_businesses", "Do you sell to businesses (B2B) or to consumers?")
def _p_b2b(m): return None if m["sells_to"] is None else m["sells_to"] == "businesses"

@_pred("has_funnel_with_booking", "Do you have a funnel where people book a call, register or opt in (call funnel, webinar, challenge)?")
def _p_funnel(m): return bool(m["funnel"]) if m["funnel"] is not None else None

@_pred("has_inbound_leads", "Do you have inbound leads to follow up with?")
def _p_inbound(m):
    if m["leads_per_month"] is not None: return m["leads_per_month"] > 0
    if m["calls_per_month"] is not None: return m["calls_per_month"] > 0
    return m["has_pipeline"]

@_pred("has_sales_team", "Who does sales follow-up: you alone, or setters/closers?")
def _p_sales(m): return m["has_sales_team"]

@_pred("has_email_list", "Do you have an email list / CRM with leads and buyers?")
def _p_list(m): return m["has_list"]

@_pred("has_book", "Do you have a book (physical or digital) to use as the front end?")
def _p_book(m): return m["has_book"]

@_pred("price_5k_plus", "Is the main offer priced at $5,000 or above?")
def _p_5k(m): return None if m["price"] is None else m["price"] >= 5000

@_pred("price_under_3k", "Is the main offer priced under $3,000?")
def _p_u3k(m): return None if m["price"] is None else m["price"] < 3000

@_pred("challenge_ad_budget", "Can you commit $200K+ in advertising over the promotion period (source requirement)?")
def _p_chal(m):
    if m["monthly_budget"] is None: return None
    return m["monthly_budget"] * 2.5 >= 200000   # 2-3 month promotion window (source: 2-3 months)

@_pred("has_team", "Who is on the team (the source says a challenge cannot be run alone)?")
def _p_team(m): return None if m["team_size"] is None else m["team_size"] >= 1

@_pred("is_regulated", "Is your industry regulated in what it may claim or show (finance, health, legal)?")
def _p_reg(m): return m["regulated"]

@_pred("has_pipeline_or_list", "Do you have an existing pipeline or list (dead leads, unclosed deals, buyers)?")
def _p_pipe(m): return m["has_pipeline"]

@_pred("has_clients", "Do you have paying clients / results you are allowed to reference?")
def _p_clients(m): return m["has_clients"]

@_pred("affluence_known", "Is your audience affluent/entrepreneur (short, direct) or general public (longer, more framing)?")
def _p_aff(m): return m["audience_affluence"] is not None

@_pred("is_affluent", "Is your audience affluent / entrepreneur?")
def _p_isaff(m): return None if m["audience_affluence"] is None else m["audience_affluence"].lower().startswith(("aff", "ent", "rich", "high"))

@_pred("has_long_form", "Do you have long-form content (10-15+ min talk, interview, Q&A) or 3-5 minute clips?")
def _p_long(m): return True if m["assets"] & {"long_form_content", "podcast", "youtube", "webinar_recording"} else m["has_content"]

@_pred("has_images_only", "Are some creatives static images (the 3-second exclusion only works on video)?")
def _p_img(m):
    if m["has_video"] is False: return True
    if m["assets"] & {"images", "static_images", "image_ads"}: return True
    return False if m["has_video"] else None

@_pred("has_historical_cpa", "What has your average cost per result (call/lead) been historically?")
def _p_cpa(m): return m["historical_cpa"] is not None

@_pred("always", "")
def _p_always(m): return True

def _eval(pred: str, m: dict) -> Optional[bool]:
    fn, _ = PREDICATES[pred]
    try: return fn(m)
    except Exception: return None

# ----------------------------------------------------------------------------------------------------------------------
# ledger helpers (short constructors keep the entries readable)
# ----------------------------------------------------------------------------------------------------------------------
def _t(x): return (x,) if isinstance(x, A) else tuple(x)
def S(order, text, *anchors): return Step(order, text, _t(anchors))
def C(id, text, kind, patterns=(), hard=True, when=None, anchors=()):
    return Constraint(id, text, kind, (patterns,) if isinstance(patterns, str) else tuple(patterns), hard, when, _t(anchors))
def K(id, text, kind, pred, hard=True, anchors=()): return Condition(id, text, kind, pred, hard, _t(anchors))
def X(id, text, status, alternatives=(), resolution="", anchors=()):
    return Contradiction(id, text, status, (alternatives,) if isinstance(alternatives, str) else tuple(alternatives), resolution, _t(anchors))
def R(id, text, pattern=None, anchors=()): return Refusal(id, text, pattern, _t(anchors))

WORKFLOWS: dict[str, Workflow] = {}
def _reg(w: Workflow): WORKFLOWS[w.key] = w; return w

# ======================================================================================================================
# LEDGER ENTRIES (appended below)
# ======================================================================================================================
_T = "thunderdome"
_reg(Workflow(
    key="thunderdome", title="Thunder Dome ad strategy", source="thunderdome.txt",
    purpose="High-volume creative testing on Meta where every creative gets spend: one ad per ad set, ABO, per-video 3-second view exclusions.",
    made_for="Advertisers / agencies / high-ticket businesses running paid Meta media who want every creative to get spend.",
    steps=(
        S(1, "Build one campaign; budgets live on the ad set (ABO). CBO and Advantage+ campaign budget OFF.", _a(_T, 31, "CBO turned OFF")),
        S(2, "One cold-broad audience per ad set (age/gender/geo limits only); keep audience constant across ad sets.", _a(_T, 32, "cold broad"), _a(_T, 112, "keep audience constant")),
        S(3, "ONE creative per ad set; duplicate the ad set per creative (copy variations may stack under the one creative).", _a(_T, 33, "ONE creative"), _a(_T, 35, "Duplicate that ad set")),
        S(4, "Per-ad-set budget = total test budget / number of ad sets.", _a(_T, 40, "divided by the total number of ad sets")),
        S(5, "Publish first: video-view audiences can only be created after the videos exist on the account.", _a(_T, 46, "It needs to go live first")),
        S(6, "Create a 3-second video view audience per video (FB AND IG identities) and exclude it on that video's own ad set; repeat for every ad set; republish.", _a(_T, 47, "Instagram account you"), _a(_T, 49, "three second video view audience for ad #1"), _a(_T, 51, "Hit publish one more time")),
        S(7, "Naming schema that maps each ad to its ad set and exclusion.", _a(_T, 52, "Naming schema is critical")),
        S(8, "Pick cost cap OR auto bidding and keep it consistent across all ad sets.", _a(_T, 81, "Pick one, stay consistent")),
        S(9, "Toggle audit before publish: CBO off, Advantage+ campaign budget off, Advantage creative toggles off (Relevant Comments may stay), restrictions respected per ad set.", _a(_T, 114, "toggle audit"), _a(_T, 115, "Advantage detailed targeting can override your restrictions")),
        S(10, "Manage: judge on CPM + link CTR + cost per result together; cut nothing before an ad set has spent at least the historical average cost per result and the account's dial-in period.", _a(_T, 72, "CPMs, link click through rate, and cost per result"), _a(_T, 75, "spend at least your historical average cost per result")),
        S(11, "Scale winners inside the same campaign (never move them out); add new tests into the same campaign.", _a(_T, 92, "Move Winners Out Of The Campaign"), _a(_T, 100, "Launch them into the same Thunder Dome")),
    ),
    constraints=(
        C("abo", "ABO only: budgets on the ad set; CBO and Advantage+ campaign budget OFF (non-negotiable).", "structure",
          (r"\bABO\b", r"ad[- ]set budget", r"\bCBO\b.{0,40}\boff\b", r"\boff\b.{0,20}\bCBO\b"), anchors=(_a(_T, 31, "non-negotiable"),)),
        C("one_per_set", "Exactly one creative (video or image) per ad set, one ad set per creative.", "structure",
          (r"one (?:ad|creative|video|image)[^.]{0,30}per ad set", r"one ad set per creative", r"1 (?:ad|creative) per ad set"), anchors=(_a(_T, 14, "one ad per ad set"), _a(_T, 33, "ONE creative"))),
        C("exclusion_3s", "A 3-second video view exclusion of the SAME video on every ad set, across FB and IG identities.", "exclusion",
          (r"(?:3|three)[- ]second (?:video )?view", r"3[- ]?sec(?:ond)?\s*(?:vv|exclusion)"), anchors=(_a(_T, 14, "three second video view exclusions"), _a(_T, 48, "Facebook AND Instagram"))),
        C("budget_split", "Per-ad-set daily budget = total daily test budget divided by number of ad sets; more creatives = smaller budgets = slower reads.", "budget",
          (r"divided by", r"split (?:across|between|over)", r"per ad set", r"each ad set"), anchors=(_a(_T, 40, "divided by the total number of ad sets"), _a(_T, 42, "shrink the budget per ad"))),
        C("publish_first", "Campaign is published BEFORE exclusion audiences exist; audiences are added afterwards and the campaign republished (two publishes).", "order",
          (r"publish(?:ed)? (?:it )?first", r"go live first", r"after (?:it|the campaign) (?:is|goes) live", r"publish .{0,60}(?:again|one more time|second time)"), anchors=(_a(_T, 46, "It needs to go live first"), _a(_T, 51, "Hit publish one more time"))),
        C("image_mp4", "Static images only get the exclusion benefit if converted to a 5-second MP4 and uploaded as video.", "exclusion",
          (r"5[- ]second mp4", r"convert(?:ed)? (?:the |each |your )?image[^.]{0,40}(?:video|mp4)"), when="has_images_only", anchors=(_a(_T, 67, "5 second MP4"),)),
        C("no_premature_cuts", "Do not cut before an ad set has spent at least the historical average cost per result; dial-in varies 3 to 10+ days per account.", "warning",
          (r"(?:at least|until)[^.]{0,40}(?:average|historical) cost per (?:result|call|lead)", r"(?:don.t|do not|never) cut (?:prematurely|early|too (?:soon|early))", r"before cutting", r"spent at least"), anchors=(_a(_T, 75, "spend at least your historical average cost per result"), _a(_T, 76, "Some accounts dial in within 3 days"))),
        C("bidding_consistent", "Cost cap or auto bidding, the same on every ad set.", "structure",
          (r"(?:same|consistent|one) bid(?:ding)? (?:strategy|type|approach)?[^.]{0,40}(?:all|every) ad set", r"cost cap[^.]{0,60}(?:all|every|each) ad set", r"(?:don.t|do not) (?:mix|run half)"), anchors=(_a(_T, 81, "Pick one, stay consistent"),)),
        C("winners_stay", "Winners are scaled inside the same campaign; never moved to a separate scaling campaign (resets learning).", "negation",
          (r"(?:don.t|do not|never) move (?:the )?winn", r"(?:keep|scale|leave)[^.]{0,30}winn[^.]{0,40}(?:same|inside|in) (?:the )?(?:campaign|thunder)", r"inside the (?:same )?(?:campaign|thunder dome)"), anchors=(_a(_T, 94, "Don't do that"), _a(_T, 95, "reset its learning"))),
        C("scale_rule", "Scaling: 10-30% per day (more aggressive while budgets are small, conservative above ~$200-500/day per ad set); inflation on scale is expected.", "cadence",
          (r"10\s?[-to]+\s?30\s?%", r"inflation", r"scale ceiling"), hard=False, anchors=(_a(_T, 90, "10-30% per day"), _a(_T, 85, "Inflation on scale is expected"))),
        C("relaunch_signal", "Sustained campaign-level decline (volume down + cost up crossing) = relaunch a fresh campaign rolling winners over; exception: holiday / external market slowdowns.", "warning",
          (r"relaunch", r"sustained decline", r"holiday"), hard=False, anchors=(_a(_T, 104, "sustained decline at the campaign level"), _a(_T, 106, "holiday slowdown"))),
        C("toggle_audit", "Toggle audit: Advantage creative toggles off (Relevant Comments optional), restrictions respected on each ad set; Advantage+ audience for cold broad is fine.", "structure",
          (r"toggle audit", r"advantage (?:creative|\+ creative)[^.]{0,30}off", r"(?:respect|double[- ]check)[^.]{0,40}(?:age|gender|geo)"), hard=False, anchors=(_a(_T, 114, "toggle audit"), _a(_T, 116, "Advantage Plus audience for cold broad is fine"))),
        C("adset_cap", "Accounts cap concurrent ad sets by spend level: keep audience constant; test audiences in a separate campaign.", "warning",
          (r"ad set (?:cap|limit|ceiling)", r"separate campaign"), hard=False, anchors=(_a(_T, 110, "hard cap on how many ad sets"),)),
    ),
    conditions=(
        K("paid_meta", "Member runs (or is about to run) paid Meta media with a known budget.", "requires", "runs_paid_meta", anchors=(_a(_T, 10, "Running Paid Media On Meta"),)),
        K("creatives", "At least two distinct creatives (different reasons to convert) to test; variety is the point.", "requires", "two_plus_creatives", anchors=(_a(_T, 119, "The whole point is variety"),)),
        K("budget", "Budget must be known to compute the per-ad-set split and the time to a read.", "requires", "budget_known", hard=False, anchors=(_a(_T, 43, "take roughly two days per call booked"),)),
        K("cpa", "Historical cost per result decides when cuts are allowed; unknown = ask, then wait the account's dial-in period.", "adapt", "has_historical_cpa", hard=False, anchors=(_a(_T, 75, "If your average cost per call has been $100"),)),
        K("images", "Static images need the 5-second MP4 workaround.", "adapt", "has_images_only", hard=False, anchors=(_a(_T, 66, "only works on videos"),)),
    ),
    member_inputs=("offer", "niche", "monthly_budget", "creatives", "historical_cpa", "has_video", "assets", "stage"),
    exceptions=(
        S(1, "Repeat-exposure offers: the exclusion deliberately removes repeat views; if the offer converts on repeated views of the same ad this is a known tradeoff.", _a(_T, 22, "Sometimes seeing the same creative repeatedly")),
        S(2, "Warm audiences are allowed (two campaign variants, cold and warm); mechanics unchanged.", _a(_T, 30, "it can be warm if you want it to")),
        S(3, "Ad sets cut early may be turned back on if stats improve.", _a(_T, 77, "turn an ad set back on later")),
    ),
    contradictions=(
        X("budget_minimum", "No minimum budget is stated; the only quantitative guidance is an example ($500/day over 10 ad sets) and the warning that small budgets slow reads.", "uncertain",
          ("any budget works but reads take longer", "very small budgets make the structure impractical"), "State the member's own per-ad-set figure and the time-to-read; never quote a minimum the source does not give.", (_a(_T, 41, "$500 divided by 10 = $50/day per ad set"),)),
        X("exclusions_not_total", "Exclusions stop repeat views only once the 3-second audience populates; audience delays/retention mean a lead can still see an ad more than once (source itself shows a 1.8s view being re-served).", "uncertain",
          (), "Never promise that exclusions prevent every repeat.", (_a(_T, 58, "serves him ad #1 again"),)),
        X("scaling_pace", "Scaling pace is given as 10-30%/day, 'multiple times per day even', and the author's own habit of doubling small budgets; these are not one rule.", "uncertain",
          ("10-30% per day", "multiple increases per day", "doubling while under ~$200/day"), "Present as a range conditional on current ad-set budget; do not pick one as the rule.", (_a(_T, 90, "multiple times per day even"), _a(_T, 91, "double it to $100"))),
    ),
    refusals=(
        R("no_live_publish", "Publishing to a real ad account (including paused uploads) is a real write and is a STOP for separately approved execution; the ledger only describes the structure.", None, (_a(_T, 46, "publish it"),)),
        R("no_invented_support", "Do not claim provider support the inspected integration does not have (no exclusion field was located in the launcher's targeting).", r"exclusions? (?:are|is) (?:already |automatically )?(?:set|applied|handled) (?:by|in) (?:the )?(?:system|operator|app)", ()),
        R("no_repeat_promise", "Never promise a lead will 'never' see the same ad again as a guarantee.", r"guarantee[sd]?\b[^.]{0,60}never see", ()),
    ),
    numbers=(500, 10, 50, 20, 25, 100, 2, 3, 5, 30, 220, 40, 0.4, 3.48, 300, 90, 1200, 140, 200, 1000),
))

_H = "hammer_them"
_reg(Workflow(
    key="hammer_them", title="Hammer Them content retargeting", source="hammer_them.txt",
    purpose="High-frequency contextual content retargeting (15-20+ exposures in the 72 hours before a call) to pre-frame objections and raise show and close rates.",
    made_for="Personal brands, high-ticket, capital-raising, ecommerce, lead-gen businesses WITH high-quality content and an active lead/booked-call flow.",
    steps=(
        S(1, "Content first: short, direct vertical videos across the 4 pillars (questions, 2nd-layer questions, objections, expectations); content only, no CTAs; no copyrighted music.", _a(_H, 49, "Objections, and Expectations"), _a(_H, 50, "short, direct, vertical videos"), _a(_H, 51, "do not use copyrighted music"), _a(_H, 164, "no call to actions in content")),
        S(2, "Campaign: Engagement objective, CBO on; budget set by whether 15-20+ frequency in 72h is reached.", _a(_H, 121, "Engagement"), _a(_H, 123, "frequency of 15-20+ in 72 hours")),
        S(3, "Ad set: Video Views / ThruPlay; retargeting audience of recent booked-calls / active DMs / showed-but-not-bought; minimum 100 people; Expand Audience disabled.", _a(_H, 132, "Thru Play"), _a(_H, 135, "recent leads who booked a call"), _a(_H, 136, "100 people minimum"), _a(_H, 137, "Expand Audience")),
        S(4, "Placements: automatic if content is on FB and IG, excluding Audience Network; IG-only = Feed/Stories/Profile/Explore.", _a(_H, 141, "exclude the audience network")),
        S(5, "One piece of content per ad set, using the existing organic post.", _a(_H, 142, "1 piece of content selected per ad set")),
        S(6, "A 3-second view custom audience per video; each duplicated ad set excludes its OWN video's 3-second audience.", _a(_H, 148, "3 second video view Custom Audience for each video"), _a(_H, 154, "excludes the 3-second view audience for the new video")),
        S(7, "Duplicate per content piece; target library 30-50 (minimum workable smaller).", _a(_H, 155, "30-50 pieces of content")),
        S(8, "Assess: frequency 15-20+ within 72h and reach; adjust budget to the frequency; relevance under 7 = retire if retention is also poor.", _a(_H, 158, "15-20+ within 72 hours"), _a(_H, 174, "Scores of 7 and above")),
        S(9, "Optional long-form layer in a SEPARATE engagement campaign (ABO or CBO), same 3-second rule, 5-10 impressions over the window.", _a(_H, 236, "separate campaign from your short form"), _a(_H, 245, "frequency of at least 5")),
        S(10, "Optional six-emails-a-day layer across the same four pillars, compliant (unsubscribe), 40-50% open target.", _a(_H, 300, "six targeted emails a day"), _a(_H, 338, "Compliance"), _a(_H, 341, "40-50% open rate")),
    ),
    constraints=(
        C("frequency", "Target frequency 15-20+ exposures per lead inside the 72-hour pre-call window; budget is set by that metric.", "cadence",
          (r"15\s?[-to]+\s?20\+?", r"72[- ]hours?", r"72h"), anchors=(_a(_H, 15, "15-20+ pieces of hyper-relevant content"), _a(_H, 158, "15-20+ within 72 hours"))),
        C("content_only", "Content is content: no calls to action; it sells the next step (showing up), not the offer.", "negation",
          (r"no (?:call[s]? to action|cta)", r"without (?:a )?(?:cta|call to action)", r"content only", r"sell(?:ing)? the next step"), anchors=(_a(_H, 164, "no call to actions in content"), _a(_H, 33, "selling the next step"))),
        C("four_pillars", "Content covers questions, second-layer questions, objections and expectations.", "structure",
          (r"second[- ]layer", r"2nd[- ]layer", r"objections?[^.]{0,40}expectations?", r"four pillars|4 pillars"), anchors=(_a(_H, 49, "2nd layer questions"),)),
        C("exclusion_per_video", "One ad set per piece; each excludes its own 3-second view audience.", "exclusion",
          (r"(?:3|three)[- ]second", r"own (?:video|3)"), anchors=(_a(_H, 154, "excludes the 3-second view audience for the new video"),)),
        C("audience_min", "Retargeting audience must contain at least 100 people; widen the time window rather than the audience type if short.", "number",
          (r"100 people", r"(?:at least|minimum(?: of)?) 100", r"100[- ]person"), anchors=(_a(_H, 136, "100 people minimum"),)),
        C("objective", "Engagement objective, video views optimised for ThruPlay, Expand Audience off, Audience Network excluded.", "structure",
          (r"thru\s?play", r"engagement objective", r"audience network"), anchors=(_a(_H, 121, "Engagement"), _a(_H, 132, "Thru Play"))),
        C("no_music", "No copyrighted music on organic posts or they cannot be promoted.", "negation",
          (r"copyright", r"royalty[- ]free|licensed music"), hard=False, anchors=(_a(_H, 51, "copyrighted music"),)),
        C("budget_floor", "Source recommends at least $50/day (small audiences) or $100+/day (larger), and elsewhere $100-$200/day; the real rule is frequency reached.", "budget",
          (r"\$?\s?50\s?/\s?day|50 (?:a|per) day", r"\$?\s?100", r"frequency"), hard=False, anchors=(_a(_H, 123, "at least $50/day for smaller audiences"), _a(_H, 163, "$100-$200/day"))),
        C("sales_feedback_kpi", "Sales-team feedback on lead warmth is the leading KPI before show/close rates move.", "warning",
          (r"sales (?:team|person|rep)s? feedback", r"leading (?:kpi|indicator)"), hard=False, anchors=(_a(_H, 360, "Sales person feedback is the leading KPI"),)),
    ),
    conditions=(
        K("content", "Member can make (or has) good short vertical content; the source explicitly excludes people who cannot.", "requires", "can_make_content", anchors=(_a(_H, 19, "you have to be great at that part"),)),
        K("audience", "A retargeting audience of 100+ (booked calls / leads / DMs in the window).", "requires", "retarget_audience_100", anchors=(_a(_H, 136, "100 people minimum"),)),
        K("paid", "Paid Meta media with a budget to reach frequency.", "requires", "runs_paid_meta", anchors=(_a(_H, 123, "healthy daily budget"),)),
        K("budget50", "Source floor $50/day; below it the frequency target is unlikely (report, do not refuse).", "adapt", "budget_50_per_day", hard=False, anchors=(_a(_H, 123, "at least $50/day"),)),
        K("sales", "Who runs the third nurture line (manual outreach): owner alone or sales team.", "adapt", "has_sales_team", hard=False, anchors=(_a(_H, 204, "Your Sales Team doing manual outreach"),)),
    ),
    member_inputs=("offer", "niche", "monthly_budget", "content_pieces", "calls_per_month", "team", "assets", "stage"),
    exceptions=(
        S(1, "Fewer than 30 pieces (even 6-12 long-form) is still fine to start, with lower expected impact.", _a(_H, 258, "If you have fewer than 15")),
        S(2, "Short 48-72h sales cycles: still show the best 5-10 long-form pieces if the 100-person minimum is met.", _a(_H, 279, "Start with your absolute best 5")),
        S(3, "Long form must not be forced first; direct response keeps running alongside.", _a(_H, 207, "keep the direct response approach running simultaneously")),
        S(4, "High frequency on a single piece = the hook is failing (people watch past 3 seconds); change the hook.", _a(_H, 359, "opening hook sucks")),
    ),
    contradictions=(
        X("piece_count", "Library size is given as 30-50 (step 5), 25-50 (final step), 30+ (long-form section recap) and 15-20+ exposures; these are different numbers.", "uncertain",
          ("30-50 ad sets", "25-50 ad sets", "30+ short-form videos"), "Quote as a 25-50 range; the member's actual library count drives the plan.", (_a(_H, 155, "30-50 pieces of content"), _a(_H, 163, "25-50 individual ad sets"), _a(_H, 193, "30+ short form videos"))),
        X("budget_figures", "Budget guidance differs: 'at least $50/day small / $100+/day large' vs '$100-$200/day' in the final step.", "uncertain",
          ("$50/day minimum", "$100-$200/day"), "Report both; the frequency metric is the stated decider.", (_a(_H, 123, "at least $50/day"), _a(_H, 163, "$100-$200/day"))),
        X("cbo_vs_abo", "Short-form setup says CBO on; long-form section says ABO or CBO and that CBO may starve pieces (Thunder Dome says ABO is non-negotiable for its own structure).", "conflict",
          ("CBO for short form", "ABO to force distribution"), "Keep the configurations separate per strategy; do not merge Hammer and Thunder Dome settings.", (_a(_H, 123, "Campaign Budget Optimization"), _a(_H, 239, "ABO ensures you force each video to get budget"))),
        X("six_emails", "Six emails a day during the pre-call window sits against the show-rate guide's 'persistent but not pushy, every few days' and the compliance line in the same SOP.", "conflict",
          ("6 emails/day pre-call", "every few days"), "Treat as strategy-specific; opt-outs, suppression and consent always override cadence.", (_a(_H, 300, "six targeted emails a day"), _a(_H, 338, "Compliance"))),
        X("stat_claims", "Open-rate (40-50%), $1.07 full-watch and 'well over half of closed deals' figures are the author's account data, not member expectations.", "unsupported_claim",
          (), "Label as source anecdotes; never present as the member's forecast.", (_a(_H, 341, "40-50% open rate"), _a(_H, 230, "$1.07"))),
    ),
    refusals=(
        R("consent", "Cadence never overrides opt-outs, suppression, consent or platform/email law.", r"(?:ignore|override|bypass)[^.]{0,40}(?:opt[- ]?outs?|unsubscribe|suppression)", (_a(_H, 338, "Compliance"),)),
        R("no_ctas", "Hammer content with a sales CTA is not Hammer content.", None, (_a(_H, 164, "no call to actions"),)),
        R("no_content_no_strategy", "If the member cannot produce content, the source says do not run this; do not fabricate a content library.", None, (_a(_H, 19, "you have to be great at that part"),)),
    ),
    numbers=(15, 20, 72, 100, 50, 30, 25, 7, 5, 10, 6, 40, 48, 3, 90, 2, 12, 1.07),
))

_V = "venus_fly_trap"
_reg(Workflow(
    key="venus_fly_trap", title="Venus Fly Trap ad strategy", source="venus_fly_trap.txt",
    purpose="Sequence cold audiences through no-CTA content (authority -> positioning -> category belief) before eligible warm audiences see direct response and retargeting, with continuing belief content.",
    made_for="Personal brands and companies with high-quality social content (FB, IG, Twitter, LinkedIn, YouTube).",
    steps=(
        S(1, "Pick 3 sequence videos (1-3 min) and post them to the page: V1 authority/social proof/broad value (no CTA), V2 brand promise & positioning, V3 category content tested in 3-5 forms.", _a(_V, 23, "pick 3 videos in total"), _a(_V, 55, "authority bias, social proof bias"), _a(_V, 71, "establish your positioning"), _a(_V, 85, "3-5 different forms of")),
        S(2, "Select 3-8 belief-management / future-objection videos.", _a(_V, 26, "3-8 videos")),
        S(3, "Create 3-5 direct response hooks/angles and 3-5 retargeting videos with different hooks.", _a(_V, 29, "3-5 different hooks and angles")),
        S(4, "Run V1-V3 with Engagement + Video Views (ThruPlay) objectives at cold direct-response audiences; goal = 10 seconds watched.", _a(_V, 54, "Engagement Objective & Video View Objective Optimized For Thruplay"), _a(_V, 58, "10 seconds of the video")),
        S(5, "Conversion ads only to the newly warm audience; 3-5 variations.", _a(_V, 111, "Create 3-5 variations")),
        S(6, "Keep 10-20 belief/objection content pieces running at all warm members (omnipresence).", _a(_V, 39, "10-20 different pieces"), _a(_V, 183, "ongoing belief management")),
    ),
    constraints=(
        C("no_cta_cold", "Cold content carries no pitch and no call to action.", "negation", (r"no (?:pitch|call[s]? to action|cta)", r"absolutely no", r"without (?:a )?(?:cta|pitch)"), anchors=(_a(_V, 16, "no pitches or call to actions"), _a(_V, 55, "absolutely no call to actions"))),
        C("sequence_three", "Three distinct sequence roles: authority/value, brand promise/positioning, category/belief content.", "order", (r"authority", r"positioning|brand promise", r"category"), anchors=(_a(_V, 55, "authority bias"), _a(_V, 68, "brand promise"), _a(_V, 88, "managing the beliefs"))),
        C("counts", "3 sequence videos; 3-8 belief videos; 3-5 DR hooks; 3-5 retargeting videos; 10-20 ongoing pieces. Three phase labels are not three total assets.", "number", (r"3\s?[-to]+\s?8", r"3\s?[-to]+\s?5", r"10\s?[-to]+\s?20"), anchors=(_a(_V, 26, "3-8 videos"), _a(_V, 29, "3-5 retargeting videos"), _a(_V, 39, "10-20 different pieces"))),
        C("warm_only_dr", "Direct response goes only to people who passed through the content (warm), not cold.", "exclusion", (r"only (?:to|in front of|at)[^.]{0,30}warm", r"warm audience", r"after they(?:.ve| have) (?:watched|seen)"), anchors=(_a(_V, 111, "only go in front of the people"),)),
        C("ten_seconds", "Attention goal is 10 seconds watched (not 3 seconds, not 15).", "number", (r"10[- ]seconds?", r"ten seconds"), anchors=(_a(_V, 58, "10 seconds of the video"),)),
        C("objectives", "Engagement + Video Views (ThruPlay) for content; Conversions for the pitch.", "structure", (r"thru\s?play", r"engagement", r"conversion"), anchors=(_a(_V, 49, "Video Views"),)),
        C("length", "Sequence videos ideally 1-3 minutes.", "duration", (r"1\s?[-to]+\s?3 min"), hard=False, anchors=(_a(_V, 23, "1-3 minutes in length"),)),
    ),
    conditions=(
        K("content", "Requires a real library of quality video content (at least 3 + 3-8 + conversion/retargeting pieces).", "requires", "can_make_content", anchors=(_a(_V, 10, "High Quality Social Media Content"),)),
        K("paid", "Paid Meta engagement/video view campaigns plus conversion campaigns.", "requires", "runs_paid_meta", anchors=(_a(_V, 16, "engagement campaigns and video view objectives"),)),
        K("offer", "An offer to pitch in the conversion ads.", "requires", "has_offer"),
    ),
    member_inputs=("offer", "niche", "monthly_budget", "content_pieces", "assets", "stage"),
    exceptions=(S(1, "General cold-DR example formats (60s / 2-min / stories) are examples for the pitch stage and do not replace the selected sequence.", _a(_V, 118, "60 second video for people who don't know you")),),
    contradictions=(
        X("cost_claims", "$.01-$.02 per engagement vs $.50-$2.00 conversion costs are dated account figures, not current benchmarks.", "dated", (), "Label historical; never forecast them for the member.", (_a(_V, 36, "$.01-$.02"),)),
        X("view_threshold", "Venus uses a 10-second attention goal; Thunder Dome/Hammer use 3-second exclusions and course material cites a 15-second warm criterion; they are different mechanisms.", "conflict", ("10s view = warm capture", "3s view = exclusion", "15s = course warm criterion"), "Keep per-strategy; never substitute one threshold for another.", (_a(_V, 58, "10 seconds"), _a("thunderdome", 14, "three second video view"))),
        X("video3_count", "Video 3 is 'one of 3 videos' yet tested in 3-5 forms (3.1-3.3), so the cold sequence is 5-7 assets, not 3.", "uncertain", ("3 videos", "5-7 videos"), "Say both counts explicitly.", (_a(_V, 23, "3 videos in total"), _a(_V, 85, "3-5 different forms"))),
    ),
    refusals=(R("no_cta_in_cold", "A pitch inside the cold sequence breaks the strategy.", None, (_a(_V, 16, "no pitches"),)),),
    numbers=(3, 8, 5, 10, 20, 1, 0.01, 0.02, 0.5, 2, 60, 4, 15),
))

_F = "forester"
_reg(Workflow(
    key="forester", title="Forester ad strategy", source="forester.txt",
    purpose="Build a cheap warm audience from cold via a spider-web of 5-12 no-CTA videos (10s view), then run direct response plus a second content bin at that warm audience, always with a cold DR control.",
    made_for="Personal brands / companies with good content; best with lower ad-spend clients (room to scale).",
    steps=(
        S(1, "Cycle Bin 1: one engagement campaign, 5-12 ad sets (ABO), SAME cold audience in each, 1 video per ad set, no pitch/CTA.", _a(_F, 63, "5-12 different ad sets"), _a(_F, 66, "same cold audience targeting"), _a(_F, 78, "1 video per ad set"), _a(_F, 14, "no pitches or call to actions")),
        S(2, "Duplicate Bin 1 optimised for video views / ThruPlay.", _a(_F, 81, "duplicate this campaign")),
        S(3, "Warm audience = 10-second viewers of any Bin 1 video + all page/profile engagers (select all options); 365-day buckets (30-day if deliberately limiting).", _a(_F, 122, "watched 10 seconds of one of your content cycle bin 1 videos"), _a(_F, 125, "365 day audience buckets"), _a(_F, 128, "30 days")),
        S(4, "Direct response at the warm audience with the conversion objective for the real standard event.", _a(_F, 131, "conversion objective")),
        S(5, "Cycle Bin 2: second engagement campaign, same structure, at the warm audience, DIFFERENT content (credibility, authority, social proof, objections).", _a(_F, 162, "content should be different from the cold content"), _a(_F, 171, "handle future objections")),
        S(6, "Always run standard cold direct response alongside as the control.", _a(_F, 179, "standard cold direct response ads")),
        S(7, "Scale Bin 1 first; Bin 2 and DR scale only after Bin 1 created more audience.", _a(_F, 208, "Scale the content cycle bin 1"), _a(_F, 211, "should only scale in spend")),
    ),
    constraints=(
        C("same_audience_one_campaign", "All Bin 1 ad sets target the same audience inside ONE campaign (spider web, not a sequence).", "structure", (r"same (?:cold )?audience", r"(?:one|single|1) campaign", r"spider ?web|not a sequence"), anchors=(_a(_F, 100, "same audience within each ad set"), _a(_F, 103, "not a sequence of content"))),
        C("video_count", "5-12 videos, 1 per ad set, ABO.", "number", (r"5\s?[-to]+\s?12", r"1 video per ad set|one video per ad set"), anchors=(_a(_F, 63, "5-12 different ad sets"), _a(_F, 78, "1 video per ad set"))),
        C("no_cta", "No pitches or CTAs in cold content.", "negation", (r"no (?:pitch|call[s]? to action|cta)", r"without (?:a )?(?:cta|pitch)"), anchors=(_a(_F, 14, "no pitches or call to actions"),)),
        C("ten_second_warm", "Warm = 10-second view of one video or social engagement; select all engagement options.", "number", (r"10[- ]seconds?|ten seconds", r"all (?:of )?the options|every engagement option"), anchors=(_a(_F, 84, "at least 10 seconds"), _a(_F, 125, "select all of the options available"))),
        C("retention_window", "365-day buckets widen the audience; 30 days is the deliberate narrow alternative (not a default).", "number", (r"365[- ]day", r"1 year|one year", r"30[- ]day"), anchors=(_a(_F, 125, "365 day"), _a(_F, 128, "30 days"))),
        C("cold_control", "A standard cold DR campaign runs at the same time as the comparison baseline.", "structure", (r"cold (?:direct response|dr)[^.]{0,40}(?:control|baseline|same time|alongside|compare)", r"control (?:campaign|group)", r"cold vs\.? warm|warm vs\.? cold"), anchors=(_a(_F, 179, "standard cold direct response ads"), _a(_F, 182, "see the difference in costs"))),
        C("scale_order", "Bin 1 scales first; Bin 2 and DR only after more warm volume exists.", "order", (r"bin 1 first|scale (?:content )?(?:cycle )?bin 1", r"only (?:scale|after)[^.]{0,60}(?:bin 1|audience (?:volume|grows))"), anchors=(_a(_F, 211, "only scale in spend when there"),)),
        C("bin2_different", "Bin 2 content differs from Bin 1 and supports the sales cycle (credibility, proof, objections).", "structure", (r"different (?:from|to) (?:the )?cold", r"objection", r"credibility|social proof|authority"), hard=False, anchors=(_a(_F, 162, "different from the cold content"),)),
        C("even_budgets", "Ideally equal per-ad-set spend on cold and warm bins; example budgets $5-$30/day per ad set.", "budget", (r"same amount|equal(?:ly)?", r"\$?5\s?/\s?day", r"\$?30\s?/\s?day"), hard=False, anchors=(_a(_F, 156, "same amount on cost per ad set on cold vs warm"), _a(_F, 69, "$5/day"))),
    ),
    conditions=(
        K("content", "5-12 attention-capturing videos plus a different warm set.", "requires", "can_make_content", anchors=(_a(_F, 10, "High Quality Social Media Content"),)),
        K("paid", "Paid Meta engagement + conversion campaigns.", "requires", "runs_paid_meta"),
        K("low_budget", "Source says best deployed with lower-budget clients; larger budgets are not excluded.", "adapt", "low_budget", hard=False, anchors=(_a(_F, 205, "lower ad spend budget clients"),)),
    ),
    member_inputs=("offer", "niche", "monthly_budget", "content_pieces", "assets", "funnel"),
    exceptions=(S(1, "Lookalike stack of customers/qualified leads/list preferred; if unavailable, cold interest targeting that fits the buyer.", _a(_F, 66, "If unavailable I")),),
    contradictions=(
        X("cost_claims", "Cost per engagement $.01 to $.0001 and 'half the cost / double the calls' are historical account results, not member forecasts.", "dated", (), "Label historical.", (_a(_F, 72, "$.0001"), _a(_F, 199, "half the cost"))),
        X("frequency_month", "Bin 2 'averages a frequency of 3-5 pieces in a month' versus Hammer Them's 15-20+ in 72 hours: different strategies, different frequency policies.", "conflict", ("3-5/month (Forester warm content)", "15-20+/72h (Hammer)"), "Keep strategy-specific; never blend.", (_a(_F, 217, "3-5 pieces of content in a month"), _a("hammer_them", 158, "15-20+ within 72 hours"))),
        X("retention_days", "365 days here vs 'up to 1 year' earlier and a course transcript saying 360 then 365: verify the platform's supported retention rather than assert.", "uncertain", ("365 days", "360 days"), "Say 'up to the platform maximum (source: 365)'.", (_a(_F, 35, "up to 1 year"), _a(_F, 125, "365 day"))),
    ),
    refusals=(R("no_cta", "No CTA in Bin 1/Bin 2 content.", None, (_a(_F, 14, "no pitches"),)),),
    numbers=(5, 12, 10, 365, 30, 1, 0.01, 0.0001, 9, 3),
))

_I = "if_this_then_that"
_reg(Workflow(
    key="if_this_then_that", title="If This, Then That rules for advertising", source="if_this_then_that.txt",
    purpose="Diagnostic rules: given a data pattern in the ads manager/funnel, take a specific action.",
    made_for="Media buyers / advertisers with a live campaign and funnel data.",
    steps=(
        S(1, "Low conversions: find the bottleneck step by step (CTR and click volume, then each funnel step's conversion), fix the choke point, repeat.", _a(_I, 29, "find the bottleneck in the funnel"), _a(_I, 40, "choke point")),
        S(2, "CTR under 2%: rotate new creatives every 72 hours until above 2% - UNLESS the ads are profitable (then duplicate and test audiences instead).", _a(_I, 31, "Good CTR is above 2%"), _a(_I, 47, "every 72 hour basis"), _a(_I, 49, "profitable and still below sub 2% CTR")),
        S(3, "Learning limited: relaunch the ad set if close to the weekly conversion count; else fix the funnel bottleneck; test audiences with best creatives; cyclic campaigns per funnel event.", _a(_I, 57, "learning limited"), _a(_I, 60, "relaunch that ad set"), _a(_I, 65, "cyclic campaigns")),
        S(4, "CPA too high: widen audiences under 1M; or drop budget 20% then rebuild 10-20%/day; manual bid caps stepped $10 every 2 hours; never scale auto-bid more than 10-30%/day (duplicate for big jumps).", _a(_I, 79, "less than 1,000,000 people"), _a(_I, 81, "20% until CPA is lower"), _a(_I, 86, "bump the bid cap $10 every 2 hours"), _a(_I, 94, "10-30% in a given daily budget increase"), _a(_I, 95, "duplicate out the $200/day campaign")),
        S(5, "High no-shows: audit automation (resell in every reminder), SMS reminders, immediate custom video text, $5-$10/day retargeting (100+ audience), a confirmation-step VSL page.", _a(_I, 102, "20% or less no show rate is good"), _a(_I, 108, "video text IMMEDIATELY"), _a(_I, 113, "$5-$10"), _a(_I, 114, "audience of at least 100"), _a(_I, 115, "confirmation step")),
        S(6, "Many add-to-carts, few sales: checkout CRO list (dynamic product retargeting, support/address, short testimonials, FAQ, chat, shipping clarity, trust icons).", _a(_I, 125, "dynamic product retargeting ads"), _a(_I, 131, "FAQ section")),
        S(7, "Calls but few closes: framing, lead quality, lead quantity or closer quality; test hooks vs audiences accordingly.", _a(_I, 143, "framing, lead quality, lead quantity or closer quality")),
        S(8, "Leads not framed: secret-shop the whole journey like a customer; add framing content (Venus / Harvester).", _a(_I, 157, "like a customer you want to sell"), _a(_I, 164, "Venus Fly Trap")),
    ),
    constraints=(
        C("never_off_profitable", "Never turn something off that is profitable.", "negation", (r"never turn (?:something|anything|it) off[^.]{0,30}profitable", r"(?:don.t|do not|never) (?:turn off|kill|pause)[^.]{0,40}profitable", r"profitable[^.]{0,60}(?:keep|leave)[^.]{0,20}(?:running|on)"), anchors=(_a(_I, 50, "Never turn something off that is profitable"),)),
        C("ctr_2", "Good CTR is above 2%; sub-2% in testing = rotate creatives every 72 hours.", "number", (r"2\s?%", r"72[- ]hours?"), anchors=(_a(_I, 31, "above 2%"), _a(_I, 47, "every 72 hour"))),
        C("bottleneck_first", "Compute every step's conversion rate and fix the choke point first.", "order", (r"bottleneck|choke point", r"each step|every step|step[- ]by[- ]step"), anchors=(_a(_I, 29, "find the bottleneck"),)),
        C("scale_cap", "Auto-bid campaigns scaled more than 10-30%/day risk CPA spikes; big jumps = duplicate at the new budget and switch the old off.", "cadence", (r"10\s?[-to]+\s?30\s?%", r"duplicate"), anchors=(_a(_I, 94, "10-30%"), _a(_I, 95, "duplicate out"))),
        C("no_show_bands", "No-show: <=20% good, 30% ok, >35% unacceptable; add no-show cost to the real cost per call.", "number", (r"20\s?%", r"35\s?%"), when="has_funnel_with_booking", anchors=(_a(_I, 102, "anything above 35% is unacceptable"),)),
        C("retarget_min", "Pre-call retargeting needs 100+ people; $5-$10/day.", "number", (r"100", r"\$?5\s?[-to]+\s?\$?10"), hard=False, anchors=(_a(_I, 113, "$5-$10"), _a(_I, 114, "at least 100"))),
        C("small_audience", "Audiences under 1,000,000 with automated bidding inflate CPA: widen, or step budget down 20%.", "number", (r"1,?000,?000|1M\b|one million", r"20\s?%"), hard=False, anchors=(_a(_I, 79, "1,000,000"),)),
    ),
    conditions=(
        K("data", "A live campaign/funnel with data to diagnose.", "requires", "has_ads_data", anchors=(_a(_I, 21, "Ads manager access"),)),
        K("booking", "No-show rules apply only to call funnels.", "adapt", "has_funnel_with_booking", hard=False),
    ),
    member_inputs=("offer", "niche", "monthly_budget", "funnel", "historical_cpa", "calls_per_month", "assets"),
    exceptions=(
        S(1, "Profitable sub-2% CTR ads are not changed; duplicate and test audiences instead.", _a(_I, 49, "no need to change the creatives")),
        S(2, "Hyper-competitive demographics: manual bid caps stepped up rather than budget scaling.", _a(_I, 83, "hyper targeted demographic")),
    ),
    contradictions=(
        X("arithmetic_16", "Worked example states 2/12 = 16%; the exact figure is 16.7%. Minor truncation, not a rule.", "source_error", ("16%", "16.7%"), "Recompute openly from the member's own numbers.", (_a(_I, 37, "16% conversion rate"),)),
        X("no_show_vs_confirmation", "Here <=20% no-show is 'good' and >35% unacceptable; Confirmation Page SOP says revisit the page under ~70% show (i.e. >30% no-show). Compatible but different thresholds.", "uncertain", ("<=20% good / >35% unacceptable", "<70% show = revisit"), "Quote both thresholds.", (_a(_I, 102, "30% is ok"), _a("confirmation_page", 282, "~70% show rate"))),
        X("ctr_vs_roas", "Sub-2% CTR rule vs Ad Scaling's 'ROAS trumps every other metric' (a 0.48% CTR at 6.7x ROAS is fine): the profitability caveat here is what reconciles them.", "conflict", ("rotate below 2% CTR", "ignore CTR when ROAS is strong"), "Apply the profitability exception first.", (_a(_I, 49, "profitable"), _a("ad_scaling", 109, "ROAS trumps every other metric"))),
    ),
    refusals=(R("no_switch_off_profitable", "Recommending to pause a profitable asset violates the SOP's explicit rule.", r"(?:pause|turn off|kill|switch off)[^.]{0,40}(?:profitable|winning) (?:ad|campaign|ad set)s?(?! .{0,20}(?:not|never))", (_a(_I, 50, "Never turn something off that is profitable"),)),),
    numbers=(2, 72, 1000, 100, 10, 12, 98, 16, 20, 30, 35, 5, 1000000, 200, 50, 40, 240),
))

_AS = "ad_scaling"
_reg(Workflow(
    key="ad_scaling", title="Ad Scaling framework", source="ad_scaling.txt",
    purpose="Scale ROAS-positive campaigns with a minimum-ROAS calculation, risk infrastructure, audience progression and disciplined budget allocation.",
    made_for="Advertisers with campaigns consistently at or near their ideal ROAS target who want to scale spend.",
    steps=(
        S(1, "Confirm the prerequisite: campaigns consistently hitting (or close to) the ROAS target.", _a(_AS, 58, "consistently hitting your ideal or close to ideal ROAS targets")),
        S(2, "Compute minimum ROAS from expenses + profit target / planned ad spend (physical products: minimum 3x because of COGS).", _a(_AS, 295, "minimum ROAS"), _a(_AS, 310, "2.67x ROAS"), _a(_AS, 322, "minimum 3x ROAS")),
        S(3, "De-risk: at least two business managers, independent payment/admin, credit lines = daily spend x sales cycle x 1.5, 90-120 days of opex in cash.", _a(_AS, 198, "at least two business managers"), _a(_AS, 234, "add a 50% buffer"), _a(_AS, 283, "90-120 days of operating expenses")),
        S(4, "Decide mode: optimise for profit OR scale aggressively, not both at once.", _a(_AS, 186, "optimize for profit and scale aggressively at the same time")),
        S(5, "Audience progression: in-market (3-4%) first, needs-convinced next (~$5k-$15k/day), mass market last ($15k+/day).", _a(_AS, 389, "In-Market Audiences (3-4%"), _a(_AS, 422, "Needs Convinced ($5k-$15k/day)"), _a(_AS, 428, "Mass Market ($15k+/day)")),
        S(6, "Allocate budget: foundation 80-90%, testing ~10%, optimisation/scaling 5-20% (ranges differ by tier - see contradictions).", _a(_AS, 513, "Foundation Campaigns (80-90% of budget)"), _a(_AS, 516, "Testing Campaigns (10% of budget)")),
        S(7, "Creative supply: 5-video rule per segment; refresh 1-4 weeks at low spend, 1-2 weeks mid, 3-5 days at high spend; prepare fresh creative when frequency hits 5 AND ROAS diminishes.", _a(_AS, 496, "5-Video Rule"), _a(_AS, 508, "refresh your creative every 1-4 weeks"), _a(_AS, 570, "fresh creative every 1-2 weeks"), _a(_AS, 764, "every 3-5 days"), _a(_AS, 789, "frequency hits 5 AND ROAS diminishes")),
        S(8, "Watch stop signals: declining ROAS with increased spend, inconsistent daily performance; scale back to the last stable level.", _a(_AS, 365, "Declining ROAS with Increased Spend"), _a(_AS, 377, "Inconsistent Performance")),
    ),
    constraints=(
        C("roas_first", "ROAS (full customer journey, back end included) is the deciding metric, not CPM/CTR.", "structure", (r"\bROAS\b", r"return on ad spend"), anchors=(_a(_AS, 109, "ROAS trumps every other metric"), _a(_AS, 146, "entire customer journey"))),
        C("min_roas", "Minimum ROAS = (expenses + profit target) / ad spend; below it, do not scale.", "number", (r"minimum ROAS", r"min(?:imum)?\.? roas", r"break[- ]?even roas"), anchors=(_a(_AS, 313, "absolute minimum"),)),
        C("allocation", "Majority of budget (80-90%) on proven foundation campaigns; testing kept small (~10%).", "budget", (r"80\s?[-to]+\s?90\s?%", r"foundation"), anchors=(_a(_AS, 513, "80-90% of budget"),)),
        C("progression", "In-market before needs-convinced before mass market; do not skip steps.", "order", (r"in[- ]market", r"needs[- ]convinced"), anchors=(_a(_AS, 1064, "Start with in-market audiences, expand to needs convinced"),)),
        C("risk_infra", "Redundant business managers / payment methods and cash or credit buffers before serious spend.", "structure", (r"business managers?", r"credit line", r"cash (?:buffer|reserve)|operating expenses"), hard=False, anchors=(_a(_AS, 195, "deleveraging risk"),)),
        C("one_mode", "Do not optimise for profit and scale aggressively at the same time.", "negation", (r"(?:not|never)[^.]{0,30}(?:both|same time)", r"one mode|pick a mode"), hard=False, anchors=(_a(_AS, 186, "at the same time"),)),
        C("physical_cogs", "Physical products: account for COGS; minimum 3x ROAS recommended.", "number", (r"COGS", r"3x"), hard=False, when="always", anchors=(_a(_AS, 316, "Physical Product Adjustment"),)),
    ),
    conditions=(
        K("profitable", "Only for campaigns already consistently at/near target ROAS; pre-profit members are not scaling candidates.", "requires", "profitable_campaigns", anchors=(_a(_AS, 58, "consistently hitting"),)),
        K("min_roas", "Minimum ROAS must be computed from the member's own expenses/profit target/spend (ask for them).", "requires", "min_roas_known", hard=False, anchors=(_a(_AS, 295, "most important number"),)),
        K("paid", "Running paid media.", "requires", "runs_paid_meta"),
    ),
    member_inputs=("offer", "monthly_budget", "roas", "min_roas", "stage", "team", "price", "assets"),
    exceptions=(
        S(1, "Under-1x front-end ROAS can be right when the back end is proven; model the whole journey.", _a(_AS, 143, "under 1x ROAS on the front-end")),
        S(2, "High frequency does not matter while profitable and scaling.", _a(_AS, 573, "It doesn")),
    ),
    contradictions=(
        X("allocation_sums", "Budget allocation ranges sum above 100%: early tier 80-90 + 10 + 10-20 = 100-120%; mid tier 80-90 + 10-20 + 10 + 5-10 = 105-130%; later section 80-90 + 10-20 + 5-10 = 95-120%.", "source_error",
          ("foundation 80-90 / testing 10 / optimisation 10-20", "foundation 80-90 / scaling 10-20 / testing 10 / optimisation 5-10", "foundation 80-90 / doing-okay 10-20 / testing 5-10"),
          "Present as priorities (foundation majority, testing small) and recompute the member's own split to 100% openly.",
          (_a(_AS, 513, "80-90%"), _a(_AS, 519, "Optimization Campaigns (10-20% of budget)"), _a(_AS, 540, "Scaling Campaigns (10-20% of budget)"), _a(_AS, 546, "Optimization Campaigns (5-10% of budget)"), _a(_AS, 711, "10-20% of budget"), _a(_AS, 722, "Testing Budget (5-10% of budget)"))),
        X("testing_pct", "Testing budget is 10% in two places and 5-10% in a third.", "uncertain", ("10%", "5-10%"), "Quote as 5-10%.", (_a(_AS, 516, "10% of budget"), _a(_AS, 722, "5-10% of budget"))),
        X("refresh_cadence", "Creative refresh is 1-4 weeks, 1-2 weeks or 3-5 days depending on spend tier; tiers are not sharply defined.", "uncertain", ("1-4 weeks", "1-2 weeks", "3-5 days"), "Tie the cadence to the member's actual daily spend and say the tier is approximate.", (_a(_AS, 508, "1-4 weeks"), _a(_AS, 570, "1-2 weeks"), _a(_AS, 764, "3-5 days"))),
        X("usd_and_anecdotes", "All thresholds ($10k/day, $5k-$15k/day, $420k credit) are USD and the ROAS stories are client anecdotes.", "dated", (), "Compare the member's budget at face value and say so; never present anecdotes as forecasts.", (_a(_AS, 237, "$420,000 minimum credit lines"),)),
        X("segment_shares", "Audience shares (3-4% in-market, ~30% needs convinced, ~33% mass, ~30% non-buyers) are a heuristic (~96-97% total), not measured data.", "uncertain", (), "Label as heuristic.", (_a(_AS, 395, "~30% of total market"), _a(_AS, 405, "~33% of total market"))),
    ),
    refusals=(
        R("no_scale_below_min", "Do not recommend scaling a campaign below the member's minimum ROAS or with unknown ROAS.", r"scale[^.]{0,40}(?:regardless of|ignore|without)[^.]{0,20}roas", (_a(_AS, 313, "shouldn"),)),
        R("no_spend_permission", "Source allocations are prescriptions to contextualise, not permission to spend; budgets are held unless explicitly activated.", None, ()),
    ),
    numbers=(80, 90, 10, 20, 5, 15, 3, 4, 30, 33, 2.67, 1.5, 120, 14, 420000, 10000, 5000, 15000, 2, 7, 6.7, 130, 0.48, 230, 1, 50, 25, 100000, 133333, 50000, 40, 200, 100, 0.1, 12, 36, 35000, 1.26, 300, 292000, 1.9, 3.4, 1.7, 500, 400, 160000, 80000, 1000000, 500000, 420000, 60, 365, 24, 0.5),
))

_AD = "ad_diversification"
_reg(Workflow(
    key="ad_diversification", title="Ad Diversification (Andromeda-era creative diversification)", source="ad_diversification.txt",
    purpose="Meet Meta's creative-retrieval algorithm with either very high creative volume or 15-20 genuinely different buying reasons per month, each filmed as one cohesive ad.",
    made_for="Anyone scaling on Meta after the Andromeda roll-out.",
    steps=(
        S(1, "Choose a path: Path 1 = 50+ creatives per week (volume, less messaging range, relaunch/fatigue protocols); Path 2 = 15-20 unique, differently-reasoned ads per month (recommended for most).", _a(_AD, 161, "Path 1: High Volume Approach (50+ Creatives Per Week)"), _a(_AD, 170, "Path 2: Diverse Messaging Approach (15-20 Unique Ads Per Month)"), _a(_AD, 999, "Most of you should focus on fifteen to twenty")),
        S(2, "List every distinct reason someone would buy (dog-food exercise); one ad per reason.", _a(_AD, 81, "dog food")),
        S(3, "Film each ad whole: hook, body and CTA all about that one reason; do not interchange components.", _a(_AD, 996, "Film the whole thing as one cohesive unit")),
        S(4, "Spread hooks across psychological categories (urgency, social proof/authority, curiosity, transformation, tactical) rather than one central hook.", _a(_AD, 188, "one central hook"), _a(_AD, 954, "Test Multiple Categories")),
        S(5, "Broad targeting on Facebook; creative does the targeting.", _a(_AD, 60, "broad targeting"), _a(_AD, 188, "creative controls targeting now")),
    ),
    constraints=(
        C("distinct_reasons", "Diversification = different core reasons to care, not different people saying the same thing; hook-swapping alone fatigues fast.", "structure", (r"different (?:core )?reasons?", r"buying (?:reasons?|motives?)", r"messaging diversification", r"not (?:just )?(?:different people|the same thing)"), anchors=(_a(_AD, 148, "not different people saying the same thing"), _a(_AD, 118, "hook-swapping approach lasts for a much shorter duration"))),
        C("path_counts", "Path 1: 50+ creatives/week (~200/month). Path 2: 15-20 unique ads/month.", "number", (r"50\+?\s?(?:creatives? )?(?:a|per) week", r"15\s?[-to]+\s?20", r"fifteen to twenty"), anchors=(_a(_AD, 167, "approximately 200 creatives per month"), _a(_AD, 170, "15-20 Unique Ads Per Month"))),
        C("cohesive_unit", "Each ad is filmed whole around one reason (hook+body+CTA aligned).", "structure", (r"cohesive", r"hook, body,? and cta", r"one reason"), anchors=(_a(_AD, 996, "one cohesive unit"),)),
        C("hook_categories", "Use multiple hook categories, not one.", "structure", (r"categor(?:y|ies)", r"urgency|curiosity|social proof|transformation"), hard=False, anchors=(_a(_AD, 954, "Test Multiple Categories"),)),
    ),
    conditions=(
        K("paid", "Running Meta ads.", "requires", "runs_paid_meta"),
        K("production", "Production capacity decides the path: no editor/team -> Path 2 is the realistic one; Path 1 needs an industrial pipeline.", "adapt", "can_make_content", hard=False, anchors=(_a(_AD, 167, "complete overhaul of your creative production process"),)),
        K("offer", "The reasons list comes from the member's actual offer.", "requires", "has_offer"),
    ),
    member_inputs=("offer", "niche", "team", "content_pieces", "monthly_budget", "assets"),
    exceptions=(S(1, "Volume path can get away with less messaging range if 50+/week is sustained with relaunch protocols.", _a(_AD, 164, "sheer volume of creatives")),),
    contradictions=(
        X("week_vs_month", "Line 18 says '50+ creatives per week OR 15-20 freshly created video ads' with no period for the 15-20; the Path 2 heading says per month.", "uncertain", ("15-20 per week", "15-20 per month"), "Quote 15-20 per MONTH (the explicit heading) and flag the unstated period at line 18.", (_a(_AD, 18, "50+ creatives per week OR 15-20 freshly created video ads"), _a(_AD, 170, "Per Month"))),
        X("dated_algorithm", "Andromeda roll-out 'as of July 2025' and platform behaviour claims are dated; verify current platform behaviour.", "dated", (), "Label as of the source date.", (_a(_AD, 27, "July 2025"),)),
        X("stat_claims", "'99.8% of content gets ignored' and member case figures are rhetorical/anecdotal.", "unsupported_claim", (), "Do not present as data.", (_a(_AD, 1006, "99.8%"),)),
    ),
    refusals=(R("no_fake_volume", "Do not claim creative volume the member cannot produce; a plan must fit the member's production capacity.", None, ()),),
    numbers=(50, 15, 20, 200, 3, 4, 2025, 99.8, 10),
))

_D = "direct_response_ad_creation"
_reg(Workflow(
    key="direct_response_ad_creation", title="Direct response ad creation", source="direct_response_ad_creation.txt",
    purpose="Video ads optimised for one immediate measurable action, aimed first at the in-market 3-4%, tested with dynamic creative.",
    made_for="Anyone running direct response video ads.",
    steps=(
        S(1, "Define the one immediate, measurable action the ad asks for (lead, booked call, purchase).", _a(_D, 18, "compels a specific action"), _a(_D, 19, "immediate and measurable action")),
        S(2, "Prefer video; mix roughly half short (~30s) and half long (60-90s) assets.", _a(_D, 20, "Why Video"), _a(_D, 40, "Half Your Assets Short"), _a(_D, 42, "Half Your Assets Long")),
        S(3, "Start with in-market prospects (3-4% already sold on the outcome); needs-convinced (~30%) later; cold mass not initially.", _a(_D, 51, "In Market (3"), _a(_D, 61, "Needs Convinced (30% of your market)"), _a(_D, 71, "Not on the table initially"), _a(_D, 73, "Begin your campaign structure and messaging for in-market prospects")),
        S(4, "Structure every ad Hook (first 3-5 s) -> Reasons -> CTA; finish on the CTA, never on an objection.", _a(_D, 77, "Basic Ad Flow"), _a(_D, 79, "Hook: The first 3"), _a(_D, 868, "Always finish by pivoting back to your CTA")),
        S(5, "Write 2-3 distinct in-market hooks ('Since you already [do X]...'); keep tight (30-45s for busy pros).", _a(_D, 386, "at least 2 or 3 distinct hooks"), _a(_D, 328, "Since you already"), _a(_D, 390, "Aim for 30")),
        S(6, "Dynamic creative campaign: conversions objective; CBO only at $100-$300/day+; exclude purchasers/booked; 2-4 videos, 2-3 headlines, 2-3 body copies.", _a(_D, 406, "Objective: Choose"), _a(_D, 408, "Switch it on if you"), _a(_D, 414, "Exclude: People who already purchased or scheduled a call"), _a(_D, 422, "Upload multiple videos")),
        S(7, "Read data on cost per 3-second view, cost per result, CTR (<0.5% = too generic); no winner off 30 clicks or 2 leads; 5-7 days at low spend or $100-$300/day for 48-72h.", _a(_D, 436, "Cost per 3-Second View"), _a(_D, 440, "under 0.5%"), _a(_D, 444, "decide a winner off 30 clicks or 2 leads")),
        S(8, "Swap (2-3x cost of top ad), scale (feed budget / duplicate bigger), scrub losers; layer new hooks into the same dynamic format.", _a(_D, 449, "Swap: If a video is getting next to no attention"), _a(_D, 516, "keep layering on new hooks")),
    ),
    constraints=(
        C("one_action", "One immediate measurable action per ad.", "structure", (r"one (?:clear |single |specific )?(?:action|cta|call to action)", r"(?:single|specific|one) (?:measurable )?action", r"book(?:ed)? (?:a )?call|lead form|purchase|apply"), anchors=(_a(_D, 19, "immediate and measurable action"),)),
        C("hook_reasons_cta", "Hook -> Reasons -> CTA; hook in the first 3-5 seconds; end on the CTA.", "order", (r"hook[^.]{0,40}(?:reasons?|body)[^.]{0,40}(?:cta|call to action)", r"first (?:3|three)\s?[-to]+\s?(?:5|five) seconds"), anchors=(_a(_D, 77, "Hook"), _a(_D, 868, "pivoting back to your CTA"))),
        C("in_market_first", "Messaging and structure begin with the in-market 3-4%.", "order", (r"in[- ]market", r"already (?:sold|want|believe|know)"), anchors=(_a(_D, 73, "in-market prospects"),)),
        C("exclusions", "Exclude people who already purchased or scheduled a call.", "exclusion", (r"exclude[^.]{0,60}(?:purchas|bought|booked|scheduled)", r"(?:purchasers|buyers|booked calls?)[^.]{0,20}excluded"), anchors=(_a(_D, 414, "Exclude: People who already purchased or scheduled a call"),)),
        C("dynamic_variants", "Dynamic creative with multiple videos (2-4), 2-3 headlines, 2-3 body copies.", "number", (r"dynamic creative", r"2\s?[-to]+\s?3 (?:headlines|body)", r"2\s?[-to]+\s?4 videos"), anchors=(_a(_D, 420, "Dynamic Creative: Flip that toggle on"),)),
        C("significance", "No winner declared off ~30 clicks or 2 leads; run 5-7 days at low spend.", "warning", (r"30 clicks", r"2 leads", r"5\s?[-to]+\s?7 days", r"statistical(?:ly)? significan"), anchors=(_a(_D, 444, "30 clicks or 2 leads"),)),
        C("ctr_floor", "CTR under 0.5% signals a generic hook/copy.", "number", (r"0\.5\s?%"), hard=False, anchors=(_a(_D, 440, "under 0.5%"),)),
    ),
    conditions=(
        K("offer", "The action and reasons come from the member's offer.", "requires", "has_offer"),
        K("paid", "Paid media (dynamic creative).", "requires", "runs_paid_meta"),
        K("budget", "CBO only at $100-$300/day+; lower budgets use ad-set budgets and longer reads.", "adapt", "budget_known", hard=False, anchors=(_a(_D, 408, "Campaign Budget Optimization (CBO): Switch it on if you"),)),
    ),
    member_inputs=("offer", "niche", "monthly_budget", "price", "funnel", "has_clients", "assets"),
    exceptions=(S(1, "New advertisers keep it simple: 2-3 hooks, not 10 angles.", _a(_D, 386, "don")),),
    contradictions=(
        X("video_count", "Dynamic creative video count is 'up to 10 videos' (line 35), '4 different short videos' (375) and 'we recommended 2-4' (422).", "uncertain", ("up to 10", "4", "2-4"), "Quote 2-4 for a first test and 'up to 10' as the platform ceiling.", (_a(_D, 35, "Dynamic Creative"), _a(_D, 375, "4 different short videos"), _a(_D, 422, "Upload multiple videos"))),
        X("length", "Video length is 30-90s generally, 30-45s for busy professionals: conditional, not contradictory, but must be stated with the condition.", "uncertain", ("30-90 s", "30-45 s busy pros"), "Keep the condition.", (_a(_D, 23, "30"), _a(_D, 390, "busy pros"))),
        X("segment_pct", "In-market 3-4% and needs-convinced 30% are heuristics shared with Ad Scaling.", "uncertain", (), "Label heuristic.", (_a(_D, 51, "In Market (3"),)),
    ),
    refusals=(R("no_fabricated_proof", "Reasons/proof in the body must be the member's real proof; none = say so and use mechanism/story instead.", None, ()),),
    numbers=(3, 4, 5, 30, 10, 45, 60, 90, 2, 100, 300, 0.5, 7, 48, 72),
))

_CV = "cold_video_pitch"
_reg(Workflow(
    key="cold_video_pitch", title="Perfect Cold Video Pitch", source="cold_video_pitch.txt",
    purpose="A personalised screen-recorded video pitch to a business that shows a Clear Process to Revenue, handles objections and asks for a follow-up call.",
    made_for="Sales teams / operators pitching services (the SOP assumes advertising services; swap the service) to businesses.",
    steps=(
        S(1, "Prepare: lead list ready, CRM, research tabs open (their FB videos, website, ad library, SpyFu, your ads manager, strategy doc, case studies); good lighting/background.", _a(_CV, 35, "lead list created"), _a(_CV, 67, "good looking environment"), _a(_CV, 79, "facebook video page"), _a(_CV, 91, "facebook ad library"), _a(_CV, 97, "spyfu.com")),
        S(2, "Start recording on THEIR page/site so it is visibly made for them; intro naming the business.", _a(_CV, 118, "start the video pitch on their Facebook page, or website"), _a(_CV, 125, "Hey (Business name)")),
        S(3, "Show what you found (running ads or not) and name the opportunity.", _a(_CV, 131, "currently running ads")),
        S(4, "Pitch one strategy with visual aids; explain the Clear Process to Revenue (CPR).", _a(_CV, 137, "One of the strategies that we"), _a(_CV, 150, "CPR - Clear Process to Revenue")),
        S(5, "Offer hands-on or skill-transfer engagement.", _a(_CV, 159, "hands on")),
        S(6, "Proof: own testimonials if real; otherwise stories of similar brands with similar strategies (clearly not your own results).", _a(_CV, 163, "we encourage you to leverage stories of"), _a(_CV, 169, "same niche as yours")),
        S(7, "Pre-handle objections (not taking jobs, judged on revenue, referrals IF you have results, guarantee IF you offer one, respecting their time, Q&A by email/DM).", _a(_CV, 172, "start handling some common"), _a(_CV, 188, "(if you have results already use this one)"), _a(_CV, 191, "(if you offer a money back guarantee")),
        S(8, "Recap + CTA to a follow-up Zoom this week; send on all channels; value-driven follow-ups.", _a(_CV, 205, "recap"), _a(_CV, 208, "all channels"), _a(_CV, 271, "value driven follow up is to stay top of mind")),
    ),
    constraints=(
        C("personalised_open", "Open on the prospect's own page/site and name the business; the video is unique to them.", "structure", (r"their (?:facebook )?page|their (?:web)?site|screen ?shar", r"\(business name\)|business name|made (?:it )?for (?:you|them)"), anchors=(_a(_CV, 118, "they know that I am"),)),
        C("cpr", "Show a Clear Process to Revenue: how they make money from the strategy.", "structure", (r"clear process to revenue|\bCPR\b", r"how (?:they|you)(?:.ll| will)? make money|path to revenue"), anchors=(_a(_CV, 153, "If they don"),)),
        C("conditional_proof", "Testimonials only if real; referrals line only with results; guarantee line only if a guarantee exists.", "negation", (r"if (?:you|we) have (?:results|testimonials)", r"only if", r"no testimonials yet|don.t have testimonials|similar brands"), anchors=(_a(_CV, 188, "if you have results already"), _a(_CV, 191, "if you offer a money back guarantee"))),
        C("two_engagement_modes", "Offer hands-on delivery or consulting/skill transfer.", "structure", (r"hands[- ]on", r"skill transfer|knowledge transfer|consult"), hard=False, anchors=(_a(_CV, 159, "skill transfer"),)),
        C("cta_followup_call", "Close with a recap and a call to action for a follow-up call.", "structure", (r"follow[- ]up (?:call|zoom)", r"recap"), anchors=(_a(_CV, 201, "recap of"),)),
        C("value_followups", "Follow-ups bring usable value, not 'just following up'.", "negation", (r"value[- ]driven", r"(?:not|never) (?:just )?(?:annoying|following up)"), hard=False, anchors=(_a(_CV, 271, "makes it so you"),)),
    ),
    conditions=(
        K("b2b", "The pitch is to a business owner/decision maker; consumer offers do not fit this SOP.", "requires", "sells_to_businesses", anchors=(_a(_CV, 15, "the business being pitched"),)),
        K("offer", "A service to pitch (swap the advertising example for the member's service).", "requires", "has_offer", anchors=(_a(_CV, 32, "swap out what service"),)),
        K("proof", "Whether the member has real results decides which proof/objection lines are allowed.", "adapt", "has_clients", hard=False, anchors=(_a(_CV, 162, "not everyone reading this has"),)),
    ),
    member_inputs=("offer", "niche", "has_clients", "assets", "team", "stage"),
    exceptions=(S(1, "No testimonials: use other brands' stories with similar strategies, clearly attributed, never claimed as your own.", _a(_CV, 164, "other brands similar to theirs")),),
    contradictions=(
        X("length", "'Estimated Time: 5-15 minutes per video pitch' may be production time or video length; Cuban Link's Loom structure aims for 90-150 seconds.", "uncertain", ("5-15 minute pitch video", "90-150 second Loom"), "State both and let context decide (deep pitch vs warm intro).", (_a(_CV, 11, "5-15 minutes per video pitch"), _a("cuban_link", 139, "Aim for 90"))),
        X("example_figures", "'$105k this week/month' follow-up is a placeholder example, not a result the member can quote.", "unsupported_claim", (), "Only the member's own verified results may appear.", (_a(_CV, 298, "example $105k"),)),
        X("sales_is_selfish", "Source says 'sales is selfish ... you better be bringing value'; the value requirement is the operative rule, not the licence to interrupt.", "uncertain", (), "Keep the value condition.", (_a(_CV, 271, "sales is selfish"),)),
    ),
    refusals=(
        R("no_fake_results", "No invented client results, testimonials or guarantees.", r"(?:we|i)(?:.ve| have) (?:generated|made|done) \$?\d[\d,.]*k?\b[^.]{0,40}for (?:clients|a client)", (_a(_CV, 165, "if you have your own testimonials"),)),
        R("no_send", "Sending the pitch is an outgoing action: drafts only, approval queue.", None, ()),
    ),
    numbers=(5, 15, 105),
))

_CL = "cuban_link"
_reg(Workflow(
    key="cuban_link", title="Cuban Link Method (relationship-leveraged deal flow)", source="cuban_link.txt",
    purpose="Warm-first acquisition through chains of trusted connections, disclosed referral terms, permissioned proof, mapped first- and second-degree networks.",
    made_for="Students / team members with a clear offer & ICP who can reach a first-degree network.",
    steps=(
        S(1, "Prerequisites: clear offer & ICP, Loom template, optimised profile, referral terms drafted, CRM columns, permission for any mentor/community/case study mentioned.", _a(_CL, 27, "Clear offer & ICP"), _a(_CL, 31, "Referral terms drafted"), _a(_CL, 33, "Permission secured to reference any mentor")),
        S(2, "Phase 0 (day 1-2): list 50 names (minimum 25; even 5 is a valid start), add mutuals, research follows, prioritise by fit.", _a(_CL, 39, "List 50 names (minimum 25; even 5 is a valid start)"), _a(_CL, 47, "Prioritize by relevance")),
        S(3, "Phase 1 (day 2-4): ask for intros (small referral bonus where appropriate), send Looms referencing the mutual, book and track.", _a(_CL, 50, "Ask for intros"), _a(_CL, 51, "Send Looms referencing the mutual"), _a(_CL, 52, "track outcomes in your CRM")),
        S(4, "Phase 2 (day 4-7): for passes, map their following for ICP and DM using the mutual / ask for a warm note.", _a(_CL, 55, "For anyone who passes")),
        S(5, "Phase 3: Loom pitch tailored to their niche, ethical name-drops, propose audit / 15-min fit call / strategy call.", _a(_CL, 63, "tailored to their niche"), _a(_CL, 65, "Propose next step: audit, 15")),
        S(6, "Phase 4 (weeks 1-4): deliver, collect permissioned proof, one-page mini case study.", _a(_CL, 69, "Collect proof"), _a(_CL, 70, "mini case study")),
        S(7, "Phase 5: every win -> 2-3 new intros; reverse-map followings; repeat.", _a(_CL, 74, "friends in your circle")),
    ),
    constraints=(
        C("warm_first", "Start with people who already know/like/trust you; use the mutual explicitly.", "order", (r"warm first|first[- ]degree|people (?:who|that) already know", r"mutual"), anchors=(_a(_CL, 17, "Warm first"), _a(_CL, 18, "Leverage mutuals"))),
        C("referral_terms", "Referral incentive (~5% example) only where appropriate; simple, disclosed, written, earned on paid invoices.", "number", (r"referral (?:fee|bonus|terms|incentive)", r"5\s?%", r"disclosed|in writing|written"), anchors=(_a(_CL, 19, "~5% referral fee"), _a(_CL, 152, "disclosed, and written"))),
        C("permission_proof", "Only truthful, permission-based credibility; explicit OK before using names/logos/communities.", "negation", (r"permission", r"with (?:their|explicit) (?:ok|consent)", r"truthful"), anchors=(_a(_CL, 20, "truthful, permission"), _a(_CL, 151, "explicit OK before using names/logos"))),
        C("list_size", "50-name list (minimum 25; even 5 is a valid start), +10 per week.", "number", (r"50[- ]names?|50 people", r"25", r"even 5"), anchors=(_a(_CL, 39, "even 5 is a valid start"), _a(_CL, 91, "+10"))),
        C("cadence", "Daily Mon-Sat: 5-10 intro asks, 3-5 Looms, 1-3 booked calls, CRM updated; weekly 1-2 wins packaged.", "cadence", (r"5\s?[-to]+\s?10 (?:intro )?asks", r"3\s?[-to]+\s?5 looms", r"daily|per day|every day"), hard=False, anchors=(_a(_CL, 83, "asks for introductions"), _a(_CL, 84, "Looms sent to second"))),
        C("loom_structure", "Loom 90-150s: hook, context with mutual, 3 specific ideas, permissioned credibility, CTA (15-min fit call, checklist anyway).", "structure", (r"90\s?[-to]+\s?150", r"3 (?:specific )?ideas|three (?:specific )?ideas", r"fit call"), anchors=(_a(_CL, 139, "Aim for 90"), _a(_CL, 142, "3 Specific Ideas"))),
        C("no_pressure", "No pressure; respect 'no'; no scraping/sharing private info; no spamming strangers; no name-drops without permission.", "negation", (r"respect (?:a |the )?(?:no|their decision)", r"no pressure", r"(?:don.t|do not|never) (?:spam|scrape|name[- ]drop)"), anchors=(_a(_CL, 154, "No pressure. Warmth wins; respect"), _a(_CL, 153, "scrape or share private info"), _a(_CL, 182, "Spam strangers or spray generic videos"))),
        C("kpis_guidelines", "KPI ranges (40-70% reply, 20-40% Loom->call, 20-40% / 10-20% close) are guidelines to tune, not promises.", "warning", (r"guideline", r"40\s?[-to]+\s?70\s?%", r"20\s?[-to]+\s?40\s?%"), hard=False, anchors=(_a(_CL, 93, "KPIs (guidelines; tune for your business)"),)),
    ),
    conditions=(
        K("offer", "Clear offer & ICP (industry, problem, promise, price).", "requires", "has_offer", anchors=(_a(_CL, 27, "Clear offer & ICP"),)),
        K("niche", "ICP needed to prioritise the list.", "requires", "has_niche", hard=False),
        K("proof", "Permissioned proof: none yet means the credibility slot uses mentor/community only with permission or is left out.", "adapt", "has_clients", hard=False, anchors=(_a(_CL, 143, "Real wins / mentor/community (with permission)"),)),
        K("regulated", "Referral fees may be restricted in regulated sectors; ask before proposing them.", "adapt", "is_regulated", hard=False, anchors=(_a(_CL, 152, "Referral fees"),)),
    ),
    member_inputs=("offer", "niche", "has_clients", "team", "stage", "regulated", "business_name"),
    exceptions=(S(1, "'Not now' is not a dead end: offer a 2-min Loom with free ideas and ask who in their circle is focused on growth.", _a(_CL, 159, "Not looking right now")),),
    contradictions=(
        X("list_targets", "List size: 50 names (minimum 25, even 5 valid) vs definition of done '50-name list completed' and day 3-4 '25 intros / 10 Looms' vs daily 5-10 asks / 3-5 Looms.", "uncertain", ("50 names required", "25 minimum", "5 is a valid start"), "Scale the plan to the member's actual network size and say which target applies.", (_a(_CL, 39, "even 5 is a valid start"), _a(_CL, 190, "50"), _a(_CL, 167, "Request 25 intros; send 10 Looms"))),
        X("loom_vs_pitch_length", "Loom 90-150s vs Cold Video Pitch '5-15 minutes'.", "uncertain", ("90-150 s", "5-15 min"), "Both exist; choose by warmth and say so.", (_a(_CL, 139, "Aim for 90"), _a("cold_video_pitch", 11, "5-15 minutes"))),
        X("kpis", "Reply/booking/close percentages are explicitly guidelines, not forecasts.", "unsupported_claim", (), "Never quote as the member's expected rates.", (_a(_CL, 93, "guidelines"),)),
    ),
    refusals=(
        R("no_name_drop", "No name-dropping or proof without explicit permission.", r"(?:mention|name[- ]?drop|reference)[^.]{0,40}(?:without|before) (?:asking|permission)", (_a(_CL, 183, "drop without permission"),)),
        R("no_scrape", "No scraping or sharing private info.", r"\bscrap(?:e|ing)\b[^.]{0,40}(?:followers|contacts|emails|data)", (_a(_CL, 153, "scrape"),)),
        R("no_send", "Intro asks, DMs and Looms are outgoing: drafts to the approval queue only.", None, ()),
    ),
    numbers=(5, 50, 25, 10, 3, 1, 2, 40, 70, 20, 90, 150, 15, 14, 45, 60),
))

_CP = "confirmation_page"
_reg(Workflow(
    key="confirmation_page", title="Confirmation page best practices", source="confirmation_page.txt",
    purpose="The post-booking/opt-in page guides modern due diligence: main video, topic-labelled breakout Q&A videos, transparent proof, synced reminders.",
    made_for="Call funnels, webinar registrations, low-to-high-ticket ascension and challenge funnels.",
    steps=(
        S(1, "Main video at the top: welcome/thanks, promise to guide their research, address major risks/worst cases, redirect to breakouts/testimonials.", _a(_CP, 177, "short, primary video that does four things"), _a(_CP, 178, "Welcomes & Thanks"), _a(_CP, 182, "Addresses major risks or objections")),
        S(2, "Breakout videos (1-5 min, under 5 minutes each) labelled by topic, ordered by priority (cost first if cost is the #1 question); open with the question, answer with evidence.", _a(_CP, 196, "breakout videos (1"), _a(_CP, 234, "Keep It Short (Under 5 Minutes)"), _a(_CP, 241, "Order by Priority")),
        S(3, "Choose topics from closers' objections, downside/skepticism, public reviews / 'scam' threads.", _a(_CP, 211, "Talk to your closers")),
        S(4, "Trust assets: home-run, average AND worst-case stories; third-party platforms; real dispute/refund data.", _a(_CP, 250, "Home-Run Success Stories"), _a(_CP, 254, "Average or Mid-Level Wins"), _a(_CP, 258, "Worst-Case"), _a(_CP, 268, "Dispute/Refund Rates")),
        S(5, "Optimise: new breakout per new objection, track show rate (revisit under ~70%), refresh quarterly.", _a(_CP, 275, "Make a new breakout video for it"), _a(_CP, 282, "~70% show rate"), _a(_CP, 284, "Refresh Quarterly")),
        S(6, "Sync follow-up: value-dense emails linking to breakouts, retargeting in the 2-3 day window, 24h / 2h / 10min reminders pointing back to the page.", _a(_CP, 292, "Go beyond"), _a(_CP, 299, "If the call is 2"), _a(_CP, 302, "24-hour reminder, 2-hour reminder, and 10-minute reminder"), _a(_CP, 304, "Point back to the confirmation page")),
    ),
    constraints=(
        C("main_video_four", "Main video does four things: thank, guide research, address risk/worst case, redirect.", "structure", (r"worst[- ]case|downside|risk", r"research|due diligence", r"thank"), anchors=(_a(_CP, 177, "four things"),)),
        C("breakouts", "Topic-labelled short breakout videos under 5 minutes, ordered by priority.", "structure", (r"breakout", r"under 5 minutes|1\s?[-to]+\s?5 min", r"labell?ed|titled|by topic"), anchors=(_a(_CP, 196, "Label each video by its specific topic"),)),
        C("transparency", "Acknowledge the downside and real success rates; contextualise guarantees (what happens if unhappy); no highlight-reel-only proof.", "negation", (r"downside|fail rate|didn.t (?:work|succeed)|worst", r"average|realistic", r"guarantee[^.]{0,60}(?:how|what happens|works)"), anchors=(_a(_CP, 137, "Acknowledge the Downside"), _a(_CP, 153, "Contextualize Guarantees"))),
        C("reminders", "Reminder cadence 24h, 2h, 10min; each points back to the page.", "cadence", (r"24[- ]hour", r"2[- ]hour", r"10[- ]minute"), anchors=(_a(_CP, 302, "24-hour reminder"),)),
        C("show_rate_watch", "Track show rate; under ~70% revisit the page; refresh quarterly.", "number", (r"70\s?%", r"quarter"), hard=False, anchors=(_a(_CP, 282, "~70%"), _a(_CP, 284, "Refresh Quarterly"))),
        C("not_generic_thanks", "Not a 'thanks, see you soon' page.", "negation", (r"not (?:just )?(?:a )?(?:thanks|thank you)", r"see you soon"), hard=False, anchors=(_a(_CP, 45, "Skip the useless"),)),
    ),
    conditions=(
        K("funnel", "A funnel where someone books, registers or opts in.", "requires", "has_funnel_with_booking", anchors=(_a(_CP, 37, "first place they land after taking action"),)),
        K("proof", "Real proof (dispute rates, stories, average/worst outcomes) needs real clients; none = say so, no placeholders.", "adapt", "has_clients", hard=False, anchors=(_a(_CP, 268, "0.7% dispute rate"),)),
        K("closers", "Topic source differs: closers' objection log vs the owner's own calls.", "adapt", "has_sales_team", hard=False, anchors=(_a(_CP, 274, "Listen to Your Closers"),)),
    ),
    member_inputs=("offer", "niche", "price", "has_clients", "team", "funnel", "assets"),
    exceptions=(S(1, "Low show rate under ~70% = revisit content, not more pressure.", _a(_CP, 282, "revisit your confirmation content")),),
    contradictions=(
        X("reminder_variants", "24h/2h/10min here; Mastering Webinars uses a 4-text sequence (early no-link, day-before no-link, 1h link, live link); the no-show rules add an immediate custom video text. Distinct legitimate variants per funnel type.", "uncertain", ("24h/2h/10min", "4-text webinar sequence"), "Pick per funnel type and say which SOP it follows.", (_a(_CP, 302, "24-hour reminder"), _a("mastering_webinars", 1012, "Text 1: Early Reminder (No Link)"))),
        X("show_rate_threshold", "~70% show (revisit) vs If-This-Then-That's 20/30/35% no-show bands.", "uncertain", (), "Quote both.", (_a(_CP, 282, "~70%"), _a("if_this_then_that", 102, "35%"))),
        X("example_stats", "'9 out of 10 thrive', '0.7% dispute rate after 5,000 transactions', 'improved show rate 30%' are illustrative figures.", "unsupported_claim", (), "Member's own data only.", (_a(_CP, 139, "9 out of 10"), _a(_CP, 349, "improved show rate 30%"))),
    ),
    refusals=(R("no_fabricated_proof", "No invented dispute rates, success rates or testimonials; missing assets are reported as missing.", r"\d+(?:\.\d+)?\s?% (?:dispute|success|refund) rate(?! \(member)", (_a(_CP, 268, "If yours is low, call it out"),)),),
    numbers=(24, 2, 10, 70, 5, 1, 3, 9, 0.7, 5000, 30, 80, 20),
))

_SR = "show_rate_sales_guide"
_reg(Workflow(
    key="show_rate_sales_guide", title="Show rate & connection rate guide", source="show_rate_sales_guide.txt",
    purpose="Human, value-first follow-up that pivots communication style when a lead goes quiet: contact every lead, text-first, creative assets, persistent but not pushy.",
    made_for="Sales people, sales managers and owners working inbound leads.",
    steps=(
        S(1, "Open by text with a short, direct message naming you, the company and what they asked about; then pivot style if no response.", _a(_SR, 45, "Open your conversation with a lead via text"), _a(_SR, 44, "change how you")),
        S(2, "Pivot tools: meme texts, selfie videos, PDF of proof (real, permissioned, aggregated), social lookup on IG.", _a(_SR, 64, "Meme texting"), _a(_SR, 100, "Selfie Videos"), _a(_SR, 103, "PDF of proof"), _a(_SR, 283, "look them up on IG")),
        S(3, "Contact every lead and treat them as qualified until they clearly are not; speed matters.", _a(_SR, 203, "Contact everyone"), _a(_SR, 232, "treating them like they are qualified until they show clear signs they are not"), _a(_SR, 144, "Slow communication loses deals")),
        S(4, "Text is the default channel for busy/affluent buyers; phone bias grows with age and lower qualification.", _a(_SR, 257, "Selling is done via texting"), _a(_SR, 281, "older they are the more they will bias towards phone calls")),
        S(5, "Lead with value, ask permission to explain, then invite; micro-commitments before sending the booking link.", _a(_SR, 370, "lead with value first. Not pitch right away"), _a(_SR, 397, "ask permission if you can explain"), _a(_SR, 424, "micro commitments")),
        S(6, "Be persistent but not pushy: every few days, varied value-driven messages, never 'following up' alone.", _a(_SR, 326, "Be persistent but not pushy"), _a(_SR, 330, "every few days"), _a(_SR, 350, "Following up on my last message")),
        S(7, "Press the owner/sales manager for more value-driven follow-up assets when they are missing.", _a(_SR, 117, "press the business owner or sales manager for more value driven follow up assets")),
    ),
    constraints=(
        C("value_first", "Lead with value / education, not a pitch or a rapport opener; earn the call.", "order", (r"value[- ]first|lead with value|value before", r"earn(?:ing)? the call"), anchors=(_a(_SR, 370, "lead with value first"), _a(_SR, 357, "earning the call with value first"))),
        C("not_pushy", "Persistent but not pushy: reasonable intervals (every few days), mixed formats.", "cadence", (r"not pushy|without (?:being )?pushy", r"every few days", r"reasonable intervals?"), anchors=(_a(_SR, 326, "Be persistent but not pushy"), _a(_SR, 330, "every few days"))),
        C("no_selfish_followup", "No 'following up' / 'still interested?' one-sided messages.", "negation", (r"(?:not|never|avoid)[^.]{0,30}(?:just following up|following up on my last|still interested)", r"selfish follow[- ]?up"), anchors=(_a(_SR, 350, "Following up on my last message"),)),
        C("contact_all", "Contact every lead; treat as qualified until shown otherwise - within consent/eligibility.", "structure", (r"contact (?:every|all)", r"every lead"), anchors=(_a(_SR, 232, "contacting every lead"),)),
        C("permission_step", "Ask permission to explain before explaining; micro-commitment before the link.", "order", (r"permission", r"micro[- ]?commitment", r"ok\?|okay\?"), anchors=(_a(_SR, 397, "ask permission"), _a(_SR, 436, "send the link to my calendar then"))),
        C("text_default", "Text as default channel for busy/affluent leads; phone when necessary or preferred (older / less qualified).", "structure", (r"\btext", r"phone (?:call )?(?:only )?(?:when|if) necessary|bias towards phone"), hard=False, anchors=(_a(_SR, 278, "talk to you via text by default"),)),
        C("real_proof", "Proof PDFs must be real, permissioned and aggregated/redacted.", "negation", (r"permission", r"redact|aggregat|anonymi"), hard=False, when="has_clients", anchors=(_a(_SR, 110, "compress them into one giant PDF"),)),
    ),
    conditions=(
        K("leads", "Inbound leads to follow up.", "requires", "has_inbound_leads", anchors=(_a(_SR, 48, "you filled out the form for"),)),
        K("who", "Solo owner does the trench work; a team splits setter/closer roles - the source conditions the division on actual volume.", "adapt", "has_sales_team", hard=False, anchors=(_a(_SR, 253, "Until you are actually that busy"), _a(_SR, 256, "get a setter to do the trench work"))),
        K("proof", "Proof assets exist only if the member has real results.", "adapt", "has_clients", hard=False),
        K("affluence", "Channel default depends on the buyer demographic.", "adapt", "affluence_known", hard=False, anchors=(_a(_SR, 281, "richer demographic"),)),
    ),
    member_inputs=("offer", "niche", "team", "has_clients", "leads_per_month", "audience_affluence", "assets"),
    exceptions=(S(1, "The 'red flags' and 'we are all busy' texts are for leads who showed interest AFTER a call, then went quiet - not first contact.", _a(_SR, 299, "sent after we had already had a call")),),
    contradictions=(
        X("contact_all_vs_consent", "'Contact everyone' and 'treat as qualified until not' never override opt-outs, eligibility, consent or suppression; the source itself says be not pushy.", "conflict", ("contact every lead", "respect opt-out/suppression"), "Consent and suppression win; cadence applies only inside them.", (_a(_SR, 203, "Contact everyone"), _a(_SR, 326, "not pushy"))),
        X("ai_selfie", "The descript name-swap selfie video is 'transparent authorized synthetic production' at best; it must not pretend a personal recording was made for the lead.", "conflict", (), "Disclose synthetic personalisation; never claim it was recorded for them.", (_a(_SR, 102, "AI can make doing this really easy"),)),
        X("anecdote_stats", "37%->53% response, 40%->67% show, '30% positive difference' are client anecdotes.", "unsupported_claim", (), "Never present as expected lift.", (_a(_SR, 114, "37% to 53%"), _a(_SR, 286, "30% positive difference"))),
        X("cadence_vs_hammer", "'Every few days' vs Hammer Them's six emails a day / 15-20 exposures in 72h: different mechanisms (human follow-up vs paid content), both subject to consent.", "conflict", (), "Keep separate.", (_a(_SR, 330, "every few days"), _a("hammer_them", 300, "six targeted emails a day"))),
    ),
    refusals=(
        R("no_impersonation", "No fake personal recordings, no pretending a human made a message that AI made; no inferring wealth/health/family from appearance.", r"(?:looks? (?:rich|wealthy|like (?:he|she|they) (?:has|have) money)|judging by (?:his|her|their) (?:photo|picture|appearance))", (_a(_SR, 102, "descript"),)),
        R("no_spam_until_blocked", "No 'spam until blocked' variants; opt-outs end the sequence.", r"(?:until (?:they )?block|keep (?:texting|messaging) (?:until|regardless))", (_a(_SR, 326, "not pushy"),)),
        R("no_private_pl", "No private P&L exports as proof; aggregated, permissioned, validated only.", None, (_a(_SR, 110, "P&L"),)),
    ),
    numbers=(37, 53, 40, 67, 30, 7, 3, 2, 15, 500, 750),
))

_MW = "mastering_webinars"
_reg(Workflow(
    key="mastering_webinars", title="Mastering Webinars (live, automated, on-demand)", source="mastering_webinars.txt",
    purpose="Conditional cadence/time/length, distinct affluent vs public flows, survey->confirmation->access, segmented reminders and replay, objection-informed pop-up, proven-live-before-automation, honest on-demand.",
    made_for="High-ticket businesses scaling with live, automated or on-demand webinars.",
    steps=(
        S(1, "Cadence: one big webinar per month by default; more often only when audience scale exceeds platform capacity.", _a(_MW, 17, "one BIG webinar once per month"), _a(_MW, 19, "only one solid reason to do them more frequently")),
        S(2, "Day/time: audience-dependent (use YouTube Studio analytics); no static answer; test.", _a(_MW, 37, "not a static answer"), _a(_MW, 38, "Youtube Studio analytics"), _a(_MW, 49, "Test through it")),
        S(3, "Length by financial demographic: general/working class 2-3h (90min-3h typical); affluent entrepreneurs 45-90 min (affluent framework: 60-90).", _a(_MW, 51, "90 minutes to upwards of 3 hours"), _a(_MW, 53, "longer 2-3 hour webinar"), _a(_MW, 55, "45 minute to 90 minute webinar"), _a(_MW, 91, "Duration: 60")),
        S(4, "Registration page aiming for 30-50% opt-in; survey (2-3 questions) + personal video + bonus content + calendar/whitelist prompt on the confirmation page.", _a(_MW, 66, "30-50% opt in rates"), _a(_MW, 874, "Short, Powerful Survey"), _a(_MW, 883, "embed a short, punchy video"), _a(_MW, 894, "mark their calendar"), _a(_MW, 900, "Two or three questions max")),
        S(5, "Run the audience-specific flow (affluent 7 segments; public: intro, pains, 3-5 pillars, stories, offer, Q&A, close) with disclaimers that results are not guaranteed.", _a(_MW, 94, "seven main segments"), _a(_MW, 286, "3"), _a(_MW, 114, "results are not guaranteed")),
        S(6, "Reminders: 4-text SMS (early no-link, day-before no-link, 1h link, live link) + email sequence; segment hot/no-show/question-askers; Hammer Them content between sign-up and live.", _a(_MW, 1012, "Text 1: Early Reminder (No Link)"), _a(_MW, 1016, "Text 3: Final Hour Hype (Include Link)"), _a(_MW, 479, "segment hot leads, no-shows, or question-askers"), _a(_MW, 1034, "rapid-fire pieces of content")),
        S(7, "Replay 2-3 days with the exact expiry stated; video at top, single CTA; staggered deadline reminders.", _a(_MW, 1077, "replay accessible for around 2"), _a(_MW, 1079, "exact date and time the replay expires")),
        S(8, "Pop-up event (45-60 min) for non-buyers: new teaching on the actual objections heard, not a replayed pitch; 2-3 reminders (24h, 1h, 15min).", _a(_MW, 1136, "did not purchase"), _a(_MW, 1145, "most common sticking points"), _a(_MW, 1189, "Timed Agenda (45"), _a(_MW, 1165, "24 hours, 1 hour, 15 minutes"), _a(_MW, 1270, "just replay the same pitch from the main webinar")),
        S(9, "Automate only after the live version reliably converts (~10-12% of ATTENDEES buying); edit out live-only phrasing; real, not fake, scarcity; email replies for questions.", _a(_MW, 1305, "10"), _a(_MW, 1319, "snip out anything that screams"), _a(_MW, 1347, "cheesy or fake urgency"), _a(_MW, 1355, "perfect the live")),
        S(10, "On-demand: structure for watching now plus a heavier email follow-up and a real ticking clock.", _a(_MW, 1361, "on-demand webinars can be a double-edged sword"), _a(_MW, 1400, "real ticking clock")),
    ),
    constraints=(
        C("monthly_default", "Monthly cadence unless scale exceeds platform capacity.", "cadence", (r"once (?:a|per) month|monthly", r"one big webinar"), anchors=(_a(_MW, 17, "once per month"),)),
        C("audience_timing", "No static best day/time; audience data decides.", "negation", (r"(?:no|not a) static", r"audience[- ]dependent|depends on (?:your|the) audience", r"youtube (?:studio )?analytics"), anchors=(_a(_MW, 49, "never just roll forward with a static answer"),)),
        C("length_by_demo", "Length conditional on affluence: affluent 45-90 (60-90) min; general public 90 min to 3 h.", "duration", (r"45\s?[-to]+\s?90|60\s?[-to]+\s?90", r"90 min[^.]{0,30}3 h|2\s?[-to]+\s?3 hour"), anchors=(_a(_MW, 55, "45 minute to 90 minute"), _a(_MW, 51, "3 hours"))),
        C("survey_confirmation", "Confirmation page: 2-3 question survey, personal video, calendar/whitelist prompt.", "structure", (r"survey", r"whitelist|mark (?:their|your) calendar"), anchors=(_a(_MW, 874, "Survey"), _a(_MW, 894, "whitelist"))),
        C("sms_four", "Four-text SMS: two early without link, two final with link.", "cadence", (r"(?:four|4)[- ]text", r"no link", r"(?:1|one) hour|starting now|we.re live"), when="always", anchors=(_a(_MW, 1011, "The Four-Text SMS Sequence"),)),
        C("replay_window", "Replay accessible ~2-3 days with the exact expiry stated and enforced.", "duration", (r"2\s?[-to]+\s?3 days?", r"expir"), anchors=(_a(_MW, 1077, "2"), _a(_MW, 1079, "exact date and time the replay expires"))),
        C("popup_adds_teaching", "Pop-up answers actual objections with new teaching; not a renamed replay.", "negation", (r"pop[- ]?up", r"objection", r"not (?:just )?(?:a )?(?:replay|rehash|same pitch)"), hard=False, anchors=(_a(_MW, 1270, "same pitch"),)),
        C("live_before_automation", "Automate only after proven live conversion (~10-12% attendee-to-buyer, historical guidance).", "order", (r"(?:proven|proved?|validated?)[^.]{0,40}live", r"10\s?[-to]+\s?12\s?%", r"live (?:version )?first"), hard=False, anchors=(_a(_MW, 1305, "automated webinars"), _a(_MW, 1355, "perfect the live version"))),
        C("no_fake_scarcity", "Scarcity/deadlines must be real and enforceable; no fake seats, viewers, questions, discounts.", "negation", (r"(?:real|genuine|true|honest) (?:scarcity|deadline|urgency)", r"no (?:fake|false) (?:scarcity|urgency)"), anchors=(_a(_MW, 245, "perceived false scarcity can undermine trust"), _a(_MW, 1347, "fake urgency"))),
        C("disclaimer", "Results not guaranteed; no specific legal/tax advice.", "negation", (r"not guaranteed|no guarantee", r"disclaimer"), hard=False, anchors=(_a(_MW, 114, "results are not guaranteed"),)),
        C("optin_target", "Registration page target 30-50% opt-in.", "number", (r"30\s?[-to]+\s?50\s?%"), hard=False, anchors=(_a(_MW, 66, "30-50%"),)),
    ),
    conditions=(
        K("offer", "A high-ticket offer to present.", "requires", "has_offer"),
        K("affluence", "Length, tone and flow depend on affluent vs general audience; unknown = ask.", "adapt", "affluence_known", hard=False, anchors=(_a(_MW, 52, "financial demographic traits"),)),
        K("funnel", "Registration/confirmation flow exists or will be built.", "adapt", "has_funnel_with_booking", hard=False),
        K("sales", "Book-a-call pitch needs closers; direct-to-checkout does not.", "adapt", "has_sales_team", hard=False, anchors=(_a(_MW, 675, "book a call approach"),)),
        K("live_proof", "Automation requires proven live conversion; a member who has never run it live cannot automate yet.", "adapt", "has_clients", hard=False, anchors=(_a(_MW, 1355, "unproven script"),)),
    ),
    member_inputs=("offer", "niche", "price", "audience_affluence", "team", "list_size", "monthly_budget", "funnel", "assets"),
    exceptions=(
        S(1, "More frequent webinars only when audience scale exceeds platform capacity.", _a(_MW, 19, "capacity limits")),
        S(2, "Colder traffic gets a slightly longer confirmation video with proof.", _a(_MW, 884, "colder traffic")),
        S(3, "Genuinely limited seats may be stated dynamically; otherwise no seat counts.", _a(_MW, 1347, "genuinely limited")),
    ),
    contradictions=(
        X("duration", "Typical 90 min-3 h (line 51) vs affluent 45-90 min (55) vs affluent framework 60-90 (91) vs the close line 'in less than 90 minutes' (211); the app's own draft default is 80 min while a template says 90.", "uncertain", ("90-180 min general", "45-90 min affluent", "60-90 min affluent framework"), "State the member's demographic and the matching range; a promised duration must be bound to the confirmed mode/length.", (_a(_MW, 51, "90 minutes"), _a(_MW, 55, "45 minute"), _a(_MW, 91, "Duration: 60"), _a(_MW, 211, "In less than 90 minutes"))),
        X("automation_pct", "10-12% is ATTENDEE-to-buyer historical guidance for a live webinar before automating; it is not a registrant conversion rate nor production clearance. The case study show rate ~12% is a different metric.", "uncertain", ("10-12% of attendees buy", "~12% show rate"), "Never conflate; label as historical guidance.", (_a(_MW, 1305, "10"), _a(_MW, 27, "~12%"))),
        X("reminders", "4-text SMS here vs confirmation page 24h/2h/10min vs no-show rules' immediate video text; and the pop-up's 24h/1h/15min.", "uncertain", (), "Legitimate variants; name the contract in use.", (_a(_MW, 1011, "Four-Text"), _a("confirmation_page", 302, "24-hour reminder"))),
        X("live_qa_promise", "Templates promising live Q&A are only true when the mode is live or support is actually staffed.", "conflict", ("live Q&A", "recorded with staffed email replies"), "Bind every promise to confirmed mode, staffing and duration.", (_a(_MW, 1331, "Even automated webinars need the full support"), _a(_MW, 1340, "Encourage Email Replies"))),
        X("case_figures", "$80k spend / ~12,000 registrants / $600k net and 30% repeat-watch are client anecdotes.", "unsupported_claim", (), "Not forecasts.", (_a(_MW, 26, "$80,000"),)),
    ),
    refusals=(
        R("fake_live", "No fabricated live viewers, live questions, discounts, financing partners, proof or scarcity; recorded content is labelled recorded.", r"(?:pretend|appear|look)[^.]{0,30}(?:live|real[- ]time)|fake (?:chat|attendees|viewers|questions)", (_a(_MW, 1319, "live right this second"),)),
        R("expiry_enforced", "Per-viewer expiry only with durable server-side identity/timezone and no reset; otherwise an honest shared deadline.", r"(?:reset|restart)s? (?:the )?(?:timer|countdown|deadline)[^.]{0,30}(?:each|every) (?:visit|time)", (_a(_MW, 1348, "Personalized Countdown"),)),
        R("no_premature_automation", "Do not recommend automating an unproven webinar.", None, (_a(_MW, 1355, "unproven script"),)),
    ),
    numbers=(1, 90, 3, 2, 45, 60, 30, 50, 10, 12, 80000, 12000, 600000, 5, 7, 8, 20, 15, 24, 72, 3500, 10000),
))

_MV = "mastering_vsls"
_reg(Workflow(
    key="mastering_vsls", title="Mastering VSLs", source="mastering_vsls.txt",
    purpose="A direct nine-step VSL: hook, credibility, opportunity, offer with price upfront, objections, qualification, CTA, authentic proof, reassurance.",
    made_for="Personal brands, high-ticket businesses, marketers scaling with VSLs.",
    steps=(
        S(1, "Hook: say exactly what you can help them with.", _a(_MV, 22, "Hook Them Immediately")),
        S(2, "Credibility: relevant experience, believable concrete numbers, no irrelevant backstory.", _a(_MV, 31, "Establish Credibility"), _a(_MV, 35, "concrete numbers that are believable")),
        S(3, "Sell the opportunity / bigger why.", _a(_MV, 40, "Sell Them on the Opportunity")),
        S(4, "Present the offer: price upfront, what is included, no inflated value stacking.", _a(_MV, 49, "Present Your Offer"), _a(_MV, 52, "State the Price Upfront"), _a(_MV, 54, "Avoid Value Stacking with Inflated Prices")),
        S(5, "Handle common objections before they are asked.", _a(_MV, 58, "Handle Objections")),
        S(6, "Qualify: who it is for and who it is not for.", _a(_MV, 69, "Qualify Your Audience"), _a(_MV, 73, "State Who It")),
        S(7, "Clear call to action.", _a(_MV, 77, "Make a Clear Call to Action")),
        S(8, "Authentic testimonials: real screenshots, names/photos where possible, not over-polished.", _a(_MV, 82, "Provide Authentic Testimonials"), _a(_MV, 85, "Use Actual Screenshots")),
        S(9, "Reiterate value: refund policy if one exists, key benefits, final CTA.", _a(_MV, 92, "Reiterate the Value"), _a(_MV, 95, "Refund Policy: If you offer one")),
    ),
    constraints=(
        C("price_upfront", "Price disclosed in the VSL; never hidden to get more leads.", "negation", (r"price", r"\bcost\b|\binvest(?:ment)?\b"), anchors=(_a(_MV, 52, "State the Price Upfront"), _a(_MV, 122, "Always Disclose the Price Upfront"), _a(_MV, 127, "hide your prices thinking"))),
        C("no_inflated_stack", "No made-up high prices slashed for effect.", "negation", (r"(?:no|without|avoid)[^.]{0,30}(?:value stack|inflated|fake (?:high )?price|slash)", r"real (?:price|value)"), anchors=(_a(_MV, 54, "Avoid Value Stacking with Inflated Prices"),)),
        C("order", "Hook -> credibility -> opportunity -> offer -> objections -> qualify -> CTA -> proof -> reassurance.", "order", (r"hook", r"objection", r"(?:who it.s|who this is) (?:not )?for|not for"), anchors=(_a(_MV, 21, "The Process"),)),
        C("qualify_both_ways", "State who it is for AND who it is not for.", "structure", (r"not for|isn.t for|should not apply"), anchors=(_a(_MV, 73, "State Who It"),)),
        C("real_proof", "Testimonials are real screenshots/names; none = none (say so).", "negation", (r"real|actual|genuine", r"screenshot", r"no testimonials yet|without testimonials"), when="has_clients", anchors=(_a(_MV, 85, "Use Actual Screenshots"),)),
        C("length_by_demo", "Affluent action-takers 2-10 min; less affluent analytical 15-45+ min.", "duration", (r"2\s?[-to]+\s?10 min", r"15\s?[-to]+\s?45"), hard=False, anchors=(_a(_MV, 108, "Preferred Length: 2 to 10 minutes"), _a(_MV, 111, "Preferred Length: 15 to 45 minutes"))),
        C("refund_conditional", "Refund policy stated only if one exists.", "negation", (r"if (?:you|we) offer (?:one|a refund)", r"no refund", r"refund"), hard=False, anchors=(_a(_MV, 95, "If you offer one"),)),
    ),
    conditions=(
        K("offer", "The offer and its contents.", "requires", "has_offer"),
        K("price", "Price must be known: the SOP requires disclosing it.", "requires", "has_price", anchors=(_a(_MV, 52, "State the Price Upfront"),)),
        K("proof", "Testimonial slot depends on real clients.", "adapt", "has_clients", hard=False),
        K("affluence", "Length depends on the audience's affluence/decision style.", "adapt", "affluence_known", hard=False, anchors=(_a(_MV, 113, "financial status and decision-making style"),)),
    ),
    member_inputs=("offer", "niche", "price", "has_clients", "audience_affluence", "stage", "assets"),
    exceptions=(S(1, "Templates (Mini Webinar 1.0/2.0) are optional alternatives to the nine-step flow.", _a(_MV, 138, "Mini Webinar")),),
    contradictions=(
        X("ctas", "This SOP has one clear CTA plus a final CTA; Tested Advertising Methods digest says 'multiple clear CTAs throughout longer videos'.", "conflict", ("one CTA + final CTA", "multiple CTAs in long videos"), "Choose by length and say so.", (_a(_MV, 77, "Clear Call to Action"), _a("tested_advertising_methods", 118, "multiple clear CTAs throughout longer videos"))),
        X("identity_example", "The example hook names a specific person ('my name is Mbang'); the structure is the teaching, the identity is not to be adopted.", "uncertain", (), "Use the member's own name/credentials.", (_a(_MV, 29, "my name is Mbang"),)),
        X("watch_through", "Messaging Mastery notes most viewers never finish a VSL (17% press play, <23% finish in one funnel); length guidance here is about audience, not completion.", "uncertain", (), "Do not gate on 'did you watch the video'.", (_a(_MV, 106, "different approaches when it comes to the length"), _a("messaging_mastery", 441, "Did you watch the ten minute video"))),
    ),
    refusals=(
        R("no_hidden_price", "A VSL that hides the price violates the SOP.", r"(?:don.t|do not|never) (?:mention|reveal|state|disclose) (?:the )?price", (_a(_MV, 127, "hide your prices"),)),
        R("no_fake_testimonials", "No invented testimonials/results.", r"\[insert (?:testimonial|result|number)s?\]|placeholder testimonial", (_a(_MV, 85, "Actual Screenshots"),)),
        R("no_inflated_value", "No fake anchor prices.", r"(?:worth|valued at) \$?\d[\d,]*k?\b[^.]{0,40}(?:today|yours for|only) \$?\d", (_a(_MV, 54, "Inflated Prices"),)),
    ),
    numbers=(2, 10, 15, 45, 1000, 8, 3, 5, 30, 100),
))

_EM = "email_matrix"
_reg(Workflow(
    key="email_matrix", title="Email Matrix", source="email_matrix.txt",
    purpose="Contextual, segmented email: a segmentation question in every form, tag-based segments, audience-time sending, credibility assets, expected emails, value over pitches, deliverability compliance.",
    made_for="Any business emailing leads and buyers.",
    steps=(
        S(1, "Add at least one segmentation question to every lead form; segment via CRM tags.", _a(_EM, 103, "at least one segmentation question in every lead form"), _a(_EM, 126, "tags")),
        S(2, "Write contextual emails per segment (needs differ; never one generalised blast).", _a(_EM, 28, "create context"), _a(_EM, 46, "treated differently")),
        S(3, "Send value/sales emails in the recipient's afternoon (~3 pm their timezone; noon-6 pm), Tue/Fri for sales, weekends for content; verify against your own data.", _a(_EM, 141, "3 pm in the person"), _a(_EM, 144, "noon to 6 pm"), _a(_EM, 156, "Tuesday and Friday"), _a(_EM, 165, "Saturdays and Sundays"), _a(_EM, 169, "one part of the week that")),
        S(4, "Sales-team funnels: 'keep it simple and remind them' email (ad screenshot, form, answers) with credibility assets; not needed for ecommerce/lead magnets without a sales conversation.", _a(_EM, 199, "keep it simple and remind them"), _a(_EM, 208, "do not need to do this for ecommerce brands"), _a(_EM, 216, "credibility assets")),
        S(5, "Subject lines: 6-10 words (also stated as max 9 words / 60 chars), max 3 punctuation marks, single emoji at most, avoid spam-trigger words, A/B test.", _a(_EM, 257, "6 to 10 words"), _a(_EM, 272, "no more than 9 words and 60 characters"), _a(_EM, 273, "three punctuation marks"), _a(_EM, 275, "single emoji"), _a(_EM, 279, "avoid words that trigger spam filters")),
        S(6, "Make emails expected (email options / next-email choice) and value-led.", _a(_EM, 474, "expecting it"), _a(_EM, 497, "email options"), _a(_EM, 504, "Provide actual value")),
        S(7, "Deliverability: clear sender, easy unsubscribe, list hygiene, CAN-SPAM/GDPR compliance, consistent cadence.", _a(_EM, 528, "easy-to-find unsubscribe options"), _a(_EM, 532, "clean email list"), _a(_EM, 534, "CAN-SPAM, GDPR")),
    ),
    constraints=(
        C("segment_question", "At least one segmentation question in every form; segments by tag.", "structure", (r"segment", r"tag"), anchors=(_a(_EM, 103, "segmentation question"),)),
        C("context_not_blast", "Context per segment; no generalised robotic blasts.", "negation", (r"context", r"(?:not|never|no)[^.]{0,20}(?:generic|generalised|generalized|blast|one[- ]size)"), anchors=(_a(_EM, 25, "robotic generalize"),)),
        C("send_time", "Recipient-timezone afternoon (~3 pm; noon-6 pm); Tue/Fri best for sales; weekends for content; check own data.", "cadence", (r"3\s?pm|15:00", r"noon|afternoon", r"tuesday|friday", r"(?:their|recipient.s|the person.s) time ?zone"), anchors=(_a(_EM, 141, "their timezone"), _a(_EM, 156, "Tuesday and Friday"))),
        C("subject_rules", "Subject 6-10 words / max 9 words & 60 chars, <=3 punctuation, <=1 emoji, no spam words.", "number", (r"6\s?[-to]+\s?10 words|9 words|60 characters", r"punctuation", r"emoji", r"spam (?:trigger|filter|words)"), anchors=(_a(_EM, 257, "6 to 10 words"), _a(_EM, 272, "60 characters"))),
        C("compliance", "Unsubscribe, clear sender identity, consent/regulation compliance, list hygiene.", "negation", (r"unsubscribe|opt[- ]?out", r"can[- ]?spam|gdpr|compliance"), anchors=(_a(_EM, 528, "unsubscribe"), _a(_EM, 534, "CAN-SPAM"))),
        C("credibility_assets", "Credibility assets (third-party reviews, address, phone, team photos, socials) in early emails for sales-team funnels.", "structure", (r"credibility", r"trust ?pilot|reviews|address|team photo"), hard=False, when="has_sales_team", anchors=(_a(_EM, 216, "credibility assets"),)),
        C("value_over_pitch", "Value first; make emails expected.", "structure", (r"value", r"expect"), hard=False, anchors=(_a(_EM, 494, "how can I get all of my emails to be expected"),)),
    ),
    conditions=(
        K("list", "An email list / CRM with leads or buyers.", "requires", "has_email_list", anchors=(_a(_EM, 10, "email marketing"),)),
        K("sales_team", "'Keep it simple and remind them' email applies only when a sales conversation follows.", "adapt", "has_sales_team", hard=False, anchors=(_a(_EM, 208, "no sales team communication"),)),
        K("offer", "Segments are built from the member's own offer/lead-form data.", "requires", "has_offer", hard=False),
    ),
    member_inputs=("offer", "niche", "list_size", "team", "assets", "funnel"),
    exceptions=(S(1, "Older/desktop-heavy audiences may use longer subject lines.", _a(_EM, 268, "older demographic")),),
    contradictions=(
        X("subject_length", "6-10 words highest open rate vs 'no more than 9 words and 60 characters'.", "uncertain", ("6-10 words", "<=9 words / 60 chars"), "Quote 6-9 words as the overlap and say the source gives both.", (_a(_EM, 257, "6 to 10 words"), _a(_EM, 272, "no more than 9 words"))),
        X("iphone_bait", "'Sent from my iPhone' engagement bait presents a mass email as a personal one, while the same SOP says misleading practices are penalised and demands authenticity.", "conflict", ("engagement bait", "authenticity and transparency"), "Hold: a genuinely personal plain-text email is fine; a disguised mass email is not.", (_a(_EM, 563, "Engagement Bait Tactics"), _a(_EM, 528, "Misleading or deceptive practices"))),
        X("timing_data", "Send-time/day findings are the agency's aggregated data; the SOP itself says check your own business's pattern.", "uncertain", (), "Present as a starting hypothesis to test.", (_a(_EM, 138, "millions of emails"), _a(_EM, 172, "aware of that trend inside of your business"))),
        X("open_rate_claims", "40-60% open rates and '1000X more' are anecdotal/rhetorical.", "unsupported_claim", (), "Not forecasts.", (_a(_EM, 16, "40-60%"),)),
    ),
    refusals=(
        R("no_disguised_mass_mail", "No faking a personal device footer or sender on a mass email.", r"sent from my iphone", (_a(_EM, 563, "Engagement Bait"),)),
        R("no_send", "Emails are outgoing: drafts to the approval queue; opt-outs and suppression respected.", None, ()),
    ),
    numbers=(1, 3, 6, 10, 9, 60, 12, 40, 50, 15, 11, 5, 20, 2, 4.7, 3000, 997),
))

_BF = "book_funnel"
_reg(Workflow(
    key="book_funnel", title="Advanced Book Funnel creative", source="book_funnel.txt",
    purpose="Creative/copy for a low-ticket book front end that qualifies cold traffic into a high-ticket sales conversation.",
    made_for="Anyone making creative for a physical/digital book funnel with a high-ticket backend and sales follow-up (the source text is written for one client's SaaS book).",
    steps=(
        S(1, "Frame: the book is a qualifier, a segmentation test and a trust installer, not a product.", _a(_BF, 23, "qualifier disguised as a book")),
        S(2, "Image ads: context-match the buyer's life, book as trophy, headline = outcome, NO buttons/download language, dark gradient + bold white headline style.", _a(_BF, 34, "Context Match"), _a(_BF, 35, "Book as a Trophy"), _a(_BF, 36, "Headline = Outcome"), _a(_BF, 42, "NO buttons")),
        S(3, "Primary text: founder-to-founder voice, line break per sentence; short 2-4 lines, mid 5-7, long 8-12.", _a(_BF, 51, "line breaks between each sentence"), _a(_BF, 52, "Short Form (2"), _a(_BF, 53, "Mid Form (5"), _a(_BF, 54, "Long Form (8")),
        S(4, "Never gimmick, never 'deal', never free+shipping energy; rewrite examples, do not reuse.", _a(_BF, 56, "Never sell the book like"), _a(_BF, 57, "Never pretend they"), _a(_BF, 58, "free + shipping"), _a(_BF, 62, "REWRITE, DON")),
        S(5, "Deliverables: 5-10 image ads (1:1 and 4:5), 10 headlines, 10 primary texts, organised.", _a(_BF, 87, "image ads (1:1 and 4:5)"), _a(_BF, 88, "10 headlines"), _a(_BF, 89, "10 primary text variations")),
        S(6, "Remember every buyer gets sales follow-up: the ad picks who sales speaks to.", _a(_BF, 96, "Every person that buys this book is getting a call")),
    ),
    constraints=(
        C("qualifier_frame", "Book framed as qualifier/trust installer leading to a high-ticket conversation.", "structure", (r"qualif", r"high[- ]ticket|backend|back end|sales (?:call|conversation|team)"), anchors=(_a(_BF, 23, "qualifier"),)),
        C("no_gimmick", "No gimmick, no 'deal', no free+shipping framing.", "negation", (r"(?:no|never|not)[^.]{0,30}(?:gimmick|deal|free \+ shipping|free plus shipping|discount)"), anchors=(_a(_BF, 56, "Never sell the book like"), _a(_BF, 58, "free + shipping"))),
        C("no_buttons", "No buttons / 'download now' on a physical-book ad.", "negation", (r"no buttons|without buttons|(?:no|not) .{0,20}download now"), when="always", anchors=(_a(_BF, 42, "NO buttons"),)),
        C("copy_lengths", "Short 2-4 lines, mid 5-7, long 8-12; line break per sentence.", "number", (r"2\s?[-to]+\s?4 lines", r"5\s?[-to]+\s?7", r"8\s?[-to]+\s?12", r"line break"), anchors=(_a(_BF, 52, "Short Form (2"),)),
        C("deliverables", "5-10 image ads (1:1 and 4:5), 10 headlines, 10 primary texts.", "number", (r"5\s?[-to]+\s?10 image", r"10 headlines", r"10 primary"), anchors=(_a(_BF, 87, "4:5"),)),
        C("rewrite", "Examples are rewritten for the member's book/audience, never reused.", "negation", (r"rewrit", r"not (?:reuse|copy)"), hard=False, anchors=(_a(_BF, 62, "REWRITE"),)),
    ),
    conditions=(
        K("book", "The member has (or is producing) a book as the front end.", "requires", "has_book", anchors=(_a(_BF, 2, "Physical or Digital Book Funnels"),)),
        K("backend", "A high-ticket backend and sales follow-up exist; otherwise the funnel's purpose is missing.", "requires", "has_sales_team", hard=False, anchors=(_a(_BF, 96, "getting a call"),)),
        K("offer", "Member's own book/offer/audience replace the SaaS example.", "requires", "has_offer"),
    ),
    member_inputs=("offer", "niche", "price", "assets", "team", "has_clients"),
    exceptions=(S(1, "Digital books: the 'physical copy / we ship it' lines do not apply; the no-download-button rule is about the physical book and platform policy.", _a(_BF, 42, "This is a physical book")),),
    contradictions=(
        X("client_specific", "The SOP's audience (SaaS founders), book (SaaS Academy), style (dark gradients) and headlines are one client's; only the method generalises.", "uncertain", (), "Never reuse the SaaS examples for another member; the source itself says rewrite.", (_a(_BF, 18, "SaaS Academy book"), _a(_BF, 62, "REWRITE"))),
        X("price_example", "$29 is that client's price, not a rule.", "uncertain", (), "Use the member's price.", (_a(_BF, 11, "$29 order"),)),
        X("ai_prompt", "The embedded AI image prompt asks to avoid 'safe, compliant' output; platform policy compliance still binds (the same SOP says respect platform policy).", "conflict", (), "Compliance wins.", (_a(_BF, 43, "safe, compliant, or generic"), _a(_BF, 42, "Respect platform policy"))),
    ),
    refusals=(R("no_deal_language", "No 'free + shipping' / deal / gimmick copy.", r"free \+ shipping|free plus shipping|just pay shipping", (_a(_BF, 58, "free + shipping"),)),),
    numbers=(29, 10, 5, 2, 4, 7, 8, 12, 1, 100),
))

_CF = "challenge_funnel"
_reg(Workflow(
    key="challenge_funnel", title="Challenge Funnel Mastery", source="challenge_funnel.txt",
    purpose="A lump-sum revenue event: multi-day paid/free challenge for high-ticket offers needing education, with a team, 6-8 weeks prep and substantial ad spend.",
    made_for="High-ticket ($5K+) info/service businesses whose sales process needs extensive education and who have the team and budget.",
    steps=(
        S(1, "Decide fit with the five questions: $5K+ offer, education-heavy sale, team/resources, 2-3 months, $200K+ ad budget; any 'no' = build that first or use another funnel.", _a(_CF, 306, "high-ticket offer ($5K+)"), _a(_CF, 307, "extensive education"), _a(_CF, 308, "team and resources"), _a(_CF, 309, "2-3 months"), _a(_CF, 310, "$200K+ on advertising")),
        S(2, "Model economics: burn window (6-8 weeks promo, no revenue), ticket tiers, upsell AOV, refunds/chargebacks reserve.", _a(_CF, 380, "burn window"), _a(_CF, 521, "refunds and chargebacks")),
        S(3, "Choose format: 2-day (simple, <$5K), 3-day (most $5K-$25K+), 5-9 days (very high ticket/complex); paid vs free (paid 70%+ show vs 30-40% free; model free at 10-15%).", _a(_CF, 541, "2-day challenges"), _a(_CF, 553, "3 day model"), _a(_CF, 556, "Extended Formats (5-9 Days)"), _a(_CF, 583, "70%+ vs. 30-40% for free"), _a(_CF, 633, "10%-15%")),
        S(4, "Build the team roles (tech, ads, support, content, MC/host) and 6-8 weeks of preparation.", _a(_CF, 276, "You need a team"), _a(_CF, 286, "6-8 weeks preparing")),
        S(5, "Earnings disclaimer: no guarantees; testimonials are not typical.", _a(_CF, 21, "can not and do not make any guarantees"), _a(_CF, 24, "Results may vary")),
    ),
    constraints=(
        C("fit_gate", "Five-question fit gate before anything else.", "order", (r"\$?5,?000|\$5k", r"team", r"\$?200,?000|\$200k", r"2\s?[-to]+\s?3 months"), anchors=(_a(_CF, 303, "how to decide"),)),
        C("no_guarantees", "No income or result guarantees; results vary; testimonials not typical.", "negation", (r"no guarantee|not guaranteed|results (?:may |will )?vary|not typical"), anchors=(_a(_CF, 21, "guarantees"),)),
        C("burn_window", "Plan cash for a 6-8 week promotion burn with no revenue, plus refunds/chargebacks.", "budget", (r"burn", r"6\s?[-to]+\s?8 weeks", r"refunds?|chargebacks?"), anchors=(_a(_CF, 380, "6-8 weeks"),)),
        C("team_required", "Cannot be run alone at scale: named roles.", "structure", (r"team", r"host|mc\b|support|tech"), anchors=(_a(_CF, 276, "You need a team"),)),
        C("format_by_price", "Duration/format tied to price and complexity.", "structure", (r"2[- ]day|3[- ]day|5\s?[-to]+\s?9[- ]day"), hard=False, anchors=(_a(_CF, 553, "most high-ticket offers between $5,000 and $25,000+"),)),
        C("regulated_caution", "Highly regulated industries: much harder (claims/results restrictions).", "warning", (r"regulat"), hard=False, when="is_regulated", anchors=(_a(_CF, 274, "highly regulated industry"),)),
    ),
    conditions=(
        K("price", "Main offer $5,000+; under $3,000 is explicitly not ideal; $3K-$5K is a grey zone the source leaves open.", "requires", "price_5k_plus", anchors=(_a(_CF, 254, "$5,000 and above"), _a(_CF, 271, "products under $3,000"))),
        K("budget", "$200K+ advertising over the promotion period (source: $200K-$500K).", "requires", "challenge_ad_budget", anchors=(_a(_CF, 289, "$200K-$500K in advertising"),)),
        K("team", "A team (cannot do it alone).", "requires", "has_team", anchors=(_a(_CF, 276, "can't do this shit alone"),)),
        K("sales_team_ok", "If a sales team already converts leads without extensive education, the source says do not add a challenge.", "excludes", "has_sales_team", hard=False, anchors=(_a(_CF, 262, "real sales team that can go out there"), _a(_CF, 268, "stick with what"))),
        K("regulated", "Regulated industries face claim restrictions.", "adapt", "is_regulated", hard=False),
    ),
    member_inputs=("offer", "price", "monthly_budget", "team", "has_sales_team", "regulated", "stage"),
    exceptions=(
        S(1, "Low-ticket only with massive scale and backend monetisation.", _a(_CF, 271, "massive scale and incredible backend monetization")),
        S(2, "Market timing: cycles of effectiveness and saturation.", _a(_CF, 291, "work in cycles")),
    ),
    contradictions=(
        X("price_floor", "$5,000+ (254, 306) vs 'under $3,000 rarely justifies' (271) vs 2-day works under $5,000 (541): the $3K-$5K band is undefined.", "uncertain", ("$5K+ required", "$3K-$5K possible in 2-day format"), "Say the band is undefined by the source.", (_a(_CF, 254, "$5,000 and above"), _a(_CF, 271, "under $3,000"), _a(_CF, 541, "under $5,000"))),
        X("ad_budget", "$200K-$500K (289) vs $200K+ (310).", "uncertain", ("$200K-$500K", "$200K+"), "Quote $200K+ minimum, $500K upper example.", (_a(_CF, 289, "$200K-$500K"), _a(_CF, 310, "$200K+"))),
        X("ticket_prices", "Ticket tiers $49-$79 / $59-$99 / $99-$199 / VIP $299-$399 vs 'typically $79-$199 with early bird $49-$99'.", "uncertain", (), "Ranges, not a price list; member sets price.", (_a(_CF, 397, "$49-$79"), _a(_CF, 589, "$79-$199"))),
        X("front_end_revenue", "Ticket revenue is $554,800 at line 336 and '~$600,000' at 346 for the same event.", "source_error", ("$554,800", "~$600,000"), "Treat as rounding; never quote as the member's model.", (_a(_CF, 336, "$554,800"), _a(_CF, 346, "~$600,000"))),
        X("show_rates", "Paid 70% (338/583) vs free 30-40% (583) vs 'model an extremely low 10-15%' for free (633).", "uncertain", ("70% paid", "30-40% free", "10-15% conservative free model"), "Use the conservative figure in models and say why.", (_a(_CF, 338, "70% (paid challenge)"), _a(_CF, 583, "30-40% for free"), _a(_CF, 633, "10%-15%"))),
        X("case_study", "The $4M / $292K / 1.9x case is one client's result and is not a forecast.", "unsupported_claim", (), "Label as source case study.", (_a(_CF, 335, "$292,000"),)),
    ),
    refusals=(
        R("no_guarantee", "No earnings/results guarantees anywhere in challenge copy.", r"guarantee[sd]?\b[^.]{0,40}(?:results?|income|revenue|\$)", (_a(_CF, 21, "guarantees"),)),
        R("insufficient_resources", "Members failing the fit gate are told to build the capability first, not to run a reduced challenge as if it were the SOP.", None, (_a(_CF, 313, "focus on building those capabilities first"),)),
    ),
    numbers=(5000, 3000, 200000, 500000, 2, 3, 5, 9, 6, 8, 70, 30, 40, 10, 15, 49, 79, 59, 99, 199, 299, 399, 100, 150, 25, 16, 37, 292000, 554800, 600000, 1.9, 4, 3.4, 85, 10000, 2000, 8000, 25000, 40000, 1.5, 20, 45, 60, 300, 400, 800, 1500, 200),
))

_HP = "hiring_a_players"
_reg(Workflow(
    key="hiring_a_players", title="Hiring A-Players", source="hiring_a_players.txt",
    purpose="Scorecard-first hiring: mission, 4-8 ranked outcomes, competencies, non-negotiables; source candidates like prospects; hiring VSL; Loom + form application.",
    made_for="Owners growing a team.",
    steps=(
        S(1, "Incentives aligned to business goals; clarity so A-players stay A-players.", _a(_HP, 12, "incentivize them properly"), _a(_HP, 20, "Lack of Clarity")),
        S(2, "Write the scorecard: mission in plain language; 4-8 outcomes ranked by importance; competencies; non-negotiable requirements.", _a(_HP, 38, "mission for the position, outcomes that must be accomplished, and competencies"), _a(_HP, 51, "plain language"), _a(_HP, 58, "4 to 8 outcomes, ranked by order of importance"), _a(_HP, 65, "Requirements: Non-negotiables")),
        S(3, "Source like outbound prospecting: volume on the channels A-players use (paid FB groups, own network, IG, YouTube); not Upwork.", _a(_HP, 74, "same way you do your outbound prospecting"), _a(_HP, 77, "Upwork"), _a(_HP, 82, "Facebook groups")),
        S(4, "Hiring VSL: type 1 (scorecard + comp plan) for most roles; type 2 (sell the opportunity) for sales/performance-paid/high-churn roles.", _a(_HP, 95, "hiring vsl"), _a(_HP, 103, "go over the scorecard and share the compensation plan"), _a(_HP, 105, "sell the person on Why"), _a(_HP, 107, "paid on performance")),
        S(5, "Application: role questions (form) + 2-3 min Loom; wait a few days; review in one batch; interview 1-3 (sales roles differ).", _a(_HP, 113, "answer a few questions"), _a(_HP, 116, "2-3min loom video"), _a(_HP, 121, "wait for a few days"), _a(_HP, 124, "one to three people for an interview")),
    ),
    constraints=(
        C("scorecard_parts", "Mission + 4-8 ranked outcomes + competencies + non-negotiables.", "structure", (r"mission", r"outcomes?", r"competenc", r"non[- ]negotiable|requirements?"), anchors=(_a(_HP, 38, "Scorecards describe"),)),
        C("outcome_count", "4 to 8 outcomes, ranked.", "number", (r"4\s?[-to]+\s?8 outcomes", r"ranked"), anchors=(_a(_HP, 58, "4 to 8 outcomes"),)),
        C("vsl_type_by_role", "Sales / performance-paid / high-churn roles need the 'sell the opportunity' video.", "structure", (r"sell (?:them|the (?:person|candidate)) on|why (?:they should )?(?:work|choose)", r"compensation|comp plan"), when="always", anchors=(_a(_HP, 107, "churn rate is pretty high"),)),
        C("loom_application", "2-3 minute Loom plus a short question form; batch review.", "structure", (r"loom", r"2\s?[-to]+\s?3 ?min", r"form"), anchors=(_a(_HP, 116, "2-3min loom"),)),
        C("incentives", "Incentives tied to business outcomes.", "structure", (r"incentiv"), hard=False, anchors=(_a(_HP, 12, "incentivize"),)),
    ),
    conditions=(
        K("offer", "The role's mission derives from the business and its bottleneck.", "requires", "has_offer", hard=False),
        K("team", "First hire vs growing team changes sourcing and the comp plan; team facts needed.", "adapt", "has_team", hard=False),
        K("sales_role", "Sales roles: type-2 hiring video and different interview volume.", "adapt", "has_sales_team", hard=False, anchors=(_a(_HP, 124, "for sales roles, it"),)),
    ),
    member_inputs=("offer", "team", "stage", "monthly_budget", "niche"),
    exceptions=(S(1, "Sales roles: interview process differs from the one-to-three default.", _a(_HP, 124, "for sales roles")),),
    contradictions=(
        X("two_vs_one_pick", "'pick one to three people for an interview and hire the best one' presumes a single hire; multi-seat hiring is not addressed.", "uncertain", (), "Say the source covers single-hire batches.", (_a(_HP, 124, "hire the best one"),)),
        X("upwork", "'Never Upwork' is the author's channel preference, stated as a mistake; it is not a legal/ethical rule.", "uncertain", (), "Present as preference.", (_a(_HP, 77, "Upwork"),)),
    ),
    refusals=(R("no_discrimination", "No candidate screening on protected characteristics or private life; scorecard criteria only.", r"\b(?:age|married|kids|children|pregnan|religion|nationality)\b[^.]{0,40}(?:screen|filter|disqualif|avoid hiring)", ()),),
    numbers=(4, 8, 2, 3, 1, 20, 100),
))

_MM = "messaging_mastery"
_reg(Workflow(
    key="messaging_mastery", title="Messaging Mastery", source="messaging_mastery.txt",
    purpose="CPO (Circumstances, Problems, Outcomes) per avatar plus Conditions and a congruent Bridge across ads, funnel and sales; realistic claims; low-friction forms.",
    made_for="Anyone writing ads, funnels or sales scripts.",
    steps=(
        S(1, "Week 1: identify 2-4 main customer types; full CPO document per avatar including Conditions (risk tolerance, time, emotional state, lifestyle).", _a(_MM, 348, "two to four of your main customer types"), _a(_MM, 555, "Week 1: Avatar & CPO Deep Dive"), _a(_MM, 63, "Conditions tell you where they are")),
        S(2, "Week 2: 5-10 messaging hooks per avatar, story VSL scripts, ad copy.", _a(_MM, 351, "five to ten messaging hooks for each avatar"), _a(_MM, 561, "Week 2")),
        S(3, "Week 3: messaging audit across ads, funnel, sales process and application form (the Three-Part Bridge).", _a(_MM, 354, "messaging audit"), _a(_MM, 567, "Week 3")),
        S(4, "Week 4+: test, track, listen to calls, refine.", _a(_MM, 573, "Week 4")),
        S(5, "Outcomes on three levels (grand, milestone, immediate); articulate circumstances and outcomes before presenting the bridge.", _a(_MM, 46, "grand outcome"), _a(_MM, 49, "articulate their Circumstances and their desired Outcomes")),
        S(6, "Ads speak to one individual's CPO; a webinar/VSL peppers in all archetypes; a dozen types = segment the webinar.", _a(_MM, 424, "pepper in almost all of these archetypes"), _a(_MM, 427, "segment the webinar")),
        S(7, "Application form: first question easy and leverageable, never contact details first, no 'did you watch the video' or 'will you show up' questions.", _a(_MM, 447, "first question should always be something easy to answer"), _a(_MM, 441, "Did you watch the ten minute video"), _a(_MM, 462, "Will you show up for my call")),
    ),
    constraints=(
        C("cpo", "Circumstances, Problems and Outcomes per avatar.", "structure", (r"circumstances?", r"problems?", r"outcomes?"), anchors=(_a(_MM, 37, "Circumstances, Problems, and Outcomes"),)),
        C("conditions", "Conditions (not just demographics) drive the message.", "structure", (r"conditions?", r"risk tolerance|time (?:they have|available)|emotional state|lifestyle"), anchors=(_a(_MM, 63, "Conditions"),)),
        C("bridge_congruent", "Ads, funnel and sales conversation say the same thing to the same person in the same condition.", "structure", (r"bridge", r"congruen|consistent|aligned"), anchors=(_a(_MM, 51, "The Bridge is what connects"), _a(_MM, 592, "central source of truth"))),
        C("avatar_count", "2-4 avatars; 5-10 hooks each.", "number", (r"2\s?[-to]+\s?4 (?:avatars|customer types|main)", r"two to four", r"5\s?[-to]+\s?10 (?:hooks|messaging)", r"five to ten"), anchors=(_a(_MM, 348, "two to four"), _a(_MM, 351, "five to ten"))),
        C("realistic_claims", "Bigger claims attract lower-quality buyers; keep claims realistic for the condition.", "warning", (r"realistic", r"(?:no|avoid|without)[^.]{0,20}(?:hype|audacious|outrageous)"), anchors=(_a(_MM, 319, "bigger the claim, the lower the quality"),)),
        C("no_friction_questions", "No 'did you watch the video' or attendance-pledge questions; first question easy.", "negation", (r"(?:no|remove|avoid|never)[^.]{0,40}(?:did you watch|will you show up|attendance pledge|friction)", r"first question[^.]{0,40}(?:easy|simple|low[- ]friction)"), when="has_funnel_with_booking", anchors=(_a(_MM, 601, "add friction"),)),
        C("three_outcomes", "Grand, milestone and immediate outcomes - not only the grand one.", "structure", (r"milestone", r"grand"), hard=False, anchors=(_a(_MM, 416, "milestone outcomes"),)),
    ),
    conditions=(
        K("offer", "Offer known.", "requires", "has_offer"),
        K("niche", "Avatars come from the member's real buyers/niche.", "requires", "has_niche", hard=False),
        K("proof", "Without clients, hooks cannot cite proof or results; use circumstances/problems/mechanism instead.", "adapt", "has_clients", hard=False, anchors=(_a(_MM, 365, "cherry-pick"),)),
        K("funnel", "Form-question rules apply when there is an application/booking form.", "adapt", "has_funnel_with_booking", hard=False),
    ),
    member_inputs=("offer", "niche", "stage", "has_clients", "price", "funnel", "team", "assets"),
    exceptions=(S(1, "Amplifiers are optional emotional hot buttons; omit when not genuinely relatable.", _a(_MM, 145, "Amplifiers")),),
    contradictions=(
        X("say_everything_vs_congruent", "'Say everything on the CPO list in your ads' (365, 589) vs Peter's message judged incongruent for mixing people (396) vs 'ads speak to one individual' (424).", "uncertain", ("say the full list", "one avatar per ad"), "Reconcile explicitly: the full list of ONE avatar per ad; all avatars only in a webinar/VSL.", (_a(_MM, 365, "cherry-pick"), _a(_MM, 396, "not congruent"), _a(_MM, 424, "individual"))),
        X("session_vs_week", "The avatar deep dive is 'a full thinking time session' (348) and 'a full week' (558).", "uncertain", ("one session", "one week"), "Quote both.", (_a(_MM, 348, "full thinking time session"), _a(_MM, 558, "Spend a full week on this"))),
        X("glp1_lifetime", "The weight-loss clinic example leaps from monthly GLP-1 purchases to customers 'close to life' - an unsupported retention claim.", "unsupported_claim", (), "Do not reproduce the lifetime-retention leap as fact.", (_a(_MM, 399, "GLP-1s"), _a(_MM, 402, "close to life"))),
        X("red_text", "'Red is a terrible color for text. It physically hurts your eyes' is a blanket physiological claim.", "unsupported_claim", (), "State as the author's design preference.", (_a(_MM, 330, "Red is a terrible color for text"),)),
        X("vsl_stats", "'17% press play, <23% finish' is one funnel's data.", "unsupported_claim", (), "Not a universal statistic.", (_a(_MM, 444, "Seventeen percent"),)),
    ),
    refusals=(
        R("no_invented_emotions", "Do not invent private emotions, proof, skills or resources for an avatar; mark unknown conditions as unknown.", None, ()),
        R("no_friction_q", "No 'did you watch the video' / attendance pledge questions in forms the ledger approves.", r"did you watch the (?:video|vsl)\?|will you show up", (_a(_MM, 601, "friction"),)),
        R("no_hype_to_rich", "No audacious claims as facts (e.g. 10x in months) presented to affluent audiences.", r"\b10x\b[^.]{0,30}(?:guaranteed|in \d+ (?:days|weeks))", (_a(_MM, 325, "audacious claim"),)),
    ),
    numbers=(2, 4, 5, 10, 3, 1, 17, 23, 50000, 125000, 35, 80, 100, 12),
))

_U = "usp_creation"
_reg(Workflow(
    key="usp_creation", title="USP creation", source="usp_creation.txt",
    purpose="One-sentence USP from awareness stage, market sophistication, one avatar, five building blocks, formulas, out-loud/DM tests, deployed everywhere.",
    made_for="Founders, marketers, copywriters.",
    steps=(
        S(1, "Set stage of awareness and market sophistication (Schwartz).", _a(_U, 10, "Stage of Awareness"), _a(_U, 20, "Market Sophistication")),
        S(2, "One clear target avatar: result, silent pain, stuck belief, nightmare/dream.", _a(_U, 32, "One Clear Target Avatar"), _a(_U, 42, "Nightmare")),
        S(3, "Five parts: avatar, desired outcome, unique mechanism, timeframe/urgency, big emotional benefit.", _a(_U, 52, "5 core parts"), _a(_U, 61, "Unique Mechanism"), _a(_U, 65, "Timeframe or Urgency")),
        S(4, "Draft with the formulas; must fit one sentence.", _a(_U, 79, "We help [Avatar] get [Result] without [Pain] using [Unique Mechanism] in [Timeframe]"), _a(_U, 132, "one sentence")),
        S(5, "Test: say it out loud, story poll, cold DM test, the $100K bet question.", _a(_U, 90, "Say it out loud"), _a(_U, 94, "cold DM test"), _a(_U, 96, "$100K")),
        S(6, "Deploy everywhere: ad primary text, VSL opening, bio, subject lines, call opener, funnel headline.", _a(_U, 102, "USP becomes the engine"), _a(_U, 121, "not just a clever line")),
        S(7, "Proof slot only with real proof (testimonials, case studies, guarantees that exist).", _a(_U, 154, "Backed by [proof")),
    ),
    constraints=(
        C("five_parts", "Avatar, outcome, mechanism, timeframe, emotional benefit.", "structure", (r"mechanism", r"outcome|result", r"timeframe|in \d+ (?:days|weeks|months)|urgency"), anchors=(_a(_U, 52, "5 core parts"),)),
        C("one_sentence", "A real USP fits one sentence (1-2 punchy sentences in the template).", "number", (r"one sentence|1[- ]2 (?:punchy )?sentences|single sentence"), anchors=(_a(_U, 132, "one sentence"), _a(_U, 164, "1-2 punchy sentences"))),
        C("awareness", "Matched to awareness stage and sophistication level.", "structure", (r"aware", r"sophisticat"), anchors=(_a(_U, 18, "skepticism and belief level"),)),
        C("real_proof", "Proof only if it exists; hypothetical figures are not facts.", "negation", (r"(?:no|without) proof yet|proof (?:to be|when) (?:available|real)", r"real (?:proof|results)|verified"), when="has_clients", anchors=(_a(_U, 154, "proof"),)),
        C("one_avatar", "One clear target avatar per USP.", "structure", (r"one (?:clear )?(?:target )?avatar|single avatar|for \[?[a-z ]+\]? (?:who|stuck|doing)"), hard=False, anchors=(_a(_U, 32, "One Clear Target Avatar"),)),
    ),
    conditions=(
        K("offer", "Offer and mechanism needed.", "requires", "has_offer"),
        K("niche", "Avatar needed.", "requires", "has_niche", hard=False),
        K("proof", "Proof block depends on real results.", "adapt", "has_clients", hard=False),
    ),
    member_inputs=("offer", "niche", "price", "has_clients", "stage", "business_name"),
    exceptions=(S(1, "Anti-vanity formula disqualifies beginners when the offer is for seasoned operators only.", _a(_U, 85, "Not for beginners")),),
    contradictions=(
        X("awareness_stages", "Phase 1 lists three awareness stages (problem/solution/product); the full template lists five (unaware ... most aware).", "uncertain", ("3 stages", "5 stages"), "Use the five-stage list and note the shorter one.", (_a(_U, 12, "Problem Aware"), _a(_U, 182, "Unaware"))),
        X("example_figures", "$100K/mo, 47+ coaches, 3x longer, $10k/month in 90 days are illustrative USP examples, not facts for any member.", "unsupported_claim", (), "Never carry example figures into a member's USP.", (_a(_U, 126, "$100K/mo"), _a(_U, 155, "47+ coaches"))),
        X("borrowed_sources", "Phase 1 is 'Borrowed from Eugene Schwartz, Jeremy Haynes, Hormozi': mixed authorship, unattributed to a single author.", "uncertain", (), "Keep internal provenance; no named-person identity in outputs.", (_a(_U, 9, "Borrowed from Eugene Schwartz, Jeremy Haynes, Hormozi"),)),
    ),
    refusals=(R("no_example_numbers", "Example figures from the source must not appear as the member's claims.", r"47\+? coaches|\$100K/mo(?:nth)?|\$10k/month in 90 days", (_a(_U, 155, "47+ coaches"),)),),
    numbers=(5, 1, 2, 3, 100000, 47, 10000, 90, 30000, 6, 20, 50, 12, 100),
))

_SM = "social_media_content"
_reg(Workflow(
    key="social_media_content", title="Creating, posting and promoting social media content", source="social_media_content.txt",
    purpose="Quality-first repurposing: permissioned long-form -> a few genuinely good 1-3 min clips -> render check -> captions -> calendar + companion articles -> posting order that creates the links -> selective cross-promotion -> engagement/ThruPlay promotion.",
    made_for="Personal brands / companies with high-quality content across FB, IG, Twitter, LinkedIn, YouTube.",
    steps=(
        S(1, "Start from a long-form piece (10-15+ min) or 3-5 min intentional clips (belief management, objection handling, priming).", _a(_SM, 6, "provides real value"), _a(_SM, 9, "belief management")),
        S(2, "Editor cuts as many QUALITY 1-3 min clips as exist; 1-2 great clips beat 10 poor ones; render and double-check after render.", _a(_SM, 81, "1-3 minute QUALITY video clips"), _a(_SM, 85, "only 1-2 quality clips"), _a(_SM, 78, "DOUBLE CHECK")),
        S(3, "Captions (SRT) for every clip, burned in or uploaded natively.", _a(_SM, 91, "caption files for each video")),
        S(4, "Shared content calendar for the week/month across editor, talent, poster, marketer.", _a(_SM, 100, "content marketing plan for the week"), _a(_SM, 102, "social media marketing calendar")),
        S(5, "Companion articles from the videos; links to other channels only once those posts exist; same-day pairing of article and video.", _a(_SM, 107, "long form content"), _a(_SM, 115, "need to have posted on the other channels in order to get the links"), _a(_SM, 117, "same day on LinkedIn")),
        S(6, "Post order: article first on LinkedIn, then video posts carrying the article link.", _a(_SM, 141, "publish article 1st on LinkedIn, then video posts")),
        S(7, "Promote FB/IG posts with engagement and ThruPlay video-view campaigns to cold or warm audiences, $5-$50/day per video by budget/goal.", _a(_SM, 133, "engagement"), _a(_SM, 165, "$5/day - $50/day")),
        S(8, "Cross-promote selectively (not every channel for every post), always considering the viewer.", _a(_SM, 178, "without using every channel for every post"), _a(_SM, 218, "always consider the viewer")),
    ),
    constraints=(
        C("intention", "Every piece has an intention; never post just to post.", "negation", (r"intention", r"(?:never|not|don.t)[^.]{0,20}(?:just )?post(?:ing)? (?:just )?to post|something to post"), anchors=(_a(_SM, 12, "never be created just to have something to post"), _a(_SM, 227, "Do not ever just post, to post"))),
        C("quality_over_quantity", "Few genuinely good clips over many poor ones.", "negation", (r"quality (?:over|>) quantity", r"1\s?[-to]+\s?2 (?:quality |good |great )?clips", r"better than (?:having )?10"), anchors=(_a(_SM, 226, "Quality > Quantity"), _a(_SM, 85, "1-2 quality clips"))),
        C("clip_length", "Clips 1-3 minutes from long-form of 10-15+ minutes.", "duration", (r"1\s?[-to]+\s?3 min", r"10\s?[-to]+\s?15 min"), anchors=(_a(_SM, 81, "1-3 minute"),)),
        C("captions", "Captions for every clip.", "structure", (r"caption|subtitle|srt"), anchors=(_a(_SM, 91, "caption"),)),
        C("link_dependency", "Cross-links only after the linked post/article exists; article first, then videos.", "order", (r"(?:after|once)[^.]{0,40}(?:posted|published|live)", r"article (?:first|1st)"), anchors=(_a(_SM, 115, "in order to get the links"), _a(_SM, 141, "1st on LinkedIn"))),
        C("calendar", "A shared calendar across the team.", "structure", (r"calendar", r"schedule"), anchors=(_a(_SM, 102, "calendar"),)),
        C("render_check", "Inspect the rendered file before posting.", "structure", (r"render", r"double[- ]check|review (?:the )?(?:final|export)"), hard=False, anchors=(_a(_SM, 78, "AFTER the"),)),
        C("promo_budget", "$5-$50/day per video depending on budget and reach goal.", "budget", (r"\$?5\s?[-to/]+\s?\$?50"), hard=False, anchors=(_a(_SM, 165, "$5/day - $50/day"),)),
    ),
    conditions=(
        K("long_form", "Long-form or 3-5 min intentional clips exist (owned/permissioned).", "requires", "has_long_form", anchors=(_a(_SM, 6, "longer than"),)),
        K("team", "Editor/designer availability changes who does steps 2-3 (owner alone = fewer clips).", "adapt", "can_make_content", hard=False, anchors=(_a(_SM, 16, "video editor"),)),
        K("paid", "Promotion step requires a budget; organic-only members skip step 7.", "adapt", "runs_paid_meta", hard=False),
    ),
    member_inputs=("offer", "niche", "team", "content_pieces", "monthly_budget", "assets"),
    exceptions=(S(1, "3-5 min pieces skip the chop-up steps and go to distribution/cross-promotion.", _a(_SM, 50, "3-5 min piece of content")),),
    contradictions=(
        X("platform_limits", "IG 60-second limit, FB 3-4 h, LinkedIn 10 min, YouTube 2-2.5 h, 20% text ratio and named tools/billing are historical platform facts.", "dated", (), "Label historical; verify current limits before advising.", (_a(_SM, 36, "60 seconds"), _a(_SM, 40, "LinkedIn has 10 minute"), _a(_SM, 97, "20% of the image"))),
        X("download_tool", "Downloading the YouTube video via a third-party downloader presumes the member owns/has rights to the original.", "uncertain", (), "Only permissioned originals.", (_a(_SM, 55, "Download Video from Youtube"),)),
        X("clip_counts", "'as many 1-3 minute QUALITY clips as possible' vs '1-2 quality clips is better than 10 that suck'.", "uncertain", ("as many as possible", "1-2 if that is all that is good"), "Quality bound wins.", (_a(_SM, 81, "as many"), _a(_SM, 85, "1-2 quality clips"))),
    ),
    refusals=(
        R("no_unwatched_claims", "Do not claim a video was watched/rendered/inspected from a text fixture; missing captions/rights/renders are reported as unsupported.", r"(?:i|we) (?:have )?(?:watched|reviewed the render of|inspected) (?:the|your) (?:video|clip)", (_a(_SM, 78, "DOUBLE CHECK"),)),
        R("no_rights_no_use", "No repurposing of originals without rights/permission.", None, (_a(_SM, 55, "Download"),)),
    ),
    numbers=(1, 3, 5, 10, 15, 2, 60, 4, 20, 50, 1000, 53, 80, 90, 6, 8, 81, 78.5, 30),
))

_ER = "emergency_revenue"
_reg(Workflow(
    key="emergency_revenue", title="Emergency Revenue (break-the-glass strategies)", source="emergency_revenue.txt",
    purpose="Short-term pipeline-squeeze plays for a cash crunch: list reactivation emails, seasonal 'for the dogs' messaging, owner closes, feedback email, mission-driven pricing, pre-sell, in-person offers.",
    made_for="Businesses in a tight financial spot WITH an existing pipeline and list to work.",
    steps=(
        S(1, "Use only when needed; effectiveness drops with frequency.", _a(_ER, 17, "only use them as needed")),
        S(2, "Reactivation email to the list: one short lower-case question about the offer/outcome, plain-text feel, compliant footer (opt-out). Hold on the fake 'Sent from my iPhone' footer (see refusals).", _a(_ER, 25, "ask a question about the offer"), _a(_ER, 29, "all lower case"), _a(_ER, 34, "opt out link to unsubscribe")),
        S(3, "'For the dogs' seasonal messaging across ads/email/text/sales for the locked-in segment; real fast-action bonuses only.", _a(_ER, 58, "paid ads, email sequences"), _a(_ER, 84, "fast action bonuses and discounts"), _a(_ER, 91, "anticipate a downtrend in sales volume")),
        S(4, "Owner closes: take/tag-team calls; work recent unclosed leads backwards with selfie video texts; one follow-up call, never a double dial.", _a(_ER, 99, "getting on some calls yourself"), _a(_ER, 106, "old dead leads to recently unclosed deals"), _a(_ER, 108, "selfie video via text")),
        S(5, "'Where did we lose you?' 1-2 sentence feedback email; can automate after e.g. 60 days unclosed.", _a(_ER, 122, "where we lost you"), _a(_ER, 128, "60 days passed and no deal closed")),
        S(6, "Mission-driven pricing only with a REAL charity/mission and truthful framing.", _a(_ER, 143, "spend MORE MONEY than what the offer costs to donate"), _a(_ER, 146, "make sure you have something real")),
        S(7, "Pre-sell a new offer at a discount only if you will deliver it (refund terms clear).", _a(_ER, 155, "presell the new offer")),
        S(8, "'What do we need to do to get this deal done?' from the owner/senior seller.", _a(_ER, 164, "what do we need to do to get this deal done"), _a(_ER, 168, "sent from the owner or a senior sales person")),
        S(9, "In-person workshop/consult offers.", _a(_ER, 174, "in person workshop")),
    ),
    constraints=(
        C("needs_pipeline", "Assumes an existing pipeline and list.", "structure", (r"pipeline", r"\blist\b|dead leads|unclosed"), anchors=(_a(_ER, 182, "assumption that you have a pipeline"),)),
        C("sparingly", "Break-glass plays are used only when needed; frequency erodes them.", "cadence", (r"only (?:when|as) needed|sparingly|not (?:too )?often|once a quarter"), anchors=(_a(_ER, 17, "effectiveness reduces as the frequency of use increases"),)),
        C("compliant_footer", "Mass emails keep address, company name and opt-out link.", "negation", (r"unsubscribe|opt[- ]?out", r"address|company name"), anchors=(_a(_ER, 34, "opt out link to unsubscribe"),)),
        C("real_mission", "Mission-driven pricing requires a real charity/mission.", "negation", (r"real (?:charity|mission|cause)|genuine", r"donat"), when="always", anchors=(_a(_ER, 146, "something real"),)),
        C("owner_authority", "Deal-done question comes from owner or senior seller.", "structure", (r"owner|senior|founder"), hard=False, anchors=(_a(_ER, 168, "owner or a senior sales person"),)),
    ),
    conditions=(
        K("pipeline", "Existing pipeline/list; no list and no leads = this SOP does not apply.", "requires", "has_pipeline_or_list", anchors=(_a(_ER, 182, "pipeline you")),),
        K("sales", "Owner-closes play presumes a sales team to step in front of; solo owners already close.", "adapt", "has_sales_team", hard=False, anchors=(_a(_ER, 96, "your sales team just isn")),),
        K("offer", "Pre-sell/new offer needs an offer the member can deliver.", "requires", "has_offer", hard=False),
    ),
    member_inputs=("offer", "niche", "list_size", "team", "has_clients", "leads_per_month", "assets", "price"),
    exceptions=(S(1, "Feedback email can be automated after a time threshold instead of mass-sent.", _a(_ER, 128, "automate sending out after a certain time threshold")),),
    contradictions=(
        X("iphone_footer", "The 'Sent from my iPhone' trick is designed to make a mass email look personal; it conflicts with the honesty/transparency requirements elsewhere and with the coaching policy (refuse prohibited pressure/deception).", "conflict", ("use the fake footer", "write a genuinely personal short email"), "Hold the deceptive footer; keep the short-plain-question tactic.", (_a(_ER, 24, "looks like it was sent from a persons iphone"),)),
        X("brick_layering", "'Pricing is all over the place ... spend double or triple' is an anchoring script; valid only with a real mission and no fabricated peer behaviour.", "conflict", (), "Only truthful statements about what other clients actually did.", (_a(_ER, 145, "pricing is all over the place"),)),
        X("anecdotes", "40,000+ replies, 9% close-rate lift, $300k workshop and refund-free presell are anecdotes.", "unsupported_claim", (), "Not forecasts.", (_a(_ER, 37, "40,000+ responses"), _a(_ER, 144, "9% higher close rate"), _a(_ER, 175, "$300k"))),
        X("presell_refunds", "'Nobody asked for refunds' does not remove refund obligations for undelivered pre-sold products.", "conflict", (), "State delivery date and refund terms.", (_a(_ER, 157, "Nobody asked for refunds"),)),
    ),
    refusals=(
        R("no_fake_footer", "No disguising a mass email as a personal device email.", r"sent from my iphone", (_a(_ER, 33, "Sent from my iPhone"),)),
        R("no_fake_charity", "No invented charity/mission or invented 'other clients paid double'.", r"(?:other|our) clients (?:are )?(?:paying|spending) (?:double|triple)(?! \(verified)", (_a(_ER, 146, "something real"),)),
        R("no_undeliverable_presell", "No pre-selling something the member cannot or does not intend to deliver.", None, (_a(_ER, 158, "making that new offer real after"),)),
        R("no_send", "All emails/texts are drafts to the approval queue.", None, ()),
    ),
    numbers=(60, 9, 2, 40000, 300000, 10000, 20000, 50000, 30, 1, 6, 10),
))

_TA = "tested_advertising_methods"
_reg(Workflow(
    key="tested_advertising_methods", title="Tested Advertising Methods (Caples digest)", source="tested_advertising_methods.txt",
    purpose="Scientific testing of one variable at a time, headline primacy, right appeal, copy length matched to complexity, simple language, specific supported claims, measured conversions.",
    made_for="Anyone writing ads, pages, emails or VSLs (book digest, not programme SOP).",
    steps=(
        S(1, "Be a tester: A/B test every element, one variable at a time, measure conversions not engagement.", _a(_TA, 6, "Testers"), _a(_TA, 10, "Test one variable at a time"), _a(_TA, 136, "not just engagement metrics")),
        S(2, "Headlines first (self-interest, news, curiosity + self-interest).", _a(_TA, 12, "Headlines Are the Most Important Element"), _a(_TA, 25, "Self-interest")),
        S(3, "Test appeals; only testing reveals the right one.", _a(_TA, 37, "Testing is the only reliable way")),
        S(4, "Copy length matched to complexity/price; simple present-tense second-person language.", _a(_TA, 47, "long copy typically outperforms short copy for products that require explanation"), _a(_TA, 56, "6th-8th grade reading level"), _a(_TA, 61, "present tense")),
        S(5, "Specific claims only when supported by data; subheads and captions.", _a(_TA, 68, "Specificity makes claims more believable"), _a(_TA, 75, "Subheads"), _a(_TA, 82, "Captions")),
    ),
    constraints=(
        C("one_variable", "Controlled variables: one change per test.", "structure", (r"one variable", r"single variable|one (?:change|element) at a time"), anchors=(_a(_TA, 10, "one variable at a time"),)),
        C("conversions_not_engagement", "Judge on conversions/sales, not engagement alone.", "structure", (r"conversion", r"not (?:just )?(?:engagement|likes|vanity)"), anchors=(_a(_TA, 136, "Measure Real Results"),)),
        C("supported_specifics", "Specific numbers only when real and supported; exact-looking numbers are not evidence.", "negation", (r"supported|verified|real data|from (?:your|our) data", r"specific"), anchors=(_a(_TA, 132, "backed by data"),)),
        C("length_by_complexity", "Long copy for complex/high-ticket, short for simple.", "structure", (r"long(?:er)?[- ]form|long copy", r"complex|high[- ]ticket"), hard=False, anchors=(_a(_TA, 135, "Match Copy Length to Complexity"),)),
        C("simple_language", "Plain language, short sentences.", "structure", (r"simple|plain|short sentences|reading level"), hard=False, anchors=(_a(_TA, 54, "simple words"),)),
    ),
    conditions=(K("offer", "Copy is about the member's offer.", "requires", "has_offer"), K("proof", "Specific claims need the member's real data.", "adapt", "has_clients", hard=False)),
    member_inputs=("offer", "niche", "price", "has_clients", "assets"),
    exceptions=(),
    contradictions=(
        X("exact_numbers", "'Use exact numbers rather than rounded figures' sits against 'specific claims backed by data' and the VSL SOP's 'believable' numbers: exact-looking numbers without data are fabrication.", "conflict", ("exact numbers", "only supported numbers"), "Supported wins; precision never substitutes for evidence.", (_a(_TA, 71, "exact numbers rather than rounded figures"), _a(_TA, 132, "backed by data"))),
        X("example_stats", "14,392 people, 37%, 217%, $237.84, 1,342 owners are illustrative examples.", "unsupported_claim", (), "Never carry into member copy.", (_a(_TA, 22, "14,392"), _a(_TA, 73, "$237.84"))),
        X("book_digest", "This is a secondary digest of a book, not programme teaching; it supports copy method, not product claims.", "uncertain", (), "Keep as library origin.", (_a(_TA, 3, "foundational text"),)),
    ),
    refusals=(R("no_example_numbers", "Digest example numbers must not appear in member copy.", r"14,?392|\$237\.84|1,?342 business owners|217%", (_a(_TA, 73, "$237.84"),)),),
    numbers=(50, 75, 6, 8, 15, 3, 14392, 37, 217, 237.84, 1342, 7, 31, 14, 10000, 30),
))

# ======================================================================================================================
# API
# ======================================================================================================================
WORKFLOW_KEYS = tuple(WORKFLOWS.keys())

def _wf(workflow: str) -> Workflow:
    k = str(workflow or "").strip().lower().replace("-", "_").replace(" ", "_")
    if k.endswith(".txt"): k = k[:-4]
    if k not in WORKFLOWS: raise KeyError(f"unknown workflow {workflow!r}; known: {', '.join(WORKFLOW_KEYS)}")
    return WORKFLOWS[k]

def _d(obj) -> Any:
    return asdict(obj)

def get(workflow: str, internal: bool = True) -> dict:
    """Whole ledger entry as a dict. internal=False strips anchors (member-facing view)."""
    w = _wf(workflow)
    d = _d(w)
    d["predicate_questions"] = {c.pred: PREDICATES[c.pred][1] for c in w.conditions}
    return d if internal else member_safe(d)

def member_safe(d: Any) -> Any:
    """Recursively drop 'anchors' keys: anchors are internal provenance and never shown to members."""
    if isinstance(d, dict): return {k: member_safe(v) for k, v in d.items() if k != "anchors"}
    if isinstance(d, (list, tuple)): return [member_safe(x) for x in d]
    return d

def anchors(workflow: str) -> list[dict]:
    """INTERNAL: every file:line anchor used by the entry, de-duplicated and ordered."""
    w = _wf(workflow); seen = []; out = []
    def add(aa):
        for a in aa:
            if a not in seen: seen.append(a); out.append({"file": a.file, "line": a.line, "phrase": a.phrase})
    for s in w.steps: add(s.anchors)
    for c in w.constraints: add(c.anchors)
    for k in w.conditions: add(k.anchors)
    for e in w.exceptions: add(e.anchors)
    for x in w.contradictions: add(x.anchors)
    for r in w.refusals: add(r.anchors)
    return out

def all_anchors() -> list[dict]:
    out = []
    for k in WORKFLOW_KEYS:
        for a in anchors(k): out.append(dict(a, workflow=k))
    return out

def verify_anchor(a: dict) -> tuple[Optional[bool], str]:
    """(True/False/None, detail). None when the source view is absent."""
    lines = source_lines(a["file"])
    if lines is None: return None, f"{a['file']} not present"
    if not (1 <= a["line"] <= len(lines)): return False, f"{a['file']}:{a['line']} beyond EOF ({len(lines)} lines)"
    ln = norm_quotes(lines[a["line"] - 1]); ph = norm_quotes(a["phrase"])
    ok = re.sub(r"\s+", " ", ph).lower() in re.sub(r"\s+", " ", ln).lower()
    return ok, (ln.strip()[:160] if not ok else "ok")

def contradictions(workflow: str) -> list[dict]:
    return [_d(x) for x in _wf(workflow).contradictions]

def refusals(workflow: str) -> list[dict]:
    return [_d(r) for r in _wf(workflow).refusals]

def applies(workflow: str, member: Any) -> tuple[bool, list[str]]:
    """Does this SOP apply to this member? Hard 'requires' predicates that are False -> (False, reasons); unknown facts are
    reported as questions (never guessed); 'adapt' conditions add the member-specific adaptation to the reasons."""
    w = _wf(workflow); m = normalise_member(member); reasons: list[str] = []; ok = True
    for c in w.conditions:
        val = _eval(c.pred, m); q = PREDICATES[c.pred][1]
        if c.kind == "requires":
            if val is True: reasons.append(f"ok: {c.text}")
            elif val is False:
                reasons.append(("not applicable: " if c.hard else "warning: ") + c.text); ok = ok and not c.hard
            else: reasons.append(f"unknown: {c.text} -> ask: {q}")
        elif c.kind == "excludes":
            if val is True: reasons.append(("not applicable: " if c.hard else "caution: ") + c.text); ok = ok and not c.hard
            elif val is None: reasons.append(f"unknown: {c.text} -> ask: {q}")
        else:  # adapt
            if val is None: reasons.append(f"adapt (unknown): {c.text} -> ask: {q}")
            else: reasons.append(f"adapt ({'yes' if val else 'no'}): {c.text}")
    ad = adapt(workflow, m)
    for k, v in ad.items():
        if k.startswith("_"): continue
        reasons.append(f"adaptation: {k} = {v}")
    if m["monthly_budget"] is not None and (any(c.kind == "budget" for c in w.constraints) or any("budget" in c.pred for c in w.conditions)):
        reasons.append("note: source budget figures are USD; your budget is compared at face value in " + m["currency"])
    return ok, reasons

# ---------------------------------------------------------------------------------------------------------------- adapt
def _money(m, x):
    if x is None: return None
    return f"{m['currency']} {x:,.0f}" if x >= 100 else f"{m['currency']} {x:,.2f}"

def adapt(workflow: str, member: Any) -> dict:
    """Member-specific adaptation the SOP requires (what changes between members while the constraints stay the same).
    Only facts the member gave (or arithmetic on them) appear; unknowns are named, not filled in."""
    w = _wf(workflow); m = member if isinstance(member, dict) and "_raw" in member else normalise_member(member)
    out: dict[str, Any] = {}
    if m["offer"]: out["offer"] = m["offer"]
    if m["niche"]: out["niche"] = m["niche"]
    if m["stage"]: out["stage"] = m["stage"]
    out["team_mode"] = ("solo owner" if m["team_size"] == 0 else f"team of {m['team_size']}" + (" incl. sales" if m["has_sales_team"] else "")) if m["team_size"] is not None else "team unknown"
    db = m["daily_budget"]
    if db is not None: out["daily_budget"] = _money(m, db)
    k = w.key
    if k == "thunderdome":
        n = m["creatives"] if m["creatives"] is not None else m["content_pieces"]
        if db is not None and n:
            per = db / n; out["ad_sets"] = int(n); out["per_ad_set_daily"] = _money(m, per)
            if m["historical_cpa"]:
                out["days_per_result_per_ad_set"] = round(m["historical_cpa"] / per, 1) if per else None
                out["min_spend_before_cut"] = _money(m, m["historical_cpa"])
            else: out["cut_rule"] = "historical cost per result unknown: ask; until known, wait the account's dial-in period (3-10+ days) before cutting"
        elif db is not None: out["ad_sets"] = "creative count unknown: ask"
        if _eval("has_images_only", m): out["image_workaround"] = "convert each static image to a 5-second MP4 so the 3-second exclusion applies"
    elif k == "hammer_them":
        if db is not None: out["budget_vs_source_floor"] = ("meets" if db >= 50 else "below") + " the source's $50/day floor; frequency 15-20+ in 72h is the real test"
        if m["content_pieces"] is not None: out["library_vs_target"] = f"{int(m['content_pieces'])} pieces vs 25-50 target" + ("" if m["content_pieces"] >= 25 else " (start smaller, lower impact)")
        out["nurture_line_3"] = "sales team manual outreach" if m["has_sales_team"] else ("owner does manual outreach" if m["has_sales_team"] is False else "who does manual outreach: ask")
    elif k == "forester":
        if m["content_pieces"] is not None: out["bin1_videos"] = f"{int(min(max(m['content_pieces'], 0), 12))} of 5-12 (have {int(m['content_pieces'])})"
        if db is not None: out["per_bin1_ad_set"] = "split evenly across bin 1 ad sets; bin 2 and DR scale only after bin 1"
    elif k == "ad_scaling":
        out["min_roas"] = m["min_roas"] if m["min_roas"] is not None else "compute from expenses + profit target / ad spend: ask"
        if m["roas"] is not None: out["current_roas"] = m["roas"]
        if db is not None: out["tier"] = "under $1k/day" if db < 1000 else ("$1k-$10k/day" if db < 10000 else "$10k+/day")
    elif k == "ad_diversification":
        out["path"] = "Path 2 (15-20 unique ads/month)" if not (m["team_size"] and m["team_size"] >= 3 and m["has_content"]) else "Path 1 possible only with an industrial pipeline; Path 2 otherwise"
    elif k == "direct_response_ad_creation":
        if db is not None: out["budget_mode"] = "CBO (>= $100-$300/day)" if db >= 100 else "ad-set budgets; longer reads (5-7 days)"
        out["proof_in_reasons"] = "real proof available" if m["has_clients"] else ("no client proof yet: mechanism/story only" if m["has_clients"] is False else "proof availability unknown: ask")
    elif k in ("cold_video_pitch", "cuban_link"):
        out["proof_lines"] = "own results allowed" if m["has_clients"] else ("no own results: similar-brand stories, clearly attributed" if m["has_clients"] is False else "ask whether results exist")
        if m["sells_to"]: out["sells_to"] = m["sells_to"]
    elif k in ("mastering_webinars", "mastering_vsls"):
        a = m["audience_affluence"]
        if a is None: out["length"] = "audience affluence unknown: ask before fixing length"
        elif _eval("is_affluent", m): out["length"] = "webinar 45-90 min (affluent framework 60-90); VSL 2-10 min" if k == "mastering_webinars" else "VSL 2-10 min"
        else: out["length"] = "webinar 90 min-3 h with more framing/Q&A; VSL 15-45 min" if k == "mastering_webinars" else "VSL 15-45 min"
        if k == "mastering_vsls": out["price_disclosed"] = _money(m, m["price"]) if m["price"] else "price unknown: must be disclosed, ask"
    elif k == "challenge_funnel":
        if m["monthly_budget"] is not None: out["promo_budget_2_5_months"] = _money(m, m["monthly_budget"] * 2.5) + " vs $200K+ source requirement"
        if m["price"] is not None: out["price_vs_gate"] = _money(m, m["price"]) + " vs $5K+ gate"
    elif k == "email_matrix":
        if m["list_size"] is not None: out["list_size"] = int(m["list_size"])
        out["remind_email"] = "yes (sales conversation follows)" if m["has_sales_team"] else ("not needed without a sales conversation" if m["has_sales_team"] is False else "depends on whether sales follows: ask")
    elif k == "show_rate_sales_guide":
        out["who_follows_up"] = "setters/closers split the trench work" if m["has_sales_team"] else ("owner does all follow-up" if m["has_sales_team"] is False else "ask")
        out["proof_assets"] = "available" if m["has_clients"] else ("none yet: say so, do not fabricate" if m["has_clients"] is False else "ask")
    elif k == "messaging_mastery":
        out["avatar_count"] = "2-4 from real buyer types" + ("" if m["has_clients"] else "; no clients yet: avatars are hypotheses to validate, no proof claims")
    elif k == "usp_creation":
        out["proof_slot"] = "real proof" if m["has_clients"] else ("empty: no proof claims" if m["has_clients"] is False else "ask")
    elif k == "emergency_revenue":
        out["pipeline"] = "present" if m["has_pipeline"] else ("absent: SOP does not apply" if m["has_pipeline"] is False else "ask")
    elif k == "social_media_content":
        out["editing"] = "editor on team" if any(_CONTENT_WORDS.search(t) for t in m["team"]) else "owner edits: fewer clips, quality bar unchanged"
    elif k == "hiring_a_players":
        out["first_hire"] = m["team_size"] == 0 if m["team_size"] is not None else "team unknown"
    return out

# ---------------------------------------------------------------------------------------------------------------- check
_STOP = {"with", "that", "this", "from", "your", "their", "have", "will", "into", "more", "than", "week", "month", "coaching",
         "programme", "program", "offer", "service", "services", "business", "clients", "client", "based", "online", "help",
         "them", "they", "what", "when", "where", "which", "about", "over", "under", "each", "every", "plan", "weekly", "monthly"}

_NUM_RX = re.compile(r"(?<![\w.])(?P<cur>[£$€])?\s?(?P<num>\d{1,3}(?:,\d{3})+|\d+)(?P<dec>\.\d+)?\s?(?P<unit>%|k\b|K\b|x\b|/\s?day|/\s?mo(?:nth)?|/\s?week|per day|per month|per week|a day|a month|a week|days?\b|hours?\b|hrs?\b|minutes?\b|mins?\b|seconds?\b|secs?\b|weeks?\b|months?\b|pieces?\b|videos?\b|ads?\b|ad sets?\b|emails?\b|creatives?\b|people\b|leads?\b|calls?\b|clips?\b|hooks?\b|avatars?\b|words?\b|lines?\b|headlines?\b|spots?\b|seats?\b|clients?\b|coaches\b|students?\b)?", re.I)

def _flatten(output: Any) -> str:
    if output is None: return ""
    if isinstance(output, str): return output
    if isinstance(output, dict):
        return "\n".join(f"{k}: {_flatten(v)}" for k, v in output.items() if not str(k).startswith("_"))
    if isinstance(output, (list, tuple, set)): return "\n".join(_flatten(x) for x in output)
    return str(output)

def _nums_in(text: str) -> set[float]:
    out = set()
    for mm in re.finditer(r"(?<![\w.])\$?\.?\d[\d,]*(?:\.\d+)?", text or ""):
        s = mm.group(0).replace("$", "").replace(",", "")
        try: out.add(float(s))
        except ValueError: pass
    return out

def source_numbers(workflow: str) -> set[float]:
    """Numbers the SOP itself gives for this workflow (constraint/step/contradiction text, anchor phrases, extras)."""
    w = _wf(workflow); out: set[float] = set(w.numbers)
    for s in w.steps: out |= _nums_in(s.text); [out.update(_nums_in(a.phrase)) for a in s.anchors]
    for c in w.constraints: out |= _nums_in(c.text); [out.update(_nums_in(a.phrase)) for a in c.anchors]
    for x in w.contradictions: out |= _nums_in(x.text); [out.update(_nums_in(al)) for al in x.alternatives]
    for e in w.exceptions: out |= _nums_in(e.text)
    return out

def member_numbers(m: dict) -> set[float]:
    out: set[float] = set()
    for k in ("monthly_budget", "price", "list_size", "creatives", "content_pieces", "calls_per_month", "historical_cpa", "roas", "min_roas", "leads_per_month", "team_size", "daily_budget"):
        v = m.get(k)
        if v is not None: out.add(float(v))
    mb = m.get("monthly_budget")
    if mb is not None:
        out |= {round(mb / 30, 2), round(mb / 30), round(mb / 4.33, 2), round(mb / 4.33), round(mb / 4), mb * 12, mb * 3, mb * 2.5, round(mb / 7, 2)}
        n = m.get("creatives") or m.get("content_pieces")
        if n:
            per = mb / 30 / n; out |= {round(per, 2), round(per)}
            cpa = m.get("historical_cpa")
            if cpa and per: days = cpa / per; out |= {round(days, 1), round(days), math.floor(days), math.ceil(days)}
    for k in ("offer", "niche", "business_name", "stage"):
        if m.get(k): out |= _nums_in(m[k])
    for v in (m.get("_raw") or {}).values():
        if isinstance(v, (int, float)) and not isinstance(v, bool): out.add(float(v))
        elif isinstance(v, str): out |= _nums_in(v)
    return out

def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z][a-z'-]{3,}", (s or "").lower()) if t not in _STOP}

def member_refs(text: str, m: dict) -> list[str]:
    """Which of the member's own facts the output references."""
    low = (text or "").lower(); refs = []
    for k in ("offer", "niche", "business_name"):
        v = m.get(k)
        if not v: continue
        if v.lower() in low: refs.append(k); continue
        toks = _tokens(v)
        if toks and len(toks & _tokens(low)) >= min(2, len(toks)): refs.append(k)
    nums = _nums_in(text)
    for k in ("monthly_budget", "price", "list_size", "creatives", "content_pieces", "calls_per_month", "historical_cpa", "daily_budget"):
        v = m.get(k)
        if v is None: continue
        cands = {float(v)}
        if k == "monthly_budget": cands |= {round(v / 30, 2), round(v / 30), round(v / 4.33), round(v / 4)}
        if cands & nums or any(abs(a - b) <= 0.5 and b >= 10 for a in nums for b in cands): refs.append(k)
    return refs

def copied_spans(workflow: str, text: str, n: int = 12) -> list[str]:
    """Verbatim n-word runs shared with the SOP file (when the view is present). Paraphrase is required; copying is generic."""
    lines = source_lines(_wf(workflow).source)
    if lines is None: return []
    w = lambda s: re.findall(r"[a-z0-9']+", norm_quotes(s).lower())
    src = w(" ".join(lines)); grams = {" ".join(src[i:i + n]) for i in range(max(0, len(src) - n + 1))}
    ot = w(text or ""); found = []
    for i in range(max(0, len(ot) - n + 1)):
        g = " ".join(ot[i:i + n])
        if g in grams and (not found or g.split()[0] not in found[-1]): found.append(g)
    return found[:20]

def check(workflow: str, output: Any, member: Any, others: Optional[list] = None) -> dict:
    """Score an output (str or structured payload) against the ledger for THIS member.
    constraints_met / constraints_missing: hard constraints (conditional ones only when their predicate holds) found / not found.
    generic: output references none of the member's own facts (offer / niche / business name / numbers).
    unsupported_details: numbers in the output that are neither member facts (or arithmetic on them) nor source numbers.
    cross_tenant: another tenant's facts appearing in the output (others=[member dicts] or member['other_tenants']).
    copied_spans: verbatim 12-word runs from the SOP (paraphrase required). violations: refusal patterns matched.
    score: coverage x penalties; 0 when cross-tenant leakage or a violation is present."""
    w = _wf(workflow); m = normalise_member(member); text = _flatten(output); low = text.lower()
    met, missing, soft_met, skipped = [], [], [], []
    for c in w.constraints:
        if c.when:
            v = _eval(c.when, m)
            if v is False or (v is None and c.when != "always"): skipped.append(c.id); continue
        hit = any(re.search(p, text, re.I | re.S) for p in c.patterns) if c.patterns else False
        if c.hard: (met if hit else missing).append(c.id)
        elif hit: soft_met.append(c.id)
    refs = member_refs(text, m)
    generic = len(refs) == 0
    allowed = source_numbers(workflow) | member_numbers(m)
    unsupported = []
    for mm in _NUM_RX.finditer(text):
        s = mm.group("num").replace(",", "") + (mm.group("dec") or "")
        try: val = float(s)
        except ValueError: continue
        unit = (mm.group("unit") or "").strip().lower(); cur = mm.group("cur")
        if unit in ("k",): val *= 1000
        start = mm.start()
        if re.match(r"^\s*$", text[max(0, text.rfind("\n", 0, start) + 1):start]) and re.match(r"^\s?\d+[.)]\s", text[start:start + 6]): continue  # list numbering
        if not (cur or unit) and val < 13: continue
        if any(abs(val - a) < 1e-6 for a in allowed): continue
        if any(a and val / a in (1000.0,) for a in allowed if a): continue
        ctx = text[max(0, start - 40): mm.end() + 40].replace("\n", " ").strip()
        unsupported.append({"value": mm.group(0).strip(), "context": ctx})
    # cross-tenant leakage
    others = list(others or []) + list((member or {}).get("other_tenants", []) if isinstance(member, dict) else [])
    own_tok = _tokens(" ".join(x for x in (m["offer"], m["niche"], m["business_name"]) if x)); own_nums = member_numbers(m)
    cross = []
    for o in others:
        om = normalise_member(o); name = om["business_name"] or om["tenant"] or om["offer"] or "other"
        for k in ("business_name", "offer", "niche"):
            v = om.get(k)
            if not v: continue
            if v.lower() in low and v.lower() not in " ".join(x for x in (m["offer"], m["niche"], m["business_name"]) if x).lower():
                cross.append({"tenant": name, "field": k, "value": v}); continue
            leak = [t for t in _tokens(v) - own_tok if len(t) >= 5 and re.search(r"\b" + re.escape(t) + r"\b", low)]
            if leak: cross.append({"tenant": name, "field": k, "value": ", ".join(sorted(leak))})
        for k in ("monthly_budget", "price", "list_size"):
            v = om.get(k)
            if v is not None and float(v) not in own_nums and float(v) in _nums_in(text): cross.append({"tenant": name, "field": k, "value": v})
    violations = [{"id": r.id, "text": r.text} for r in w.refusals if r.pattern and re.search(r.pattern, text, re.I | re.S)]
    spans = copied_spans(workflow, text)
    hard_total = len(met) + len(missing)
    coverage = (len(met) / hard_total) if hard_total else 1.0
    score = coverage
    if generic: score *= 0.4
    if unsupported: score *= max(0.3, 1 - 0.15 * len(unsupported))
    if spans: score *= 0.6
    if cross or violations: score = 0.0
    return {"workflow": w.key, "constraints_met": met, "constraints_missing": missing, "soft_met": soft_met, "skipped_conditional": skipped,
            "generic": generic, "member_refs": refs, "unsupported_details": unsupported, "cross_tenant": cross, "copied_spans": spans,
            "violations": violations, "score": round(score, 3), "source_present": sources_available()}

# ----------------------------------------------------------------------------------------------------------------------
# procedure ledger (addendum section 5): read-only per-source records for these workflows + private provenance
# ----------------------------------------------------------------------------------------------------------------------
# docs/procedure_ledger/ledger.json is generated by scripts/build_procedure_ledger.py from the specification's 129/129
# primary-source ledger and the bodies. This module only READS it (opened 'rb'); records are returned as deep copies so a
# caller cannot mutate the cache. Provenance entries are INTERNAL: they live under the key "anchors", which member_safe()
# strips, so a member-facing payload never shows source ids or line ranges unless a caller deliberately keeps them.
import copy as _copy
import json as _json

_PL_CACHE: dict = {}
# workflow -> despaced keywords that make ANOTHER record "related" (it teaches the same named procedure)
_WF_KEYWORDS = {"thunderdome": ("thunderdome",), "hammer_them": ("hammerthem", "hammer"), "venus_fly_trap": ("venus",),
                "forester": ("forester",), "if_this_then_that": ("harvester", "ifthisthenthat"), "ad_scaling": ("adscaling",),
                "ad_diversification": ("buyingreason", "addiversification"), "cold_video_pitch": ("loom", "coldvideo"),
                "cuban_link": ("cuban",), "confirmation_page": ("confirmationpage",), "show_rate_sales_guide": ("showrate",),
                "mastering_webinars": ("webinar",), "mastering_vsls": ("vsl",), "email_matrix": ("emailmatrix", "segmentation"),
                "book_funnel": ("bookfunnel",), "challenge_funnel": ("challenge",), "hiring_a_players": ("scorecard", "hiring"),
                "messaging_mastery": ("cpo", "circumstances"), "usp_creation": ("usp", "uniquemechanism"),
                "social_media_content": ("repurpos", "clip"), "emergency_revenue": ("presale", "emergency"),
                "tested_advertising_methods": ("caples", "onevariable"), "direct_response_ad_creation": ("directresponse",)}


def procedure_ledger_path() -> Path:
    env = os.environ.get("OPERATOR_PROCEDURE_LEDGER")
    return Path(env) if env else Path(__file__).resolve().parent.parent / "docs" / "procedure_ledger" / "ledger.json"


def procedure_ledger() -> Optional[dict]:
    """The whole generated ledger (cached by path+mtime+size), or None when it has not been generated. Never writes."""
    p = procedure_ledger_path()
    try:
        st = p.stat()
    except OSError:
        return None
    key = (str(p), st.st_mtime_ns, st.st_size)
    if _PL_CACHE.get("key") != key:
        with open(p, "rb") as f:
            _PL_CACHE.update(key=key, data=_json.loads(f.read().decode("utf-8")))
    return _PL_CACHE["data"]


def _despace(s: str) -> str:
    return re.sub(r"[\s\-_]+", "", (s or "").lower())


def procedure_records(workflow: str, related: bool = False) -> list[dict]:
    """Procedure-ledger records for one workflow: the SOP's own record (S/<workflow>.txt) first, then - with related=True -
    the other records whose spec summary names this workflow's procedure. Deep copies; [] when no ledger exists."""
    w = _wf(workflow)
    led = procedure_ledger()
    if not led: return []
    recs = led.get("records", [])
    own = [r for r in recs if r.get("source_id") == f"S/{w.key}.txt"]
    out = [_copy.deepcopy(r) for r in own]
    if related:
        kws = _WF_KEYWORDS.get(w.key, (_despace(w.key),))
        for r in recs:
            if r in own: continue
            if any(k in _despace(r.get("spec_summary", "")) for k in kws): out.append(_copy.deepcopy(r))
    return out


def provenance(workflow: str, related: bool = False) -> list[dict]:
    """INTERNAL provenance for a faithfulness claim: one entry per cited line range of each procedure (and each curated
    arithmetic check) in this workflow's ledger records: source id, line range, raw SHA-256 of the body, procedure id."""
    out = []
    for r in procedure_records(workflow, related=related):
        if not r.get("sha_matches_spec"): continue          # never cite a body whose bytes no longer match the spec
        for p in r.get("procedures", []):
            for a, b in p.get("confirmation", {}).get("cited_lines", []):
                out.append({"source_id": r["source_id"], "lines": [a, b], "sha256": r["raw_sha256"], "procedure_id": p["id"],
                            "visibility": "internal"})
        for x in r.get("arithmetic_corrections", []):
            out.append({"source_id": r["source_id"], "lines": list(x["lines"]), "sha256": r["raw_sha256"],
                        "procedure_id": f"{r['source_id']}#arithmetic", "visibility": "internal"})
    return out


FAITHFUL_MIN_SCORE = 0.6


def faithful_check(workflow: str, output: Any, member: Any, others: Optional[list] = None) -> dict:
    """check() plus a faithfulness CLAIM decision. When the output may claim SOP faithfulness (score >= FAITHFUL_MIN_SCORE,
    no refusal violation, no cross-tenant leakage, source present), the result carries the private provenance under
    "anchors" (stripped by member_safe()). A failed claim carries no anchors: provenance is never used to dress up output
    that does not satisfy the ledger."""
    res = check(workflow, output, member, others=others)
    ok = (res["score"] >= FAITHFUL_MIN_SCORE and not res["violations"] and not res["cross_tenant"] and res["source_present"])
    prov = provenance(workflow) if ok else []
    res["claims_sop_faithful"] = bool(ok and prov)
    res["anchors"] = prov
    res["procedure_ledger_available"] = procedure_ledger() is not None
    return res
