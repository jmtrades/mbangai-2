"""v5 decision 1: the one brand / name rule.

The member-facing brand is exactly "MBang AI" (also "MBang AI's"). Forbidden in anything a member reads: "MBang" as a person, the
Bank-for-Bang misspelling, MGO, Megalodon, the outside people and course brands, and AI model / vendor names. Owner-only routes are
exempt from vendor names, never from people names. The patterns live in brand_rule.json so the web build checks
(web/scripts/check.mjs, door-assets.mjs) and scripts/gate_names.py read the same rule."""
import json, re
from pathlib import Path

_RULE = json.loads((Path(__file__).parent / "brand_rule.json").read_text(encoding="utf-8"))
BRAND = _RULE["brand"]
OWNER_EXEMPT = set(_RULE["owner_exempt_kinds"])
RULES = [(r["kind"], re.compile(r["pattern"], re.I if "i" in r["flags"] else 0)) for r in _RULE["rules"]]
PERSON = re.compile(_RULE["person"], re.I)
MISSPELT_BRAND = re.compile(r"\bM-?Bank(\s+AI\b)", re.I)
# t996u (Junior, 8 Dec 2026): the owner/legal operator credit on the public pages and landing footer names both operators. Only this
# exact credit is ignored by the name check; "Junior" anywhere else still fails.
OPERATOR_CREDIT = re.compile(r"(?:MBang AI is operated by|\bthe operator of MBang AI,) Junior Martin and Ramsey Elkhatib\b")
def _mask_operator_credit(t):
    return OPERATOR_CREDIT.sub(lambda m: " " * len(m.group(0)), t)


def violations(text, owner=False):
    """Every forbidden name in `text`, in order: [{kind, match, start}]. owner=True skips the vendor kinds only."""
    t = text if isinstance(text, str) else ""
    if not t: return []
    t = _mask_operator_credit(t)
    out, seen = [], []
    for kind, rx in RULES:
        if owner and kind in OWNER_EXEMPT: continue
        for m in rx.finditer(t):
            if any(a < m.end() and m.start() < b for a, b in seen): continue      # one hit per stretch of text ("Jeremy AI", "gpt-4")
            seen.append((m.start(), m.end()))
            out.append({"kind": kind, "match": m.group(0), "start": m.start()})
    return sorted(out, key=lambda v: v["start"])


def ok(text, owner=False):
    return not violations(text, owner=owner)


def fix_brand(text):
    """The misspelt product name becomes the product name (the Bank-for-Bang misspelling followed by "AI"); nothing else changes."""
    return MISSPELT_BRAND.sub(lambda m: "MBang" + m.group(1), text or "")


_PROGRAMME_LABEL = re.compile(r"\bM[\s-]?Bang(?:'s|’s)?\s+programme\b", re.I)
_SRC_FILE = re.compile(r"\b(?:refs/)?(?:mbang_)?kajabi/", re.I)
_PLATFORM_SOP = re.compile(r"\(\s*Kajabi Resources\s*\)", re.I)
_PLATFORM = re.compile(r"\bKajabi\s+", re.I)


def member_text(s):
    """One string as a non-owner reads it: the programme owner's name comes off the citation label ("Programme, <lesson>"), the
    course platform's name comes off lesson / SOP titles and source file folders. The brand "MBang AI" is untouched."""
    if not isinstance(s, str) or not s: return s
    from . import attribution
    s = _SRC_FILE.sub("programme/", s)
    s = _PROGRAMME_LABEL.sub("Programme", attribution.text_net(s))
    return _PLATFORM.sub("", _PLATFORM_SOP.sub("(SOP)", s))


def member_obj(o):
    """member_text over every string value of a JSON-able value (keys untouched)."""
    if isinstance(o, str): return member_text(o)
    if isinstance(o, dict): return {k: member_obj(v) for k, v in o.items()}
    if isinstance(o, list): return [member_obj(v) for v in o]
    return o
