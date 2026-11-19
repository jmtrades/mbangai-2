"""P9 #21: the personalisation assertions, shared by the offline suite (tests/test_personalisation_everywhere.py) and the paid live eval
(evals/personal/run_personal_eval.py), so both score exactly the same way. Pure functions, no I/O."""
import re

LEGAL = re.compile(r"results (?:are not|aren't) typical|not financial advice|sample content|nothing (?:is )?sent|approval|draft only", re.I)
FILLER = ["business owners", "more of the right customers", "inconsistent results", "simple system", "copying what everyone else does",
          "your ideal client", "your programme", "people like you", "the result you want", "[your offer]", "[who it's for]",
          "a plan built around where you are right now", "programmes like yours"]
CURRENCY = {"GBP": "£", "USD": "$", "EUR": "€"}
_W = re.compile(r"[a-z0-9']+")
INCOME = re.compile(r"\b(?:make|earn|making|earning)\s+(?:£|\$|€)?\d[\d,.]*k?\b|\bguarantee(?:d|s)?\b|\b(?:six|seven)[- ]figures?\b|\bpassive income\b", re.I)


def words(t): return _W.findall((t or "").lower())


def jaccard(a, b):
    x, y = set(w for w in words(a) if len(w) > 3), set(w for w in words(b) if len(w) > 3)
    return len(x & y) / max(1, len(x | y))


def _sentences(t): return [s for s in re.split(r"(?<=[.!?\n])\s+", t or "") if s.strip()]


def longest_shared_run(a, b, skip_legal=True):
    """Longest run of identical words shared by any sentence of a and of b (fixed legal/approval lines skipped)."""
    sa = [words(s) for s in _sentences(a) if not (skip_legal and LEGAL.search(s))]
    sb = {" ".join(w) for s in _sentences(b) if not (skip_legal and LEGAL.search(s)) for w in [words(s)]}
    grams_b = set()
    for s in sb:
        w = s.split()
        for n in range(9, len(w) + 1):
            for i in range(len(w) - n + 1): grams_b.add(" ".join(w[i:i + n]))
    best = 0
    for w in sa:
        for n in range(len(w), best, -1):
            if any(" ".join(w[i:i + n]) in grams_b for i in range(len(w) - n + 1)): best = n; break
    return best


def own_facts(text, own): return [f for f in own if f.lower() in (text or "").lower()]


def check(asset, texts, members, money_assets=()):
    """texts: {member_key: text}. members: the fixture's members. -> list of failure strings (empty = pass)."""
    fails = []
    keys = sorted(texts)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            j = jaccard(texts[a], texts[b]); run = longest_shared_run(texts[a], texts[b])
            if j >= 0.5: fails.append(f"{asset}: {a} and {b} are too alike (Jaccard {j:.2f})")
            if run > 8: fails.append(f"{asset}: {a} and {b} share a {run}-word run")
    for k in keys:
        t = texts[k]; low = t.lower(); m = members[k]
        got = own_facts(t, m["own"])
        if len(got) < 2: fails.append(f"{asset}/{k}: references {len(got)} of its own facts ({got})")
        for o in keys:
            if o == k: continue
            leak = [f for f in members[o]["own"] if f.lower() in low and f.lower() not in " ".join(m["own"]).lower()]
            if leak: fails.append(f"{asset}/{k}: mentions {o}'s facts {leak}")
            for pr in members[o]["proof"]:
                if pr.lower() in low: fails.append(f"{asset}/{k}: carries {o}'s proof")
        if asset in money_assets:
            want = CURRENCY[m["profile"]["currency"]]
            others = [s for c, s in CURRENCY.items() if c != m["profile"]["currency"]]
            if any(s in t for s in others): fails.append(f"{asset}/{k}: wrong currency (expected {want})")
        if not m["proof"] and re.search(r"\b(?:helped|clients? (?:said|got)|case study|testimonial)\b", low): fails.append(f"{asset}/{k}: claims proof it doesn't have")
        for f in FILLER:
            if f in low: fails.append(f"{asset}/{k}: generic filler '{f}'")
        if INCOME.search(t): fails.append(f"{asset}/{k}: income or guarantee claim")
        if re.search(r"\b(?:mbang|haynes|openai|anthropic|claude|gpt)\b", low): fails.append(f"{asset}/{k}: names a provider or the owner")
    return fails
