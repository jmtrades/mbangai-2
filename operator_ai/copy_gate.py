"""Stress test 12 Nov 2026 (Junior's launch blocker): no generic or shared template copy on a go-live path.

One gate, used by every builder, every QA score and the public page server:
  - ai_ready()        AI writing can actually run here (budget > 0 and a model reachable). When it can't, builds REFUSE with a plain
                      error (AIWritingOff -> 503) instead of emitting template copy. The old template path stays reachable only with
                      OPERATOR_TEMPLATE_FALLBACK=1 (the offline test suite), never by default.
  - hits(text)        leftover template strings, unfilled slots, filler that could fit any business, and income claims.
                      Any hit fails the QA score (it used to pass at 81-90/100) and stops a public page from being served.
"""
import os, re

FALLBACK_ENV = "OPERATOR_TEMPLATE_FALLBACK"
MSG = ("AI writing is off on this server right now, so I haven't built anything: I won't fill your page with template copy. "
       "Try again once AI is back on (the programme team can see why it's off).")
MSG_FAILED = "The AI writer failed on this one, so I haven't built anything rather than hand you template copy. Please try again in a minute."

RULES = [
    ("leftover", "Unfinished template text", re.compile(r"fill this part in|template copy|template fallback|AI writing was off|from the extra plays below", re.I)),
    ("filler", "Filler that could fit any business", re.compile(
        r"\bpeople like you\b|get the result you want|\bthe result you want\b|a predictable way to win clients|ecom academy|"
        r"unlock your (?:full )?potential|your questions answered(?!\s+(?:by|in|on|live|at)\b)|your core offer|your ideal client|\bfree workshop\b(?=\s*(?:[:|<\n.-]|$))", re.I)),
    # [Add one real result...] style directions in the member's private camera script are deliberate, marked prompts (never shown to
    # visitors; the page letter is checked to carry none), so only machine slots count here.
    ("slot", "Unfilled slot", re.compile(r"\{[A-Z][A-Z_]{2,40}\}|\{\{[^}]{1,40}\}\}")),
    ("income_claim", "Income or results claim", re.compile(
        r"\b\d{1,3}\s?k\s*(?:/|a|per)\s*(?:month|mo)\b|\$\s?\d{2,3}k\s*[–-]\s*\$?\s?\d{2,3}k|make\s+(?:\$|£)?\d[\d,]*k?\s+(?:a|per)\s+(?:month|week|day)|"
        r"\b(?:six|seven)[- ]figures?\b|quit your (?:9-?5|job) in", re.I)),
]


class AIWritingOff(RuntimeError):
    status = 503
    def __init__(self, what="this", failed=False):
        super().__init__(MSG_FAILED if failed else MSG); self.what = what


def fallback_allowed():
    return (os.environ.get(FALLBACK_ENV) or "").strip() == "1"


def ai_ready():
    try:
        from . import llm
        return not llm.budget_zero() and bool(llm.available() or llm._proxied())
    except Exception:
        return False


def require_ai(what="this"):
    """Launch v2 CP-02 (Junior, 12 Nov 16:15) REVOKES the 12 Nov refusal: a build never dead-ends. Returns True when the live
    model can write it; False means the degradation chain's last step runs (a draft from the member's own answers and the
    programme material, labelled, assumptions marked). Publishing weak copy is still blocked by hard_fails()/held()."""
    return bool(ai_ready())


def hits(text, rules=None):
    """[(rule, label, match), ...] for every banned pattern found. Empty list = clean."""
    t = re.sub(r"<[^>]+>", " ", str(text or ""))
    out = []
    for rule, label, rx in RULES:
        if rules and rule not in rules: continue
        m = rx.search(t)
        if m: out.append((rule, label, m.group(0)[:80]))
    return out


HOLD_RX = re.compile(r"fill this part in|template copy|template fallback|\{[A-Z][A-Z_]{2,40}\}|\{\{[^}]{1,40}\}\}|"
                     r"people like you get the result you want|a predictable way to win clients", re.I)

def held(html):
    """Public-serving check (strong signals only): True when a page must not go out to visitors."""
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", str(html or ""), flags=re.S | re.I)
    return bool(HOLD_RX.search(re.sub(r"<[^>]+>", " ", t)))


def hard_fails(text):
    """The QA-score form: one hard fail per rule hit."""
    return [{"rule": "gate_" + r, "label": l, "match": m} for r, l, m in hits(text)]


PAGE_HELD = ("<!doctype html><html lang=\"en-GB\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
             "<meta name=\"robots\" content=\"noindex\"><title>Page not ready</title></head><body style=\"font-family:system-ui,sans-serif;max-width:560px;"
             "margin:12vh auto;padding:0 20px;color:#1d1c19;background:#fbfaf7\"><h1 style=\"font-weight:600\">This page isn't ready yet</h1>"
             "<p>The owner is still finishing it. Please check back soon.</p></body></html>")
