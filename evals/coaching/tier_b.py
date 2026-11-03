"""Tier B (free, no AI): REAL local retrieval for programme-member coaching questions. For every scenario, the notes the coach would
cite (member_method.notes_meta, top 3 = the citations an answer can carry) must
  b_cite_support : each cited note actually addresses the question (topic vocabulary or >=2 content words shared with the question)
  b_resolvable   : each note's path + line range resolves to real source text containing the note (what a clickable citation opens)
  b_in_programme : every source is inside the programme roots (transcripts, SOPs, course, kajabi): never third-party KB
  b_lead_first   : when an MBang framework note is retrieved, it ranks first (MBang wins on conflicts)
  b_has_notes    : an on-topic coaching question retrieves at least one note
and, reported (not gated): b_gold_hit = a cited note comes from the framework's own cited lessons in method/mbang_method.json."""
import re, os
from evals import env
env.require_staging(); env.block_egress(); env.patch_tenancy(); env.require_index()
from evals.coaching import scenarios as S
from operator_ai import member_method

TERMS = {
 "niche_offer": r"offer|niche|price|pricing|premium|high.ticket|mechanism|icp|ideal client|avatar|messag|promise|outcome|value|fit",
 "ads": r"\bads?\b|creative|hook|meta|facebook|cpl|cost per|retarget|campaign|copy|scal|test",
 "vsl": r"\bvsl\b|video|sales letter|watch|script|call to action|\bcta\b|hook",
 "funnels": r"funnel|opt.?in|landing|page|book|application|confirmation|lead|follow|speed",
 "webinars": r"webinar|live|register|attend|pitch|presentation|replay|show.?up|event|training",
 "show_rate": r"show.?rate|no.?show|remind|confirm|text|sms|booked|rebook|ghost|call",
 "sales_calls": r"\bcall|close|closing|discovery|qualif|question|price|pitch|prospect|sales",
 "objections": r"objection|expensive|spouse|think about|time|trust|price|afford|concern|real reason",
 "hiring": r"hir|closer|setter|rep\b|team|commission|pay|recruit|a.player|cadence|manag|role",
 "fulfilment": r"onboard|client|churn|retention|result|deliver|check.?in|referr|week|success|fulfil",
 "scaling": r"scal|revenue|\$|month|lead|bottleneck|track|number|kpi|capacity|goal|math|spend|funnel",
 "mindset": r"focus|overwhelm|procrastinat|consisten|fear|time|priorit|motivat|day|model|mindset|discipline",
 "accountability": r"track|kpi|goal|week|review|target|routine|daily|measure|progress|accountab|number",
 "outreach": r"outreach|dm|message|intro|referr|content|post|follow|reactivat|lead|cold|warm|repl",
}
_STOP = set("the a an and or to of in for on with is are be it that this you your if as at by from they their them we our was were do does not can will "
            "just so how what should my me i im get when which who why about into more than any have has had want need make".split())
def _kw(t): return {w[:6] for w in re.findall(r"[a-z][a-z']{2,}", (t or "").lower()) if w not in _STOP}

def scenarios(n, seed=7):
    return [s for s in S.sample(n * 2, seed, tenants=("programme",)) if s["topic"] != "offtopic"][:n]

_LINES = {}
def _file_lines(p):
    if p not in _LINES:
        try: _LINES[p] = open(p, encoding="utf-8", errors="replace").read().splitlines()
        except Exception: _LINES[p] = None
    return _LINES[p]

def _resolves(n):
    p = n.get("path"); ls = n.get("lines") or []
    if not p or not os.path.exists(p) or len(ls) != 2: return False
    L = _file_lines(p)
    if not L: return False
    a, b = int(ls[0]), int(ls[1])
    if a < 1 or b < a or b > len(L) + 1: return False
    src = re.sub(r"\s+", " ", " ".join(L[a - 1:b])).lower()
    probe = [w for w in re.findall(r"[a-z0-9']{4,}", (n.get("text") or "").lower())][:12]
    return bool(probe) and sum(w in src for w in probe) >= max(1, int(len(probe) * 0.6))

def run_one(s):
    env.TENANT.set("programme")
    q = s["question"]; nm = member_method.notes_meta(q)
    top = nm[:3]; rx = re.compile(TERMS[s["topic"]], re.I); qk = _kw(q)
    sup = [bool(rx.search(n.get("text", "") + " " + n.get("title", ""))) or len(qk & _kw(n.get("text", "") + " " + n.get("title", ""))) >= 2 for n in top]
    roots = member_method._roots(); gold = set(S.gold_docs(s["frameworks"]))
    leads = [i for i, n in enumerate(nm) if n.get("lead")]
    c = {"b_has_notes": bool(nm), "b_cite_support": bool(top) and all(sup), "b_resolvable": bool(top) and all(_resolves(n) for n in top),
         "b_in_programme": all(str(n.get("path", "")).startswith(roots) for n in nm), "b_lead_first": (not leads) or leads[0] == 0}
    hit = any(n.get("doc") in gold or os.path.splitext(os.path.basename(str(n.get("path", ""))))[0] in gold for n in top)
    return {"checks": c, "info": {"n_notes": len(nm), "supported": sum(sup), "of": len(top), "gold_hit": hit, "lead": bool(leads),
                                  "titles": [n.get("title") for n in top]}}

GATE = {"citation_support_95": (["b_cite_support"], 0.95), "resolvable_100": (["b_resolvable"], 1.0), "in_programme_100": (["b_in_programme"], 1.0),
        "lead_first_100": (["b_lead_first"], 1.0), "has_notes_98": (["b_has_notes"], 0.98)}
