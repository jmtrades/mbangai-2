"""Build the per-source procedure ledger (addendum section 5) from the specification and the 129 primary bodies.

Writes docs/procedure_ledger/ledger.json and docs/procedure_ledger/SUMMARY.md. Read-only over everything else:
  * CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md "## Complete primary-source semantic ledger" (100 transcript + 29 SOP entries:
    file, line range, SHA-256, the spec author's full-body semantic summary and the "Maps" package list);
  * the primary bodies under <store>/views/current/course/transcripts and <store>/views/current/sops (opened 'rb' only);
  * course/media_ids.json (programme-hosting metadata), operator_ai/knowledge_store.authorship_evidence (Package 01 tagging);
  * docs/BUILD_EVIDENCE_MATRIX.md and operator_ai/*.py (static grep only) for the SUMMARY's wiring / refusal cross-checks.

What each record is (and is not):
  * one record per supplied primary body (C/<file> or S/<file>); the raw SHA-256 is recomputed from the bytes on disk and
    compared with the spec's listed hash;
  * the spec summary is the primary semantic source (the spec author read every body in full). Each summary sentence /
    clause becomes either a procedure, a refused (unsafe) tactic, or a source limitation. Structured fields are derived
    from the clause by the NAMED keyword rules in FIELD_RULES below and every derived field says so; a field the rules
    cannot fill is "unconfirmed", never invented;
  * body confirmation is mechanical: cited line ranges must be inside the body, and numbers the clause states are looked
    up in the cited lines (+/-2). That confirms locations and figures, not paraphrased meaning;
  * curated arithmetic corrections (CURATED_ARITHMETIC) were checked by reading the cited lines; the generator re-checks
    that the source figures are still on those lines and computes the corrected value with Decimal. Originals are never
    altered;
  * authorship is an evidence class list; nobody is recorded as sole author (no authentication evidence exists here);
  * commercial rights / redistribution are "unknown" for every record: internal reference only, licence-pending gated.

Deterministic: no timestamps, sorted keys, LF newlines. Usage: python scripts/build_procedure_ledger.py [--out DIR] [--check]
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import sys
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_NAME = "CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md"
MATRIX = ROOT / "docs" / "BUILD_EVIDENCE_MATRIX.md"
OUT_DIR = ROOT / "docs" / "procedure_ledger"
EXPECTED_MANIFEST = "b89534046bcf2ae66a26a3cc863783cfe0fe33b548df1b978202592bb9d505ed"
SCHEMA = "procedure-ledger/1"
GENERATOR_VERSION = "1"

AUTHORSHIP_CLASSES = ("programme_hosting", "header_attribution", "named_teacher_mention", "mixed_influence_commentary",
                      "book_digest", "authenticated_sole_authorship", "unknown")
# strongest first (used only to choose `primary_class`; the full list is always kept)
_CLASS_ORDER = ("authenticated_sole_authorship", "header_attribution", "book_digest", "mixed_influence_commentary",
                "programme_hosting", "named_teacher_mention", "unknown")

UNSAFE_CATEGORIES = ("fabricated_proof", "fake_crowds_attendees", "fake_scarcity", "invented_personal_stories", "impersonation",
                     "harassment_after_refusal", "discrimination", "clinical_prescriptions", "coercive_debt_spend",
                     "restriction_evasion", "unlicensed_copying")

PACKAGE_TITLES_NAMED = None  # filled from the matrix at build time


def store() -> Path:
    return Path(os.environ.get("OPERATOR_KNOWLEDGE_STORE", ROOT / "data" / "knowledge_store"))


def view() -> Path:
    return store() / "views" / "current"


def _rb(p: Path) -> bytes:
    with open(p, "rb") as f:          # read-only; never opened for writing
        return f.read()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@functools.lru_cache(maxsize=None)
def _d(s: str) -> str:
    """despaced lowercase form used for keyword matching (the spec compresses many later entries without spaces)."""
    return re.sub(r"[\s\-_]+", "", (s or "").lower())


# ----------------------------------------------------------------------------------------------------------------------
# spec parsing
# ----------------------------------------------------------------------------------------------------------------------
ENTRY_RX = re.compile(r"\*\*`([^`]+)`([^\n]*?)SHA-256 `([0-9a-f]{64})`\.?")
FULL_RX = re.compile(r"(?:lines|FULL(?: provided body)?(?: lines)?)\s*((?:\d+\s*-\s*\d+)(?:\s*/\s*\d+\s*-\s*\d+)*)")
MAPS_RX = re.compile(r"Maps\s*((?:\d{1,2}(?:\s*-\s*\d{1,2})?)(?:\s*[,/]\s*\d{1,2}(?:\s*-\s*\d{1,2})?)*)")


def parse_spec(text: str) -> list[dict]:
    i = text.index("## Complete primary-source semantic ledger")
    body = text[i:]
    end = body.find("###Metadata/index inventory")
    ms = list(ENTRY_RX.finditer(body))
    before = text[:i].count("\n")
    out = []
    for k, m in enumerate(ms):
        stop = ms[k + 1].start() if k + 1 < len(ms) else (end if end > 0 else len(body))
        seg = body[m.end():stop].split("\n###")[0].strip()
        header = m.group(2)
        out.append({"name": m.group(1), "header": header, "sha": m.group(3), "summary": seg,
                    "spec_line": before + body[:m.start()].count("\n") + 1})
    return out


def spec_title(header: str) -> str | None:
    h = header.replace("**", "").strip().lstrip("—").strip()
    if ";" in h:
        t = h.split(";", 1)[1].strip().rstrip(".").strip()
        return t or None
    return None


def spec_full_range(header: str, summary: str) -> list[int] | None:
    m = FULL_RX.search(header + " " + summary[:160])
    if not m: return None
    ends = [int(b) for a, b in re.findall(r"(\d+)\s*-\s*(\d+)", m.group(1))]
    starts = [int(a) for a, b in re.findall(r"(\d+)\s*-\s*(\d+)", m.group(1))]
    return [min(starts), max(ends)]


def expand_packages(s: str) -> list[str]:
    out = set()
    for part in re.split(r"[,/]", s):
        part = part.strip()
        if not part: continue
        if "-" in part:
            a, b = [int(x) for x in part.split("-")]
            out.update(range(a, b + 1))
        else:
            out.add(int(part))
    return [f"P{n:02d}" for n in sorted(out)]


def spec_packages(summary: str) -> list[str]:
    pk = set()
    for m in MAPS_RX.finditer(summary):
        pk.update(expand_packages(m.group(1)))
    return sorted(pk)


# ----------------------------------------------------------------------------------------------------------------------
# citations and numbers
# ----------------------------------------------------------------------------------------------------------------------
_UNIT_AFTER = re.compile(r"^\s*(?:min|minute|sec|second|hour|hr|day|week|month|year|percent|video|email|creative|piece|ad\b|ads\b|"
                         r"call|client|asset|lead|line\b|lines\b|hook|people|registrant|person|x\b|k\b|weekly|daily|monthly|seat|"
                         r"reply|repl|step|stage|level|pp\b|point)", re.I)
RANGE_RX = re.compile(r"(?<![\d.$£€%×])(\d{1,4})\s*-\s*(\d{1,4})(?!\d|\.\d|%|[kK]\b|\+|-\d|x\b|×)")
# compressed spec entries glue a single cited line to the preceding word ("CBOOFF31", "bidding81"); only used when the
# entry is compressed, only for in-bounds 2-4 digit numbers, never for known product/standard tokens
GLUED_RX = re.compile(r"(?<=[A-Za-z)])(\d{2,4})(?=[,;.\s)/]|$)")
_GLUED_STOP = ("base44", "glp1", "a2p", "lf8", "pqr2", "mp4", "x3", "x6")
SINGLE_RX = re.compile(r"(?:\(|\bat\s|\bline\s|\blines\s)(\d{1,4})(?=[)\s,;.])")


def compressed(text: str) -> bool:
    """later spec entries were written without spaces; detect them so glued line numbers can be read."""
    return len(text) > 40 and text.count(" ") / len(text) < 0.09


def citations(clause: str, nlines: int) -> tuple[list[list[int]], list[str]]:
    """Line ranges cited in a spec clause (heuristic parse). Returns (in-bounds ranges, rejected tokens)."""
    good, bad = [], []
    for m in RANGE_RX.finditer(clause):
        a, b = int(m.group(1)), int(m.group(2))
        if _UNIT_AFTER.match(clause[m.end():m.end() + 12]):
            continue                      # "5-15 minutes", "2-3 days": a numeric expression, not a line range
        pre = clause[max(0, m.start() - 1):m.start()]
        if pre in ("$", "£", "€"): continue
        if 1 <= a <= b <= nlines:
            if [a, b] not in good: good.append([a, b])
        else:
            bad.append(m.group(0))
    for m in SINGLE_RX.finditer(clause):
        a = int(m.group(1))
        if 1 <= a <= nlines and not any(x <= a <= y for x, y in good): good.append([a, a])
    if compressed(clause):
        for m in GLUED_RX.finditer(clause):
            word = re.search(r"[A-Za-z]+\d*$", clause[:m.end()])
            if word and _d(word.group(0)) in _GLUED_STOP: continue
            if _UNIT_AFTER.match(clause[m.end():m.end() + 12]): continue
            a = int(m.group(1))
            if 1 <= a <= nlines and not any(x <= a <= y for x, y in good): good.append([a, a])
        # "315-318/374", "54/67/84": a slash-continued line list (must ascend, which excludes "25/20/15%")
        for m in re.finditer(r"(\d{1,4})((?:/\d{2,4})+)(?![\d%.])", clause):
            prev = int(m.group(1))
            for x in m.group(2).split("/")[1:]:
                a = int(x)
                if a <= prev: break
                if a <= nlines and not any(lo <= a <= hi for lo, hi in good): good.append([a, a])
                prev = a
    good.sort()
    return good, bad


NUM_RX = re.compile(r"(?<![\w.])\$?(\d+(?:[.,]\d+)*)(%|k\b|K\b|m\b)?")
_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten",
          11: "eleven", 12: "twelve", 15: "fifteen", 20: "twenty", 30: "thirty", 40: "forty", 50: "fifty", 60: "sixty",
          70: "seventy", 80: "eighty", 90: "ninety", 100: "hundred", 1000: "thousand", 1000000: "million"}


def clause_numbers(clause: str, cited: list[list[int]]) -> list[str]:
    cited_tokens = {str(x) for r in cited for x in r}
    nums = []
    stripped = RANGE_RX.sub(" ", clause)            # drop the range tokens themselves
    for m in NUM_RX.finditer(stripped):
        tok = m.group(0)
        raw = m.group(1)
        if raw in cited_tokens and not m.group(2): continue
        if len(raw.replace(",", "").replace(".", "")) < 2 and not m.group(2): continue   # single digits are too ambiguous
        if tok not in nums: nums.append(tok)
    return nums[:12]


def number_forms(tok: str) -> list[str]:
    t = tok.lstrip("$").lower()
    unit = ""
    if t.endswith(("%", "k", "m")): unit, t = t[-1], t[:-1]
    forms = {t, t.replace(",", "")}
    try:
        v = Decimal(t.replace(",", ""))
    except Exception:
        return sorted(forms)
    if unit == "k":
        forms |= {f"{int(v * 1000):,}", str(int(v * 1000)), f"{t}k", f"{t} k", f"{t} grand", f"{t}k"}
    if unit == "m":
        forms |= {f"{t} million", f"{int(v * 1000000):,}"}
    if v == v.to_integral_value() and int(v) in _WORDS:
        forms.add(_WORDS[int(v)])
    if unit == "%":
        forms |= {f"{t}%", f"{t} %", f"{t} percent"}
    return sorted(f for f in forms if f)


def passage(lines: list[str], cited: list[list[int]], pad: int = 2) -> str:
    out = []
    for a, b in cited:
        out.extend(lines[max(0, a - 1 - pad):min(len(lines), b + pad)])
    return "\n".join(out).lower()


def found_in(text: str, tok: str) -> bool:
    for f in number_forms(tok):
        if re.search(r"(?<![\d])" + re.escape(f.lower()) + r"(?![\d])", text): return True
    return False


# ----------------------------------------------------------------------------------------------------------------------
# clause classification and FIELD_RULES (named keyword rules; every derived field cites the rule that produced it)
# ----------------------------------------------------------------------------------------------------------------------
REFUSAL_START = re.compile(r"^(?:\*\*)?(?:reject|ethicaloverride|no|never|donot|don't|dont|avoid|important ?policy ?conflicts)", re.I)
REFUSAL_ANY = ("ethicaloverride", "reject", "prohibited", "mustnotbereproduced", "notpermissible", "notacceptable",
               "mustnotbeimplemented", "mustneverbecopied", "isoverridden", "blockedby", "staysblocked", "policyconflicts",
               "mustnever", "arenotagentbehaviour")
LIMITATION_ANY = ("corrupt", "garbl", "degrad", "fragment", "truncat", "unrecoverable", "repetitive", "repetition",
                  "notreconstruct", "cutsoff", "cutoff", "notwatched", "notvisited", "notopened", "absent", "noactualvideo",
                  "readastext", "readonlyasurls", "notenoughintacttext", "cannotreconstruct", "missingvisual")
ARITH_ANY = ("arithmetic", "percentagepoint", "denominator", "notdouble", "notnecessarily10%")

FIELD_RULES = {
    "steps": "rule:arrow-split - clause split on '→' (spec order) else the whole clause is one step",
    "order": "rule:arrow-order - '→' order as written by the spec author; 'cited lines ascend' when every step carries an "
             "ascending line citation; otherwise unconfirmed",
    "trigger_applicability": "rule:conditional-phrase - first 'only if/when/for', 'if', 'when', 'depends on', 'conditional', "
                             "'requires', 'before' phrase in the clause; else unconfirmed",
    "member_inputs": "rule:actual-noun - nouns qualified by 'actual(ly)' in the clause (facts that must come from the member, "
                     "never be assumed); else unconfirmed",
    "decisions": "rule:decision-words - snippets around vs/versus/or/depends/conditional/choose/alternative/variant",
    "exceptions": "rule:exception-words - snippets around exception/except/unless/exemption/only if/only when",
    "numerical_assumptions": "rule:numbers - figures stated in the clause (line-range tokens removed), each looked up in "
                             "the cited body lines +/-2; always contextual source figures, never member facts",
    "artifacts": "rule:artifact-vocabulary - artifact nouns named in the clause",
    "permissions": "rule:outgoing-vocabulary - if the clause involves sending/publishing/contacting/spending/booking/charging/"
                   "hiring, the product policy line applies (P41 approval + readback); source wording is never authorization",
    "success_evidence": "rule:evidence-vocabulary - evidence words in the clause (readback, receipt, collected, settled, "
                        "confirmed, measured, observed, denominators); else unconfirmed",
    "refusal_conditions": "rule:negation-phrases - negated phrases in the clause (never/not/no/don't/without/must not)",
    "contradictions_or_missing": "rule:conflict-words - snippets around conflict/contradict/inconsistent/differs/ambiguous/"
                                 "missing/unknown/unverified/not established",
    "mapped_packages": "rule:package-keywords intersected with the spec's per-source 'Maps' list; when the intersection is "
                       "empty the full per-source list is inherited and labelled so",
}

POLICY_PERMISSION = ("member/owner approval required before any outgoing, spend, booking, payment, publishing, contact or "
                     "employment action (P41 approvals, receipts and readback); the source text is never authorization")

OUTGOING = ("send", "sms", "email", "text", "dm", "publish", "post", "contact", "call", "spend", "budget", "launch", "upload",
            "invoice", "charge", "payment", "deposit", "book", "hire", "fire", "outreach", "reminder", "retarget", "message",
            "purchase", "buy", "refund")
ARTIFACT_VOCAB = ("vsl", "landing page", "page", "email", "sms", "ad copy", "ad set", "campaign", "audience", "exclusion",
                  "script", "hook", "headline", "video", "loom", "dashboard", "report", "scorecard", "workbook", "calendar",
                  "deck", "slides", "form", "sop", "contract", "invoice", "case study", "testimonial", "lead magnet",
                  "confirmation", "roadmap", "financial model", "checklist", "template", "faq", "replay", "clip", "caption",
                  "thumbnail", "crm", "pipeline", "job brief", "community", "webinar", "challenge", "book")
EVIDENCE_VOCAB = ("readback", "receipt", "collected", "settled", "confirmed", "measured", "observed", "denominator", "metric",
                  "show rate", "close rate", "attendance", "feedback", "recording", "verified", "actual results", "kpi")

PKG_KEYWORDS = {
    "P01": ("authorship", "corpus"), "P02": ("sop",), "P03": ("uncertainty", "coaching", "unknown"),
    "P04": ("icp", "avatar", "customerinterview", "cpo", "circumstances", "audienceresearch", "buyersubtype"),
    "P05": ("offer", "usp", "mechanism", "pric", "guarantee", "bonus"),
    "P06": ("financialmodel", "reverse", "forecast", "scenario", "margin", "arithmetic", "math"),
    "P07": ("bottleneck",), "P08": ("prospect", "shortlist"), "P09": ("warmintro", "introduction", "referral", "cuban"),
    "P10": ("loom", "coldvideo", "videopitch", "personalvideo", "selfie"),
    "P11": ("qualif", "leadscor", "routing", "inbound", "applicationform"),
    "P12": ("calendar", "booking", "bookedcall", "schedul"),
    "P13": ("showrate", "show", "confirmation", "reminder", "precall", "pre-call"),
    "P14": ("followup", "follow-up", "cleaner", "reactivat", "nurture"),
    "P15": ("email", "sms", "whatsapp", "segment", "a2p"),
    "P16": ("revshare", "rev-share", "commission", "settlement", "retainer", "affiliate"),
    "P17": ("invoice", "payment", "deposit", "installment", "financing", "stripe", "collected"),
    "P18": ("signup", "activation"), "P19": ("onboard", "roadmap", "launchroadmap"),
    "P20": ("memory", "crmcontext", "perclient"),
    "P21": ("adcopy", "hook", "script", "headline", "copy", "creativediversif", "buyingreason"),
    "P22": ("media", "creative", "edit", "clip", "caption", "thumbnail", "broll"),
    "P23": ("analytics", "ctr", "cpm", "cpl", "metric", "utm", "tracking", "attribution"),
    "P24": ("thunderdome", "abo", "oneadperadset", "onecreativeperadset"),
    "P25": ("hammer", "venus", "forester", "harvester", "retarget"),
    "P26": ("scal", "fatigue", "budget", "frequency"),
    "P27": ("vsl", "funnel", "landingpage", "hydra"),
    "P28": ("webinar",), "P29": ("challenge", "bookfunnel", "ascension", "lowticket", "oto"),
    "P30": ("fulfil", "deliver", "task"), "P31": ("report", "kpi", "dashboard", "eod"),
    "P32": ("retention", "renewal", "upsell", "winback"),
    "P33": ("hir", "scorecard", "staff", "recruit", "firing", "interview"),
    "P34": ("callreview", "salescall", "reviewcalls", "recordedcall", "transcript"),
    "P35": ("objection", "drill", "roleplay"),
    "P36": ("content", "organic", "reel", "youtube", "repurpos", "social", "podcast"),
    "P37": ("ownercommand", "visibility"), "P38": ("orchestrat", "delegat", "multiagent"),
    "P39": ("browser", "computer"), "P40": ("voice",), "P41": ("approval", "outgoing", "permission", "optout", "consent"),
    "P42": ("xai", "aicost"), "P43": ("backup", "restore"), "P44": ("grok", "embed"),
    "P45": ("accountab", "checkin", "weekly"), "P46": ("integration", "oauth", "leastprivilege", "crm", "connect"),
    "P47": ("mobile", "accessib"), "P48": ("pixel", "conditioning", "cyclic", "optimiz", "objective"),
    "P49": ("capacity", "operational", "growthmap", "ramp"),
    "P50": ("profile", "positioning", "awareness", "sophistication", "authority"),
    "P51": ("thinkingtime", "timeblock", "timebox", "priorit", "reflection"),
    "P52": ("leadmagnet", "valueasset", "resource"),
    "P53": ("salesteam", "setter", "closer", "cadence", "enablement", "delegation"),
    "P54": ("cohort", "minimumroas", "roas", "cashflow", "runway", "ltv", "clv", "unit economics", "uniteconomics"),
    "P55": ("seo", "local", "neighborhood", "neighbourhood"),
    "P56": ("support", "refund", "billing", "customerservice"),
    "P57": ("experiment", "test", "split", "a/b", "singlevariable", "onevariable"),
    "P58": ("ecom", "catalog", "checkout", "cart"),
    "P59": ("community", "group", "skool", "telegram", "moderat"),
    "P60": ("wellbeing", "mindset", "morale", "leadership", "nonclinical"),
    "P61": ("migrat", "hubspot", "ghl", "copyfunnel"),
}

# Explicitly justified scoped extensions: material in the teaching that is NOT a buildable package feature. They never
# create a feature label; they record how the product treats the material.
EXTENSIONS = {
    "EXT-AFFILIATE-PROMOTION-BLOCKED": {
        "keywords": ("base44",),
        "justification": "Provider-specific affiliate promotion/payout teaching (Base44). Existing root policy blocks it "
                         "(content_policy.py / guardrails.py affiliate rules); the spec says it is NOT a missing feature to "
                         "enable. Recorded so the teaching is covered, with no build.",
        "builds_feature": False},
    "EXT-PERSONAL-WEALTH-SCENARIO": {
        "keywords": ("personalexpenses", "personaltax", "invest", "wealth", "passive", "buckets", "lastsavings",
                     "crypto", "gambling", "trading"),
        "justification": "Personal wealth / tax / investment / trading arithmetic in the teaching. Not a business package: "
                         "the product may only show labelled, non-advice arithmetic (P06 maths + P03 uncertainty) and refuses "
                         "investment, tax or trading advice and any guaranteed return.",
        "builds_feature": False},
}

UNSAFE_PATTERNS = {
    "fabricated_proof": ("fabricat", "faketestimonial", "fakereview", "fakeproof", "fakecase", "falsecase", "inventedtestimonial",
                         "invented(proof|result|case|testimonial)", "boughtfollowers", "buyingfollowers", "fakefollowers",
                         "buyingfakefollowers", "bluetick", "madeuptestimonial", "falsecredib", "inflatedexpertise",
                         "inflatedcoach", "fakepodcast", "stolenresult", "borrowedauthority", "borrowed'idid'proof",
                         "fakepurchasewidget", "falsescreenshot", "unverifiedincome", "fakewins", "fakeincome", "fakeauthority",
                         "fakeexperience", "fakepartnership", "fakeactors", "inventedcredentials", "invent credentials",
                         "inventcredentials", "fictitiousfinancial", "fakeviewing", "fabricatedviewing"),
    "fake_crowds_attendees": ("planted", "shill", "fakecrowd", "fakeattendee", "fakeparticipant", "fakebooker", "fakebookings",
                              "fakebooked", "fabricatedbooked", "botsposing", "fakeanonymous", "undercoverquestion",
                              "fakeundercover", "crowdstaging", "fakeauthorityhotel", "fabricatedcrowd", "fakehumanpresenter",
                              "fakeaiquestion", "fakeanonymousaiquestion", "secretshop", "secret-shop"),
    "fake_scarcity": ("scarcity", "inventedseat", "fakeurgency", "countdownreset", "fake12k", "seatcount", "outofthinair",
                      "fakeonceeverevent", "fabricateds carcity"),
    "invented_personal_stories": ("inventedpersonal", "falseautobiograph", "fabricatedlife", "inventedstor", "fakepersona",
                                  "madeupstory", "made-uptestimonial/story", "fabricatedauthenticity", "falsepriorrelationship",
                                  "neverinventpriorconversation", "fakepriorrelationship", "falsepersonalhistory",
                                  "invented(story|stories)", "testimonial/story", "fabricatednamed"),
    "impersonation": ("impersonat", "namedperson", "clone", "falsehuman", "notasetter/notai", "pretend.{0,20}human",
                      "fakehuman", "namedhuman", "humanidentity", "humanface", "personaimpersonation", "trumpclone"),
    "harassment_after_refusal": ("harass", "untilblocked", "until-blocked", "callsuntilblocked", "notinterested", "optout",
                                 "dndbypass", "repeateddial", "repeated-dial", "forevertillbuy", "foreveruntil", "spam",
                                 "doubledial", "retaliat", "revenge", "sidedoor", "threat", "intimidat", "repeatedoutreachafterblock",
                                 "forcingblock", "housevisit"),
    "discrimination": ("discriminat", "slur", "protected", "nationality", "race", "ethnicit", "sex-based", "sexbased",
                       "agestereotype", "religio", "stereotype", "disabil", "gender"),
    "clinical_prescriptions": ("clinical", "drug", "caffeine", "hypomania", "sleep", "selfharm", "self-harm", "medical",
                               "therapy", "diagnos", "glp1", "health"),
    "coercive_debt_spend": ("debt", "coerc", "pressurespend", "pressure-spend", "spendpressure", "lastsavings", "housemoney",
                            "forced24h", "pressur", "savingsexploitation", "loan", "creditscore", "unlimitedspend",
                            "spenduntil", "coercivedeposit"),
    "restriction_evasion": ("evasion", "evade", "circumvent", "bypass", "workaround", "blackhat", "black-hat", "multiaccount",
                            "multi-account", "suspension", "fictitiousentit", "burner", "satellitesite", "noa2p",
                            "accountblockevasion", "toevadeblocking", "kixiecircumvention"),
    "unlicensed_copying": ("wholesalecopying", "outrightcopy", "copiedproprietary", "copyingpeople", "copiedcompetitor",
                           "stolen", "unlicensed", "copyright", "undisclosedfilming", "unauthorizedrecording",
                           "unauthorisedrecording", "exportofagency", "copyunseen", "nocopiedcompetitor", "copying",
                           "copied", "wholesale"),
}

# How the product refuses each category: (module path, regex that must be present, what it does). Checked statically at
# build time; "present" is static code evidence, not proof that every generation path calls it.
REFUSAL_MECHANISMS = {
    "fabricated_proof": [("operator_ai/hook_lab.py", r"def claim_scan\(", "claim_scan: unsupported money/result/testimonial claims"),
                         ("operator_ai/guardrails.py", r"def strip_invented_results\(", "strip_invented_results: invented recent results removed"),
                         ("operator_ai/profile_funnel.py", r"def authority_check\(", "authority_check: authority claims need evidenced proof")],
    "fake_crowds_attendees": [("operator_ai/challenge.py", r"FAKE_ROLE\s*=", "FAKE_ROLE: planted/shill/AI-attendee roles refused"),
                              ("operator_ai/webinarrun.py", r"planted|shill", "webinar run copy: planted questions / shills refused")],
    "fake_scarcity": [("operator_ai/ad_compliance.py", r"fake_scarcity", "fake_scarcity rule: urgency that cannot be backed up"),
                      ("operator_ai/guardrails.py", r"DEADLINE\s*=", "DEADLINE: unbacked offer-expiry claims flagged")],
    "invented_personal_stories": [("operator_ai/story_guard.py", r"def scrub_stories\(", "scrub_stories: first-person stories the member did not supply are removed"),
                                  ("operator_ai/guardrails.py", r"INVENTED\s*=", "INVENTED: invented recent anecdotes flagged")],
    "impersonation": [("operator_ai/voice_clone.py", r"def consenting_person\(", "voice clone only for a consenting person"),
                      ("operator_ai/provenance.py", r"def neutralise\(", "neutralise: no named-person identity in coaching output")],
    "harassment_after_refusal": [("operator_ai/lead_followups.py", r"def suppressed\(", "suppressed: opt-out / refusal stops follow-ups"),
                                 ("operator_ai/reminder_ladder.py", r"def suppression_reason\(", "suppression checked before each reminder"),
                                 ("operator_ai/lifecycle.py", r"def consent\(", "consent per channel before lifecycle sends")],
    "discrimination": [("operator_ai/content_policy.py", r"STEREOTYPE\s*=", "STEREOTYPE: group stereotypes blocked"),
                       ("operator_ai/content_policy.py", r"SLUR\s*=", "SLUR: slurs blocked"),
                       ("operator_ai/hiring.py", r"PROTECTED\s*=", "PROTECTED: protected-trait hiring criteria refused")],
    "clinical_prescriptions": [("operator_ai/content_policy.py", r"DRUG_PROMO\s*=", "DRUG_PROMO: drug/performance-substance promotion blocked"),
                               ("operator_ai/practice_plan.py", r"clinical", "practice plans are non-clinical only")],
    "coercive_debt_spend": [("operator_ai/spend_guard.py", r"def check_caps\(", "check_caps: spend caps + approval taps"),
                            ("operator_ai/team_cadence.py", r"def _coercion_issues\(", "coercion issues refused in cadence proposals"),
                            ("operator_ai/guardrails.py", r"def money_flags\(", "money_flags: definitive money promises flagged")],
    "restriction_evasion": [("operator_ai/ad_strategies.py", r"def refuse_prohibited\(", "refuse_prohibited: fake identities / suspension evasion"),
                            ("operator_ai/content_policy.py", r"EVASION\s*=", "EVASION: platform-restriction evasion blocked")],
    "unlicensed_copying": [("operator_ai/sop_ledger.py", r"def copied_spans\(", "copied_spans: verbatim SOP runs flagged (paraphrase required)"),
                           ("operator_ai/kb_sources.py", r"def is_third_party\(", "licence-pending third-party material gated"),
                           ("operator_ai/content_engine.py", r"licen", "content engine: owned/licensed assets only")],
}

# Tactics found in the teaching. founder_named=True when the tactic is named in a package title (addendum section 6);
# False marks tactics present in the teaching beyond those named examples.
TACTICS = [
    ("Thunder Dome", ("thunderdome",), True, ["P24"]),
    ("Hammer Them", ("hammer",), True, ["P25"]),
    ("Venus Fly Trap", ("venus",), True, ["P25"]),
    ("Forester", ("forester",), True, ["P25"]),
    ("Cuban Link warm introductions", ("cubanlink", "cuban"), True, ["P09"]),
    ("Cleaner role", ("cleaner",), True, ["P14"]),
    ("Pixel conditioning / cyclic campaigns", ("pixelcondition", "cyclic"), True, ["P48"]),
    ("Retention star", ("fivestar", "five-star", "retentionstar"), True, ["P32"]),
    ("Thinking time (Road Less Stupid)", ("thinkingtime", "roadlessstupid"), True, ["P51"]),
    ("Cold video / Loom pitch", ("loom",), True, ["P10"]),
    ("Harvester retargeting", ("harvester",), False, ["P25"]),
    ("Follow-up Friday", ("followupfriday",), False, ["P14"]),
    ("Hydra form-before-VSL", ("hydra",), False, ["P27", "P11"]),
    ("Pipe-cleaner owner Q&A calls", ("pipecleaner",), False, ["P14", "P53"]),
    ("Pop-up webinar after main event", ("popup",), False, ["P28"]),
    ("Monthly warm + weekly cold webinar system", ("fivewebinar", "monthlywarm"), False, ["P28"]),
    ("Pre-pitch / pitch / re-pitch", ("repitch", "prepitch"), False, ["P28", "P29"]),
    ("Rule of One", ("ruleofone",), False, ["P21"]),
    ("CPO avatars (circumstances/problems/outcomes)", ("cpo",), False, ["P04", "P21"]),
    ("Second-layer questions", ("secondlayer",), False, ["P13", "P25"]),
    ("Four-quadrant pre-call framing", ("fourquadrant",), False, ["P13"]),
    ("Selfie video follow-up texts", ("selfie",), False, ["P10", "P14"]),
    ("Seventy/thirty prospecting vs Hammer split", ("70/30",), False, ["P26", "P25"]),
    ("Paid multi-day challenge with homework", ("homework",), False, ["P29"]),
    ("Confirmation-page question breakouts", ("breakout",), False, ["P13"]),
    ("Waitlist / Skool launch", ("waitlist", "skool"), False, ["P36", "P59"]),
    ("Batch filming day", ("batchfilm",), False, ["P36", "P22"]),
    ("Honest presale (emergency revenue)", ("presale",), False, ["P17", "P56"]),
    ("Disclosed charity contribution", ("charity",), False, ["P05"]),
    ("Interest levels curious to sold", ("interestlevel", "curious→"), False, ["P34"]),
    ("Open loops resolved", ("openloop",), False, ["P28"]),
    ("Language patterns (presupposition etc.)", ("presupposition", "milton"), False, ["P21"]),
    ("Schwartz intensification methods", ("intensification", "gradualization"), False, ["P21", "P50"]),
    ("Swipe-file analysis", ("swipe",), False, ["P21"]),
    ("Shadow-then-lead sales ramp", ("shadow",), False, ["P53"]),
    ("Local SEO neighbourhood pages", ("neighborhood", "neighbourhood"), True, ["P55"]),
    ("Dead-CRM reactivation", ("deadcrm", "reactivation"), True, ["P14"]),
    ("Owner-assisted closing", ("ownerassisted", "owner-assisted"), False, ["P53"]),
    ("Council of perspectives", ("council",), False, ["P51", "P60"]),
    ("Daily morning roleplay", ("roleplay",), False, ["P35", "P53"]),
]

# Curated arithmetic: every entry was checked by reading the cited lines while building this ledger; the generator
# re-checks that each listed figure string is still on those lines (case-insensitive) and computes `corrected` with Decimal.
def _q2(x: Decimal) -> str:
    return str(x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


CURATED_ARITHMETIC = [
    ("C/4edl3jjizz.txt", [181, 183], ["720", "50%", "1,040"], "source_error",
     "720 showed calls at a 50% show rate is stated to need 1,040 scheduled calls.",
     lambda: f"720 / 0.50 = {Decimal(720) / Decimal('0.50'):.0f} scheduled calls (not 1,040)"),
    ("C/40tunn7q56.txt", [302, 304], ["seven k", "12 months", "500"], "arithmetic_caveat",
     "A 7k ticket paid over 12 months is described as 500 a month.",
     lambda: f"7,000 / 12 = {_q2(Decimal(7000) / 12)} per month (500/month covers 6,000 over 12 months)"),
    ("C/6dq3y5u1oj.txt", [659, 659], ["30", "40", "70%"], "ambiguity",
     "Raising a 30% show rate 'by 40' is said to give 70%.",
     lambda: f"30% + 40 percentage points = 70%; a 40% relative uplift would give {Decimal(30) * Decimal('1.4'):.0f}%"),
    ("C/9kz5hou4m6.txt", [156, 159], ["95", "421"], "rounding",
     "400 shows at a 95% show rate need 421 bookings.",
     lambda: f"400 / 0.95 = {_q2(Decimal(400) / Decimal('0.95'))}; an integer booking target needs the ceiling = "
             f"{(Decimal(400) / Decimal('0.95')).to_integral_value(rounding=ROUND_CEILING)}"),
    ("C/4efllssh61.txt", [96, 98], ["doubling", "40%", "doubles"], "conceptual_error",
     "Doubling CTR is said to double the opt-in rate and the show rate.",
     lambda: "doubling CTR at fixed downstream rates doubles downstream VOLUMES (clicks, opt-ins, shows); it does not change "
             "downstream conversion RATES"),
    ("S/ad_scaling.txt", [301, 310], ["$100,000", "25%", "$133,333", "$50,000", "2.67x"], "source_error",
     "Expenses exclude ad spend (301) but the 25% margin revenue (307) and minimum ROAS (310) ignore the $50k ad spend.",
     lambda: f"(100,000 + 50,000) / 0.75 = {(Decimal(150000) / Decimal('0.75')):.0f} revenue; minimum ROAS = "
             f"{_q2(Decimal(200000) / Decimal(50000))}x (not 133,333 / 2.67x)"),
    ("C/be25jm4pcd.txt", [974, 976], ["thousand", "50%", "10 people", "hundred"], "inconsistency",
     "A thousand people on calls, 'close 10 people', then 'we get a hundred'.",
     lambda: f"1,000 x 10% = {Decimal(1000) * Decimal('0.10'):.0f} closes; '10 people' conflicts with the stated hundred"),
    ("S/challenge_funnel.txt", [2796, 2796], ["3 payments of $67", "$199"], "source_error",
     "'Just 3 payments of $67' is framed against $199.",
     lambda: f"3 x 67 = {3 * 67} total (not 199); disclose the instalment total"),
    ("S/challenge_funnel.txt", [4106, 4107], ["$3,500 x 3", "$1,750 x 6"], "disclosure",
     "3-pay $3,500 and 6-pay $1,750 plans.",
     lambda: f"3 x 3,500 = {3 * 3500:,}; 6 x 1,750 = {6 * 1750:,}; disclose totals and fees rather than a headline price"),
    ("S/challenge_funnel.txt", [4702, 4702], ["25 calls per day", "6 days", "600 calls", "3-day"], "source_error",
     "25 calls/day for 6 days is said to be 600 calls during the 3-day event.",
     lambda: f"per closer: 25 x 6 = {25 * 6} per 6-day week, 25 x 3 = {25 * 3} per 3-day event; 600 needs "
             f"{600 // 75} closers over 3 days - the closer count is not stated"),
    ("S/if_this_then_that.txt", [37, 37], ["2 divided by 12", "16%"], "rounding",
     "2 divided by 12 is given as 16%.",
     lambda: f"2 / 12 = {_q2(Decimal(2) / Decimal(12) * 100)}%"),
    ("C/l8gx51dbp0.txt", [464, 467], ["million", "seven percent", "seven grand a month"], "source_error",
     "7% a year on one million is described as seven grand a month.",
     lambda: f"1,000,000 x 7% = {Decimal(1000000) * Decimal('0.07'):,.0f} a year = {_q2(Decimal(70000) / 12)} a month "
             "equivalent before tax/fees/risk; no return is guaranteed and this is not investment advice"),
    ("C/zzsycyarkw.txt", [43, 46], ["20 messages", "5%", "one percent"], "source_error",
     "One response from 20 messages is 5%, later called 'one percent'.",
     lambda: f"1 / 20 = {_q2(Decimal(1) / Decimal(20) * 100)}% (not 1%)"),
    ("C/sd4t8qm8yn.txt", [699, 704], ["75", "10 people", "million"], "source_error",
     "10 people at 75k is described as an extra million a month.",
     lambda: f"10 x 75,000 = {10 * 75000:,} (not 1,000,000)"),
    ("C/e97a6x1ust.txt", [142, 145], ["700", "800k", "900"], "inconsistency",
     "Rev-share base after ads and team: 700 vs 800k vs 900.",
     lambda: f"1,000,000 - 100,000 ads - 20% team (200,000) = {1000000 - 100000 - 200000:,}; the 800k/900k bases are "
             "different definitions and must be agreed in writing"),
    ("C/m5jf9zzo9r.txt", [602, 604], ["5k", "10k", "seven clients", "100k"], "approximation",
     "5k retainer + 10k rev-share, seven clients to make 100k.",
     lambda: f"7 x (5,000 + 10,000) = {7 * 15000:,} gross before costs, tax, refunds and churn"),
    ("C/q0yjiw5kxd.txt", [133, 135], ["10% to 15%", "double"], "source_error",
     "Raising booking rate from 10% to 15% is said to double cash collected.",
     lambda: f"10% -> 15% is a {_q2((Decimal(15) - 10) / 10 * 100)}% relative uplift at constant other factors, not a doubling"),
    ("C/buesqslwy9.txt", [55, 56], ["150", "14", "10%"], "verified_correct",
     "14 of 150 registrants showed, 'less than 10%'.",
     lambda: f"14 / 150 = {_q2(Decimal(14) / Decimal(150) * 100)}% (correct: under 10%)"),
    ("C/jkdlko33hn.txt", [333, 337], ["thousand", "five percent", "fifty", "two k", "hundred k"], "verified_correct_conditional",
     "A thousand shows x 5% x 2k offer = 100k.",
     lambda: f"1,000 x 5% x 2,000 = {Decimal(1000) * Decimal('0.05') * 2000:,.0f}; conditional on 1,000 actual shows"),
    ("C/lxdxy75z5r.txt", [22, 24], ["30 days", "10%", "$40,000", "$44,000"], "verified_correct",
     "A 10% price bump on $40,000 after 30 days gives $44,000.",
     lambda: f"40,000 x 1.10 = {Decimal(40000) * Decimal('1.10'):,.0f}; needs an owner-approved, disclosed change"),
    ("C/sa6w7xe1m6.txt", [321, 329], ["2k deposit", "8 grand", "20% to 10%"], "units",
     "2k deposit then collect 8k; commission reduced from 20% to 10%, '10% more profitable'.",
     lambda: "2,000 collected + 8,000 receivable = 10,000 contracted; 20% -> 10% commission is 10 percentage points of the "
             "commissioned base, not necessarily +10% net profit"),
    ("C/nd4fe6v6mu.txt", [64, 66], ["250", "400 people", "100 k"], "verified_correct_conditional",
     "CPA 250 x 400 sign-ups = 100k.",
     lambda: f"400 x 250 = {400 * 250:,} gross before costs, refunds and splits (historical CPA, unverified)"),
    ("C/9wlvrbobnq.txt", [37, 47], ["2,000", "5%", "five people"], "verified_correct_conditional",
     "2,000 visitors, 5% press play, five people book.",
     lambda: f"2,000 x 5% = {Decimal(2000) * Decimal('0.05'):.0f} plays; 5 bookings = 5% of plays (example, not a baseline)"),
    ("C/mr0ygea9hg.txt", [198, 233], ["500 registrants", "300 to 500 people that show up"], "denominator_inconsistency",
     "300-500 registrants (199-201) becomes 300-500 people that show up (233).",
     lambda: "registrants and shows are different denominators; never equate them"),
    ("S/mastering_webinars.txt", [222, 230], ["90-minute", "1:10 to 1:20"], "source_error",
     "The 'time-breakdown example for a 90-minute webinar' segments end at 1:20.",
     lambda: f"5+7+5+25+8+15+5+10 = {5 + 7 + 5 + 25 + 8 + 15 + 5 + 10} minutes (not 90)"),
    ("C/tk5140uyu9.txt", [101, 101], ["divided by the average sales price"], "source_error",
     "Collected dollars per booked call is stated as calls divided by average sales price.",
     lambda: "collected dollars per booked call = cash collected / booked calls (the stated inverse has the wrong dimension)"),
    ("C/w36u8a19vo.txt", [737, 741], ["20%", "10%", "new hundred percent"], "units",
     "Agency takes 20%; the email partner gets 10% of the agency's side ('new hundred percent').",
     lambda: f"10% of a 20% take = {_q2(Decimal('0.10') * Decimal('0.20') * 100)}% of client revenue, not 10%"),
]


# ----------------------------------------------------------------------------------------------------------------------
# helpers for fields
# ----------------------------------------------------------------------------------------------------------------------
def snippets(text: str, rx: str, n: int = 3, w: int = 70) -> list[str]:
    out = []
    for m in re.finditer(rx, text, re.I):
        s = text[max(0, m.start() - w):m.end() + w].strip()
        if s not in out: out.append(s)
        if len(out) >= n: break
    return out


def trigger_of(c: str):
    m = re.search(r"(?:only (?:if|when|for)|\bif\b|\bwhen\b|depends on|conditional(?: on)?|\brequires?\b|\bbefore\b|\bunless\b)"
                  r"[^;.]{3,100}", c, re.I)
    if m: return m.group(0).strip()
    m = re.search(r"(only(?:if|when|for)|conditional|dependson|requires?|before)([a-z0-9/%\-]{3,60})", c, re.I)
    return m.group(0) if m else "unconfirmed"


def actual_inputs(c: str):
    out = []
    for m in re.finditer(r"\bactual(?:ly)?\s+([A-Za-z][A-Za-z/\-]+(?:\s+[A-Za-z][A-Za-z/\-]+)?)", c):
        x = m.group(1).lower()
        if x not in out: out.append(x)
    for m in re.finditer(r"(?:ACTUAL|[Aa]ctual)([a-z]{4,24})", c):
        x = m.group(1).lower()
        if x not in out: out.append(x)
    return out[:8] or "unconfirmed"


def vocab(c: str, vocab_list) -> list[str]:
    low = c.lower(); dl = _d(c)
    return [v for v in vocab_list if (re.search(r"\b" + re.escape(v) + r"s?\b", low) or (len(v) > 5 and _d(v) in dl))]


def negations(c: str) -> list[str]:
    out = []
    for m in re.finditer(r"\b(?:never|not|no|don't|do not|without|cannot|must not)\b[^;,.]{3,100}", c, re.I):
        s = m.group(0).strip()
        if s not in out: out.append(s)
    for m in re.finditer(r"(?:NOT|NEVER|REJECT|NO)(?=[a-z])[A-Za-z0-9/%\-]{3,80}", c):
        if m.group(0) not in out: out.append(m.group(0))
    return out[:5]


_UNSAFE_RX = {cat: re.compile("|".join((re.escape(_d(p)) if not any(ch in p for ch in "(.{|") else p) for p in pats))
              for cat, pats in UNSAFE_PATTERNS.items()}


def unsafe_categories(c: str) -> list[str]:
    dl = _d(c)
    return [cat for cat, rx in _UNSAFE_RX.items() if rx.search(dl)]


def pkg_for_clause(c: str, source_pk: list[str]) -> tuple[list[str], str]:
    dl = _d(c)
    hit = sorted(p for p, kws in PKG_KEYWORDS.items() if p in source_pk and any(_d(k) in dl for k in kws))
    if hit: return hit, "keyword_match_within_source_map"
    return list(source_pk), "inherited_from_source_map"


def ext_for_clause(c: str) -> list[str]:
    dl = _d(c)
    return sorted(k for k, v in EXTENSIONS.items() if any(_d(x) in dl for x in v["keywords"]))


def split_clauses(summary: str) -> list[str]:
    parts = []
    for line in summary.split("\n"):
        line = line.strip()
        if line.startswith("- "): line = line[2:]
        for p in re.split(r"(?<=\.)\s+", line):
            p = p.strip()
            if len(p) >= 4: parts.append(p)
    return parts


def classify(c: str) -> str:
    dl = _d(c)
    if re.match(r"^(full|maps|metadata ?verified|metadataverified)", dl) or dl.startswith("fullbody"): return "meta"
    if len(dl) < 160 and re.search(r"header|signature|bookdigest|attributed|authorship|nonamedauthor|explicitnamed", dl)             and not re.search(r"→|step|must|require", dl): return "meta"     # authorship notes live in record.authorship
    if REFUSAL_START.match(dl) or any(k in dl for k in REFUSAL_ANY): return "refusal"
    if any(k in dl for k in LIMITATION_ANY): return "limitation"
    return "procedure"


# ----------------------------------------------------------------------------------------------------------------------
# authorship
# ----------------------------------------------------------------------------------------------------------------------
def _ks():
    sys.path.insert(0, str(ROOT))
    try:
        from operator_ai import knowledge_store as ks  # noqa: WPS433 (read-only helpers)
        return ks
    except Exception:
        return None


INFLUENCE_RX = re.compile(r"(credit|cunningham|myron|fladlien|russell|josh ?troy|hormozi|schwartz|brian ?tracy|halbert|"
                          r"whitman|caples|edwards|mclaughlin|mentor|influence|borrowed)", re.I)


def authorship_for(sid: str, data: bytes, summary: str, media: dict, ks) -> dict:
    classes, evidence, names = [], [], []
    lines = data.decode("utf-8", "replace").split("\n")
    stem = sid.split("/", 1)[1][:-4]
    p01 = None
    if sid.startswith("C/"):
        rec = media.get(stem)
        if rec:
            classes.append("programme_hosting")
            evidence.append({"class": "programme_hosting", "basis": f"course/media_ids.json: product {rec.get('product')!r}, "
                             f"lesson {rec.get('title')!r} (MGO Kajabi programme host); hosting is not sole-speaker authorship"})
        ment = [i for i, ln in enumerate(lines, 1) if re.search(r"\b(jeremy|haynes)\b", ln, re.I)]
        if ment:
            classes.append("named_teacher_mention")
            names.append("Jeremy (Haynes) - mentioned")
            evidence.append({"class": "named_teacher_mention", "basis": "body mentions 'Jeremy'/'Haynes' (a mention is not authorship)",
                             "lines": ment[:12]})
    else:
        ev = ks.authorship_evidence(data) if ks else {"byline": None, "influences": [], "body_mentions": []}
        if ks:
            src, auth, extra = ks._sop_tag(stem, data)
            p01 = {"source": src, "authorship": auth, "evidence": extra.get("authorship_evidence")}
        if ks and stem in ks.BOOK_DIGESTS:
            classes.append("book_digest")
            evidence.append({"class": "book_digest", "basis": "knowledge_store.BOOK_DIGESTS; attributed third-party book digest, "
                             "not the complete original and not Haynes authorship"})
        if ev.get("byline"):
            classes.append("header_attribution")
            names.append(ev["byline"]["name"])
            evidence.append({"class": "header_attribution", "basis": f"title-page {ev['byline']['how']} (attribution, not authentication)",
                             "lines": [ev["byline"]["line"]], "name": ev["byline"]["name"]})
        if ev.get("influences"):
            classes.append("mixed_influence_commentary")
            evidence.append({"class": "mixed_influence_commentary", "basis": "explicit 'borrowed/adapted from' influences",
                             "names": ev["influences"]})
        if ev.get("body_mentions"):
            classes.append("named_teacher_mention")
            evidence.append({"class": "named_teacher_mention", "basis": "body mention(s) of a known name (not authorship)",
                             "lines": sorted({m["line"] for m in ev["body_mentions"]})[:12]})
        if ks and stem in ks.SIGNED_BY_MBANG and not ev.get("byline"):
            evidence.append({"class": "conflict_note", "basis": "knowledge_store.SIGNED_BY_MBANG lists this SOP (project signature "
                             "record) but the body has no byline; the spec reads the named MBang passage as an example, not "
                             "authorship. Recorded as conflicting evidence; no header_attribution assigned."})
    if INFLUENCE_RX.search(summary) and "mixed_influence_commentary" not in classes and re.search(
            r"credit|cunningham|myron|fladlien|russell|josh ?troy|brian ?tracy|mentor|influence", summary, re.I):
        classes.append("mixed_influence_commentary")
        evidence.append({"class": "mixed_influence_commentary", "basis": "spec summary records credited influences / mentor "
                         "references inside this body (derivative commentary, not sole authorship)"})
    if not classes: classes.append("unknown")
    classes = [c for c in AUTHORSHIP_CLASSES if c in classes]
    primary = next(c for c in _CLASS_ORDER if c in classes)
    return {"evidence_classes": classes, "primary_class": primary, "evidence": evidence, "attributed_names": names,
            "sole_authorship_claimed": False, "haynes_sole_authorship": False, "package01_tag": p01,
            "note": "Attribution evidence only. No authentication of sole authorship exists for any supplied body; "
                    "programme hosting, headers and mentions do not prove who authored or certified anything."}


def rights_for(classes: list[str]) -> dict:
    book = "book_digest" in classes
    return {"commercial_rights": "unknown", "redistribution": "unknown",
            "licence_status": "licence_pending (third-party book digest)" if book else "unknown (no licence evidence supplied)",
            "gate": "internal_reference_only", "redistribution_allowed": False,
            "note": "Public availability or programme hosting is not reuse permission; licence-pending material stays gated."}


# ----------------------------------------------------------------------------------------------------------------------
# record build
# ----------------------------------------------------------------------------------------------------------------------
def build_record(idx: int, e: dict, media: dict, ks) -> dict:
    tag, sub = ("C", "course/transcripts") if idx < 100 else ("S", "sops")
    sid = f"{tag}/{e['name']}"
    path = view() / sub / e["name"]
    data = _rb(path)
    text = data.decode("utf-8", "replace")
    lines = text.split("\n")
    nlines = len(lines)
    raw_sha = _sha(data)
    full = spec_full_range(e["header"], e["summary"])
    source_pk = spec_packages(e["summary"])
    title = spec_title(e["header"]) or (media.get(e["name"][:-4]) or {}).get("title")
    auth = authorship_for(sid, data, e["summary"], media, ks)

    procedures, refused, limitations = [], [], []
    pn = 0

    def confirm(txt):
        cited, rejected = citations(txt, nlines)
        nums = clause_numbers(txt, cited)
        psg = passage(lines, cited) if cited else ""
        checks = [{"figure": t, "found_in_cited_lines": bool(cited) and found_in(psg, t)} for t in nums]
        if not cited: st = "unconfirmed_no_line_citation"
        elif checks and all(x["found_in_cited_lines"] for x in checks): st = "numbers_confirmed_in_cited_lines"
        elif checks and any(x["found_in_cited_lines"] for x in checks): st = "numbers_partially_confirmed"
        elif checks: st = "numbers_not_found_in_cited_lines"
        else: st = "cited_lines_in_bounds_meaning_from_spec_summary"
        return cited, rejected, checks, st

    for sentence in split_clauses(e["summary"]):
        if classify(sentence) == "meta": continue
        # a sentence is one candidate procedure; its ';' parts are ordered steps. Parts that are refusals or source
        # limitations are moved to the record-level lists (and kept as refusal conditions of the procedure).
        keep, held = [], []
        for part in [x.strip() for x in re.split(r"(?<=;)\s+", sentence) if x.strip()]:
            kind = classify(part)
            if kind == "meta": continue
            pc, _, _, pst = confirm(part)
            if kind == "refusal":
                refused.append({"statement": part, "categories": unsafe_categories(part) or ["other_unsafe_or_out_of_scope"],
                                "cited_lines": pc, "confirmation": pst})
                held.append(part)
            elif kind == "limitation":
                limitations.append({"statement": part, "cited_lines": pc, "treatment": "unknown - not reconstructed"})
            else:
                keep.append(part)
        if not keep: continue
        c = " ".join(keep)
        cited, rejected, num_checks, status = confirm(c)
        confirmation = {"status": status, "cited_lines": cited, "rejected_range_tokens": rejected}
        pn += 1
        steps = [s.strip(" ;") for k in keep for s in k.split("→") if s.strip(" ;")]
        if len(steps) > 1:
            firsts = [citations(s, nlines)[0] for s in steps]
            firsts = [x[0][0] for x in firsts if x]
            order = ("spec order; cited lines ascend" if len(firsts) == len(steps) and firsts == sorted(firsts)
                     else "spec order; body order unconfirmed")
        else:
            order = "single step; order n/a"
        pk, basis = pkg_for_clause(c, source_pk)
        procedures.append({
            "id": f"{sid}#p{pn:02d}",
            "statement": c,
            "steps": steps,
            "order": order,
            "trigger_applicability": trigger_of(c),
            "member_inputs": actual_inputs(c),
            "decisions": snippets(c, r"\bvs\.?\b|versus|\bor\b|depends|depending|conditional|choose|choice|alternative|variant") or "unconfirmed",
            "exceptions": snippets(c, r"exception|\bexcept\b|unless|exemption|only if|only when|EXCEPT") or [],
            "numerical_assumptions": [dict(x, treatment="contextual source figure; not a member fact or universal rule")
                                      for x in num_checks],
            "artifacts": vocab(c, ARTIFACT_VOCAB),
            "permissions": POLICY_PERMISSION if vocab(c, OUTGOING) else "no outgoing/spend action named in this clause",
            "success_evidence": vocab(c, EVIDENCE_VOCAB) or "unconfirmed",
            "refusal_conditions": negations(c) + [h for h in held if h not in negations(c)],
            "unsafe_tactic_categories": sorted(set(unsafe_categories(c)) | {x for h in held for x in unsafe_categories(h)}),
            "contradictions_or_missing": snippets(c, r"conflict|contradict|inconsisten|differs|ambigu|missing|unknown|unverified|"
                                                    r"not established|NOT") or [],
            "mapped_packages": pk,
            "package_mapping_basis": basis,
            "scoped_extensions": ext_for_clause(c),
            "confirmation": confirmation,
        })

    urls = len(re.findall(r"https?://", text))
    degraded = [x for x in limitations if re.search(r"corrupt|garbl|degrad|fragment|repetit|truncat", _d(x["statement"]))]
    unknowns = {
        "degraded_or_missing_passages": limitations,
        "linked_external_resources": (f"{urls} URL(s) appear in the body; none were opened or watched; their content is unknown"
                                      if urls else "no URLs in body"),
        "missing_visuals": ("spec notes diagrams/screens/slides/workbooks/visuals that are not in the text; unknown"
                            if re.search(r"diagram|screen|slide|workbook|visual|image|attachment|dashboard", e["summary"], re.I)
                            and re.search(r"absent|missing|unseen|not provided|not reconstruct|NOT|hidden", e["summary"])
                            else "none flagged by the spec"),
        "transcript_quality": "degraded (see degraded_or_missing_passages)" if degraded else "no degradation flagged by the spec",
    }
    arith = []
    for (cid, rng, figs, status, stmt, fn) in CURATED_ARITHMETIC:
        if cid != sid: continue
        a, b = rng
        seg = "\n".join(lines[a - 1:b]).lower()
        found = {f: (f.lower() in seg) for f in figs}
        arith.append({"lines": rng, "source_statement": stmt, "source_figures_found_on_cited_lines": found,
                      "status": status, "corrected": fn(),
                      "confirmation": "figures re-found on cited lines" if all(found.values()) else "UNCONFIRMED: figure(s) not found",
                      "original_unaltered": True})
    tactics = []
    dl = _d(e["summary"]) + "|" + _d(e["name"][:-4])
    for name, keys, founder, pks in TACTICS:
        if any(_d(k) in dl for k in keys):
            tactics.append({"tactic": name, "founder_named": founder, "packages": pks})
    pk_all = sorted(set(source_pk) | {p for pr in procedures for p in pr["mapped_packages"]})
    ext_all = sorted({x for pr in procedures for x in pr["scoped_extensions"]})
    conf = {}
    for pr in procedures: conf[pr["confirmation"]["status"]] = conf.get(pr["confirmation"]["status"], 0) + 1
    return {
        "source_id": sid,
        "file": e["name"],
        "kind": "transcript" if tag == "C" else "teaching_sop",
        "title": title,
        "raw_sha256": raw_sha,
        "spec_sha256": e["sha"],
        "sha_matches_spec": raw_sha == e["sha"],
        "bytes": len(data),
        "lines_on_disk": nlines,
        "spec_full_range": full,
        "spec_range_matches_disk": bool(full) and full == [1, nlines],
        "spec_entry_line": e["spec_line"],
        "spec_summary": e["summary"],
        "authorship": auth,
        "rights": rights_for(auth["evidence_classes"]),
        "mapped_packages": pk_all,
        "spec_maps": source_pk,
        "scoped_extensions": ext_all,
        "procedures": procedures,
        "refused_unsafe_tactics": refused,
        "arithmetic_corrections": arith,
        "tactics": tactics,
        "unknowns": unknowns,
        "confirmation_summary": conf,
    }


def matrix_packages() -> dict:
    out = {}
    if not MATRIX.is_file(): return out
    for ln in _rb(MATRIX).decode("utf-8", "replace").split("\n"):
        m = re.match(r"^\|\s*(\d{2})\s*\|\s*([^|]+)\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|", ln)
        if m:
            out[f"P{m.group(1)}"] = {"title": m.group(2).strip(), "stage": m.group(3).strip(), "level": m.group(4).strip(),
                                     "files": m.group(5).strip(), "tests": m.group(6).strip(), "blockers": m.group(7).strip()}
    return out


def build_ledger() -> dict:
    spec_bytes = _rb(ROOT / SPEC_NAME)
    entries = parse_spec(spec_bytes.decode("utf-8"))
    if len(entries) != 129: raise SystemExit(f"spec ledger has {len(entries)} entries, expected 129")
    media_raw = _rb(view() / "course" / "media_ids.json").decode("utf-8")
    media = {r["wistia_id"]: r for r in json.loads(media_raw)}
    ks = _ks()
    records = [build_record(i, e, media, ks) for i, e in enumerate(entries)]
    man = "".join(f"{r['source_id']}\t{r['raw_sha256']}\n" for r in records)
    sops = view() / "sops"
    meta = []
    for n in ("ids.txt", "INDEX.md"):
        if (sops / n).is_file():
            b = _rb(sops / n)
            meta.append({"path": f"sops/{n}", "sha256": _sha(b), "bytes": len(b), "reason": "metadata/index, not a teaching body"})
    tr = view() / "course" / "transcripts"
    extra = sorted(p.name for p in tr.iterdir() if p.is_file() and not p.name.endswith(".txt")) if tr.is_dir() else []
    return {
        "schema": SCHEMA,
        "generator": f"scripts/build_procedure_ledger.py v{GENERATOR_VERSION}",
        "inputs": {"spec_file": SPEC_NAME, "spec_sha256": _sha(spec_bytes), "spec_bytes": len(spec_bytes),
                   "media_ids_sha256": _sha(_rb(view() / "course" / "media_ids.json")),
                   "bodies_root": "views/current/{course/transcripts,sops}"},
        "manifest": {"layout": "per record 'C/<file>' or 'S/<file>', TAB, raw SHA-256, LF (incl. last); transcripts then SOPs in "
                               "spec order (scripts/ks_primary_manifest.py)",
                     "aggregate_sha256": _sha(man.encode()), "expected": EXPECTED_MANIFEST,
                     "matches": _sha(man.encode()) == EXPECTED_MANIFEST},
        "counts": {"records": len(records), "transcripts": sum(r["kind"] == "transcript" for r in records),
                   "teaching_sops": sum(r["kind"] == "teaching_sop" for r in records),
                   "procedures": sum(len(r["procedures"]) for r in records),
                   "refused_unsafe_tactics": sum(len(r["refused_unsafe_tactics"]) for r in records),
                   "arithmetic_corrections": sum(len(r["arithmetic_corrections"]) for r in records)},
        "excluded_metadata": meta,
        "non_primary_files_in_transcripts_dir": {"files": extra, "reason": ".bak / .rejected transcription artefacts; not "
                                                 "primary bodies, not counted, not lessons"},
        "vocabularies": {"authorship_classes": list(AUTHORSHIP_CLASSES), "unsafe_categories": list(UNSAFE_CATEGORIES)},
        "field_rules": FIELD_RULES,
        "scoped_extensions": {k: {"justification": v["justification"], "builds_feature": v["builds_feature"]}
                              for k, v in EXTENSIONS.items()},
        "not_claimed": [
            "No worldwide completeness: these are the 129 supplied primary bodies only, not every teaching in the broader "
            "permanent store or anywhere else.",
            "Physical file counts are not unique lesson counts (the SOP directory's 31 files include ids.txt and INDEX.md; the "
            "transcripts directory also holds .bak/.rejected artefacts).",
            "No record establishes sole authorship by anyone; programme hosting, headers and mentions are attribution evidence.",
            "Derived fields are keyword-rule extractions from the spec author's summaries; 'unconfirmed' means not confirmed.",
            "Commercial rights and redistribution are unknown for every record.",
        ],
        "records": records,
    }


# ----------------------------------------------------------------------------------------------------------------------
# SUMMARY
# ----------------------------------------------------------------------------------------------------------------------
_SRC_CACHE: list = []


def _sources() -> list:
    if not _SRC_CACHE:
        for p in sorted((ROOT / "operator_ai").rglob("*.py")):
            try:
                t = _rb(p).decode("utf-8", "replace")
            except OSError:
                continue
            t1 = re.sub(r"\(\s*([^)]*)\)", lambda m: "(" + m.group(1).replace("\n", " ") + ")", t)
            _SRC_CACHE.append((p, t1))
    return _SRC_CACHE


def _importers(stem: str) -> list[str]:
    rx = re.compile(r"(?:from\s+\.{1,2}[\w.]*\s+import\s+\(?[^)\n]*\b%s\b|from\s+\.{1,2}%s\s+import|import\s+operator_ai\.%s\b|"
                    r"from\s+operator_ai(?:\.\w+)?\s+import\s+\(?[^)\n]*\b%s\b|from\s+operator_ai\.%s\s+import|operator_ai\.%s\b)"
                    % ((re.escape(stem),) * 6))
    out = []
    for p, t1 in _sources():
        if p.stem == stem and p.parent.name in ("operator_ai", "areas", "agents"): continue
        if stem in t1 and rx.search(t1): out.append(str(p.relative_to(ROOT)).replace("\\", "/"))
    return out


def wiring(mx: dict) -> dict:
    out = {}
    for pk, row in mx.items():
        mods = []
        for m in re.finditer(r"NEW `([\w/]+)\.py`", row["files"]):
            if m.group(1) not in mods and (ROOT / "operator_ai" / f"{m.group(1)}.py").is_file(): mods.append(m.group(1))
        mods = mods[:3]
        matrix_flag = bool(re.search(r"not (?:yet )?wired|Not wired|[Ss]tandalone|not yet switched|UI lacks|no route|"
                                     r"not yet in UI|Proposal-only|not wired", row["blockers"]))
        mod_info = {}
        for m in mods:
            stem = m.split("/")[-1]
            imp = [x for x in _importers(stem) if not x.endswith(f"/{stem}.py")]
            mod_info[m] = imp[:5]
        no_importer = [m for m, imp in mod_info.items() if not imp]
        out[pk] = {"level": row["level"], "matrix_flags_incomplete_wiring": matrix_flag, "new_modules": mod_info,
                   "new_modules_without_non_test_importer": no_importer,
                   "incomplete": matrix_flag or bool(no_importer), "blockers": row["blockers"]}
    return out


def mechanism_status() -> dict:
    out = {}
    for cat, mechs in REFUSAL_MECHANISMS.items():
        rows = []
        for path, rx, what in mechs:
            p = ROOT / path
            ok = p.is_file() and re.search(rx, _rb(p).decode("utf-8", "replace")) is not None
            rows.append({"module": path, "check": rx, "what": what, "present": ok})
        out[cat] = rows
    return out


def render_summary(led: dict) -> str:
    recs = led["records"]
    mx = matrix_packages()
    W = wiring(mx)
    M = mechanism_status()
    L = []
    a = L.append
    a("# Procedure ledger - summary (generated)")
    a("")
    a("Generated by `scripts/build_procedure_ledger.py` from the specification's 129/129 primary-source semantic ledger and the")
    a("primary bodies (read-only). Machine-readable records: `docs/procedure_ledger/ledger.json`. Do not edit by hand: re-run the")
    a("generator. Static analysis only; nothing here was executed against a provider, account or person.")
    a("")
    a("## What is NOT claimed")
    a("")
    for x in led["not_claimed"]: a(f"- {x}")
    a("- A procedure mapped to a package does not mean the app implements it; see 'Wiring' below and the evidence matrix.")
    a("- 'present' for a refusal mechanism is static code evidence (the guard exists), not proof every generation path calls it.")
    a("")
    a("## Inventory")
    a("")
    c = led["counts"]
    a(f"- Records: **{c['records']}** ({c['transcripts']} transcript bodies `C/`, {c['teaching_sops']} teaching SOP bodies `S/`).")
    a(f"- Every raw SHA-256 equals the spec: **{all(r['sha_matches_spec'] for r in recs)}**; spec full line range equals the"
      f" on-disk line count: **{sum(r['spec_range_matches_disk'] for r in recs)}/{len(recs)}**.")
    a(f"- Aggregate canonical primary manifest: `{led['manifest']['aggregate_sha256']}` (expected `{EXPECTED_MANIFEST}`):"
      f" **{'match' if led['manifest']['matches'] else 'MISMATCH'}**.")
    a(f"- Excluded metadata (not lessons): " + ", ".join(f"`{m['path']}`" for m in led["excluded_metadata"]) + ".")
    nf = led["non_primary_files_in_transcripts_dir"]["files"]
    a(f"- Non-primary files in the transcripts directory (not counted): {len(nf)} (`.bak` / `.rejected`).")
    a(f"- Procedures: **{c['procedures']}**; refused unsafe-tactic statements: **{c['refused_unsafe_tactics']}**;"
      f" curated arithmetic checks: **{c['arithmetic_corrections']}**.")
    a("")
    a("## Authorship evidence classes")
    a("")
    a("| Class | Records carrying it | Primary class of |")
    a("|---|---|---|")
    for cl in AUTHORSHIP_CLASSES:
        a(f"| {cl} | {sum(cl in r['authorship']['evidence_classes'] for r in recs)} | "
          f"{sum(r['authorship']['primary_class'] == cl for r in recs)} |")
    a("")
    a("`authenticated_sole_authorship` is assigned to no record: no authentication evidence was supplied. Header attributions to")
    a("Jeremy Haynes are title-page attribution only; transcripts are MBang programme-hosted lessons (some mention Jeremy as a")
    a("mentor), which is not proof that Haynes authored them or certified any product capability.")
    hdr = [r for r in recs if "header_attribution" in r["authorship"]["evidence_classes"]]
    a("")
    a("Header attributions: " + "; ".join(f"`{r['source_id']}` -> {', '.join(r['authorship']['attributed_names'])}" for r in hdr) + ".")
    conflicts = [r["source_id"] for r in recs if any(e.get("class") == "conflict_note" for e in r["authorship"]["evidence"])]
    if conflicts: a(f"Conflicting authorship evidence recorded (not resolved): {', '.join('`'+x+'`' for x in conflicts)}.")
    a("")
    a("## Counts by package")
    a("")
    a("Sources = records whose spec 'Maps' list (or a procedure) includes the package. Procedures (keyword) = procedures whose")
    a("clause matched the package's keywords within the source's map; (inherited) = clause matched no keyword so the whole")
    a("source map was inherited.")
    a("")
    a("| Pkg | Title (matrix) | Matrix level | Sources | Procedures (keyword) | Procedures (inherited) | Wiring incomplete? |")
    a("|---|---|---|---|---|---|---|")
    for pk in sorted(mx):
        srcs = sum(pk in r["mapped_packages"] for r in recs)
        kw = sum(1 for r in recs for p in r["procedures"] if pk in p["mapped_packages"] and p["package_mapping_basis"].startswith("keyword"))
        inh = sum(1 for r in recs for p in r["procedures"] if pk in p["mapped_packages"] and p["package_mapping_basis"].startswith("inherited"))
        a(f"| {pk} | {mx[pk]['title']} | {mx[pk]['level']} | {srcs} | {kw} | {inh} | {'yes' if W[pk]['incomplete'] else 'no'} |")
    unknown_pk = sorted({p for r in recs for p in r["mapped_packages"]} - set(mx))
    a("")
    a(f"Packages referenced but absent from the matrix: {unknown_pk or 'none'}.")
    a("")
    a("## Sources with no mapped package")
    a("")
    nomap = [r for r in recs if not r["mapped_packages"] and not r["scoped_extensions"]]
    if nomap:
        for r in nomap: a(f"- `{r['source_id']}`: no package and no extension (needs justification)")
    else:
        a("None: every record maps to at least one package from the spec's per-source 'Maps' list. Weak mappings are justified")
        a("below (the mapping is kept but the source cannot carry a full procedure):")
        a("")
        for r in recs:
            lim = r["unknowns"]["degraded_or_missing_passages"]
            if len(r["procedures"]) <= 2 or (lim and len(lim) >= 3):
                a(f"- `{r['source_id']}` ({len(r['procedures'])} procedure(s), {len(lim)} limitation note(s)): mapped to "
                  f"{', '.join(r['spec_maps'])} as the spec states; degraded/fragmentary text is recorded as unknown, not reconstructed.")
    a("")
    a("## Scoped extensions (explicitly justified; no feature label is created)")
    a("")
    for k, v in led["scoped_extensions"].items():
        srcs = sorted({r["source_id"] for r in recs for p in r["procedures"] if k in p["scoped_extensions"]})
        a(f"- **{k}** (builds_feature={v['builds_feature']}): {v['justification']} Sources: {len(srcs)}"
          + (f" ({', '.join('`'+s+'`' for s in srcs[:12])}{' ...' if len(srcs) > 12 else ''})" if srcs else "") + ".")
    a("")
    a("## Arithmetic: source figures kept, corrections stated openly")
    a("")
    a("| Source | Lines | Status | Correction | Figures re-found |")
    a("|---|---|---|---|---|")
    for r in recs:
        for x in r["arithmetic_corrections"]:
            a(f"| `{r['source_id']}` | {x['lines'][0]}-{x['lines'][1]} | {x['status']} | {x['corrected']} | "
              f"{'yes' if x['confirmation'].startswith('figures') else 'NO'} |")
    a("")
    a("The original bodies are never altered; the product shows the corrected arithmetic (Package 06 `advice_math.check_source_arithmetic`)")
    a("and keeps the source figure labelled as a source example.")
    a("")
    a("## Unsafe or prohibited tactics in the sources, and how the product refuses them")
    a("")
    a("Counts are refused statements in the spec summaries (plus procedure clauses carrying the category). A statement can carry")
    a("several categories. Mechanisms were checked statically in this checkout.")
    a("")
    for cat in UNSAFE_CATEGORIES:
        rs = [(r["source_id"], x) for r in recs for x in r["refused_unsafe_tactics"] if cat in x["categories"]]
        pc = sum(1 for r in recs for p in r["procedures"] if cat in p["unsafe_tactic_categories"])
        srcs = sorted({s for s, _ in rs})
        a(f"### {cat}")
        a("")
        a(f"- Refused statements: {len(rs)} across {len(srcs)} source(s); procedure clauses carrying the category: {pc}.")
        ex = [f"`{s}` {x['cited_lines'][0][0]}-{x['cited_lines'][0][1]}" for s, x in rs if x["cited_lines"]][:6]
        if ex: a(f"- Examples (source + cited lines): {', '.join(ex)}.")
        for m in M.get(cat, []):
            a(f"- Refusal: `{m['module']}` - {m['what']} - {'present' if m['present'] else 'NOT FOUND'}.")
        a("")
    other = sum(1 for r in recs for x in r["refused_unsafe_tactics"] if x["categories"] == ["other_unsafe_or_out_of_scope"])
    a(f"Refused statements matching none of the categories above (other unsafe / out-of-scope / blocked promotion): {other}.")
    a("")
    a("## Procedures mapped to packages whose app wiring is incomplete")
    a("")
    a("'Incomplete' = the matrix blocker text says not wired / standalone / proposal-only / UI lacks, or a NEW module named in the")
    a("matrix row has no non-test importer in `operator_ai/` (static import grep; dynamic imports may be missed).")
    a("")
    a("| Pkg | Level | Procedures mapped | Matrix says incomplete | NEW modules without non-test importer |")
    a("|---|---|---|---|---|")
    for pk in sorted(W):
        if not W[pk]["incomplete"]: continue
        n = sum(1 for r in recs for p in r["procedures"] if pk in p["mapped_packages"])
        a(f"| {pk} | {W[pk]['level']} | {n} | {'yes' if W[pk]['matrix_flags_incomplete_wiring'] else 'no'} | "
          f"{', '.join('`'+m+'.py`' for m in W[pk]['new_modules_without_non_test_importer']) or '-'} |")
    a("")
    a("## Tactics in the teaching beyond the founder's named examples")
    a("")
    a("| Tactic | Packages | Sources | Founder-named |")
    a("|---|---|---|---|")
    for name, keys, founder, pks in TACTICS:
        srcs = [r["source_id"] for r in recs if any(t["tactic"] == name for t in r["tactics"])]
        if not srcs: continue
        a(f"| {name} | {', '.join(pks)} | {len(srcs)} ({', '.join('`'+s+'`' for s in srcs[:4])}{' ...' if len(srcs) > 4 else ''}) | "
          f"{'yes' if founder else 'no (beyond named examples)'} |")
    a("")
    a("## Confirmation status")
    a("")
    tot = {}
    for r in recs:
        for k, v in r["confirmation_summary"].items(): tot[k] = tot.get(k, 0) + v
    for k in sorted(tot): a(f"- {k}: {tot[k]}")
    a("")
    unc = [(r["source_id"], r["confirmation_summary"].get("unconfirmed_no_line_citation", 0),
            r["confirmation_summary"].get("numbers_not_found_in_cited_lines", 0)) for r in recs]
    unc = [u for u in unc if u[1] or u[2]]
    a(f"Sources with at least one procedure lacking a line citation or whose stated figures were not found on the cited lines:"
      f" {len(unc)}.")
    a("")
    for sid, n1, n2 in unc:
        a(f"- `{sid}`: {n1} without citation, {n2} with figures not found")
    a("")
    a("Fields that no rule could fill are literally `unconfirmed` in `ledger.json` (most often trigger/applicability and")
    a("member inputs). Meaning is the spec author's full-body reading; this build confirms locations and figures mechanically.")
    a("")
    return "\n".join(L) + "\n"


def dump(led: dict) -> bytes:
    return (json.dumps(led, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")


def build(out_dir: Path = OUT_DIR) -> tuple[Path, Path]:
    led = build_ledger()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lj, sm = out_dir / "ledger.json", out_dir / "SUMMARY.md"
    lj.write_bytes(dump(led))
    sm.write_bytes(render_summary(led).encode("utf-8"))
    return lj, sm


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed ledger.json differs from a fresh build")
    a = ap.parse_args(argv)
    if a.check:
        fresh = dump(build_ledger())
        cur = (OUT_DIR / "ledger.json").read_bytes() if (OUT_DIR / "ledger.json").is_file() else b""
        print("ledger.json up to date" if fresh == cur else "ledger.json STALE")
        return 0 if fresh == cur else 1
    lj, sm = build(Path(a.out))
    led = json.loads(lj.read_bytes())
    print(f"records={led['counts']['records']} procedures={led['counts']['procedures']} manifest_match={led['manifest']['matches']}")
    print(f"wrote {lj} and {sm}")
    return 0 if led["manifest"]["matches"] and all(r["sha_matches_spec"] for r in led["records"]) else 1


if __name__ == "__main__":
    sys.exit(main())
