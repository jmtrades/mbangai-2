"""Provenance of the programme's methods (SPEC_MBANG_v2.md §9 provenance; docs/GUARDRAILS.md).

In Kajabi Live #39 [0:41:27-0:42:17] MBang says Hammer Them and other methods came from his mentor ("That's all for my
mentor. I just took them."). So the KB carries a provenance field on every document and chunk:
  mbang_confirmed    -> we have his own statement (or signature) that the material is his.
  source_unconfirmed -> everything else, including anything his material credits to a mentor or to others. DEFAULT.
Students are never told an unconfirmed method is "MBang's method": they see only the neutral method label, with no
ownership claim. Which material is really his own is an open question for MBang (SPEC §10). Basis strings are INTERNAL
(owner view and docs only); they may quote the recording."""
import re

CONFIRMED, UNCONFIRMED = "mbang_confirmed", "source_unconfirmed"
# Real-model review of b789e869 (R5): 88 of 89 coaching citations read "Method taught in the course" while their provenance was
# source_unconfirmed, including summaries of outside books and web articles. The label now says what the provenance says:
#   a course lesson / SOP / portal module that is not confirmed as the programme's own -> NEUTRAL (taught in the course, source unconfirmed)
#   anything that is not a course lesson (notes, reading, summaries of outside material, public videos) -> REFERENCE
NEUTRAL = "Taught in the course (source unconfirmed)"      # unconfirmed course material with no named method
REFERENCE = "Reference material (outside source, not a course lesson)"
COURSE_CORPORA = ("course", "sops", "kajabi")
_OUTSIDE = re.compile(r"\b(?:book|books|summar(?:y|ies)|article|articles|blog|recommended (?:material|reading)|reading list|further reading|podcast|newsletter)\b", re.I)
_COURSE_HOST = re.compile(r"kajabi|wistia|skool", re.I)

def source_class(c):
    """'course' | 'reference' for an owner-licensed chunk: is this passage a lesson the course teaches, or outside material kept with it?"""
    corpus = getattr(c, "corpus", "course") or "course"
    if corpus not in COURSE_CORPORA: return "reference"
    if getattr(c, "kind", "") == "article" and str(getattr(c, "doc_type", "") or "") in ("reading", "summary", "article", "show_notes"): return "reference"
    url = str(getattr(c, "url", "") or "")
    if url and not _COURSE_HOST.search(url): return "reference"
    title = f"{getattr(c, 'title', '')} {getattr(c, 'internal_title', '')}"
    stem = str(getattr(c, "path", "") or "").replace("\\", "/").rsplit("/", 1)[-1].replace("_", " ")
    return "reference" if _OUTSIDE.search(f"{title} {stem}") else "course"
OWN = "Programme method"                      # label for material he has confirmed as his own

# Named methods: key -> (pattern, neutral label, status, internal basis). Order matters only for display.
METHODS = {
    "hammer_them": (r"\bhammer[\s-]?(?:them|dam)\b|\bhammerthem\b", "Hammer Them ad method", UNCONFIRMED,
                    "Kajabi Live #39 [0:42:17]: 'the hammer dam and shit. That's all for my mentor. I just took them.'"),
    "mastermind_model": (r"\bmastermind\s+(?:program(?:me)?|model)\b", "Mastermind programme model", UNCONFIRMED,
                         "Kajabi Live #39 [0:41:27-0:42:17]: the model came from his mentor ('He told me to start this mastermind program')."),
    "thunder_dome": (r"\bthunder[\s-]?dome\b|\bthunderdome\b", "Thunder Dome ad test", UNCONFIRMED,
                     "No ownership statement found; Live #39 says some of his methods came from his mentor."),
    "venus_fly_trap": (r"\bvenus\s*fly\s*trap\b|\bvenusflytrap\b", "Venus Fly Trap funnel", UNCONFIRMED,
                       "No ownership statement found; Live #39 says some of his methods came from his mentor."),
    "if_this_then_that": (r"\bif\s+this\s+then\s+that\b", "If-this-then-that ad rules", UNCONFIRMED,
                          "No ownership statement found; Live #39 says some of his methods came from his mentor."),
    "thinking_time": (r"\bthinking[\s-]time\b", "Thinking-time habit", UNCONFIRMED,
                      "Kajabi Live #47: 'thinking time' is credited to a named mentor (refs/mbang_kajabi/reports/batch_14.md, Q7)."),
    "sop_library": (r"\bsop\s+library\b|\ball\s+(?:the|of\s+the|our)\s+sops\b", "SOP library", UNCONFIRMED,
                    "Weekly call #2: 'all the SOPs… we also have it from our mentors' (batch_14.md, Q7). Only his 4 signed SOPs stay confirmed."),
    "cuban_link": (r"\bcuban[\s-]?link\b", "Cuban Link method", CONFIRMED,
                   "Kajabi Live #39 [0:41:27]: 'My back-end unique mechanism is for example, my methods, man. The unique, the Cuban link methods'."),
    "review_doc": (r"\bback[\s-]?end\s+(?:unique\s+)?mechanism\b", "Review-doc feedback (back-end mechanism)", CONFIRMED,
                   "Kajabi Live #39 [0:42:17]: he created the review doc to differ from his mentor ('That's my back-end unique mechanism')."),
}
_RX = {k: re.compile(v[0], re.I) for k, v in METHODS.items()}
# SOPs he signed (refs/mbang_all/sops_by_mbang.md authorship check): the document is his; named methods inside keep their own status.
SIGNED = {"cold_video_pitch", "show_rate_sales_guide", "mastering_vsls", "5_point_client_retention_star_-_standard_operating_procedure_1_"}

def methods_in(text):
    return [k for k, rx in _RX.items() if rx.search(text or "")]

def for_doc(title="", path="", signed=False):
    """Document-level provenance. Unconfirmed unless signed by him or wholly about a method he claimed as his own."""
    stem = re.sub(r"\.[a-z]+$", "", (path or "").rsplit("/", 1)[-1]).lower()
    named = methods_in(f"{title} {stem.replace('_', ' ')}")
    if any(METHODS[k][2] == UNCONFIRMED for k in named): return UNCONFIRMED
    if signed or stem in SIGNED or named: return CONFIRMED
    return UNCONFIRMED

def for_chunk(c):
    """(provenance, label, named methods with status) for a chunk. Older pickled chunks have no field: computed here."""
    text = getattr(c, "text", "")
    doc = getattr(c, "provenance", None) or for_doc(getattr(c, "title", ""), getattr(c, "path", ""))
    named = methods_in(f"{getattr(c, 'title', '')} {text}")
    unconf = [k for k in named if METHODS[k][2] == UNCONFIRMED]
    prov = UNCONFIRMED if unconf or doc == UNCONFIRMED else CONFIRMED
    if prov == CONFIRMED: label = OWN
    else: label = METHODS[unconf[0]][1] if unconf else (METHODS[named[0]][1] if named else (REFERENCE if source_class(c) == "reference" else NEUTRAL))
    return prov, label, [{"method": METHODS[k][1], "provenance": METHODS[k][2]} for k in named]

# Ownership claims attached to an unconfirmed method, or a generic "MBang's method", in student-facing text.
_OWNER = r"(?:(?:david\s+)?(?:m\s?-?\s?bang|ambang)|david|\[course author\]|the course author|the programme owner|the owner|his)(?:'s|’s)?\s+(?:own\s+)?"
_UNCONF = "|".join(f"(?:{METHODS[k][0]})" for k in METHODS if METHODS[k][2] == UNCONFIRMED)
_CLAIM_NAMED = re.compile(_OWNER + rf"((?:{_UNCONF})(?:\s+(?:method|strategy|framework|system|sop))?)", re.I)
_CLAIM_GENERIC = re.compile(r"(?:(?:david\s+)?(?:m\s?-?\s?bang|ambang)|\[course author\]|the course author)(?:'s|’s)\s+(?:own\s+)?(method|framework|system|strategy)\b", re.I)
_WHO = r"(?:(?:david\s+)?(?:m\s?-?\s?bang|ambang)|david|\[course author\]|the course author|the programme owner)"
_CLAIM_BY = re.compile(rf"((?:{_UNCONF})(?:\s+(?:method|strategy|framework|system))?)\s*,?\s+(?:(?:which|that)\s+)?(?:(?:was|is)\s+)?(?:invented|created|developed|designed|pioneered)\s+by\s+{_WHO},?", re.I)

# SOP title-page bylines ("Presented By Joël Daniel Mbang"): dropped from student text; they read as an authorship claim.
_BYLINE = re.compile(r"\bpresented\s+by\s+(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:ambang|m\s?-?\s?bang)\b\s*", re.I)

def neutralise(s):
    """Drop ownership claims for unconfirmed material: "MBang's Hammer Them method" -> "the Hammer Them method"."""
    if not isinstance(s, str): return s
    s = _BYLINE.sub("", s)
    s = _CLAIM_NAMED.sub(lambda m: "the " + m.group(1), s)
    s = _CLAIM_BY.sub(lambda m: m.group(1), s)
    s = _CLAIM_GENERIC.sub(lambda m: "the " + m.group(1), s)
    return s
