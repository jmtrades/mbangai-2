"""Audit of 596beae5, item 18: coach currency and [S#] markers.

Currency. Coaching answers showed the course's dollar figures bare ("$5k–$50k+", "$25-50 per ad set") in a GBP workspace, where a
bare "$" amount reads as the member's own number. usd_label(): in a workspace whose currency is not USD,
  - an amount the member typed themselves (same number in their own message or saved profile) is THEIR figure: it takes the
    workspace's symbol (a relabel of their own number, never a conversion);
  - every other "$" amount is the course's: it is written "USD 25-50" and the answer says once that these are the course's own
    figures in US dollars, not the member's numbers. Nothing is converted: no rate is invented.

Markers. Every coach answer that shows a sources card carries at least one inline [S#] marker that points at a cited source.
ensure_markers(): when the writer left them out (or the orphan-line clean-up removed them), coach.mark_claims puts each ref on the
sentence its cited passage states; when no sentence is supported by any cited passage, no claim is cited, so the sources card is not
shown (a marker is never invented). The guarantee applies only to coach answers with a sources card: app-state answers carry none."""
import re

_NUM = r"\d[\d,]*(?:\.\d+)?"
_UNIT = r"(?:\s?(?i:k|m|bn|b|million|billion|thousand|grand)\b)?"   # A5: "$427K" is one amount; a small-letters-only unit left "USD 427 (...)K"
_AMT = r"\$\s?" + _NUM + _UNIT + r"\+?"
# "$5k–$50k+", "$25-50", "$1,000 to $3,000", "$97"
USD_AMOUNT = re.compile(r"(?<![A-Za-z$])" + _AMT + r"(?:\s?(?:-|–|—|to)\s?\$?\s?" + _NUM + _UNIT + r"\+?)?")
NOTE = "_Amounts written in USD are the course's own figures in US dollars, not your numbers; nothing here has been converted._"
_FIRST = " (the course's figure, in US dollars)"
EXAMPLE = " (an illustrative example)"   # A5: what a member reads instead. No disclaimer, and never "the course's" (their own surface rewrote it to "the approach own figures")
REF = re.compile(r"\[((?:[SE]\d+)(?:\s*[,;]\s*[SE]\d+)*)\]")
COACH_TOOLS = ("coach", "quick_answer")


def _digits(s):
    """'5k' -> '5000', '1,000' -> '1000', '25' -> '25' (the first number of an amount, normalised)."""
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s?(k|m|bn|b|million|billion|thousand|grand)?\b", s or "", re.I)
    if not m: return ""
    try: v = float(m.group(1).replace(",", ""))
    except ValueError: return ""
    v *= {"k": 1e3, "thousand": 1e3, "grand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "b": 1e9, "billion": 1e9}.get((m.group(2) or "").lower(), 1)
    return str(int(v)) if v == int(v) else str(v)


def own_numbers(member_text):
    """Money amounts the member wrote themselves (any currency symbol, or a number next to a money word)."""
    out = set()
    for m in re.finditer(r"[£$€]\s?(" + _NUM + _UNIT + r")|\b(" + _NUM + r"\s?k?)\s?(?:gbp|usd|eur|pounds?|dollars?|quid|euros?|a\s+day|per\s+day|/\s?day|a\s+month|per\s+month)\b", member_text or "", re.I):
        d = _digits(m.group(1) or m.group(2))
        if d: out.add(d)
    return out


def usd_label(text, code="GBP", member_text="", member=False):
    """-> text with no bare '$' figure in a non-USD workspace. `code`: the workspace currency (ISO)."""
    if not isinstance(text, str) or "$" not in text or str(code or "").upper() == "USD": return text
    from . import workers
    sym = workers.SYMBOL.get(str(code or "GBP").upper(), "£")
    own = own_numbers(member_text)
    st = {"course": 0}
    def _f(m):
        s = m.group(0)
        if _digits(s) in own: return s.replace("$", sym)          # the member's own figure, in the workspace's currency
        if re.search(r"(?i)\b(?:your|you're|you are|you charge|you sell|you want|you make|my|our)\s+(?:\w+\s+){0,2}$", text[max(0, m.start() - 40):m.start()]):
            return s.replace("$", sym)   # t936u: "your $3k offer" is the member's figure, never "the course's"
        st["course"] += 1
        body = re.sub(r"\$\s?", "", s)
        return "USD " + body + ((EXAMPLE if member else _FIRST) if st["course"] == 1 else "")
    out = USD_AMOUNT.sub(_f, text)
    if member: return out
    if st["course"] and NOTE not in out: out = out.rstrip() + "\n\n" + NOTE
    return out


def workspace_currency(user, member_text=""):
    """The workspace's currency: what the member typed or saved, else the product default (GBP)."""
    try:
        from . import member_context
        u = user.get("username") if isinstance(user, dict) else user
        cur = member_context.account_currency(u, member_text) if u else ""
    except Exception: cur = ""
    return cur or "GBP"


def _for_member(user):
    from . import member_face
    return member_face.for_member(user)


def refs_in(text):
    return {x.strip() for m in REF.finditer(text or "") for x in re.split(r"[,;]", m.group(1)) if x.strip()}


def ensure_markers(ans, cites):
    """(answer, citations) such that a non-empty citation list always has at least one of its refs inline in the answer."""
    cites = [c for c in (cites or []) if isinstance(c, dict)]
    if not cites or not ans: return ans, cites
    have = {str(c.get("ref")) for c in cites if c.get("ref")}
    if refs_in(ans) & have: return ans, cites
    try:
        from .agents import coach
        marked = coach.mark_claims(REF.sub("", ans) if refs_in(ans) else ans, cites)
    except Exception: marked = ans
    if refs_in(marked) & have: return marked, cites
    return ans, []                                                    # no claim is cited: no sources card


def before_say(turn, ans, cites, user=None):
    """agent.t_coach, just before the answer is shown: currency labels, then the marker guarantee."""
    try:
        mt = (getattr(turn, "user_text", "") or "")
        ans = usd_label(ans, workspace_currency(user or getattr(turn, "user", None), mt), _member_text(turn), _for_member(user or getattr(turn, "user", None)))
    except Exception: pass
    try: ans, cites = ensure_markers(ans, cites)
    except Exception: pass
    return ans, cites


def _member_text(turn):
    """The member's own words in this chat (their message, earlier messages) plus their saved price."""
    bits = [getattr(turn, "user_text", "") or ""]
    try:
        from . import db
        from . import member_context
        if member_context.FOR_CLIENT.get():
            bits.extend(member_context.THREAD_SAID.get())
        else:
            bits += [r["text"] or "" for r in db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 12", (turn.tid,))]
    except Exception: pass
    try:
        from . import member_context
        u = getattr(turn, "user", None); u = u.get("username") if isinstance(u, dict) else u
        p = member_context.profile(u) or {}
        bits += [str(p.get(k) or "") for k in ("price", "offer", "budget", "ad_budget", "goal")]
        for k in ("price", "budget", "ad_budget", "offer", "goal", "revenue", "business"):   # t936u: a saved figure is the member's own even without a symbol ("3000", "3k")
            bits += ["$" + m.group(0) for m in re.finditer(r"\d[\d,]*(?:\.\d+)?\s?k?\b", str(p.get(k) or ""), re.I)]
    except Exception: pass
    try:   # t936u: figures in what the member told us before (long-term memory) are theirs too ("my offer is 3k")
        from . import member_memory
        u = getattr(turn, "user", None); u = u.get("username") if isinstance(u, dict) else u
        from .client_memory import active_facts
        scoped = active_facts(u)
        if scoped is not None: return "\n".join([*bits, *scoped.values()])
        for r in (member_memory.list_(u, limit=80) if u else []):
            t = str(r.get("text") or "")
            bits.append(t); bits += ["$" + m.group(0) for m in re.finditer(r"\d[\d,]*(?:\.\d+)?\s?k\b|\d{3,}(?:,\d{3})*", t, re.I)]
    except Exception: pass
    return "\n".join(bits)


def is_coach_turn(turn):
    tools = set((getattr(turn, "__dict__", {}).get("_step_tools") or {}).values())
    return bool(tools) and tools <= set(COACH_TOOLS)


def finish(turn, text):
    """Turn.finish backstop for every coach path (the quick answer streams its text; the coach says it): the same two rules on the final
    text. A sources card whose answer ended with no marker is taken off the turn."""
    if not is_coach_turn(turn): return text
    try: text = usd_label(text, workspace_currency(getattr(turn, "user", None), getattr(turn, "user_text", "") or ""), _member_text(turn), _for_member(getattr(turn, "user", None)))
    except Exception: pass
    try:
        evs = getattr(turn, "events", None) or []
        if any(e.get("t") == "card" and e.get("kind") == "sources" for e in evs) and not refs_in(text):
            turn.events[:] = [e for e in evs if not (e.get("t") == "card" and e.get("kind") == "sources")]
    except Exception: pass
    return text
