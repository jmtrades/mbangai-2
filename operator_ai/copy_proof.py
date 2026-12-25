"""Item 6: a result claimed in copy with nothing behind it ("the plan consistently gets them 20lbs lighter", "gets them results") goes as a whole
claim. The offer in the member's own words ("helps busy dads lose 20lbs") is not proof, and real proof they typed or saved stays."""
import re

from contextvars import ContextVar

from . import claim_clean

OFFER = ContextVar("copy_proof_own_offer", default=frozenset())   # the result named in the member's own offer this turn: {"20lbs"}
_AIM = re.compile(r"\b(?:help(?:s|ed|ing)?|(?:want|need|look|try|aim)(?:s|ed|ing)?\s+to|trying\s+to)\b[^.!?\n]{0,50}$", re.I)
_LOSE = re.compile(r"\b(?:los(?:e|es|ing)|drop(?:s|ping)?|shed(?:s|ding)?|burn(?:s|ing)?)\s+(\d+(?:\.\d+)?\s?(?:lbs?|pounds|kgs?|kilos?|stone|inches))\b", re.I)


def _unit(x): return re.sub(r"\s|s$", "", x.lower())


def start(*said):
    """Remember the offer the member stated in their own words ("helps busy dads lose 20lbs"), so it can be written back to them."""
    t = "\n".join(x for x in said if x)
    OFFER.set(frozenset(_unit(m[1]) for m in _LOSE.finditer(t) if _AIM.search(t[:m.start()])))


def own_offer(s, a, b):
    """s[a:b] is the member's own stated offer, said as who it is for ("I help dads lose 20lbs"): not a promise and not proof."""
    if not OFFER.get(): return False
    m = _LOSE.search(s, a)
    return bool(m and m.start() <= b and _unit(m[1]) in OFFER.get() and _AIM.search(s[:m.start()]) and not re.match(r"\s*,?\s*(?:in|within|by|every|each|guaranteed)\b", s[m.end():], re.I))

_PEOPLE = r"(?:clients?|dads?|mums?|moms?|parents|guys|men|women|members|people|customers|students|coaches|owners|founders)"
_WHO = rf"(?:them|him|her|(?:(?:my|our|the|these|those|busy)\s+)(?:[\w-]+\s+){{0,2}}?{_PEOPLE}|{_PEOPLE})"
_MEASURE = r"\d[\d,.]*(?:\s?-\s?\d+)?\s?(?:lbs?|pounds?|kgs?|kilos?|stone|inches|cm|%)(?!\w)"
_SURE = r"(?:(?:consistently|reliably|always|routinely|regularly|predictably)\s+)"
_GETS = r"(?:gets?|getting|got|gives?|leaves?|makes?|delivers?)"
_REST = r"(?:\s+(?:lighter|leaner|down|off|stronger|fitter|gone|each\s+time|every\s+(?:time|week|month)|in\s+(?:just\s+)?\w+\s+(?:days|weeks|months)|on\s+average))*"
MEASURED = re.compile(rf"\b{_SURE}?{_GETS}\s+{_WHO}\s+(?:[\w-]+\s+){{0,3}}?{_MEASURE}{_REST}", re.I)
RESULTS = re.compile(rf"\b{_SURE}?{_GETS}\s+{_WHO}\s+(?:(?:real|fast|great|amazing|big|serious|lasting)\s+)*results\b{_REST}|\b{_SURE}{_GETS}\s+(?:(?:real|fast|great|lasting)\s+)*results\b{_REST}", re.I)
_REAL = re.compile(rf"\b(?:{_PEOPLE}|they)\b[^.!?\n]*\b(?:lost|dropped|got|gets?|are|average[ds]?|shed|went)\b", re.I)
_NOT = re.compile(r"\b(?:never|don['’]?t|do\s+not|avoid|without|no|not|cannot|can['’]?t|if|instead\s+of|remove|cut)\b[^.!?\n]*$", re.I)


def _backed(claim, known):
    if not _REAL.search(known): return False
    n = re.findall(_MEASURE, claim, re.I)
    return any(_REAL.search(s) and all(re.sub(r"\s", "", x).lower() in re.sub(r"\s", "", s).lower() for x in n) for s in re.split(r"(?<=[.!?\n])\s*", known))


def _without(s, rx, known):
    m = rx.search(s)
    if not m or s.rstrip(" \"'”’*_").endswith("?") or _NOT.search(s[:m.start()]) or _backed(m[0], known): return s
    before, after = s[:m.start()], s[m.end():]
    joined = re.search(r"\s*,?\s*\b(?:that|which|who|and|and\s+it|so\s+it|because\s+it)(?:['’]ll|\s+will|\s+can)?\s*$", before, re.I)
    if joined and claim_clean._VERB.search(before[:joined.start()]):
        left = before[:joined.start()].rstrip(" ,") + (after if re.match(r"\s*(?:[.!?,;]|and\b)", after) else re.search(r"[.!?]*\s*$", after)[0] or ".")
        left = re.sub(r",\s*(?=[.!?])", "", left)
        if claim_clean.whole(left, s): return left
    return ""


def drop(text, asked="", profile=None):
    if not text or not (MEASURED.search(text) or RESULTS.search(text)): return text
    from .turn_evidence import _COPY_ASK
    known = (asked or "") + "\n" + "\n".join(str(v) for v in (profile or {}).values() if isinstance(v, (str, list, tuple)))
    rules = (MEASURED, RESULTS) if _COPY_ASK.search((asked or "")[:1500]) else (MEASURED,)   # "a quick win gets them results" is advice when no copy was asked for
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence
        if fence or line.lstrip().startswith("|") or not any(rx.search(line) for rx in rules): out.append(line); continue
        lead = claim_clean._LEAD.match(line)[0]; body = line[len(lead):]
        label = re.match(r"\s*(?:DM|Hook|Email|Message|Line|Ad)\s*#?\d{1,2}\s*[:.–-]\s*", body, re.I)
        if label: lead += label[0]; body = body[label.end():]
        keep = []
        for s in claim_clean._SENT.split(body):
            for rx in rules: s = _without(s, rx, known) if s else s
            if s.strip(): keep.append(s)
        if keep: out.append(lead + " ".join(keep) + (re.search(r"\s*$", line)[0] if not re.search(r"\s$", keep[-1]) else ""))
    return "\n".join(out)
