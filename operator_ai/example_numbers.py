"""B8: a new member has no numbers yet. "Right now: 15% reply, 5 calls a week, 40% show, 25% close" is made up, however useful it is as a
worked example. A figure put forward as where the member stands today, that they never gave, is shown as an example to replace.

Targets, benchmarks, advice and anything the member did give are left alone. No model."""
import re

STAGE = r"(?:repl(?:y|ies)|response|open|click|opt[- ]?in|book(?:ing|ed|s)?|show(?:[- ]?up|ed|ing|s)?|clos(?:e|ed|ing|es)|conver(?:t|sion|ting)|calls?|leads?|sales|clients?|no[- ]shows?)"
RATE = re.compile(rf"(?P<n>\d+(?:\.\d+)?\s?%)[^.\n|;,]{{0,30}}?\b{STAGE}\b|\b{STAGE}(?:\s+rate)?\W{{1,6}}(?:(?:is|at|of|about|around)\s+)?(?P<n2>\d+(?:\.\d+)?\s?%)", re.I)
COUNT = re.compile(r"(?P<n>\d[\d,]*)\s+(?:booked\s+|sales\s+)?(?:calls?|leads?|sales|clients?|dms?|messages)\b", re.I)
NOW = re.compile(r"^(?P<lead>[\s>*_#-]*)(?:your\s+|the\s+)?(?:(?:current\s+|starting\s+)?(?P<base>baseline|starting\s+(?:point|numbers))|right\s+now|currently|at\s+the\s+moment|where\s+you\s+are(?:\s+(?:now|today))?|"
                 r"current\s+(?:numbers|state|rates|stats|funnel)|(?:the\s+|your\s+)?numbers\s+(?:today|now))(?:\s+(?:numbers|today|is|are|looks?\s+like(?:\s+this)?))?\s*\**\s*[:,-]\s*\**\s*", re.I)
CELL = re.compile(r"^\W*(?:you\s+)?(?:now|current(?:ly)?(?:\s+\w+)?|today|baseline|where\s+you\s+are(?:\s+now)?|your\s+numbers?(?:\s+now)?|right\s+now)\W*$", re.I)
BULLET = re.compile(rf"^(?P<mark>\s*(?:[-*•]|\d{{1,2}}[.)])\s+)(?P<bold>\**)(?P<label>[A-Za-z][\w /&'-]{{1,34}})(?P<rest>\**\s*:\s*\**\s*~?\d[^\n]*)$")
AIM = re.compile(r"\b(?:targets?|goals?|aim|benchmarks?|good|healthy|typical|usual|industry|examples?|assum\w*|should|need|hit|get\s+to|reach)\b", re.I)
SAY = "Example numbers to replace with yours: "


def metric_row(line):
    b = BULLET.match(line.rstrip("\n"))
    return b if b and re.search(rf"\b{STAGE}\b", b["label"], re.I) else None


def _made_up(text, backs):
    return any(not backs(m["n"] or m.groupdict().get("n2")) for rx in (RATE, COUNT) for m in rx.finditer(text))


def _made_up_rate(text, backs): return any(not backs(m["n"] or m["n2"]) for m in RATE.finditer(text))


def _table(rows, backs):
    """The "Now" column of a table whose figures the member never gave gets a heading that says so."""
    def cut(r): return r.strip().strip("|").split("|")
    head, was = cut(rows[0]), cut(rows[0])
    for i, cell in enumerate(head):
        if not CELL.match(cell.strip()): continue
        col = [c[i].strip() for c in map(cut, rows[2:]) if len(c) > i]
        if any(re.search(r"\d", c) and not backs(re.search(r"[$£€]?\d[\d,.]*\s?%?", c)[0].rstrip(".,")) for c in col): head[i] = " Example (put yours in) "
    return rows if head == was else ["|" + "|".join(head) + "|"] + rows[1:]


def label(text, backs, reported=False):
    """The reply with made-up "where you are now" figures shown as examples. The same text when there are none.
    `reported`: a tool read the member's own data this turn, so a wrong line in a plain list is the ledger's to remove, not an example."""
    if not text or not re.search(r"\d", text): return text
    lines, out, i, above, header = text.split("\n"), [], 0, "", False   # above: the last line of prose before a list; header: it said "right now:"
    while i < len(lines):
        s = lines[i]
        if s.lstrip().startswith("|") and i + 2 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|?\s*$", lines[i + 1]):
            j = next((k for k in range(i, len(lines)) if not lines[k].lstrip().startswith("|")), len(lines))
            out += _table(lines[i:j], backs); i = j; continue
        if metric_row(s):
            j = next((k for k in range(i, len(lines)) if not metric_row(lines[k])), len(lines))
            theirs = header or (j - i > 1 and not reported)
            for b in map(metric_row, lines[i:j]):
                made = theirs and not AIM.search(above) and not AIM.search(b[0]) and _made_up(f"{b['label']} {b['rest'].replace('*', '')}", backs)
                out.append(f"{b['mark']}{b['bold']}Example {b['label'][0].lower() + b['label'][1:]}{b['rest']}" if made else b[0])
            i = j; continue
        now = NOW.match(s)
        if now and not AIM.search(s) and (_made_up if now["base"] else _made_up_rate)(s[now.end():], backs): s = now["lead"] + SAY + s[now.end():]
        if s.strip(): above, header = s, bool(now and not lines[i][now.end():].strip())
        out.append(s); i += 1
    return "\n".join(out)
