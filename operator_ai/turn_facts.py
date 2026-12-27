"""CORRECTIONS C-11 (NEW-50): facts the member types in THIS message win over the saved profile.

Live: "I sell 1:1 coaching at £300 a month. How should I price a group offer to scale?" -> "That slots neatly between your 1:1 at
£3000..." (the profile's price), no price given, and a dangling "Check them against yours._". Now:
  prompt_line(text)      -> a line for the answer prompt: the price they typed, marked as winning over the profile;
  clean(seg, text, prof) -> one streamed segment with the profile's stale price swapped for the typed one and orphan "_" removed;
  price_tail(text, ans)  -> when a pricing question's answer gave no amount, one closing line with a range worked from their own price.
Nothing here calls a model."""
import re

_SYM = {"£": "GBP", "$": "USD", "€": "EUR"}
_OWN = re.compile(r"\b(?:i|we)\s+(?:sell|charge|offer|run|price|bill)\b|\bmy\s+(?:price|rate|fee|1[:-]1|one[- ]to[- ]one|coaching|programme|program|offer)\b"
                  r"|\b(?:i'm|i am|we're|we are)\s+charging\b", re.I)
_AMT = re.compile(r"(?P<sym>[£$€])\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<k>k\b)?(?:\s*(?:a|per|/|each)\s*(?P<per>month|mo|week|session|hour|year))?", re.I)
PRICING_Q = re.compile(r"\bhow (?:should|do|would|can) (?:i|we) price\b|\bwhat (?:should|do|would) (?:i|we) charge\b|\bhow much (?:should|do|would|can) "
                       r"(?:i|we) charge\b|\bwhat (?:price|to charge)\b|\bpric(?:e|ing) (?:for |of )?(?:a |my |the )?(?:group|new|offer|programme|program)\b"
                       r"|\bhow (?:should|do) (?:i|we) (?:set|structure) (?:the |my )?pric", re.I)
_GROUP = re.compile(r"\bgroup\b|\bcohort\b|\bcommunity\b|\bmembership\b|\bone[- ]to[- ]many\b", re.I)
_MONEY = re.compile(r"[£$€]\s?\d")
_ORPHAN = re.compile(r"(?<=[.!?:)\]])_+(?=\s|$)|^\s*_+\s*$|(?<=\s)_(?=\s)", re.M)


_EARNED = re.compile(r"\b(?:earn\w*|ma[dk]e|makes|making|guarantee\w*|revenue|income|turnover|profit\w*|generat\w+|worth|sav(?:e|ed|ing)|bank\w*|budget|spend\w*|spent)\b[^.;,\n]{0,25}$", re.I)


def own_price(text):
    """-> {"amount": 300.0, "symbol": "£", "per": "month"} when this message states the member's own price; else None."""
    t = text or ""
    m0 = _OWN.search(t)
    if not m0: return None
    m = next((x for x in _AMT.finditer(t, max(0, m0.start() - 40)) if not _EARNED.search(t[max(0, x.start() - 60):x.start()])), None)
    if not m: return None   # 15 Dec: "we sell X to people who made £120k last year, £180": the £120k is their client's income, not the price
    n = float(m.group("n").replace(",", "")) * (1000 if m.group("k") else 1)
    per = (m.group("per") or "").lower(); per = "month" if per == "mo" else per
    return {"amount": n, "symbol": m.group("sym"), "per": per, "code": _SYM.get(m.group("sym"), "")}


def _fmt(sym, n):
    return f"{sym}{int(round(n)):,}" if abs(n - round(n)) < 1e-9 else f"{sym}{n:,.2f}"


def prompt_line(text):
    """The answer-prompt line for facts typed in this message ('' when none)."""
    p = own_price(text)
    if not p: return ""
    per = f" a {p['per']}" if p["per"] else ""
    line = (f"THIS MESSAGE (wins over the saved profile for this answer): the member's own price is {_fmt(p['symbol'], p['amount'])}{per}. "
            "Use that figure; never the profile's price.")
    if PRICING_Q.search(text or ""): line += f" They asked about pricing: end with a recommended price or range in {p['symbol']}."
    return line


def _num_variants(n):
    i = int(round(n))
    return {f"{i:,}", str(i)} if abs(n - i) < 1e-9 else {f"{n:,.2f}", f"{n:.2f}"}


_OPENER = re.compile(r"(?<![\w_])_(?=[^\s_])")
_CLOSER = re.compile(r"(?<=[^\s_])_(?![\w_])")


def _italic_open(shown):
    """True when the paragraph on screen has an italic note that is not closed yet ("_The figures here are examples. ")."""
    para = re.split(r"\n[ \t]*\n", shown or "")[-1]
    return len(_OPENER.findall(para)) > len(_CLOSER.findall(para))


def _no_orphans(seg, before):
    """Orphan "_" gone; the mark that closes a note stays, also when its first half was shown in an earlier piece."""
    return _ORPHAN.sub(lambda m: m[0] if len(m[0].strip()) == 1 and m.start() and not seg[m.start() - 1].isspace() and _italic_open((before or "") + seg[:m.start()]) else "", seg)


def clean(seg, text="", profile=None, before=""):
    """One streamed/said segment: the profile's price swapped for the typed one (when this message states its own), orphan '_' gone."""
    if not seg or not isinstance(seg, str): return seg
    out = _no_orphans(seg, before)
    p = own_price(text)
    if p and profile:
        raw = str((profile or {}).get("price") or "")
        mm = re.search(r"\d[\d,]*(?:\.\d+)?", raw)
        if mm:
            try: old = float(mm.group(0).replace(",", "")) * (1000 if re.search(r"\d\s*k\b", raw, re.I) else 1)
            except ValueError: old = None
            if old and abs(old - p["amount"]) > 1e-9:
                for v in sorted(_num_variants(old), key=len, reverse=True):
                    out = re.sub(r"([£$€])\s?" + re.escape(v) + r"(?![\d,.]*\d)", lambda m: _fmt(p["symbol"], p["amount"]), out)
    return out


def price_tail(text, answer):
    """A pricing question answered without any amount -> one closing line worked from the member's own price; else ''."""
    if not PRICING_Q.search(text or "") or _MONEY.search(answer or ""): return ""
    p = own_price(text)
    if not p: return ""
    s, n = p["symbol"], p["amount"]; per = f" a {p['per']}" if p["per"] else ""
    if _GROUP.search(text or ""):
        lo, hi = n * 0.25, n * 0.5
        return (f"A starting point: {_fmt(s, lo)} to {_fmt(s, hi)}{per} per person for the group (a quarter to half of your {_fmt(s, n)} 1:1), "
                "then raise it as results come in.")
    lo, hi = n * 1.1, n * 1.3
    return f"A starting point: test {_fmt(s, lo)} to {_fmt(s, hi)}{per}, up from your {_fmt(s, n)}, and keep the one that still converts."
