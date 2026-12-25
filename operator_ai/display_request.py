"""What a saved piece's "request" may show (v5 P0-6). The builders receive the member's words plus private guidance (scanned evidence, locked
names, rules for one step). Only the member's words are saved and shown. Rows saved before this are cleaned when they are read: nothing in the
database is rewritten."""
import re
from contextvars import ContextVar

ASKED = ContextVar("asked", default=None)   # the member's own message for the build now running; saved in place of the prompt the builder got

_EVIDENCE = re.compile(r"EVIDENCE \(only these were read.*?(?:Never ask what to analyse\.|\Z)", re.S)
_PARTS = tuple(re.compile(p, re.S) for p in (
    r"LOCKED NAMES FROM THE OFFER.*?(?:\n\n|\Z)", r"DETERMINISTIC BOTTLENECK.*?(?:\n|\Z)", r"FIX FROM THE METHOD.*?(?:\n|\Z)",
    r"\(Deliver exactly \d+ .*?(?:there must be \d+\.\)|\Z)", r"\(Write this for .{0,200}?exactly as asked\..*?(?:\)|\Z)",
    r"\(This step writes ONE part of that request:.*?(?:its own step\.\)|\Z)", r"The new client is NOT named\..*?(?:their details\.|\Z)",
    r"\[(?:rewrite|cut|slot|add proof)\b[^\]]*(?:\]|\Z)"))
_FROM_HERE = re.compile(
    r"\s*(?:Strict rules:|Earlier in this chat|Apply this ONLY to|Apply this to the ad the member|\\?\(Write this for my high-ticket business|SAVED BUSINESS INFO|\[Attached |"
    r"Rewrite it as a completely fresh, fully custom version for my business|Rebuild it step by step on the programme['\u2019]s method|Label every rate['\u2019]s denominator|"
    r"Review the following measured figures|Method layer:|Enrichment layer:|Real in-app numbers for the last|This report is for the client ).*", re.S)
_PRIVATE = re.compile(r"\boperator brain \S+ job \S+|\b(?:ads_library|ref_sales_line)\b|/api/[^\s)]+|(?:[A-Z][\w&' -]{2,40}\s*)?\u00b7\s*reference\s+\d+|\[?\bS\d{1,2}\]?\s*\u00b7")
_OWNER_ASKED = re.compile(r"The owner asked:\s*")
_REPORT_RULE = re.compile(r"^(?:Weekly|Client) performance report\. Use ONLY .*", re.S)


def display_request(text, title=""):
    """The member's own words from a saved request, else the piece's title, else "Build"."""
    t = str(text or "")
    if _OWNER_ASKED.search(t): t = _OWNER_ASKED.split(t)[-1]
    t = _EVIDENCE.sub(" ", t)
    for rx in _PARTS: t = rx.sub(" ", t)
    t = _FROM_HERE.sub("", t)
    t = _REPORT_RULE.sub("", t)
    t = re.sub(r"\s+", " ", _PRIVATE.sub(" ", t)).strip(" \t\n;|")
    if re.search(r"\w", t): return t
    t = re.sub(r"\s+", " ", str(title or "")).strip()
    return display_request(t) if t else "Build"


def asked_for(turn_text, request, answered=False):
    """The words to save for a chat build: the message itself, or the original ask when the message only answered a question or said yes."""
    own = str(turn_text or "").strip()
    if answered or len(own.split()) <= 3: own = display_request(request, own)
    return display_request(own, request)[:2000]


# ---- coaching notes in Memory ----
_LABEL = re.compile(r"(?:[A-Z][\w&'/ -]{2,60}?\s*)?\u00b7\s*reference\s+\d+|\[?\bS\d{1,2}(?:\s*[-\u2013,]\s*S?\d{1,2})*\]?\s*\u00b7?|\[[A-Z]{1,2}\d+\]")
_DANGLING = re.compile(r"(?i)\b(?:and|or|but|the|a|an|to|of|for|with|then|your|our|because|so|is|are|most similar guidance|guidance)$")


# v7 item 7: words the screen puts above a draft (web/src/lib/scrub.ts offlineStatus and the badges), never something the coach said
_STATUS = re.compile(r"(?i)(?:\b(?:draft|built-in (?:version|template)|quick reply|saved ai output)\b[^.!?\n;]{0,40}?(?:\bno (?:ai|credits)\b[^.!?\n;)]{0,30}\)?|\bshown again\b)|\bdraft without ai\b|\bbuilt-in (?:version|template)\b(?=\s*(?:[.:\u00b7(]|$))|"
                     r"^\W*written with ai\b[^.!?\n;]{0,40}|\bsearch-only answer\b|\bno credits used\b)[ \t]*[.\u00b7:;]?")


def no_status(text):
    return re.sub(r"^[\s.;:\u00b7,_*-]+(?=\w)", "", re.sub(r"[ \t]{2,}", " ", _STATUS.sub(" ", str(text or "")))).strip()


def gist(text, limit=220):
    """The first whole sentence of a coaching reply that stands on its own, or ''. Never a fragment, a heading or a source label."""
    from . import coverage
    lines = [ln for ln in str(text or "").splitlines() if not re.match(r"\s*(?:#|\||---|```)", ln)]
    for line in lines:
        line = re.sub(r"[*`_>]+", "", re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", line)).strip()
        if _LABEL.search(line): line = _LABEL.sub("\u0000", line)
        line = coverage.strip(no_status(line))
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"\u201c'\u00a3$\u20ac\d])", line):
            s = re.sub(r"\s+", " ", s).strip()
            if "\u0000" in s or len(s.split()) < 4 or len(re.findall(r"[^\W\d_]{2,}", s)) < 4 or len(s) > limit or not re.search(r"[.!?][\"\u201d')]?$", s): continue
            if not re.match(r"[A-Z\"\u201c'\u00a3$\u20ac\d]", s) or re.search(r"[:;]\s*[.!?]?$|:;", s) or _DANGLING.search(s.rstrip(".!?\"\u201d')")): continue
            return s
    return ""


_NOTE = re.compile(r"^(Coaching \([^)]*\): you asked \".*?\")\.?\s*(?:Gist:\s*(.*))?$", re.S)


def coaching_note(text):
    """A coaching note as shown: rows saved before v5 lose source labels and cut-off fragments when read."""
    m = _NOTE.match(str(text or "").strip())
    if not m: return re.sub(r"[\s:;,]+$", "", re.sub(r"\s+", " ", _LABEL.sub(" ", no_status(text)))).strip()
    g = gist(m[2] or "")
    return m[1] + "." + (f" Gist: {g}" if g else "")
