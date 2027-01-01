"""Stress test 12 Nov 2026 (Junior's launch blocker): no generic or shared template copy on a go-live path.

One gate, used by every builder, every QA score and the public page server:
  - ai_ready()        AI writing can actually run here (budget > 0 and a model reachable). When it can't, builds REFUSE with a plain
                      error (AIWritingOff -> 503) instead of emitting template copy. The old template path stays reachable only with
                      OPERATOR_TEMPLATE_FALLBACK=1 (the offline test suite), never by default.
  - hits(text)        leftover template strings, unfilled slots, filler that could fit any business, and income claims.
                      Any hit fails the QA score (it used to pass at 81-90/100) and stops a public page from being served.
"""
import os, re

from . import guardrails

FALLBACK_ENV = "OPERATOR_TEMPLATE_FALLBACK"
MSG = ("AI writing is off on this server right now, so I haven't built anything: I won't fill your page with generic copy. "
       "Try again once AI is back on (the workspace owner can see why it's off).")
MSG_FAILED = "The AI writer failed on this one, so I haven't built anything rather than hand you a generic draft. Please try again in a minute."

RULES = [
    ("prefill", "Replace field labels and unfinished wording", re.compile(
        r"(?<!the )(?<!your )(?<!our )(?<!this )(?<!their )\b(?:(?:target )?audience|offer)\s*:\s+|\ba\s+8(?:\b|0|8)|\bwe help demo\s", re.I)),
    ("outcome", "Unsupported outcome", guardrails.PUBLISH_OUTCOME),
    ("internal", "Internal reference", re.compile(
        r"\b(?:chat\s?gpt|gpt|claude|grok|openai|anthropic|higgsfield|kling|ffmpeg|go\s*high\s*level|sops?|"
        r"(?:Jeremy )?Haynes|(?:course|programme) (?:lesson|module|library)|(?:lesson|module) \d+|lines? \d+\s*[-–—]\s*\d+|"
        r"built-in template|ai writer is paused|no sources cited|at \d{1,2}:\d\d:\d\d)\b|\(\d+:\d+[-–—]\d+:\d+\)", re.I)),
    ("placeholder", "Unfilled detail", re.compile(
        r"\[(?:your (?:story here|client['’]s real story)[^\]\n]*|(?:your |the )?(?:[\w'’]+ ){0,3}(?:name|link|testimonial|case study|proof placeholder|offer)|a result you can prove)\](?!\()", re.I)),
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


def hits(text, rules=None, *, brand=""):
    """[(rule, label, match), ...] for every banned pattern found. Empty list = clean."""
    t = re.sub(r"(?i)<((?:your |business |booking |clinic |company |calendar |first )+(?:name|link))>", r"[\1]", str(text or ""))
    t = re.sub(r"<[^>]+>|https?://\S+|/(?:s|api)/\S+", " ", t)
    out = []
    for rule, label, rx in RULES:
        if rules and rule not in rules: continue
        candidate = re.sub(r"(?i)\becom academy\b", "", t) if str(brand).strip().casefold() == "ecom academy" else t
        if rule == "income_claim":
            candidate = re.sub(
                r"\b(?:for\s+)?(?:agencies|businesses|founders|coaches|companies|stores|teams|owners)\s+(?:already\s+)?(?:doing|making|earning|at|generating|billing)\s+"
                r"[$£€]\d+k\s*[–-]\s*[$£€]?\d+k(?:\s*(?:/|a |per )\s*(?:month|mo))?\b", "", t, flags=re.I)
        m = rx.search(candidate)
        if m: out.append((rule, label, m.group(0)[:80]))
    return out


HOLD_RX = re.compile(r"fill this part in|template copy|template fallback|\{[A-Z][A-Z_]{2,40}\}|\{\{[^}]{1,40}\}\}|"
                     r"people like you get the result you want|a predictable way to win clients", re.I)

def held(html):
    """Public-serving check (strong signals only): True when a page must not go out to visitors."""
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", str(html or ""), flags=re.S | re.I)
    return bool(HOLD_RX.search(re.sub(r"<[^>]+>", " ", t)))


def hard_fails(text, *, brand=""):
    """The QA-score form: one hard fail per rule hit."""
    return [{"rule": "gate_" + r, "label": l, "match": m} for r, l, m in hits(text, brand=brand)]


PAGE_HELD = ("<!doctype html><html lang=\"en-GB\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
             "<meta name=\"robots\" content=\"noindex\"><title>Page not ready</title></head><body style=\"font-family:system-ui,sans-serif;max-width:560px;"
             "margin:12vh auto;padding:0 20px;color:#1d1c19;background:#fbfaf7\"><h1 style=\"font-weight:600\">This page isn't ready yet</h1>"
             "<p>The owner is still finishing it. Please check back soon.</p></body></html>")


# F-145 (c), fix lane 15 Nov 2026: a delivered hook or headline must read as a complete line. Sweep 2 shipped "here's the exact
# system to without burning out" (a word dropped by the writer). broken_line() catches the dropped-word shapes: an infinitive or
# article followed straight by a preposition/conjunction/punctuation, or a line that ends on one of those words.
_BROKEN = re.compile(
    r"\bto\s+(?:without|with|for|of|by|from|into|than|and|or|but|the\s+(?:and|or|of|to)\b)\b|"
    r"\b(?:the|an|your|my|our|their)\s+(?:the|a|an|your|and|or|but|to|of|for|with|without|from|by|than)\b(?!-)|"
    r"\b(?:to|the|a|an|your|of|for|with|without|and|or|from|into|by|than)\s*[,;:]|"
    r"\b(?:to|the|a|an|your|of|for|with|without|and|or|from|into|by|than|my|our|their)\s*[.!]*\s*$", re.I)   # a question may end on a preposition ("What are you waiting for?")
_OK = re.compile(r"\bfrom a to z\b|\bdown to a\s", re.I)


def broken_line(text):
    """True when a short ad line (hook, headline, sub) has a dropped word or ends mid-phrase."""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text or ""))).strip()
    if not t: return False
    return bool(_BROKEN.search(_OK.sub(" ", t)))


# ---- F-155: ad copy quality gate (grammar, the brief's own terms, AI-sounding words) ----
_STOP = set("""a an and or the of for to in on at by with from your you their them they our this that these those who what how
into over under than then just very more most less only also about every each any all some can will would should could
is are was were be been being have has had do does did get gets got make makes help helps ready want wants need needs one two three
people business businesses owner owners program programme course offer system method plan""".split())


def brief_terms(text):
    """Distinct content words (4+ letters, not filler) from a brief field such as the offer or the audience."""
    words = re.findall(r"[a-z\u00e0-\u00ff£$\d][a-z\u00e0-\u00ff'\d£$k]+", str(text or "").lower())
    out = []
    for w in words:
        w = w.strip("'")
        if (len(w) >= 4 or re.match(r"[£$]?\d", w)) and w not in _STOP and w not in out: out.append(w)
    return out[:12]


def _has_term(text, terms):
    t = str(text or "").lower()
    return any(re.search(r"(?<![a-z])" + re.escape(re.sub(r"(?:es|s)$", "", w) if len(w) > 4 else w), t) for w in terms)


def ad_problems(ad, offer="", audience=""):
    """Plain problems with one finished ad, empty when it passes. Checked before any ad is shown (F-155): a hook or headline with a
    dropped word, AI-sounding words, and copy that never mentions the brief's audience or its offer/outcome."""
    from .rubrics import AI_WORDS
    ad = ad if isinstance(ad, dict) else {}
    hook, head, body = str(ad.get("hook") or ""), str(ad.get("headline") or ""), str(ad.get("primary_text") or "")
    out = []
    for name, line in (("hook", hook), ("headline", head)):
        if broken_line(line): out.append(f"The {name} has a missing word: '{line[:90]}'")
    blob = " ".join((hook, head, body, str(ad.get("description") or "")))
    aiw = sorted({w for w in AI_WORDS if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", blob.lower())})
    if aiw: out.append("AI-sounding words: " + ", ".join(aiw))
    ot, at = brief_terms(offer), brief_terms(audience)
    if at and not _has_term(blob, at): out.append(f"Never names who it's for ({str(audience)[:60]})")
    if ot and not _has_term(blob, ot): out.append(f"Never mentions the offer or its result ({str(offer)[:60]})")
    if (ot or at) and hook and not _has_term(hook + " " + head, ot + at): out.append(f"The hook is generic: it doesn't use the brief's words ('{hook[:90]}')")
    return out
