"""Named ad-strategy manifests (Packages 24, 25, 25-F, 25-H, 25-V/R, 26, 26-C): typed, tenant/account/source-bound plans that
compile to the provider payload shapes meta_ads uses, and a validator that returns BLOCKED instead of a weakened strategy.

Teaching basis (data/knowledge_store/views/<current>/sops, read-only): thunderdome.txt (ABO, one creative per ad set, total budget
split across ad sets, own-video 3-second-view exclusion per ad set paired across the FB Page and the connected IG account, static
images only get the exclusion as a 5-second MP4, let an ad set spend its historical cost per result before judging, one bidding mode
across the campaign, toggle audit, winners stay in the campaign, decline has holiday/external exceptions); forester.txt (bin 1 cold
value-only 5-12 unique videos, ABO one video per ad set, SAME audience, ONE campaign, lookalike stack or honest cold fallback;
10-second views / social engagement move people to the warm pool; stage 2 = concurrent DR + a DIFFERENT warm value bin; bin 2 and DR
scale only after bin 1 fills the warm pool); hammer_them.txt (post-action shortform engagement/ThruPlay CBO on the active recent
cohort, one licensed existing post per ad set with its own 3-second exclusion, four content pillars, no sales CTA in pure value,
frequency/reach tracked as averages, optional separate long-form ABO-or-CBO campaign from a real 6-12+ library, six emails a day
in the booking window counted WITH reminders and kept under 15); venus_fly_trap.txt (ordered cold value authority -> positioning ->
at least 3 category variants -> warm DR + value bin; no CTA in the intro; the 10-second attention goal is not the 3-second exclusion);
if_this_then_that.txt 54-71 (cyclic event ladders, near-threshold vs far-short diagnosis) and 380-605 (Harvester: resource-qualified
evergreen multi-window flow); ad_scaling.txt 505-550 (foundation/testing/optimization/scaling percentages that must be read as one
coherent portfolio, never summed past 100%).

Rules enforced here (not in the UI):
- Every creation / activation / upload / audience mutation compiles to a payload marked outgoing=True, approval_required=True.
- A native capability the account has not been verified to support (3s/10s/ThruPlay video-view audiences, engagement audiences,
  crossposted existing posts, 365/180-day retention, CBO on this account) = BLOCKED, never "assume it works".
- Missing or stale audience data, a wrong-bin asset, a sales CTA in value-only content, a mismatched video/exclusion binding,
  cross-tenant or cross-account binding, special_ad_categories=None (category review required) = BLOCKED.
- Frequency policy is per strategy stage: warm retargeting frequency is a target, not cold fatigue.
- Scaling: an explicit coherent portfolio (<=100%), approved caps and duration are hard limits, profitable low-CTR is never killed,
  no fake identities / suspension evasion / undocumented paid intermediaries.
This module makes no network calls and does not import the knowledge store; it is the contract meta_ads wires into.

Manifest v2 (addendum section 14): every manifest is versioned (MANIFEST_VERSION) and typed end to end: objective, audience
source/cohort, exclusions, attribution and native event windows (NATIVE_EVENTS: 3-second exclusion, 10-second attention / warm
entry and 15-second / ThruPlay warm views are distinct native events and never substitute for each other), asset rights and
native post/video ids, placements, ABO/CBO, bidding/toggles, exact budget allocation (Decimal, explicit currency, minor units
allocated so ad-set budgets sum exactly to the stage total), learning evidence, retention, buyer suppression, publication
prerequisites, approved stage transitions (APPROVED_TRANSITIONS; transition() needs observed evidence) and the readback that
must confirm a staged write (verify_readback(); no readback = UNKNOWN, never success). Execution only ever happens as an
exec_hub proposal (propose_stage(): op adsfix_meta.launch_strategy, gate "spend", owner tap, spend_guard registered); nothing in
this module mutates an ad object, audience, upload, activation or budget."""
from __future__ import annotations
import dataclasses, datetime as dt, hashlib, json, re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from . import money as MN

SUPPORTED, UNSUPPORTED, UNVERIFIED = "supported", "unsupported", "unverified"
STRATEGIES = ("thunderdome", "forester", "hammer", "venus", "harvester", "cyclic")
SOURCE = {"thunderdome": "sops/thunderdome.txt", "forester": "sops/forester.txt", "hammer": "sops/hammer_them.txt", "venus": "sops/venus_fly_trap.txt",
          "harvester": "sops/if_this_then_that.txt:380-605", "cyclic": "sops/if_this_then_that.txt:54-71"}

# Native features a manifest may depend on. The account state must say SUPPORTED for each one a stage requires.
CAP_VV3 = "custom_audience_video_view_3s"
CAP_VV10 = "custom_audience_video_view_10s"
CAP_THRUPLAY = "custom_audience_thruplay_15s"
CAP_ENGAGEMENT = "custom_audience_page_ig_engagement"
CAP_CROSSPOST = "crosspost_existing_post_ads"
CAP_RET365 = "audience_retention_365_days"
CAP_RET180 = "audience_retention_180_days"
CAP_CBO = "campaign_budget_optimization"
CAP_LOOKALIKE = "lookalike_audiences"
CAP_WEBSITE_DWELL = "website_time_on_page_audiences"
ALL_CAPS = (CAP_VV3, CAP_VV10, CAP_THRUPLAY, CAP_ENGAGEMENT, CAP_CROSSPOST, CAP_RET365, CAP_RET180, CAP_CBO, CAP_LOOKALIKE, CAP_WEBSITE_DWELL)

SALES_CTA = {"APPLY_NOW", "BOOK_NOW", "SIGN_UP", "SHOP_NOW", "BUY_NOW", "GET_OFFER", "SUBSCRIBE", "GET_QUOTE", "ORDER_NOW", "DOWNLOAD"}
VALUE_CTA = {None, "", "NO_BUTTON", "LEARN_MORE", "WATCH_MORE"}
SALES_WORDS = re.compile(r"\b(book (a|your) call|apply now|buy now|sign up|enrol+ now|join now|limited (spots|time)|checkout|order now|get started today)\b", re.I)
GENERIC_FATIGUE_ABOVE = 3.0      # the pre-existing generic rule (ad_playbook): frequency > 3 on a cold creative = fatigue
MAX_DAILY_RAISE = 0.20           # if_this_then_that: 10-20% a day
HAMMER_PILLARS = ("questions", "second_layer_questions", "objections", "expectations")
IDEM_SALT = "ad_strategies-v2"
MANIFEST_VERSION = 2

# Native events. Each is its own provider audience rule with its own capability; they are NOT interchangeable.
NATIVE_EVENTS = {
    "video_view_3s":      {"capability": CAP_VV3, "seconds": 3, "roles": ("exclusion",), "what": "3-second video view (own-video exclusion)"},
    "video_view_10s":     {"capability": CAP_VV10, "seconds": 10, "roles": ("attention", "warm_entry"), "what": "10-second video view (attention goal / warm entry)"},
    "video_view_15s":     {"capability": CAP_THRUPLAY, "seconds": 15, "roles": ("warm_entry",), "what": "15-second / ThruPlay view (warm criterion)"},
    "thruplay":           {"capability": CAP_THRUPLAY, "seconds": 15, "roles": ("warm_entry", "optimisation"), "what": "ThruPlay (15s or complete)"},
    "page_ig_engagement": {"capability": CAP_ENGAGEMENT, "seconds": None, "roles": ("warm_entry",), "what": "FB Page / IG profile engagement"},
    "website":            {"capability": None, "seconds": None, "roles": ("warm_entry",), "what": "website visit (pixel); time on page is NOT a watch"},
    "purchase":           {"capability": None, "seconds": None, "roles": ("customer_entry",), "what": "confirmed purchase (payment record / pixel purchase); a thank-you page view is not one"},
}
# The event each strategy's role must use. A different event for that role is a substitution and BLOCKS.
ROLE_EVENTS = {"thunderdome": {"exclusion": "video_view_3s"}, "hammer": {"exclusion": "video_view_3s"},
               "forester": {"warm_entry": ("video_view_10s", "page_ig_engagement")},
               "venus": {"attention": "video_view_10s", "warm_entry": ("video_view_10s", "page_ig_engagement")},
               "harvester": {"warm_entry": ("video_view_15s", "page_ig_engagement", "website")}}

# Approved stage transitions per strategy and the observed evidence each one needs. Anything else is refused.
APPROVED_TRANSITIONS = {
    "thunderdome": [("dome", "dome", "winner keeps running in place; new tests are new ad sets in the same campaign (no new campaign)")],
    "forester": [("bin1", "dr", "warm pool built from 10-second views of ANY bin-1 video or profile/post engagement (no compulsory video order)"),
                 ("bin1", "bin2", "same warm pool evidence; bin 2 is a DIFFERENT value bin and cannot outscale observed new warm volume")],
    "hammer": [("shortform", "longform", "optional supplement on the same post-action cohort; never a gate before sales")],
    "venus": [("v1", "v2", "10-second attention viewers of video 1"), ("v2", "v3", "warm viewers of video 2"),
              ("v3", "dr", "warm pool after the category variants"), ("v3", "value_bin", "warm pool after the category variants")],
    "harvester": [("v1", "bin1", "warm (15s/ThruPlay or engagement) viewers"), ("bin1", "dr", "3-5 day warm frame elapsed"),
                  ("dr", "post_purchase", "a CONFIRMED purchase (not a thank-you page view)")],
    "cyclic": [],
}
WARM_MIN_AUDIENCE = 1000     # house minimum for a warm stage to receive scaled spend (provider minimum for delivery is 100)

class Blocked(Exception):
    """validate() said BLOCKED. .reasons lists every reason; nothing is weakened to get past it."""
    def __init__(self, reasons, warnings=None):
        self.reasons = list(reasons); self.warnings = list(warnings or [])
        super().__init__("BLOCKED: " + "; ".join(self.reasons))
    def public(self): return {"status": "BLOCKED", "reasons": self.reasons, "warnings": self.warnings}

# ------------------------------------------------------------------ typed pieces
@dataclass
class Creative:
    ref: str                       # stable id inside the manifest (what exclusions bind to)
    kind: str                      # "video" | "image" | "existing_post"
    path: str = ""                 # local file for upload (video/image)
    thumb: str | None = None
    seconds: float | None = None   # video length; a converted static image is exactly 5.0
    headline: str = ""
    text: str = ""
    cta: str | None = None         # None = no button (value content)
    stage: str = ""                # which manifest stage owns it (bin1 / bin2 / dr / v1 / v2 / v3 / shortform / longform ...)
    pillar: str | None = None      # Hammer: questions | second_layer_questions | objections | expectations
    category: str | None = None    # Venus v3.x: the buying-reason category this variant speaks to
    post_id: str | None = None     # Hammer: the licensed existing post the ad promotes
    licensed: bool = True
    copyrighted_music: bool = False
    origin: str | None = None      # "image->mp4" when a static image was converted for the exclusion
    video_ref: str | None = None   # the uploaded/posted video identity the exclusion audience is built from (defaults to ref)
    def video_identity(self): return self.video_ref or self.ref

@dataclass
class Exclusion:
    creative_ref: str
    video_ref: str
    event: str                     # "video_view_3s" (the only exclusion event the SOPs use)
    identities: list               # ["fb_page:<id>", "ig:<id>"] -> the audience must cover both when IG is connected
    retention_days: int = 365
    audience_id: str | None = None # set when the account already has this audience (readback); None = must be created after publish
    def key(self): return f"{self.video_ref}|{self.event}|{'+'.join(sorted(self.identities))}"

@dataclass
class FrequencyPolicy:
    stage: str                     # "cold" | "warm"
    window_hours: int
    target_min: float | None = None
    target_max: float | None = None
    fatigue_above: float | None = None   # None: frequency is NOT a fatigue signal at this stage (warm retargeting wants frequency)
    note: str = ""
    def to_dict(self): return dataclasses.asdict(self)

@dataclass
class Stage:
    key: str
    label: str
    objective: str                 # Meta OUTCOME_* objective
    optimization_goal: str
    buying: str                    # "ABO" | "CBO"
    audience: dict                 # {"kind": "cold_broad"|"lookalike"|"warm_pool"|"cohort"|"custom", ... , "expansion": bool}
    creatives: list                # Creative refs (one per ad set)
    exclusions: list = field(default_factory=list)   # Exclusion per creative
    includes: list = field(default_factory=list)     # audience keys (account_state.audiences) the stage targets
    suppress: list = field(default_factory=list)     # audience keys always excluded (purchased / opted out / revoked)
    frequency: FrequencyPolicy | None = None
    requires: list = field(default_factory=list)     # capability names that must be SUPPORTED on the account
    order: int = 0
    concurrent_with: list = field(default_factory=list)
    daily_budget: Decimal | None = None              # stage total per day, exact (ABO: allocated per ad set; CBO: on the campaign)
    event: str | None = None                          # DR stages: the standard event (LEAD / SCHEDULE / PURCHASE ...)
    value_only: bool = False                          # no sales CTA / sales copy allowed in these creatives
    notes: list = field(default_factory=list)
    event_bindings: dict = field(default_factory=dict)   # role -> native event (exclusion / attention / warm_entry), see NATIVE_EVENTS
    retention_days: int | None = None                 # audience retention this stage relies on (365 / 180 ... capability-gated)
    learning: dict = field(default_factory=dict)      # evidence needed before judging (results / spend / days)
    prerequisites: list = field(default_factory=list) # publication prerequisites (STOP points) for this stage

@dataclass
class Manifest:
    strategy: str
    tenant: str
    account_id: str
    member_id: str
    source: str
    page_id: str | None
    ig_user_id: str | None
    pixel_id: str | None
    link: str
    currency: str
    days: int
    stages: list
    creatives: list
    special_ad_categories: list | None = None         # explicit reviewed input; None => BLOCKED ("category review required")
    budget: dict = field(default_factory=dict)        # {"daily_total","approved_daily_cap","approved_total_cap","approved_days"}
    countries: list = field(default_factory=lambda: ["GB"])
    age: list = field(default_factory=lambda: [25, 65])
    placements: Any = "advantage"
    bidding: str = "LOWEST_COST_WITHOUT_CAP"          # one bidding mode across the whole campaign (thunderdome)
    toggles: dict = field(default_factory=dict)       # restriction / Advantage toggle audit
    extras: dict = field(default_factory=dict)
    version: int = MANIFEST_VERSION
    attribution: dict = field(default_factory=lambda: {"click_days": 7, "view_days": 1, "source": "account default; the member's stated window wins"})
    transitions: list = field(default_factory=list)   # approved (from, to, evidence needed)
    readback_required: list = field(default_factory=lambda: ["campaign buying type and budget placement", "one creative per ad set",
                                                              "ad-set budgets in minor units", "status PAUSED until activation approval",
                                                              "own-video exclusion attached per ad set", "audience expansion setting",
                                                              "special_ad_categories"])
    def allocation(self, stage):
        """Exact per-ad-set daily budgets (ABO) that sum to the stage total in this currency; CBO: one campaign budget."""
        st = self.stage(stage) if isinstance(stage, str) else stage
        if st is None or st.daily_budget is None: return []
        if st.buying == "CBO" or not st.creatives: return [MN.q(st.daily_budget, self.currency)]
        return MN.allocate(st.daily_budget, len(st.creatives), self.currency)
    def creative(self, ref): return next((c for c in self.creatives if c.ref == ref), None)
    def stage(self, key): return next((s for s in self.stages if s.key == key), None)
    def to_dict(self):
        d = dataclasses.asdict(self); return json.loads(json.dumps(d, default=str))
    def fingerprint(self): return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode()).hexdigest()[:16]

# ------------------------------------------------------------------ helpers
def clip_words(text, n=40):
    """t984u (live): an ad headline over n characters is cut at the last whole word, never mid-word ("...the same reve"), and loses a
    dangling separator. A single word longer than n is cut hard (nothing better to do)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(t) <= n: return t
    cut = t[:n + 1]
    sp = cut.rfind(" ")
    out = cut[:sp] if sp > n // 2 else t[:n]
    out = out.rstrip(" ,;:-\u2013\u2014&/").rstrip()
    w = out.split(" ")
    while len(w) > 2 and w[-1].lower() in _CLIP_TAIL: w.pop()   # never end on "the" / "to" / "your"
    return " ".join(w).rstrip(" ,;:-\u2013\u2014&/").rstrip()

_CLIP_TAIL = {"the", "a", "an", "to", "of", "and", "or", "for", "with", "at", "in", "on", "by", "your", "my", "our", "same", "-", "\u2013", "\u2014", "&"}

def _cap(account, name): return (account or {}).get("capabilities", {}).get(name, UNVERIFIED)

def _aud(account, key): return ((account or {}).get("audiences") or {}).get(key)

def _bool(v): return bool(v) and str(v).lower() not in ("0", "false", "no")

def _cr_list(member, stage=None, kind=None):
    out = []
    for i, c in enumerate(member.get("creatives") or []):
        if stage and c.get("stage") != stage: continue
        if kind and c.get("kind") != kind: continue
        out.append(Creative(ref=c.get("ref") or f"c{i}", kind=c.get("kind", "video"), path=c.get("path", ""), thumb=c.get("thumb"),
                            seconds=c.get("seconds"), headline=clip_words(c.get("headline") or ""), text=(c.get("text") or "")[:600], cta=c.get("cta"),
                            stage=c.get("stage") or (stage or ""), pillar=c.get("pillar"), category=c.get("category"), post_id=c.get("post_id"),
                            licensed=c.get("licensed", True), copyrighted_music=c.get("copyrighted_music", False), origin=c.get("origin"),
                            video_ref=c.get("video_ref")))
    return out

def _identities(account, placements):
    ids = [f"fb_page:{account.get('page_id')}"] if account.get("page_id") else []
    if account.get("ig_user_id") and placements != ["facebook"]: ids.append(f"ig:{account['ig_user_id']}")
    return ids

def _exclusions_for(creatives, account, placements, retention=365):
    out = []
    for c in creatives:
        ex = Exclusion(creative_ref=c.ref, video_ref=c.video_identity(), event="video_view_3s", identities=_identities(account, placements), retention_days=retention)
        have = _aud(account, f"vv3:{ex.video_ref}")
        if have and have.get("id"): ex.audience_id = have["id"]
        out.append(ex)
    return out

def _split(total, n, currency="GBP"):
    """Smallest exact per-ad-set share (the provider-minimum check reads the smallest one)."""
    return min(MN.allocate(total or 0, max(1, n), currency))

def _money(v):
    """Exact Decimal for a budget input (None/'' -> 0). Never a float."""
    if v in (None, ""): return Decimal(0)
    return MN.D(v)

def _share(member, key, daily, frac):
    """A stage budget: the member's explicit split if given, else the labelled default fraction of the daily total (exact)."""
    b = member.get("budget_split") or {}
    return _money(b[key]) if key in b else (daily * Decimal(frac))

def _stamp(m, strategy):
    m.transitions = [{"from": a, "to": z, "evidence": e} for a, z, e in APPROVED_TRANSITIONS.get(strategy, [])]
    for s in m.stages:
        s.retention_days = s.retention_days or (s.audience.get("retention_days") if isinstance(s.audience, dict) else None) or \
            (365 if CAP_RET365 in s.requires else 180 if CAP_RET180 in s.requires else None)
        s.learning = s.learning or {"judge_after": "the ad set has spent at least one historical cost per result, else the account learning window, else 2-3 days",
                                    "min_results_7d": 50 if s.event else None, "historical_cpr": None}
        pre = ["owner approval of this exact staged payload (exec_hub proposal)", "objects created PAUSED, read back, then a separate activation approval"]
        if s.exclusions: pre.append("videos published and processed, then each 3-second-view audience created and attached before activation")
        if s.includes: pre.append("included audiences read back: present, consented, not stale, >= provider minimum")
        if s.suppress: pre.append("buyer / opt-out / revoked suppression audiences present")
        s.prerequisites = s.prerequisites or pre
    return m

def _common(member, account, strategy, stages, creatives, **kw):
    b = member.get("budget") or {}
    daily = _money(member.get("budget_daily") or b.get("daily_total") or 0)
    m = Manifest(strategy=strategy, tenant=str(member.get("tenant") or account.get("tenant") or ""), account_id=str(account.get("account_id") or ""),
                    member_id=str(member.get("id") or ""), source=SOURCE[strategy], page_id=account.get("page_id"), ig_user_id=account.get("ig_user_id"),
                    pixel_id=account.get("pixel_id"), link=member.get("link") or "", currency=account.get("currency") or "GBP",
                    days=int(member.get("days") or 7), stages=stages, creatives=creatives,
                    special_ad_categories=member.get("special_ad_categories", None),
                    budget={"daily_total": daily, "approved_daily_cap": account.get("approved_daily_cap"), "approved_total_cap": account.get("approved_total_cap"),
                            "approved_days": account.get("approved_days")},
                    countries=list(member.get("countries") or ["GB"]), age=list(member.get("age") or [25, 65]), placements=member.get("placements") or "advantage", **kw)
    if member.get("attribution"): m.attribution = {**m.attribution, **dict(member["attribution"]), "source": "member stated"}
    m.extras.setdefault("approved_currency", account.get("approved_currency") or m.currency)
    return _stamp(m, strategy)

# ------------------------------------------------------------------ manifest builders (one per named strategy)
def thunderdome_manifest(member, account):
    """S18 thunderdome.txt: one campaign, ABO, one creative per ad set, total daily budget / ad sets, own-video 3s exclusion per ad set
    (paired FB+IG), static image only via 5-second MP4, consistent bidding, toggle audit; cold broad unless the member says warm."""
    crs = _cr_list(member)
    pl = member.get("placements") or "advantage"
    daily = _money(member.get("budget_daily"))
    st = Stage(key="dome", label="Thunder Dome test (ABO, one creative per ad set)", objective="OUTCOME_LEADS" if account.get("pixel_id") else "OUTCOME_TRAFFIC",
               optimization_goal="OFFSITE_CONVERSIONS" if account.get("pixel_id") else "LANDING_PAGE_VIEWS", buying="ABO",
               audience={"kind": member.get("audience_kind") or "cold_broad", "expansion": True, "note": "cold broad; age/gender/geo restrictions respected per ad set"},
               creatives=[c.ref for c in crs], exclusions=_exclusions_for(crs, account, pl), suppress=list(member.get("suppress") or ["purchased", "opted_out", "revoked"]),
               frequency=FrequencyPolicy("cold", 72, None, None, GENERIC_FATIGUE_ABOVE, "each ad set excludes its own 3s viewers, so a climbing frequency means the exclusion is not working"),
               requires=[CAP_VV3, CAP_RET365], order=1, daily_budget=daily, event=member.get("event") or ("LEAD" if account.get("pixel_id") else None),
               event_bindings={"exclusion": "video_view_3s"},
               notes=["let each ad set spend >= historical cost per result (or the account's learning window, else 2-3 days) before judging",
                      "winners stay in this campaign and scale in place; new tests are added as new ad sets here",
                      "campaign-level decline (volume down + cost up for days) is the relaunch signal, except holiday/external slowdowns"])
    m = _common(member, account, "thunderdome", [st], crs, bidding=member.get("bidding") or "LOWEST_COST_WITHOUT_CAP",
                toggles={"cbo": False, "advantage_campaign_budget": False, "advantage_creative": False, "relevant_comments": True,
                         "advantage_detailed_targeting": False, "restrictions_respected": True})
    st.learning = {**st.learning, "historical_cpr": member.get("historical_cpr"), "learning_window_days": member.get("learning_window_days")}
    return m

def forester_manifest(member, account):
    """25-F forester.txt: bin 1 = cold value-only 5-12 unique videos, ABO one video per ad set, SAME audience, ONE campaign; 10s view / social
    engagement moves a person to the warm pool; stage 2 = concurrent warm DR + a DIFFERENT value bin (bin 2) on the warm pool."""
    bin1 =_cr_list(member, stage="bin1"); bin2 = _cr_list(member, stage="bin2"); dr = _cr_list(member, stage="dr")
    la = member.get("lookalike_sources") or []
    cold = {"kind": "lookalike_stack", "sources": la, "expansion": False} if la else {"kind": "cold_fit", "expansion": False, "note": "honest fallback: no lookalike sources declared"}
    daily = _money(member.get("budget_daily"))
    s1 = Stage(key="bin1", label="Content cycle bin 1 (cold, value only)", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="ABO", audience=cold,
               creatives=[c.ref for c in bin1], suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("cold", 72, None, None, GENERIC_FATIGUE_ABOVE),
               requires=[CAP_VV10, CAP_ENGAGEMENT, CAP_RET365] + ([CAP_LOOKALIKE] if la else []), order=1, daily_budget=_share(member, "bin1", daily, "0.5"), value_only=True,
               event_bindings={"warm_entry": "video_view_10s"},
               notes=["warm pool = 10-second viewers of any bin-1 video OR FB/IG profile/post engagement (365-day buckets when supported)",
                      "a partial/unknown watch event does not move anyone to the warm pool"])
    warm = {"kind": "warm_pool", "events": ["video_view_10s", "page_ig_engagement"], "retention_days": 365, "expansion": False}
    s2 = Stage(key="dr", label="Warm direct response", objective="OUTCOME_LEADS" if account.get("pixel_id") else "OUTCOME_TRAFFIC",
               optimization_goal="OFFSITE_CONVERSIONS" if account.get("pixel_id") else "LANDING_PAGE_VIEWS", buying="ABO", audience=warm, creatives=[c.ref for c in dr],
               includes=["warm_pool"], suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("warm", 720, 3, 5, None, "forester bin 2 averages 3-5 pieces a month; frequency here is a target, not fatigue"),
               requires=[CAP_VV10, CAP_ENGAGEMENT], order=2, concurrent_with=["bin2"], daily_budget=_share(member, "dr", daily, "0.3"), event=member.get("event") or "LEAD",
               event_bindings={"warm_entry": "video_view_10s"})
    s3 = Stage(key="bin2", label="Content cycle bin 2 (warm, value: credibility/authority/proof)", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="ABO",
               audience=warm, creatives=[c.ref for c in bin2], includes=["warm_pool"], suppress=["purchased", "opted_out", "revoked"],
               frequency=FrequencyPolicy("warm", 720, 3, 5, None), requires=[CAP_VV10, CAP_ENGAGEMENT], order=2, concurrent_with=["dr"],
               daily_budget=_share(member, "bin2", daily, "0.2"), value_only=True, notes=["bin 2 and DR scale only after bin 1 has grown the warm pool"],
               event_bindings={"warm_entry": "video_view_10s"})
    return _common(member, account, "forester", [s1, s2, s3], bin1 + bin2 + dr, toggles={"cbo": False, "expansion": False})

def hammer_manifest(member, account):
    """25-H hammer_them.txt: POST-ACTION shortform engagement/ThruPlay CBO on the active recent cohort, expansion OFF, one licensed existing
    post per ad set with its own 3s exclusion, four pillars, no sales CTA in pure value; optional separate long-form (ABO or CBO)."""
    pl = member.get("placements") or "advantage"
    sf = _cr_list(member, stage="shortform"); lf = _cr_list(member, stage="longform")
    cohort = {"kind": "cohort", "key": member.get("cohort_key") or "booked_recent", "window_hours": int(member.get("cohort_window_hours") or 72), "expansion": False}
    s1 = Stage(key="shortform", label="Hammer Them shortform (CBO, post-action cohort)", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="CBO", audience=cohort,
               creatives=[c.ref for c in sf], exclusions=_exclusions_for(sf, account, pl), includes=[cohort["key"]], suppress=["purchased", "opted_out", "revoked", "cancelled"],
               frequency=FrequencyPolicy("warm", 72, 15, 20, None, "average frequency 15-20+ in 72h is the goal; it is an average, not proof each lead saw 15-20 distinct videos"),
               requires=[CAP_VV3, CAP_CROSSPOST, CAP_ENGAGEMENT, CAP_CBO, CAP_RET365], order=1, daily_budget=_money(member.get("budget_daily")), value_only=True,
               event_bindings={"exclusion": "video_view_3s"},
               notes=["placements: automatic FB+IG minus Audience Network when the posts are crossposted; IG-only: feed/stories/profile/explore",
                      "tracking: average frequency + reach per window; never claim every lead saw N distinct videos"])
    stages = [s1]
    if lf:
        lb = member.get("longform_buying") or "ABO"
        s2 = Stage(key="longform", label="Hammer Them long-form supplement (separate campaign)", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying=lb, audience=cohort,
                   creatives=[c.ref for c in lf], exclusions=_exclusions_for(lf, account, pl), includes=[cohort["key"]], suppress=["purchased", "opted_out", "revoked", "cancelled"],
                   frequency=FrequencyPolicy("warm", 72, 5, 10, None, "long-form: 5-10 impressions over the window"), requires=[CAP_VV3, CAP_CROSSPOST, CAP_ENGAGEMENT, CAP_RET365] + ([CAP_CBO] if lb == "CBO" else []),
                   order=1, concurrent_with=["shortform"], daily_budget=_money(member.get("longform_budget_daily")), value_only=True,
                   event_bindings={"exclusion": "video_view_3s"},
                   notes=["separate campaign so shortform does not outcompete long-form; direct response keeps running, long-form is never a gate before sales"])
        stages.append(s2)
    m = _common(member, account, "hammer", stages, sf + lf, toggles={"expansion": False, "audience_network": False})
    m.budget["daily_total"] = sum((_money(s.daily_budget) for s in stages), Decimal(0))   # shortform + the separate long-form campaign
    return m

def venus_manifest(member, account):
    """25-V venus_fly_trap.txt: ordered cold value: v1 authority/broad value (no CTA) -> v2 positioning -> v3.x >=3 category reason variants ->
    warm DR (3-5 hooks) + warm value bin (10-20). 10-second attention is the goal, distinct from any 3-second exclusion."""
    v1 = _cr_list(member, stage="v1"); v2 = _cr_list(member, stage="v2"); v3 = _cr_list(member, stage="v3"); dr = _cr_list(member, stage="dr"); vb = _cr_list(member, stage="value_bin")
    cold = {"kind": member.get("audience_kind") or "cold_dr_audiences", "expansion": False}
    warm = {"kind": "warm_pool", "events": ["video_view_10s", "page_ig_engagement"], "retention_days": 365, "expansion": False}
    daily = _money(member.get("budget_daily"))
    mk = lambda key, label, crs, order, aud, inc, **k: Stage(key=key, label=label, objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="ABO", audience=aud,
                                                              creatives=[c.ref for c in crs], includes=inc, suppress=["purchased", "opted_out", "revoked"], order=order,
                                                              requires=[CAP_VV10, CAP_THRUPLAY, CAP_ENGAGEMENT, CAP_RET365], value_only=True,
                                                              event_bindings={"attention": "video_view_10s", "warm_entry": "video_view_10s"}, **k)
    s1 = mk("v1", "Video 1: authority + broad value, no CTA", v1, 1, cold, [], frequency=FrequencyPolicy("cold", 168, None, None, GENERIC_FATIGUE_ABOVE), daily_budget=_share(member, "v1", daily, "0.25"),
            notes=["attention goal: 10 seconds watched (not a 3-second exclusion, not the 15-second warm criterion)"])
    s2 = mk("v2", "Video 2: positioning / brand promise", v2, 2, warm, ["warm_pool"], frequency=FrequencyPolicy("warm", 168, 1, 3, None), daily_budget=_share(member, "v2", daily, "0.2"))
    s3 = mk("v3", "Video 3.x: category reason variants (>= 3)", v3, 3, warm, ["warm_pool"], frequency=FrequencyPolicy("warm", 168, 1, 3, None), daily_budget=_share(member, "v3", daily, "0.2"))
    s4 = Stage(key="dr", label="Warm direct response (3-5 hooks)", objective="OUTCOME_LEADS" if account.get("pixel_id") else "OUTCOME_TRAFFIC",
               optimization_goal="OFFSITE_CONVERSIONS" if account.get("pixel_id") else "LANDING_PAGE_VIEWS", buying="ABO", audience=warm, creatives=[c.ref for c in dr], includes=["warm_pool"],
               suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("warm", 168, 2, 6, None), requires=[CAP_VV10, CAP_ENGAGEMENT], order=4, concurrent_with=["value_bin"],
               daily_budget=_share(member, "dr", daily, "0.25"), event=member.get("event") or "LEAD", event_bindings={"warm_entry": "video_view_10s"})
    s5 = mk("value_bin", "Warm value bin (10-20 belief/objection pieces)", vb, 4, warm, ["warm_pool"], frequency=FrequencyPolicy("warm", 720, 3, 8, None), daily_budget=_share(member, "value_bin", daily, "0.1"),
            concurrent_with=["dr"])
    return _common(member, account, "venus", [s1, s2, s3, s4, s5], v1 + v2 + v3 + dr + vb, toggles={"cbo": False, "expansion": False})

HARVESTER_WINDOWS = [  # (key, day_from, day_to_inclusive, upsell allowed, what)
    ("education", 0, 5, False, "customer education, no upsell (first 3-5 days)"),
    ("tending", 6, 14, False, "belief/credibility content, offer only if the member's resources and an actual offer exist"),
    ("upsell_eligible", 15, 45, True, "eligible upsell window, conditional on an actual offer and resources"),
    ("evergreen", 46, 365, False, "evergreen value; renewed eligibility only on a new payment/permission event")]

def harvester_manifest(member, account):
    """25-R if_this_then_that.txt 380-605: resource-qualified evergreen multi-window flow. Stages are time windows per cohort member,
    transitions are payment/permission events; dwell (time on page) is not a watch event; retention buckets are capability-gated."""
    v1 = _cr_list(member, stage="v1"); bin1 = _cr_list(member, stage="bin1"); dr = _cr_list(member, stage="dr"); post = _cr_list(member, stage="post_purchase")
    cold = {"kind": member.get("audience_kind") or "cold_dr_audiences", "expansion": False}
    warm = {"kind": "warm_pool", "events": ["video_view_15s", "page_ig_engagement", "website"], "retention_days": 365, "buckets_days": [5, 10, 15, 20, 25, 30], "expansion": False}
    daily = _money(member.get("budget_daily"))
    s1 = Stage(key="v1", label="Video 1 (2-3 variants): cold ThruPlay + engagement", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="ABO", audience=cold,
               creatives=[c.ref for c in v1], suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("cold", 168, None, None, GENERIC_FATIGUE_ABOVE),
               requires=[CAP_THRUPLAY, CAP_ENGAGEMENT, CAP_RET365], order=1, daily_budget=_share(member, "v1", daily, "0.4"), value_only=True,
               event_bindings={"warm_entry": "video_view_15s"})
    s2 = Stage(key="bin1", label="Cycle bin 1: warm 3-5 days, frequency 3-5 before DR", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="ABO", audience={**warm, "window_days": [0, 5]},
               creatives=[c.ref for c in bin1], includes=["warm_pool"], suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("warm", 120, 3, 5, None),
               requires=[CAP_THRUPLAY, CAP_ENGAGEMENT, CAP_RET365], order=2, daily_budget=_share(member, "bin1", daily, "0.3"), value_only=True,
               event_bindings={"warm_entry": "video_view_15s"},
               notes=["light CTA at the end of hosted trust videos is allowed; posted value videos carry no sales CTA"])
    s3 = Stage(key="dr", label="Direct response after the 3-5 day frame", objective="OUTCOME_LEADS" if account.get("pixel_id") else "OUTCOME_TRAFFIC",
               optimization_goal="OFFSITE_CONVERSIONS" if account.get("pixel_id") else "LANDING_PAGE_VIEWS", buying="ABO", audience={**warm, "window_days": [3, 45]}, creatives=[c.ref for c in dr],
               includes=["warm_pool"], suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("warm", 168, 2, 6, None), requires=[CAP_THRUPLAY, CAP_ENGAGEMENT],
               order=3, daily_budget=_share(member, "dr", daily, "0.3"), event=member.get("event") or "LEAD", event_bindings={"warm_entry": "video_view_15s"},
               notes=["page-dwell retargeting (time on page) needs its own capability and is not a watch event"])
    stages = [s1, s2, s3]
    if post:
        stages.append(Stage(key="post_purchase", label="Customer windows: education 0-5d, upsell eligible 15-45d", objective="OUTCOME_ENGAGEMENT", optimization_goal="THRUPLAY", buying="ABO",
                            audience={"kind": "customers", "windows": HARVESTER_WINDOWS, "expansion": False}, creatives=[c.ref for c in post], includes=["customers"],
                            suppress=["refunded", "opted_out", "revoked"], frequency=FrequencyPolicy("warm", 168, 1, 3, None), requires=[CAP_ENGAGEMENT, CAP_RET180], order=4,
                            daily_budget=_share(member, "post_purchase", daily, "0"), value_only=False, event_bindings={"customer_entry": "purchase"},
                            notes=["a confirmed purchase or refund overrides any thank-you-page signal"]))
    return _common(member, account, "harvester", stages, v1 + bin1 + dr + post, toggles={"cbo": False, "expansion": False})

# 26-C: typed event ladders. Each rung names the standard event and what it REALLY means for the member's funnel.
LADDERS = {"ecommerce": [("PURCHASE", "confirmed purchase"), ("INITIATE_CHECKOUT", "started checkout"), ("ADD_TO_CART", "added to cart"), ("VIEW_CONTENT", "viewed product")],
           "call": [("SCHEDULE", "confirmed booking (a calendar slot exists)"), ("SUBMIT_APPLICATION", "qualified application submitted"), ("LEAD", "lead (opt-in / request)")]}

def cyclic_ladder(funnel_kind, supported_events, member_funnel):
    """The rungs this member can honestly optimise for: the event must be supported on the pixel AND actually happen in the member's funnel.
    A request-only funnel (no confirmed booking step) never gets a SCHEDULE rung."""
    rungs = []
    for ev, meaning in LADDERS[funnel_kind]:
        if ev not in (supported_events or []): rungs.append({"event": ev, "meaning": meaning, "included": False, "why": "pixel/CAPI does not report this event"}); continue
        if ev == "SCHEDULE" and not member_funnel.get("confirmed_booking_step"):
            rungs.append({"event": ev, "meaning": meaning, "included": False, "why": "request-only funnel: no confirmed booking exists, so SCHEDULE would be a false event"}); continue
        if ev == "SUBMIT_APPLICATION" and not member_funnel.get("application_step"):
            rungs.append({"event": ev, "meaning": meaning, "included": False, "why": "no qualified application step in this funnel"}); continue
        if ev in ("ADD_TO_CART", "INITIATE_CHECKOUT") and not member_funnel.get("cart"):
            rungs.append({"event": ev, "meaning": meaning, "included": False, "why": "no cart/checkout step in this funnel"}); continue
        rungs.append({"event": ev, "meaning": meaning, "included": True})
    return rungs

def learning_diagnosis(conversions_7d, needed_7d, bottleneck=None, window_days=7):
    """if_this_then_that 54-71: near the exit threshold -> a relaunch of the SAME ad set is a reasonable proposal; far short -> fix the funnel
    bottleneck first. Nothing relaunches or duplicates budget automatically."""
    got, need = float(conversions_7d or 0), float(needed_7d or 50)
    ratio = got / need if need else 0.0
    if ratio >= 0.8: kind, action = "near_threshold", "propose relaunching the same ad set (approval card); no budget duplication"
    else: kind, action = "far_short", "find and fix the funnel bottleneck first" + (f" ({bottleneck})" if bottleneck else "") + "; relaunch only as a later, separate test"
    return {"diagnosis": kind, "ratio": round(ratio, 2), "window_days": window_days, "denominator": f"{int(need)} optimisation events per {window_days} days",
            "action": action, "automatic_relaunch": False, "duplicate_budget": False, "cyclic_option": ratio < 0.8}

def cyclic_manifest(member, account):
    """26-C: one DR campaign per included rung, same creatives, budgets explicit per rung (no silent duplication), all paused + approval."""
    dr = _cr_list(member, stage="dr") or _cr_list(member)
    fk = member.get("funnel_kind") or "call"
    rungs = cyclic_ladder(fk, account.get("supported_events") or [], member.get("funnel") or {})
    b = member.get("budget_split") or {}; daily = _money(member.get("budget_daily"))
    inc = [r for r in rungs if r["included"]]
    shares = MN.allocate(daily, len(inc), account.get("currency") or "GBP") if inc else []
    stages = []
    for i, r in enumerate(inc):
        stages.append(Stage(key=f"rung_{r['event'].lower()}", label=f"Cyclic rung: optimise for {r['event']} ({r['meaning']})", objective="OUTCOME_SALES" if fk == "ecommerce" else "OUTCOME_LEADS",
                            optimization_goal="OFFSITE_CONVERSIONS", buying="ABO", audience={"kind": member.get("audience_kind") or "cold_broad", "expansion": True}, creatives=[c.ref for c in dr],
                            suppress=["purchased", "opted_out", "revoked"], frequency=FrequencyPolicy("cold", 168, None, None, GENERIC_FATIGUE_ABOVE), order=i + 1, event=r["event"],
                            daily_budget=_money(b[r["event"]]) if r["event"] in b else shares[i], requires=[]))
    m = _common(member, account, "cyclic", stages, dr, toggles={"cbo": False})
    m.extras = {"ladder": rungs, "funnel_kind": fk, "diagnosis": learning_diagnosis(member.get("conversions_7d"), member.get("needed_7d") or 50, member.get("bottleneck"))}
    return m

BUILDERS = {"thunderdome": thunderdome_manifest, "forester": forester_manifest, "hammer": hammer_manifest, "venus": venus_manifest, "harvester": harvester_manifest, "cyclic": cyclic_manifest}

def manifest_for(strategy, member, account):
    if strategy not in BUILDERS: raise ValueError(f"unknown strategy {strategy!r}; known: {', '.join(STRATEGIES)}")
    return BUILDERS[strategy](member or {}, account or {})

# ------------------------------------------------------------------ validation (BLOCKED, never weakened)
def _has_sales_cta(c):
    return (c.cta or "").upper() in SALES_CTA or bool(SALES_WORDS.search(f"{c.headline} {c.text}"))

def validate(manifest, member, account_state):
    """-> {"status": "OK"|"BLOCKED", "reasons", "warnings", "capabilities"}. Every missing capability, audience, binding or review is a reason."""
    m, acc = manifest, account_state or {}
    R, W = [], []
    # binding
    if not m.account_id or m.account_id != str(acc.get("account_id") or ""): R.append(f"account binding: manifest is for {m.account_id or '?'} but the account state is {acc.get('account_id') or '?'}")
    if acc.get("tenant") and m.tenant != str(acc.get("tenant")): R.append(f"tenant binding: manifest tenant {m.tenant!r} != account tenant {acc.get('tenant')!r}")
    if member is not None and str((member or {}).get("id") or "") != m.member_id: R.append("member binding: manifest was built for a different member")
    if m.special_ad_categories is None: R.append("category review required: special_ad_categories must be an explicit reviewed list (None given)")
    if not m.page_id: R.append("no Facebook Page bound to this account")
    if not m.stages: R.append("manifest has no stages")
    # capabilities
    caps = {}
    for s in m.stages:
        for c in s.requires:
            caps[c] = _cap(acc, c)
            if caps[c] != SUPPORTED: R.append(f"{s.key}: native capability {c} is {caps[c]} on {m.account_id}: blocked until verified")
        if s.buying == "CBO" and _cap(acc, CAP_CBO) != SUPPORTED: caps[CAP_CBO] = _cap(acc, CAP_CBO); R.append(f"{s.key}: CBO is {caps[CAP_CBO]} on this account")
    # creatives / exclusions
    seen_refs = set()
    for s in m.stages:
        if not s.creatives: R.append(f"{s.key}: no creatives in this stage")
        for ref in s.creatives:
            c = m.creative(ref)
            if not c: R.append(f"{s.key}: creative {ref} missing from manifest"); continue
            if c.stage and c.stage != s.key and not (m.strategy == "cyclic" and s.key.startswith("rung_")):   # cyclic rungs share the DR creatives on purpose
                R.append(f"{s.key}: creative {ref} belongs to bin/stage {c.stage!r} (wrong bin)")
            if c.kind in ("video", "image") and not c.path: R.append(f"{s.key}: creative {ref} has no file")
            if c.kind == "existing_post" and not c.post_id: R.append(f"{s.key}: creative {ref} is an existing post without a post id")
            if not c.licensed: R.append(f"{s.key}: creative {ref} is not licensed for paid promotion")
            if c.copyrighted_music: R.append(f"{s.key}: creative {ref} uses copyrighted music (cannot be promoted)")
            if s.value_only and _has_sales_cta(c): R.append(f"{s.key}: creative {ref} carries a sales CTA/copy inside value-only content")
            if ref in seen_refs and m.strategy != "cyclic": R.append(f"creative {ref} appears in more than one ad set/stage")
            seen_refs.add(ref)
        ex_by_ref = {e.creative_ref: e for e in s.exclusions}
        if s.exclusions:
            if len(s.exclusions) != len(s.creatives) or set(ex_by_ref) != set(s.creatives): R.append(f"{s.key}: exclusions are not one-per-creative")
            for e in s.exclusions:
                c = m.creative(e.creative_ref)
                if not c: continue
                if e.video_ref != c.video_identity(): R.append(f"{s.key}: exclusion for {c.ref} is bound to video {e.video_ref!r}, creative now is {c.video_identity()!r}")
                if e.event != "video_view_3s": R.append(f"{s.key}: exclusion event {e.event} is not the 3-second view the SOP uses")
                if c.kind == "image" and not (c.origin == "image->mp4" and c.seconds == 5.0): R.append(f"{s.key}: static image {c.ref} needs the 5-second MP4 conversion for a 3s-view exclusion")
                want = _identities(acc, m.placements)
                if set(e.identities) != set(want): R.append(f"{s.key}: exclusion for {c.ref} is not paired across the account's identities ({', '.join(want) or 'none bound'})")
                if acc.get("ig_user_id") and not any(i.startswith("ig:") for i in e.identities) and m.placements != ["facebook"]: R.append(f"{s.key}: exclusion for {c.ref} misses the Instagram identity")
                if e.retention_days == 365 and _cap(acc, CAP_RET365) != SUPPORTED: R.append(f"{s.key}: 365-day retention is {_cap(acc, CAP_RET365)}")
                if e.audience_id is None: W.append(f"{s.key}: exclusion audience for {c.ref} does not exist yet: videos must be published first (STOP for Builder); the launch stays PAUSED until attached")
        # audiences
        for key in s.includes:
            a = _aud(acc, key)
            if not a: R.append(f"{s.key}: audience data missing for {key!r}"); continue
            if a.get("consent") is False: R.append(f"{s.key}: audience {key!r} lacks consent"); continue
            if a.get("stale"): R.append(f"{s.key}: audience {key!r} is stale")
            if a.get("size") is not None and a["size"] < 100: R.append(f"{s.key}: audience {key!r} has {a['size']} people (< 100 minimum)")
        for key in s.suppress:
            if not _aud(acc, key): R.append(f"{s.key}: suppression audience {key!r} is missing (buyers/opt-outs/revoked must be excluded)")
        if s.audience.get("kind") == "lookalike_stack" and _cap(acc, CAP_LOOKALIKE) != SUPPORTED: R.append(f"{s.key}: lookalike audiences are {_cap(acc, CAP_LOOKALIKE)}")
        if s.audience.get("kind") == "cohort" and not _aud(acc, s.audience.get("key")): R.append(f"{s.key}: cohort audience {s.audience.get('key')!r} missing")
        if s.audience.get("expansion") and m.strategy in ("hammer", "forester", "venus", "harvester"): R.append(f"{s.key}: audience expansion must be OFF for {m.strategy}")
    # native events: each role uses ITS event, each event needs its own supported capability; never interchangeable
    want = ROLE_EVENTS.get(m.strategy, {})
    for s in m.stages:
        for role, ev in (s.event_bindings or {}).items():
            if ev not in NATIVE_EVENTS: R.append(f"{s.key}: {ev!r} is not a known native event"); continue
            if role not in NATIVE_EVENTS[ev]["roles"]: R.append(f"{s.key}: {ev} cannot serve as the {role} event ({NATIVE_EVENTS[ev]['what']})")
            ok = want.get(role)
            if ok is not None and ev not in (ok if isinstance(ok, tuple) else (ok,)):
                R.append(f"{s.key}: {m.strategy} uses {ok} for {role}; {ev} is a different native event and is not substituted")
            capn = NATIVE_EVENTS[ev]["capability"]
            if capn and capn not in s.requires and _cap(acc, capn) != SUPPORTED:
                caps[capn] = _cap(acc, capn); R.append(f"{s.key}: native event {ev} needs {capn}, which is {_cap(acc, capn)}: blocked until verified")
        for ev in (s.audience.get("events") or []) if isinstance(s.audience, dict) else []:
            capn = (NATIVE_EVENTS.get(ev) or {}).get("capability")
            if ev not in NATIVE_EVENTS: R.append(f"{s.key}: warm-pool event {ev!r} is not a known native event")
            elif capn and capn not in s.requires and _cap(acc, capn) != SUPPORTED: R.append(f"{s.key}: warm-pool event {ev} needs {capn}, which is {_cap(acc, capn)}: blocked until verified")
    if int(getattr(m, "version", 1) or 1) != MANIFEST_VERSION: R.append(f"manifest version {getattr(m, 'version', None)} is not the current v{MANIFEST_VERSION}: rebuild it")
    # strategy-specific
    R += _strategy_rules(m, acc)
    # budget / duration
    b = m.budget or {}
    tot = sum((_money(s.daily_budget) for s in m.stages), Decimal(0))
    if tot <= 0: R.append("no daily budget declared")
    appr_cur = (m.extras or {}).get("approved_currency") or m.currency
    if str(appr_cur).upper() != str(m.currency).upper():
        R.append(f"currency mismatch: the approved caps are in {appr_cur} but the account spends in {m.currency}; no FX conversion is assumed")
    declared = _money(b.get("daily_total"))
    if declared and declared != tot:
        R.append(f"incoherent budget: stage budgets sum to {MN.q(tot, m.currency)} {m.currency}/day but the declared total is {MN.q(declared, m.currency)}")
    if b.get("approved_daily_cap") is not None and tot > _money(b["approved_daily_cap"]): R.append(f"daily budget {MN.q(tot, m.currency)} exceeds the approved daily cap {b['approved_daily_cap']}")
    if b.get("approved_days") is not None and m.days > int(b["approved_days"]): R.append(f"{m.days} days exceeds the approved duration {b['approved_days']}")
    if b.get("approved_total_cap") is not None and tot * m.days > _money(b["approved_total_cap"]): R.append(f"max total {MN.q(tot * m.days, m.currency)} exceeds the approved total cap {b['approved_total_cap']}")
    for s in m.stages:
        if s.daily_budget is not None and _money(s.daily_budget) < 0: R.append(f"{s.key}: negative budget")
        if s.buying == "ABO" and s.creatives and s.daily_budget:
            alloc = m.allocation(s)
            if sum(alloc, Decimal(0)) != MN.q(s.daily_budget, m.currency): R.append(f"{s.key}: ad-set allocation does not sum to the stage budget")
            if min(alloc) < 1: R.append(f"{s.key}: {min(alloc)}/day per ad set is under the provider minimum")
    if not m.link or not m.link.startswith("https://"):
        if any(s.event for s in m.stages): R.append("direct-response stage needs an https:// landing link")
    return {"status": "BLOCKED" if R else "OK", "reasons": R, "warnings": W, "capabilities": caps, "fingerprint": m.fingerprint()}

def _strategy_rules(m, acc):
    R = []
    if m.strategy == "thunderdome":
        s = m.stages[0]
        if s.buying != "ABO" or m.toggles.get("cbo") or m.toggles.get("advantage_campaign_budget"): R.append("thunderdome: ABO only (CBO / Advantage+ campaign budget off)")
        if not s.exclusions: R.append("thunderdome: every ad set needs its own 3-second-view exclusion")
        if s.audience.get("kind") in ("custom", "generic", "saved_audience") or s.audience.get("substitute_for_exclusion"):
            R.append("thunderdome: the own-video exclusions cannot be replaced by a generic/saved audience")
        if not m.bidding or any(b != m.bidding for b in (m.extras.get("bidding_per_adset") or [m.bidding])): R.append("thunderdome: one bidding mode across all ad sets")
        if m.toggles.get("advantage_creative", False): R.append("thunderdome: Advantage creative toggles must be off")
        if not m.toggles.get("restrictions_respected", True): R.append("thunderdome: age/gender/geo restrictions must be respected on every ad set")
    if m.strategy == "forester":
        b1, dr, b2 = m.stage("bin1"), m.stage("dr"), m.stage("bin2")
        n = len(b1.creatives) if b1 else 0
        if not 5 <= n <= 12: R.append(f"forester bin 1 needs 5-12 unique videos (has {n})")
        if b1 and any((m.creative(r) or Creative(r, "image")).kind != "video" for r in b1.creatives): R.append("forester bin 1 is video only")
        if b2 and b1 and set(b2.creatives) & set(b1.creatives): R.append("forester bin 2 must be a DIFFERENT value bin from bin 1")
        if b2 and not b2.creatives: R.append("forester bin 2 has no creatives")
        if dr and not dr.creatives: R.append("forester stage 2 needs direct-response creatives")
        for s in m.stages:
            if s.buying != "ABO": R.append(f"forester {s.key}: ABO only (no CBO substitution without an explicit reviewed strategy change)")
        if b1 and b1.audience.get("kind") not in ("lookalike_stack", "cold_fit"): R.append("forester bin 1 audience must be a declared lookalike stack or the honest cold fallback")
        if dr and b2 and ("bin2" not in dr.concurrent_with or "dr" not in b2.concurrent_with): R.append("forester stage 2 = DR and bin 2 run concurrently")
        if b1 and any(_aud(acc, k) is not None and _aud(acc, k).get("size", 0) < WARM_MIN_AUDIENCE for k in ("warm_pool",)) and (b2 and b2.daily_budget and _money(b2.daily_budget) > _money(b1.daily_budget)):
            R.append("forester bin 2 cannot scale ahead of the warm volume bin 1 has produced")
    if m.strategy == "hammer":
        sf = m.stage("shortform")
        if not sf: R.append("hammer: shortform stage missing"); return R
        if sf.buying != "CBO": R.append("hammer shortform is CBO")
        if sf.audience.get("expansion"): R.append("hammer: audience expansion must be OFF")
        if not sf.exclusions: R.append("hammer: each ad set excludes its own 3-second viewers")
        for r in sf.creatives:
            c = m.creative(r)
            if c and c.kind != "existing_post": R.append(f"hammer: {r} must be a licensed existing post (crossposted IG->FB)")
            if c and c.pillar not in HAMMER_PILLARS: R.append(f"hammer: {r} has no content pillar (questions / second-layer questions / objections / expectations)")
        pillars = {m.creative(r).pillar for r in sf.creatives if m.creative(r)}
        missing = [p for p in HAMMER_PILLARS if p not in pillars]
        if missing: R.append("hammer: content must cover all four pillars; missing " + ", ".join(missing))
        if sf.audience.get("kind") != "cohort": R.append("hammer: audience is the post-action recent cohort")
        lf = m.stage("longform")
        if lf:
            n = len(lf.creatives)
            if n < 6: R.append(f"hammer long-form needs a real 6-12+ library (has {n})")
            if lf.buying not in ("ABO", "CBO"): R.append("hammer long-form is ABO or CBO")
    if m.strategy == "venus":
        order = [s.key for s in sorted(m.stages, key=lambda s: s.order)]
        if order[:3] != ["v1", "v2", "v3"] or order[3:] not in (["dr", "value_bin"], ["value_bin", "dr"]): R.append(f"venus order must be v1 -> v2 -> v3.x -> warm DR + value bin (got {order})")
        v1, v2, v3, dr = m.stage("v1"), m.stage("v2"), m.stage("v3"), m.stage("dr")
        for s in (v1, v2, v3):
            for r in (s.creatives if s else []):
                c = m.creative(r)
                if c and (c.cta or "").upper() not in ("", "NO_BUTTON", "LEARN_MORE", "WATCH_MORE") or (c and _has_sales_cta(c)): R.append(f"venus {s.key}: {r} has a CTA in introductory content")
        if v3:
            cats = {m.creative(r).category for r in v3.creatives if m.creative(r) and m.creative(r).category}
            if len(cats) < 3: R.append(f"venus video 3 needs at least 3 distinct category reason variants (has {len(cats)})")
        if dr and not 3 <= len(dr.creatives) <= 5: R.append(f"venus warm DR wants 3-5 hooks (has {len(dr.creatives)})")
        if m.extras.get("attention_goal_seconds", 10) != 10: R.append("venus attention goal is 10 seconds watched")
    if m.strategy == "harvester":
        for s in m.stages:
            if s.key == "post_purchase":
                for r in s.creatives:
                    c = m.creative(r)
                    w = (c and (m.extras.get("creative_windows") or {}).get(r)) or None
                    if c and _has_sales_cta(c) and w == "education": R.append(f"harvester: {r} is an upsell inside the education window")
            if "website" in (s.audience.get("events") or []) and s.audience.get("dwell_as_watch"): R.append(f"harvester {s.key}: time on page is not a watch event")
        if not m.extras.get("offer_exists", True): R.append("harvester: upsell window needs an actual offer")
    if m.strategy == "cyclic":
        if not m.stages: R.append("cyclic: no honest rungs available for this funnel (nothing to optimise for)")
        if any(r["event"] == "SCHEDULE" and r["included"] and not (m.extras.get("member_funnel") or {}).get("confirmed_booking_step", True) for r in m.extras.get("ladder", [])):
            R.append("cyclic: SCHEDULE rung on a request-only funnel")
    return R

# ------------------------------------------------------------------ compile -> provider payloads (Meta Graph shapes meta_ads uses)
def _targeting(m, s, acc, exclusion=None):
    t = {"geo_locations": {"countries": list(m.countries)}, "age_min": int(m.age[0]), "age_max": int(m.age[1]),
         "targeting_automation": {"advantage_audience": 1 if s.audience.get("expansion") else 0}}
    if isinstance(m.placements, list) and m.placements:
        t["publisher_platforms"] = list(m.placements)
        if "facebook" in m.placements: t["facebook_positions"] = ["feed", "story", "facebook_reels"]
        if "instagram" in m.placements: t["instagram_positions"] = ["stream", "story", "reels"]
    inc = [{"id": _aud(acc, k)["id"]} for k in s.includes if _aud(acc, k) and _aud(acc, k).get("id")]
    if s.audience.get("kind") == "cohort" and _aud(acc, s.audience.get("key")): inc = [{"id": _aud(acc, s.audience["key"])["id"]}]
    if inc: t["custom_audiences"] = inc
    exc = [{"id": _aud(acc, k)["id"]} for k in s.suppress if _aud(acc, k) and _aud(acc, k).get("id")]
    if exclusion and exclusion.audience_id: exc.append({"id": exclusion.audience_id})
    if exc: t["excluded_custom_audiences"] = exc
    if s.audience.get("kind") == "lookalike_stack": t["lookalike_sources"] = list(s.audience.get("sources") or [])
    return t

def _pay(op, edge, params, m, stage, phase, idem, **extra):
    return {"op": op, "edge": edge, "params": params, "outgoing": True, "approval_required": True, "strategy": m.strategy, "stage": stage, "phase": phase,
            "idem": f"{IDEM_SALT}:{m.fingerprint()}:{idem}", **extra}

def compile(manifest, account_state, member=None, strict=True):
    """Manifest -> ordered provider payload list. Raises Blocked when validate() says BLOCKED (strict), so a blocked plan never compiles to
    a weakened one. Phases: upload -> campaign (PAUSED) -> adsets (PAUSED) -> creatives -> ads (PAUSED) -> audiences (3s exclusions, after
    publish) -> attach exclusions -> activate. Every payload is outgoing + approval_required."""
    m, acc = manifest, account_state or {}
    v = validate(m, member, acc)
    if v["status"] == "BLOCKED" and strict: raise Blocked(v["reasons"], v["warnings"])
    out = []; aid = f"act_{m.account_id}"
    for s in sorted(m.stages, key=lambda s: s.order):
        alloc = m.allocation(s) if s.daily_budget is not None else []
        camp = {"name": f"{m.strategy.title()} · {s.label} · {m.member_id}", "objective": s.objective, "status": "PAUSED", "special_ad_categories": list(m.special_ad_categories or []),
                "buying_type": "AUCTION"}
        if s.buying == "CBO": camp["daily_budget"] = _minor(s.daily_budget or 0, m.currency); camp["bid_strategy"] = m.bidding
        else: camp["is_adset_budget_sharing_enabled"] = False
        out.append(_pay("create_campaign", f"{aid}/campaigns", camp, m, s.key, "campaign", f"{s.key}-c", buying=s.buying, manifest_version=m.version,
                        currency=m.currency))
        for i, ref in enumerate(s.creatives):
            c = m.creative(ref); ex = next((e for e in s.exclusions if e.creative_ref == ref), None)
            if c.kind == "video": out.append(_pay("upload_video", f"{aid}/advideos", {"path": c.path, "name": f"{m.strategy}:{ref}"}, m, s.key, "upload", f"{s.key}-v{i}"))
            if c.kind in ("video", "image") and (c.thumb or c.kind == "image"): out.append(_pay("upload_image", f"{aid}/adimages", {"path": c.thumb or c.path}, m, s.key, "upload", f"{s.key}-t{i}"))
            d = {"name": f"AS{i + 1:02d} · {ref} · {s.key}", "campaign_id": f"<{s.key}-c>", "billing_event": "IMPRESSIONS", "optimization_goal": s.optimization_goal,
                 "bid_strategy": m.bidding, "targeting": _targeting(m, s, acc, ex), "status": "PAUSED", "days": m.days}
            if s.buying == "ABO": d["daily_budget"] = _minor(alloc[i] if i < len(alloc) else 0, m.currency)
            if s.optimization_goal == "OFFSITE_CONVERSIONS": d["promoted_object"] = {"pixel_id": m.pixel_id, "custom_event_type": s.event or "LEAD"}
            out.append(_pay("create_adset", f"{aid}/adsets", d, m, s.key, "adset", f"{s.key}-s{i}", creative_ref=ref, one_creative_per_adset=True))
            if c.kind == "existing_post": story = {"object_story_id": f"{m.page_id}_{c.post_id}"}
            elif c.kind == "video": story = {"page_id": m.page_id, "video_data": {"video_id": f"<{s.key}-v{i}>", "image_hash": f"<{s.key}-t{i}>", "title": c.headline, "message": c.text,
                                                                                   **({"call_to_action": {"type": c.cta, "value": {"link": m.link}}} if c.cta and c.cta != "NO_BUTTON" else {})}}
            else: story = {"page_id": m.page_id, "link_data": {"image_hash": f"<{s.key}-t{i}>", "link": m.link, "message": c.text, "name": c.headline,
                                                               **({"call_to_action": {"type": c.cta, "value": {"link": m.link}}} if c.cta and c.cta != "NO_BUTTON" else {})}}
            out.append(_pay("create_adcreative", f"{aid}/adcreatives", {"name": f"CR{i + 1:02d} · {ref}", "object_story_spec": story}, m, s.key, "creative", f"{s.key}-k{i}", creative_ref=ref))
            out.append(_pay("create_ad", f"{aid}/ads", {"name": f"Ad{i + 1:02d} · {ref} · {s.key}", "adset_id": f"<{s.key}-s{i}>", "creative": {"creative_id": f"<{s.key}-k{i}>"}, "status": "PAUSED"},
                            m, s.key, "ad", f"{s.key}-a{i}", creative_ref=ref))
        for i, e in enumerate(s.exclusions):   # after publish: the 3-second-view audience per video, paired across identities, then attached as an exclusion
            if not e.audience_id:
                out.append(_pay("create_custom_audience", f"{aid}/customaudiences", {"name": f"3sec VV · {e.creative_ref} · {s.key}", "subtype": "ENGAGEMENT", "prefill": True,
                                "retention_days": e.retention_days, "rule": {"event_name": "video_view", "video_ref": e.video_ref, "identities": list(e.identities)}},
                                m, s.key, "audience", f"{s.key}-x{i}", creative_ref=e.creative_ref, prerequisite="videos published and processed first (STOP for Builder)",
                                wire_shape_verified=False))
            out.append(_pay("update_adset_targeting", f"<{s.key}-s{i}>", {"targeting": {**_targeting(m, s, acc, None), "excluded_custom_audiences":
                            (_targeting(m, s, acc, None).get("excluded_custom_audiences") or []) + [{"id": e.audience_id or f"<{s.key}-x{i}>"}]}}, m, s.key, "attach_exclusion", f"{s.key}-e{i}",
                            creative_ref=e.creative_ref, binding=e.key()))
        act_ok = all(e.audience_id for e in s.exclusions) if s.exclusions else True
        out.append(_pay("activate", f"<{s.key}-c>", {"status": "ACTIVE", "cascade": ["ads", "adsets", "campaign"]}, m, s.key, "activate", f"{s.key}-go",
                        allowed_now=act_ok, why="" if act_ok else "exclusion audiences must exist and be attached before activation"))
    return out

def _minor(v, currency="GBP"):
    """Exact provider minor units (pence/cents), ROUND_HALF_EVEN, never via float * 100."""
    return MN.to_minor(_money(v), currency)

# ------------------------------------------------------------------ strategy-aware fatigue (25/26)
def fatigue_check(policy, frequency, ctr=None, ctr_prev=None):
    """policy: FrequencyPolicy | dict | None. Warm retargeting stages have fatigue_above=None: a high frequency there is the goal, not fatigue.
    None policy = the generic cold rule (frequency > 3)."""
    p = policy.to_dict() if isinstance(policy, FrequencyPolicy) else dict(policy or {"stage": "cold", "fatigue_above": GENERIC_FATIGUE_ABOVE, "window_hours": 168})
    f = float(frequency or 0)
    out = {"stage": p.get("stage", "cold"), "frequency": f, "fatigue": False, "below_target": False, "above_target": False, "why": ""}
    fa = p.get("fatigue_above")
    if fa is not None and f > float(fa): out.update(fatigue=True, why=f"frequency {f:.1f} > {fa} on a {out['stage']} creative: refresh the hook/angle (pausing is a separate approval)")
    if p.get("target_min") is not None and f < float(p["target_min"]): out.update(below_target=True, why=f"frequency {f:.1f} is under the {p['target_min']}-{p.get('target_max')} target for this warm window: raise budget or tighten the audience (approval)")
    if p.get("target_max") is not None and f > float(p["target_max"]) and fa is None: out.update(above_target=True, why=f"frequency {f:.1f} is above the {p['target_max']} target: fine for warm retargeting, watch CTR, not fatigue")
    if ctr is not None and ctr_prev and float(ctr) < float(ctr_prev) * 0.6: out.update(ctr_drop=True, why=(out["why"] + "; " if out["why"] else "") + f"CTR fell from {ctr_prev}% to {ctr}%")
    if not out["why"]: out["why"] = "frequency within policy"
    return out

# ------------------------------------------------------------------ scaling / allocation (26)
PORTFOLIO_ROLES = ("foundation", "scaling", "testing", "optimization")
PORTFOLIO_RANGES = {"foundation": (80, 90), "scaling": (10, 20), "testing": (10, 10), "optimization": (5, 20)}   # ad_scaling.txt 513-546 as taught (ranges, not disjoint sums)

def portfolio(allocations, mode="growth"):
    """An explicit coherent portfolio: named roles, percentages that sum to 100 (never more), each role a conscious choice. The SOP's ranges
    (80-90 + 10 + 10-20 ...) can exceed 100 if summed blindly; this refuses that reading."""
    a = {k: MN.D(v) for k, v in (allocations or {}).items()}
    R = []
    unknown = [k for k in a if k not in PORTFOLIO_ROLES]
    if unknown: R.append("unknown portfolio roles: " + ", ".join(unknown))
    tot = sum(a.values(), Decimal(0))   # exact: 33.3 + 33.3 + 33.4 is exactly 100
    if tot > 100: R.append(f"allocations sum to {tot}% (> 100%): pick one coherent split, don't sum the SOP's ranges")
    if tot < 100: R.append(f"allocations sum to {tot}% (< 100%): the remainder is unallocated; say where it goes")
    if a and "foundation" not in a: R.append("no foundation allocation: proven winners carry the majority of spend")
    W = [f"{k} {v}% is outside the taught {lo}-{hi}% range" for k, v in a.items() for lo, hi in [PORTFOLIO_RANGES.get(k, (0, 100))] if not lo <= v <= hi]
    return {"status": "BLOCKED" if R else "OK", "reasons": R, "warnings": W, "total_pct": MN.num(tot), "mode": mode}

def budget_change(current_daily, proposed_daily, *, approved_daily_cap, current_days, proposed_days, approved_days, profitable, learning_window_days, days_running,
                  cash_available_total=None, max_daily_raise=MAX_DAILY_RAISE):
    """A proposed budget change against the explicit constraints. Nothing here executes: the caller turns an OK into an approval card."""
    cur, new = _money(current_daily), _money(proposed_daily)
    R, W = [], []
    if approved_daily_cap is not None and new > _money(approved_daily_cap): R.append(f"{new}/day exceeds the approved daily cap {approved_daily_cap}")
    if proposed_days != current_days:
        if approved_days is None or int(proposed_days) > int(approved_days): R.append(f"duration {proposed_days} days exceeds the approved {approved_days}: a longer run is a new approval, not a side effect of a raise")
    if cash_available_total is not None and new * int(proposed_days) > _money(cash_available_total): R.append(f"max total {MN.qd(new * int(proposed_days), 2)} exceeds available cash {cash_available_total}")
    if new > cur:
        if cur and (new / cur - 1) > MN.D(max_daily_raise): R.append(f"raise of {MN.qd((new / cur - 1) * 100, 0)}% a day exceeds the {int(MN.D(max_daily_raise) * 100)}% rule (if_this_then_that)")
        if profitable is False: R.append("not profitable at the current spend: do not raise")
        if days_running is not None and learning_window_days and float(days_running) < float(learning_window_days): R.append(f"still inside the learning window ({days_running} of {learning_window_days} days): judge later, don't raise yet")
    if new < cur and profitable: R.append("profitable: never cut or switch off something that is making money")
    return {"status": "BLOCKED" if R else "OK", "reasons": R, "warnings": W, "delta": MN.num(MN.qd(new - cur, 2)), "executed": False, "kind": "proposed_change"}

def kill_check(row):
    """Never kill profitable low-CTR; strategy-aware: a warm stage's high frequency is not a kill reason."""
    cpr, target, ctr = row.get("cpr"), row.get("target"), row.get("ctr")
    if cpr is not None and target is not None and MN.D(cpr) <= MN.D(target): return {"kill": False, "why": "profitable: keep; refresh the creative if CTR is low"}
    f = fatigue_check(row.get("policy"), row.get("frequency"), ctr, row.get("ctr_prev"))
    if row.get("spend") is not None and target is not None and MN.D(row["spend"]) < MN.D(target): return {"kill": False, "why": "has not spent one target cost per result yet"}
    if f["fatigue"] and row.get("results", 1) == 0: return {"kill": True, "why": "cold fatigue with no results (proposal for approval)", "fatigue": f}
    return {"kill": False, "why": f["why"], "fatigue": f}

PROHIBITED = re.compile(r"\b(fake|new|second|another) (business|ad|ads?) (identity|account|manager)\b|\bcircumvent\b|\bevade\b.*\bsuspension\b|\bban evasion\b|\bagency account rental\b|\bfox[- ]tag\b", re.I)

def refuse_prohibited(text):
    """ad_scaling: no fake business identities, suspension evasion or undocumented paid intermediaries. Returns a refusal or None."""
    if PROHIBITED.search(text or ""): return {"refused": True, "why": "This would mean a fake identity, suspension evasion or an undocumented paid intermediary. Not something I build; appeal through the platform's own process."}
    return None

# ------------------------------------------------------------------ Hammer booking-window emails (25-H) + Harvester windows (25-R)
def hammer_email_plan(booking_at, now, *, existing_reminders, quiet_hours=(21, 8), per_day=6, cap=15, state="booked", tz_offset_hours=0):
    """A reviewable plan, not a broadcast: up to `per_day` value emails a day inside the booking window, counted WITH the existing reminders
    and kept under `cap`; nothing inside the recipient's quiet hours; empty when the booking is cancelled/purchased/opted out/revoked."""
    if state in ("cancelled", "purchased", "opted_out", "revoked", "no_booking"): return {"emails": [], "stopped": state, "total_with_reminders": int(existing_reminders)}
    b = booking_at if isinstance(booking_at, dt.datetime) else dt.datetime.fromisoformat(booking_at)
    n = now if isinstance(now, dt.datetime) else dt.datetime.fromisoformat(now)
    budget = max(0, cap - 1 - int(existing_reminders))   # strictly under the cap
    q0, q1 = quiet_hours; out = []
    t = n.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1); day_count = {}
    while t < b and len(out) < budget:
        h = (t.hour + tz_offset_hours) % 24
        quiet = (h >= q0 or h < q1) if q0 > q1 else (q0 <= h < q1)
        d = t.date()
        if not quiet and day_count.get(d, 0) < per_day:
            out.append({"at": t.isoformat(), "kind": "value", "pillar": HAMMER_PILLARS[len(out) % 4], "stop_if": ["cancelled", "purchased", "opted_out", "revoked", "rescheduled"]})
            day_count[d] = day_count.get(d, 0) + 1
        t += dt.timedelta(hours=2 if not quiet else 1)
    return {"emails": out, "total_with_reminders": len(out) + int(existing_reminders), "cap": cap, "per_day": per_day, "quiet_hours": list(quiet_hours), "booking_at": b.isoformat(), "activated": False}

def harvester_window(days_since_entry, *, offer_exists, resources_ok, purchased=None, refunded=False, thank_you_page_seen=False):
    """Which Harvester window a customer is in and what is allowed there. A confirmed purchase/refund overrides the thank-you page signal."""
    if refunded: return {"window": "refunded", "upsell": False, "why": "refund confirmed: no upsell, thank-you page signal ignored"}
    if purchased is False and thank_you_page_seen: return {"window": "unconfirmed", "upsell": False, "why": "thank-you page seen but no confirmed purchase: treated as not purchased"}
    d = int(days_since_entry)
    for key, lo, hi, up, what in HARVESTER_WINDOWS:
        if lo <= d <= hi:
            ok = up and bool(offer_exists) and bool(resources_ok)
            return {"window": key, "day": d, "upsell": ok, "why": what + ("" if ok or not up else "; blocked: " + ("no actual offer" if not offer_exists else "resources not ready"))}
    return {"window": "beyond", "day": d, "upsell": False, "why": "beyond 365 days: re-entry needs a new payment/permission event"}

def watch_event(event):
    """dwell != watch: only native watch events count toward a video-view transition; a partial/unknown watch does not advance anyone."""
    e = (event or {}); name = str(e.get("name") or "").lower()
    if name in ("video_view_10s", "video_view_15s", "thruplay", "video_view_3s") and e.get("confirmed", True): return {"advance": True, "pool": "warm", "event": name}
    if name in ("time_on_page", "dwell", "page_view"): return {"advance": False, "why": "time on page is not a watch event"}
    return {"advance": False, "why": "partial or unknown watch event"}


# ------------------------------------------------------------------ Thunder Dome judgement: learning evidence, winners, decline exceptions
DECLINE_EXCEPTIONS = {"holiday": "seasonal holiday slowdown", "external_slowdown": "market-wide / platform-wide slowdown",
                      "tracking_outage": "tracking or pixel outage (the results are unknown, not low)", "offer_change": "the offer or page changed"}

def thunderdome_judgement(row, *, historical_cpr=None, learning_window_days=None, days_running=None, target_cpr=None):
    """One ad set in the dome. Too early until it has spent >= one historical cost per result (else the account's learning window,
    else 2-3 days). A winner (cost per result at or under target) is preserved in place and never paused. Returns a proposal, never an action."""
    spend = MN.D(row.get("spend") or 0); results = int(row.get("results") or 0)
    if historical_cpr not in (None, ""):
        if spend < MN.D(historical_cpr): return {"verdict": "too_early", "why": f"spent {spend} of one historical cost per result ({historical_cpr})", "executed": False}
    elif learning_window_days is not None:
        if days_running is None or MN.D(days_running) < MN.D(learning_window_days): return {"verdict": "too_early", "why": "inside the account's learning window", "executed": False}
    elif days_running is None or MN.D(days_running) < 2: return {"verdict": "too_early", "why": "no learning evidence: judge after 2-3 days", "executed": False}
    cpr = MN.div(spend, results) if results else MN.UNKNOWN
    if target_cpr is not None and cpr != MN.UNKNOWN and cpr <= MN.D(target_cpr):
        return {"verdict": "winner", "why": f"cost per result {MN.qd(cpr, 2)} <= target {target_cpr}: keep it running in this campaign; scale in place",
                "preserve": True, "executed": False}
    return {"verdict": "review", "why": "past the learning evidence and not a winner: propose pausing for owner approval", "propose": "pause", "executed": False}


def campaign_decline(series, context=None, *, min_days=3):
    """series: daily [{"results": n, "cpr": x}] oldest first. Campaign-level decline (volume down AND cost up for >= min_days) is the
    relaunch signal, unless a context exception explains it (holiday / external slowdown / tracking outage / offer change)."""
    xs = list(series or [])[-(min_days + 1):]
    if len(xs) < min_days + 1: return {"decline": False, "why": "not enough days to call a decline", "relaunch_signal": False}
    down = all(xs[i + 1]["results"] < xs[i]["results"] for i in range(len(xs) - 1))
    up = all(MN.D(xs[i + 1]["cpr"]) > MN.D(xs[i]["cpr"]) for i in range(len(xs) - 1))
    if not (down and up): return {"decline": False, "why": "volume and cost are not both worsening", "relaunch_signal": False}
    ctx = [c for c in (context or []) if c in DECLINE_EXCEPTIONS]
    if ctx:
        return {"decline": True, "relaunch_signal": False, "exception": ctx,
                "why": "decline explained by " + ", ".join(DECLINE_EXCEPTIONS[c] for c in ctx) + ": hold, do not relaunch"}
    return {"decline": True, "relaunch_signal": True, "executed": False,
            "why": f"volume down and cost up for {min_days} days: propose a relaunch (approval card); winners keep running"}


# ------------------------------------------------------------------ approved transitions (evidence-gated proposals)
def transition(manifest, frm, to, evidence):
    """Is moving spend/attention from stage `frm` to `to` an approved transition, and does the OBSERVED evidence support it?
    evidence: {"warm_pool_size", "event", "event_confirmed", "purchase_confirmed", "days_in_frame", "new_warm_volume",
    "proposed_daily", "source_daily"}. Returns a proposal verdict; nothing executes."""
    m = manifest; ev = dict(evidence or {})
    allowed = [(a, z, e) for a, z, e in APPROVED_TRANSITIONS.get(m.strategy, []) if a == frm and z == to]
    if not allowed: return {"allowed": False, "why": f"{m.strategy}: {frm} -> {to} is not an approved transition", "executed": False}
    R = []
    if m.strategy in ("forester", "venus", "harvester") and to != "post_purchase" and not (m.strategy == "harvester" and frm == "bin1"):
        want = ROLE_EVENTS[m.strategy].get("warm_entry")
        want = want if isinstance(want, tuple) else (want,)
        if ev.get("event") not in want: R.append(f"warm entry must be one of {want}; {ev.get('event')!r} is a different native event")
        if not ev.get("event_confirmed"): R.append("the watch/engagement event is partial or unconfirmed: nobody advances")
        size = ev.get("warm_pool_size")
        if size is None: R.append("warm pool size unknown (no readback): blocked")
        elif int(size) < 100: R.append(f"warm pool has {size} people (< provider minimum 100)")
    if m.strategy == "forester" and to == "bin2":
        nw = ev.get("new_warm_volume")
        if nw is None: R.append("new warm volume not observed: bin 2 cannot scale")
        elif (ev.get("proposed_daily") is not None and ev.get("source_daily") is not None
              and MN.D(ev["proposed_daily"]) > MN.D(ev["source_daily"]) and int(nw) < WARM_MIN_AUDIENCE):
            R.append("bin 2 cannot outscale bin 1 before the warm pool has grown")
    if m.strategy == "harvester" and to == "post_purchase" and not ev.get("purchase_confirmed"):
        R.append("only a confirmed purchase moves someone to the customer windows (a thank-you page view does not)")
    if m.strategy == "harvester" and frm == "bin1" and to == "dr" and int(ev.get("days_in_frame") or 0) < 3:
        R.append("the 3-5 day warm frame has not elapsed")
    return {"allowed": not R, "why": "; ".join(R) or allowed[0][2], "proposal_only": True, "executed": False}


# ------------------------------------------------------------------ readback: compiled payload vs provider state
def verify_readback(manifest, payloads, readback):
    """Compare what was proposed with what the provider reports back. readback: {"campaigns": {stage: {...}},
    "adsets": {creative_ref: {...}}, "ads_per_adset": {creative_ref: n}}. No readback (None / empty) is UNKNOWN, never success."""
    m = manifest
    if not readback: return {"status": "UNKNOWN", "mismatches": [], "why": "no provider readback yet: the staged write is not confirmed"}
    mm = []
    for p in payloads:
        if p["op"] == "create_campaign":
            c = (readback.get("campaigns") or {}).get(p["stage"])
            if not c: mm.append(f"{p['stage']}: campaign not found on readback"); continue
            if p["buying"] == "ABO" and c.get("daily_budget"): mm.append(f"{p['stage']}: ABO campaign carries a campaign budget (CBO substituted)")
            if p["buying"] == "CBO" and int(c.get("daily_budget") or 0) != p["params"].get("daily_budget"):
                mm.append(f"{p['stage']}: campaign budget differs from the approved {p['params'].get('daily_budget')}")
            if list(c.get("special_ad_categories") or []) != list(p["params"].get("special_ad_categories") or []): mm.append(f"{p['stage']}: special_ad_categories differ")
            if c.get("status") not in ("PAUSED", None): mm.append(f"{p['stage']}: campaign is {c.get('status')} before activation approval")
        elif p["op"] == "create_adset":
            a = (readback.get("adsets") or {}).get(p["creative_ref"])
            if not a: mm.append(f"{p['stage']}: ad set for {p['creative_ref']} not found on readback"); continue
            if "daily_budget" in p["params"] and int(a.get("daily_budget") or -1) != p["params"]["daily_budget"]:
                mm.append(f"{p['creative_ref']}: ad-set budget {a.get('daily_budget')} != approved {p['params']['daily_budget']} minor units")
            if a.get("status") not in ("PAUSED", None): mm.append(f"{p['creative_ref']}: ad set is {a.get('status')} before activation approval")
            got = int(((a.get("targeting") or {}).get("targeting_automation") or {}).get("advantage_audience", 0))
            if got != p["params"]["targeting"]["targeting_automation"]["advantage_audience"]: mm.append(f"{p['creative_ref']}: audience expansion setting differs")
            n = (readback.get("ads_per_adset") or {}).get(p["creative_ref"])
            if n is not None and int(n) != 1: mm.append(f"{p['creative_ref']}: {n} ads in the ad set (one creative per ad set)")
        elif p["op"] == "update_adset_targeting":
            a = (readback.get("adsets") or {}).get(p["creative_ref"]) or {}
            ids = {x.get("id") for x in (a.get("targeting") or {}).get("excluded_custom_audiences") or []}
            want = p["params"]["targeting"]["excluded_custom_audiences"][-1]["id"]
            if not str(want).startswith("<") and want not in ids: mm.append(f"{p['creative_ref']}: own-video exclusion {want} not attached")
    return {"status": "MISMATCH" if mm else "VERIFIED", "mismatches": mm, "manifest_fp": m.fingerprint(), "version": m.version}


# ------------------------------------------------------------------ exec_hub proposal (the ONLY execution path)
def stage_proposal_payload(manifest, account_state, member, stage_key):
    """The exact payload an owner approves for one stage: compiled provider steps + exact budget + tenant/account/member binding."""
    m = manifest
    pl = [p for p in compile(m, account_state, member) if p["stage"] == stage_key]
    st = m.stage(stage_key)
    if not pl or st is None: raise Blocked([f"stage {stage_key!r} has nothing to propose"])
    daily = MN.q(st.daily_budget or 0, m.currency)
    return {"platform": "meta", "account": f"act_{str(m.account_id).removeprefix('act_')}", "tenant": m.tenant, "member": m.member_id,
            "strategy": m.strategy, "stage": stage_key, "manifest_version": m.version, "manifest_fp": m.fingerprint(), "currency": m.currency,
            "days": int(m.days), "daily_budget": str(daily), "max_total": str(MN.q(daily * int(m.days), m.currency)),
            "was": "0.00",   # a new stage spends nothing today; spend_guard sizes the delta from this
            "allocation_minor": [MN.to_minor(a, m.currency) for a in m.allocation(st)], "steps": pl,
            "readback_required": list(m.readback_required), "prerequisites": list(st.prerequisites)}


def propose_stage(manifest, account_state, member, stage_key, user, thread_id=None):
    """Validate -> compile -> ONE exec_hub proposal (area adsfix_meta, op launch_strategy, gate spend). It waits for the owner's tap and is
    registered with spend_guard; this function never executes anything. A BLOCKED manifest raises Blocked before anything is queued."""
    from . import exec_hub as hub
    payload = stage_proposal_payload(manifest, account_state, member, stage_key)
    hub.load_areas()
    return hub.propose("adsfix_meta", "launch_strategy", json.loads(json.dumps(payload, default=str)), user, thread_id)
