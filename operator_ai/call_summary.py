"""Live 300 (b03ed11a) #58 / #104: "summarise this call" returned the raw lines plus a keyword list. A call summary says what happened:
the situation, what they want, what they've tried, the offer, the objections, the decisions and the next steps.

Two writers, same sections:
- the model writes it from the transcript only (every figure it uses must be in the transcript, or the answer is thrown away);
- with the model off, or when that check fails, the same sections are filled from the transcript's own sentences, each one attributed.
Nothing is scored and nothing is added. Each section is one line ("**Objections:** ...") so the label never gets separated from it."""
import re

SYS = ("You summarise a sales or client call for the person who ran it. Use ONLY what is in the transcript: never add a fact, figure, name, "
       "date or piece of advice that is not in it, and copy every figure exactly as it was said. Write exactly these seven lines, in this order, "
       "each starting with its bold label and then plain short sentences on the same line:\n"
       "**In short:** two or three sentences: who spoke, the situation, and how the call ended.\n"
       "**What they want:** the goal the other person stated.\n"
       "**What they've tried:** what they said they have tried and how it went.\n"
       "**Offer discussed:** the offer, price and terms exactly as said, or 'None discussed.'\n"
       "**Objections:** each objection raised and how it was answered, or 'Not answered on the call.' If none: 'None raised.'\n"
       "**Decisions:** what was decided, or 'No decision was made on the call.'\n"
       "**Next steps:** who does what and by when, or 'None agreed.'\n"
       "No score, no critique, no coaching, no keyword list, no headings, no sign-off. match the requested language (UK spelling for English). Under 200 words.")

LABELS = ("In short", "What they want", "What they've tried", "Offer discussed", "Objections", "Decisions", "Next steps")
_NUM = re.compile(r"\d[\d,.]*")
_PRICE = re.compile(r"[£$€]\s?\d[\d,]*(?:\.\d+)?\s?k?\b|\b\d[\d,]*\s?(?:k|grand|pounds|dollars|quid)\b", re.I)
_GOAL = re.compile(r"\b(?:goal|ideally|aim(?:ing)?|target|hoping|would\s+love|want(?:\s+to)?|need\s+to\s+get|double|triple|grow\s+to|by\s+(?:summer|christmas|the\s+end))\b", re.I)
_TRIED = re.compile(r"\b(?:tried|tested|hired|ran|running|burnt|burned|spent|wasted|boosted|used\s+an?)\b", re.I)
_STATE = re.compile(r"\b(?:stuck|dried\s+up|slow|struggl\w+|busy|plateau\w*|flat|referrals?|at\s+the\s+moment|right\s+now|currently|around\s+\d|about\s+\d|mostly)\b", re.I)
_OBJ = re.compile(r"\b(?:that'?s\s+a\s+lot|a\s+lot\s+(?:of\s+money|right\s+now)|too\s+(?:much|expensive|pricey)|can'?t\s+afford|not\s+sure|need\s+to\s+think|think\s+about\s+it|think\s+it\s+over|"
                  r"(?:talk|speak)\s+to\s+my\s+(?:wife|husband|partner|business\s+partner|team|accountant)|send\s+me\s+(?:some\s+|more\s+)?(?:info|information|details)|not\s+right\s+now|"
                  r"maybe\s+later|bad\s+timing|don'?t\s+have\s+the\s+(?:money|time|budget|cash)|been\s+burn(?:t|ed)|sounds\s+expensive|is\s+there\s+a\s+(?:discount|cheaper))\b", re.I)
_NEXT = re.compile(r"\b(?:i'?ll|i\s+will|we'?ll|we\s+will|let'?s|follow\s+up|send\s+you|book(?:ed)?\s+(?:in|a|another)|call\s+you|speak\s+(?:on|next|again)|get\s+back\s+to)\b", re.I)
_OFFER = re.compile(r"\b(?:programme|program|package|offer|coaching|retainer|we\s+(?:build|do|help|run|set\s+up)|it'?s\s+[£$€])\b", re.I)
_SOCIAL = re.compile(r"^(?:hey|hi|hello|thanks|thank\s+you|cheers|bye|speak\s+soon|no\s+worries|sounds\s+good|ok(?:ay)?|great|perfect|got\s+it|fair)\b[^.!?]{0,40}[.!?]?$", re.I)


def _sents(msg):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\.{3,}", "…", msg or "")) if s.strip()]


def _turns(text):
    from . import parity_pack as PP
    return [(sp or "", m) for sp, m in PP._lines(text) if (m or "").strip()]


def _roles(turns):
    """(rep, other): the rep is 'Me' / 'Rep' / 'Coach' / 'Closer' when one is named, else whoever states the price, else whoever asks more."""
    names = []
    for sp, _ in turns:
        if sp and sp not in names: names.append(sp)
    if len(names) < 2: return (names[0] if names else ""), ""
    for n in names:
        if re.match(r"^(?:me|rep|coach|closer|setter|host|sales(?:\s*rep)?|agent|i)$", n.strip(), re.I): return n, next(x for x in names if x != n)
    for sp, m in turns:
        if _PRICE.search(m) and _OFFER.search(m): return sp, next(x for x in names if x != sp)
    q = {n: sum(m.count("?") for sp, m in turns if sp == n) for n in names}
    rep = max(names, key=lambda n: q[n])
    return rep, next(x for x in names if x != rep)


def _quote(sp, s):
    s = s.strip()
    return f"{sp} said \"{s}\"" if sp else f"\"{s}\""


def extractive(text):
    """The seven sections from the transcript's own sentences (model off, or the model's answer failed the figures check)."""
    T = _turns(text)
    rep, other = _roles(T)
    want, tried, state, offer, objs, nexts = [], [], [], [], [], []
    asked = ""   # the rep's last question: the answer to "what have you tried?" is what they tried, whatever words it uses
    for i, (sp, m) in enumerate(T):
        mine = (sp == rep) if rep else False
        if mine:
            qs = [s for s in _sents(m) if s.endswith("?")]
            asked = qs[-1].lower() if qs else ""
        for s in _sents(m):
            if s.endswith("?") or _SOCIAL.match(s):
                if not (_NEXT.search(s) and not s.endswith("?")): continue
            if not mine and not _OBJ.search(s) and re.search(r"\b(?:tried|done so far|doing (?:now|currently|at the moment)|working with)\b", asked): tried.append(s); continue
            if not mine and not _OBJ.search(s) and re.search(r"\b(?:goal|where do you want|want to be|looking to|hoping|aiming)\b", asked): want.append(s); continue
            if not mine and _OBJ.search(s):
                reply = next((x for sp2, m2 in T[i + 1:i + 2] if sp2 == rep for x in _sents(m2) if not x.endswith("?")), "")
                objs.append(_quote(sp, s) + (f"; {rep} answered \"{reply}\"" if reply and not _SOCIAL.match(reply) and not _NEXT.search(reply) else "; not answered on the call"))
            elif mine and _PRICE.search(s) and _OFFER.search(s): offer.append(s)
            elif _NEXT.search(s) and (mine or re.search(r"\b(?:i'?ll|i\s+will)\b", s, re.I)): nexts.append(f"{sp or 'Someone'}: \"{s}\"")
            elif not mine and _TRIED.search(s): tried.append(s)
            elif not mine and _GOAL.search(s): want.append(s)
            elif not mine and _STATE.search(s): state.append(s)
    who = f"{rep} spoke with {other}." if rep and other else "A call between two people."
    end = ("It ended with an objection that was left open and no decision." if objs and not any("answered \"" in o for o in objs) else
           "It ended without a decision." if not nexts else "It ended with a next step and no decision.")
    short = " ".join([who] + ([_quote(other, state[0])] if state else []) + [end])
    def join(xs, none): return " ".join(x if x.endswith((".", "!", "?", "\"")) else x + "." for x in xs[:4]) if xs else none
    rows = [("In short", short),
            ("What they want", join([_quote(other, s) for s in want], "Not stated on the call.")),
            ("What they've tried", join([_quote(other, s) for s in tried], "Not stated on the call.")),
            ("Offer discussed", join([_quote(rep, s) for s in offer], "None discussed.")),
            ("Objections", join(objs, "None raised.")),
            ("Decisions", "No decision was made on the call."),
            ("Next steps", join(nexts, "None agreed."))]
    return rows


def _valid(out, text):
    """The model's summary is used only when it has every label and no figure that is not in the transcript."""
    if not out or any(f"**{l}:**" not in out for l in LABELS): return False
    have = set(_NUM.findall(text))
    have |= {h.rstrip(".,") for h in have} | {h.replace(",", "") for h in have}
    for n in _NUM.findall(out):
        n = n.rstrip(".,")
        if n and n not in have and n.replace(",", "") not in have: return False
    return True


def markdown(text, r=None):
    """The call summary as member copy. `r` is parity_pack.digest()'s result (its decisions and action items are kept when it found any)."""
    rows = None
    partial = len(text or "") > 60000
    if partial:
        text = text[:30000] + "\n[Middle omitted]\n" + text[-30000:]
    try:
        from . import llm, config, untrusted
        if llm.available():
            got = llm.chat(SYS, "TRANSCRIPT:\n" + untrusted.fence(text or "", "call"), temperature=0.1, max_tokens=420, model=config.FAST_MODEL)
            out = (got[0] if isinstance(got, tuple) else got) or ""
            out = "\n".join(l.strip() for l in str(out).strip().splitlines() if l.strip())
            if _valid(out, text or ""):
                rows = [(l, re.search(r"\*\*" + re.escape(l) + r":\*\*\s*(.*)", out).group(1).strip()) for l in LABELS]
    except Exception:
        rows = None
    if not rows:
        rows = extractive(text)
        if r:
            if r.get("decisions"): rows[5] = ("Decisions", " ".join(d["what"].rstrip(".") + "." for d in r["decisions"][:4]))
            if r.get("actions") and rows[6][1] == "None agreed.":
                rows[6] = ("Next steps", " ".join(f"{a['owner']}: {a['task'].rstrip('.')}" + (f" (by {a['due']})" if a.get("due") else "") + "." for a in r["actions"][:5]))
    n = (r or {}).get("messages")
    head = "Here's the summary of that call" + (f" ({n} lines)" if n else "") + ". It is built only from what was said; nothing is added and nothing is scored."
    if partial:
        head = "Partial summary. I reviewed only the first and last 30,000 characters. The middle may contain other decisions or next steps."
        rows = [(label, "Check the full call to confirm." if label in {"Decisions", "Next steps"} and
                 re.match(r"(?:no |none |not )", value, re.I) else value) for label, value in rows]
    return head + "\n\n" + "\n\n".join(f"**{l}:** {v}" for l, v in rows) + "\n"
