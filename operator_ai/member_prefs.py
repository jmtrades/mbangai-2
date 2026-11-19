"""P9 #20: learn from feedback, edits and results.

from_feedback(user, rating, note) -> a thumbs up/down WITH a note becomes a member-memory 'preference' row in the member's own words
                                     (they see it in Memory and can delete it; deleting it removes the effect, because member_context reads
                                     the live rows). A down-vote with no note returns the one optional question "What should change?".
candidate(instruction, before, after) -> a short preference suggestion from an edit the member asked for (or made). Never saved here:
                                     accept() saves it, and only the member's one-tap consent calls that.
last_results(user)                -> the last result per asset type, each figure with its source (their own ad check, their check-in).
Nothing here calls a model or leaves the workspace."""
import json
import re

ASK = "What should change?"
SRC_FEEDBACK, SRC_EDIT = "your feedback", "an edit you approved"
_FILLER = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)", re.I)
_WORD = re.compile(r"[A-Za-z']+")


def _norm(note):
    t = re.sub(r"\s+", " ", str(note or "")).strip().strip(".")
    t = _FILLER.sub("", t)
    return (t[:1].upper() + t[1:]) if t else ""


def from_feedback(user, rating, note=""):
    """-> {"saved": {id, text} | None, "ask": str | None}"""
    who = (user or {}).get("username") if isinstance(user, dict) else user
    t = _norm(note)
    if rating and t and len(t) >= 3 and who:
        from . import member_memory as MM
        text = ("Liked: " if rating > 0 else "") + t
        try: rid = MM.save(who, "preference", text, source=SRC_FEEDBACK)
        except ValueError: rid = None   # a secret-looking note is refused by member_memory, never stored
        return {"saved": {"id": rid, "text": text} if rid else None, "ask": None}
    return {"saved": None, "ask": ASK if rating < 0 and not t else None}


def _words(t): return len(_WORD.findall(t or ""))


def candidate(instruction="", before="", after=""):
    """A short, plain preference from an edit: the member's own instruction first; else what changed in length or wording."""
    t = _norm(instruction)
    if t and 3 <= len(t) <= 160 and not re.search(r"\b(?:this|that|it)\s+(?:one|bit|part)\b", t, re.I): return t
    if before and after:
        b, a = _words(before), _words(after)
        if b >= 40 and a <= b * 0.7: return f"Prefers shorter drafts (cut from about {b} to {a} words)"
        if a >= 40 and a >= b * 1.4: return f"Prefers fuller drafts (grew from about {b} to {a} words)"
        gone = sorted({w.lower() for w in _WORD.findall(before) if len(w) > 5} - {w.lower() for w in _WORD.findall(after)})
        if 1 <= len(gone) <= 3: return "Don't use: " + ", ".join(f"'{w}'" for w in gone)
    return None


def accept(user, text):
    """The member tapped 'Remember this': save the candidate as a preference row (theirs to delete in Memory)."""
    who = (user or {}).get("username") if isinstance(user, dict) else user
    t = _norm(text)
    if not who or len(t) < 3: raise ValueError("Nothing to remember.")
    from . import member_memory as MM
    rid = MM.save(who, "preference", t[:200], source=SRC_EDIT)
    return {"id": rid, "text": t[:200]}


def last_results(user):
    """The last result per asset type, each figure with its source. Only the member's own logged numbers; never a benchmark."""
    who = (user or {}).get("username") if isinstance(user, dict) else user
    out = []
    try:
        from . import db
        r = db.q("SELECT created, result FROM ads_analysis_runs WHERE by=? AND demo=0 ORDER BY created DESC LIMIT 1", (who,), one=True)
        if r:
            res = json.loads(r["result"] or "{}"); h = str(res.get("headline") or "").strip()
            if h:
                import datetime as dt
                out.append({"asset": "ads", "text": h[:220], "source": f"your ad check on {dt.datetime.fromtimestamp(r['created']).strftime('%d %b %Y')}"})
    except Exception: pass
    try:
        from . import member_journey as MJ
        rows = MJ.history(who, 1) if who else []
        if rows:
            w = rows[0]; bits = [f"{k} {w[k]}" for k in ("outreach", "conversations", "booked", "shown", "closed") if w.get(k) not in (None, "")]
            if bits: out.append({"asset": "outreach", "text": ", ".join(bits), "source": f"your check-in, week of {w['week']}"})
    except Exception: pass
    return out


def rank(prefs, purpose_rx=None, n=6):
    """Most relevant first: ones that mention this asset type, then the newest."""
    if not purpose_rx: return prefs[:n]
    hit = [p for p in prefs if re.search(purpose_rx, p["text"], re.I)]
    return (hit + [p for p in prefs if p not in hit])[:n]
