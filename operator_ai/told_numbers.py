"""v6 P2-9: the money in a reply is the money the member gave us.

- A price typed as A$6,000 stays A$6,000, never "$6,000".
- "could save you around $2,000 a year" with no such figure from the member loses the figure: nobody measured it.
- A result from an earlier client ("$85 CPL") never appears in a script for a new one."""
import re

_AMT = r"(?:US\$|AU?\$|CA?\$|NZ\$|[$£€])\s?\d[\d,]*(?:\.\d+)?(?:\s?[kK]\b)?"
_TYPED = re.compile(r"(?<![A-Za-z])(US\$|AU?\$|CA?\$|NZ\$)\s?(\d[\d,]*(?:\.\d+)?)", re.I)
_PER = r"(?:\s*(?:(?:a|an|per|each|every)\s+(?:year|month|week|quarter|day)|/\s?(?:yr|year|mo|month|week)|annually|yearly|monthly))?"
_SAVE = re.compile(r"\b((?:could|can|will|would|may|might|to|likely)\s+(?:\w+\s+)?save\s+(?:(?:you|them|your|their|homeowners|families|people|clients|customers|owners|households|businesses)\s+(?:(?:family|household|business|home|clients?|customers?|team)\s+)?)?)"
                   r"(?:(?:around|about|roughly|up to|over|at least|as much as|an average of|an estimated|between|approximately)\s+)?(" + _AMT + r")(?:\s*(?:-|\u2013|to|and)\s*(" + _AMT + r"))?" + _PER, re.I)
_METRIC = r"(?:cpl|cpa|cpm|cpc|cac|roas|cost\s+per\s+\w+|show[- ]?up?\s+rate|show\s+rate|close\s+rate|booking\s+rate|click[- ]through\s+rate|ctr)"
_FIG = re.compile(r"(?:" + _AMT + r"|\d+(?:\.\d+)?\s?[x%])", re.I)
_NEW = re.compile(r"\b(?:new|another|different|second|other|next)\s+(?:\w+\s+){0,3}?(?:client|customer|business|company|account|offer)\b", re.I)


def _digits(s): return re.sub(r"[^\d.]", "", s).rstrip(".")
def _numbers(text): return {_digits(m) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}


def _metric_figures(text):
    """{'85', ...}: the figures a message gives for an ad or sales measure ("cpl is $85", "a 4.5x ROAS")."""
    out = set()
    for m in _FIG.finditer(text or ""):
        near = text[max(0, m.start() - 26):m.end() + 26]
        if re.search(r"\b" + _METRIC + r"\b", near, re.I): out.add(_digits(m.group(0)))
    return out


def new_client(ask, earlier):
    """This message is about a different business than the one before it."""
    if _NEW.search(ask or ""): return True
    from . import workers
    now = workers.currency_typed(ask or ""); was = next((c for c in (workers.currency_typed(t) for t in reversed(earlier or [])) if c), "")
    return bool(now and was and now != was)


_SPOKEN = re.compile(r"\b(one|two|three|four|five|six|seven|eight|nine) (twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?: (one|two|three|four|five|six|seven|eight|nine))?\b", re.I)


def spoken_prices(text, evidence):
    units = "zero one two three four five six seven eight nine".split()
    tens = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
    def price(m):
        amount = (100 * units.index(m[1].lower()) + 10 * tens.index(m[2].lower())
                  + units.index((m[3] or "zero").lower()))
        return m[0] if str(amount) in _numbers(evidence) or m[0].lower() in evidence.lower() else "the listed price"
    return _SPOKEN.sub(price, text)


def fix(text, ask="", earlier=(), known="", quoting=False):
    """text with the member's own symbol on their own prices, no made-up saving and no other client's result.
    known: other facts the member gave us (profile). quoting: the reply reads a page or a file, so its figures are that source's."""
    if not isinstance(text, str) or not text: return text
    if not quoting: text = spoken_prices(text, str(ask) + " " + str(known) + " " + str(earlier))
    if not re.search(r"\d", text): return text
    said = [str(ask or "")] + [str(t) for t in reversed(list(earlier or []))]
    sym = {}
    for t in said:   # newest first: the last symbol they typed for an amount wins
        for s, n in _TYPED.findall(t): sym.setdefault(_digits(n), {"AU$": "A$", "CA$": "C$"}.get(s.upper(), s.upper()))
        for n in re.findall(r"(?<![A-Za-z$])\$\s?(\d[\d,]*(?:\.\d+)?)", t): sym.setdefault(_digits(n), "$")
    for n, s in sym.items():
        if s == "$": continue
        text = re.sub(r"(?<![A-Za-z$])\$(\s?)(\d[\d,]*(?:\.\d+)?)", lambda m, s=s, n=n: s + m[2] if _digits(m[2]) == n else m[0], text)
    if quoting: return text
    told = _numbers(" ".join(said) + " " + (known or ""))
    text = _SAVE.sub(lambda m: m[0] if _digits(m[2]) in told else re.sub(r"\b(?:your|their)\s*$", lambda k: "you " if k[0].lower().startswith("your") else "them ", m[1]).rstrip() + " money", text)
    if earlier and new_client(ask, earlier):
        old = set().union(*(_metric_figures(t) for t in earlier)) - _numbers(ask)
        if old:
            has = lambda s: bool(_metric_figures(s) & old)
            out = []
            for line in text.split("\n"):
                if not has(line): out.append(line); continue
                keep = [s for s in re.split(r"(?<=[.!?])\s+", line) if not has(s)]
                if keep and re.search(r"[A-Za-z]{3}", " ".join(keep)): out.append(" ".join(keep))
            text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return text
