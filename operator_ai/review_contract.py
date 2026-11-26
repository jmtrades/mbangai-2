"""One review contract for every asset review (ad, funnel page, VSL, webinar, Loom, DM, sales call, email, landing page).

A reviewer returns (or embeds) a ReviewResult. validate() is the single gate: it returns the list of problems in plain words, and
check() raises ReviewInvalid when there are any. Rules that hold for every asset:
  - exactly one constraint, at least one "do not do yet", an attack point of 7 to 14 days, a confidence level;
  - every line fix quotes the reviewed text VERBATIM (whitespace-normalised), names the problem and gives the fix;
  - scores are 0-10 per criterion;
  - no rewrite (line fix or ad variant) carries an income claim, a guarantee or fake scarcity (guardrails.scan);
  - every citation has the one citation shape, or the result says no_source.
Per asset: ads carry exactly 3 variants that each change exactly one dimension, plus a test plan of one campaign with the control and
3 ad sets; a VSL says whether to rewrite the whole thing or one section, with the reason; a webinar walks the whole chain in order."""
from __future__ import annotations
import re
from dataclasses import dataclass, field, asdict

ASSET_TYPES = ("ad", "funnel_page", "vsl", "webinar", "loom", "dm", "sales_call", "email", "landing_page")
CONFIDENCE = ("low", "med", "high")
DIMENSIONS = ("hook", "body", "cta", "visual")
VSL_SCOPES = ("rewrite whole", "one section")
WEBINAR_CHAIN = ("promise", "registration", "confirmation", "reminders", "attendance", "retention", "pitch", "booking/checkout", "replay", "follow-up")
CITATION_KINDS = ("lesson", "sop", "library", "member_file", "web")
_BLOCK_GROUPS = ("claims", "pricing", "identity", "deception")
_SCARCITY = "deadline or limited capacity"   # a reviewer's own rewrite has no real basis for a deadline or a seat count, so it never adds one


class ReviewInvalid(ValueError):
    def __init__(self, problems): self.problems = list(problems); super().__init__("; ".join(self.problems))


@dataclass
class ReviewResult:
    asset_type: str
    constraint: str
    facts: list = field(default_factory=list)
    assumptions: list = field(default_factory=list)
    ranked_constraints: list = field(default_factory=list)
    do_not_do_yet: list = field(default_factory=list)
    attack_point: dict = field(default_factory=dict)          # {"action": str, "days": 7..14}
    confidence: str = "low"
    would_change_my_mind: list = field(default_factory=list)
    line_fixes: list = field(default_factory=list)            # [{"quote", "problem", "fix", "citation", ("t_start", "t_end")}]
    scores: dict = field(default_factory=dict)                # {criterion: 0..10}
    variants: list = field(default_factory=list)              # ads only
    test_plan: dict = field(default_factory=dict)             # ads only
    vsl_scope: dict = field(default_factory=dict)             # VSL only: {"scope", "reason"}
    chain: list = field(default_factory=list)                 # webinar only: [{"step", "finding"}]
    citations: list = field(default_factory=list)
    no_source: bool = False
    demo: bool = False

    def as_dict(self): return asdict(self)

    @classmethod
    def from_dict(cls, d):
        d = dict(d or {}); known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


def _norm(s): return re.sub(r"\s+", " ", str(s or "")).strip()
def _text(x): return isinstance(x, str) and bool(x.strip())
def quoted(quote, source):
    """True when the quote is in the reviewed text word for word (runs of whitespace count as one space)."""
    q = _norm(quote)
    return bool(q) and q in _norm(source)


def _claims(text):
    try:
        from . import guardrails
        return [f for f in guardrails.scan(text or "") if f.get("group") in _BLOCK_GROUPS
                or (f.get("group") == "review" and str(f.get("rule") or "").startswith(_SCARCITY))]
    except Exception:
        return []


def _citation_problems(c, where):
    out = []
    if not isinstance(c, dict): return [f"{where}: a citation must be an object"]
    if not re.fullmatch(r"S\d+", str(c.get("ref") or "")): out.append(f"{where}: citation ref must look like S1")
    if c.get("kind") not in CITATION_KINDS: out.append(f"{where}: citation kind must be one of {', '.join(CITATION_KINDS)}")
    for k in ("label", "locator", "verbatim"):
        if not _text(c.get(k)): out.append(f"{where}: citation needs {k}")
    return out


def validate(result, source_text):
    """Problems with this review, in plain words. An empty list means it meets the contract."""
    r = result if isinstance(result, ReviewResult) else ReviewResult.from_dict(result)
    p = []
    if r.asset_type not in ASSET_TYPES: p.append(f"asset_type must be one of {', '.join(ASSET_TYPES)}")
    if not _text(r.constraint): p.append("exactly one constraint is required")
    elif isinstance(r.constraint, (list, tuple)): p.append("constraint must be one sentence, not a list")
    for name in ("facts", "assumptions", "ranked_constraints", "would_change_my_mind"):
        v = getattr(r, name)
        if not isinstance(v, list) or not all(_text(x) for x in v): p.append(f"{name} must be a list of sentences")
    if not r.facts: p.append("at least one fact from the reviewed text is required")
    if not r.ranked_constraints: p.append("ranked_constraints must list the constraints in order")
    elif _text(r.constraint) and _norm(r.ranked_constraints[0]) != _norm(r.constraint): p.append("the first ranked constraint must be the constraint")
    if not (isinstance(r.do_not_do_yet, list) and r.do_not_do_yet and all(_text(x) for x in r.do_not_do_yet)): p.append("do_not_do_yet needs at least one item")
    ap = r.attack_point if isinstance(r.attack_point, dict) else {}
    if not _text(ap.get("action")): p.append("attack_point needs an action")
    if not (isinstance(ap.get("days"), int) and not isinstance(ap.get("days"), bool) and 7 <= ap["days"] <= 14): p.append("attack_point days must be a whole number from 7 to 14")
    if r.confidence not in CONFIDENCE: p.append("confidence must be low, med or high")
    if not r.would_change_my_mind: p.append("would_change_my_mind needs at least one item")
    if not isinstance(r.scores, dict) or not r.scores: p.append("scores must have at least one criterion")
    else:
        for k, v in r.scores.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 10: p.append(f"score for '{k}' must be 0 to 10")
    if not isinstance(r.line_fixes, list) or not r.line_fixes: p.append("at least one line fix is required")
    for i, f in enumerate(r.line_fixes if isinstance(r.line_fixes, list) else [], 1):
        w = f"line fix {i}"
        if not isinstance(f, dict): p.append(f"{w}: must be an object"); continue
        if not quoted(f.get("quote"), source_text): p.append(f"{w}: the quote is not in the reviewed text word for word")
        for k in ("problem", "fix"):
            if not _text(f.get(k)): p.append(f"{w}: needs {k}")
        if f.get("citation") is not None: p += _citation_problems(f["citation"], w)
        elif not r.no_source: p.append(f"{w}: needs a citation (or the review must say no_source)")
        if _claims(f.get("fix")): p.append(f"{w}: the rewrite makes a claim the copy rules block (income, guarantee or scarcity)")
        if ("t_start" in f) != ("t_end" in f): p.append(f"{w}: t_start and t_end go together")
        elif "t_start" in f and not (isinstance(f["t_start"], (int, float)) and isinstance(f["t_end"], (int, float)) and 0 <= f["t_start"] <= f["t_end"]):
            p.append(f"{w}: timestamps must be seconds with t_start <= t_end")
    if not r.no_source and not r.citations: p.append("at least one citation is required, or no_source must be true")
    if r.no_source and r.citations: p.append("no_source is true but citations were given")
    for i, c in enumerate(r.citations if isinstance(r.citations, list) else [], 1): p += _citation_problems(c, f"citation {i}")
    if not isinstance(r.demo, bool): p.append("demo must be true or false")
    p += _ad(r) if r.asset_type == "ad" else ([] if not (r.variants or r.test_plan) else ["variants and test_plan are for ads only"])
    p += _vsl(r) if r.asset_type == "vsl" else ([] if not r.vsl_scope else ["vsl_scope is for a VSL only"])
    p += _webinar(r) if r.asset_type == "webinar" else ([] if not r.chain else ["chain is for a webinar only"])
    return p


def _ad(r):
    p = []
    v = r.variants if isinstance(r.variants, list) else []
    if len(v) != 3: p.append("an ad review needs exactly 3 variants")
    for i, x in enumerate(v, 1):
        if not isinstance(x, dict): p.append(f"variant {i}: must be an object"); continue
        if x.get("changed_dimension") not in DIMENSIONS: p.append(f"variant {i}: changed_dimension must be one of {', '.join(DIMENSIONS)}")
        ch = x.get("changes")
        if not isinstance(ch, dict) or list(ch.keys()) != [x.get("changed_dimension")] or not _text(next(iter(ch.values()), "")):
            p.append(f"variant {i}: must change exactly one dimension, the one it names")
        elif _claims(next(iter(ch.values()))): p.append(f"variant {i}: the rewrite makes a claim the copy rules block (income, guarantee or scarcity)")
    tp = r.test_plan if isinstance(r.test_plan, dict) else {}
    if tp.get("campaigns") != 1: p.append("the ad test plan is one campaign")
    sets = tp.get("ad_sets") if isinstance(tp.get("ad_sets"), list) else []
    if not _text(tp.get("control")) or len(sets) != 3: p.append("the ad test plan needs the control plus 3 ad sets")
    return p


def _vsl(r):
    s = r.vsl_scope if isinstance(r.vsl_scope, dict) else {}
    p = []
    if s.get("scope") not in VSL_SCOPES: p.append("a VSL review must say 'rewrite whole' or 'one section'")
    if not _text(s.get("reason")): p.append("a VSL review must give the reason for its scope")
    if s.get("scope") == "one section" and not _text(s.get("section")): p.append("a one-section VSL rewrite must name the section")
    return p


def _webinar(r):
    steps = [str(x.get("step")) if isinstance(x, dict) else "" for x in (r.chain if isinstance(r.chain, list) else [])]
    p = []
    if tuple(steps) != WEBINAR_CHAIN: p.append("a webinar review must walk the chain in order: " + " -> ".join(WEBINAR_CHAIN))
    elif not all(_text(x.get("finding")) for x in r.chain): p.append("every webinar chain step needs a finding (say 'Not provided' when the input does not cover it)")
    return p


def check(result, source_text):
    """Return the ReviewResult when it meets the contract; raise ReviewInvalid with every problem otherwise."""
    r = result if isinstance(result, ReviewResult) else ReviewResult.from_dict(result)
    problems = validate(r, source_text)
    if problems: raise ReviewInvalid(problems)
    return r
