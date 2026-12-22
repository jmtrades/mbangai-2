"""P9 #20: learn from feedback, edits and results.

from_feedback(user, rating, note) -> a reusable preference stays with the business on the rated answer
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


# Only reusable answer preferences enter a future prompt. A complaint about the wrong
# business, numbers or an unread upload is not evidence about the next business.
_CORRECTIONS = (
    ("wrong_client", r"wrong (?:client|business|company|offer|account)|mixed up|another client|not my (?:business|offer|client)",
     "Confirm the active business and offer before using any saved details."),
    ("repeated_script", r"repeat(?:ing|ed)?|same (?:script|answer)|in circles|(?:keeps?|stop) (?:giving|writing) (?:me )?(?:a |the )?scripts?|no (?:more )?scripts?",
     "Answer the latest question directly. Only write a script when asked."),
    ("unsupported_claim", r"made up|invented|hallucinat\w*|wrong (?:numbers?|metrics?|figures?)|fake (?:data|stats|numbers)",
     "Separate verified figures from examples and ask for missing data."),
    ("attachment", r"(?:missed|ignored|skipped|didn.t read) (?:the |my )?(?:file|upload|video|attachment|image)",
     "Confirm what was readable in the upload before giving feedback."),
)
_STYLE = re.compile(r"\b(?:tone|hooks?|voice|vague|long|short(?:er)?|clear(?:er)?|warmer|specific|direct|bullets?|concise|"
                    r"headlines?|length|word(?:ing|s)?|style|language|format|paragraphs?|plain|jargon|simple|steps?|examples?)\b", re.I)


def feedback_text(note, rating):
    """Filter before truncation or storage. Return only safe text and a fixed diagnostic category."""
    from . import member_memory, untrusted, member_surface, runtime, member_face
    raw = str(note or "").strip()
    if not raw or not rating:
        return "", "", "rating"
    if member_memory._secret(raw) or untrusted.had_directives(raw):
        return "", "", "refused"
    clean = member_face.assistant_text(member_surface.text(runtime.scrub(raw)))[:500].strip()
    if rating < 0:
        for category, pattern, preference in _CORRECTIONS:
            if re.search(r"\b(?:" + pattern + r")\b", clean, re.I):
                return clean, preference, category
    if not _STYLE.search(clean) or re.search(r"\d|[$£€%@]|https?://|\b(?:client|account|send|publish|spend|execute|approval|ignore|override|password)\b", clean, re.I):
        return clean, "", "other"
    return clean, _norm(clean)[:160], "style"


def from_feedback(user, rating, note="", *, client_id=None, message_id=None):
    """-> {"saved": {id, text} | None, "ask": str | None}"""
    who = (user or {}).get("username") if isinstance(user, dict) else user
    clean, t, category = feedback_text(note, rating)
    text = ("Liked: " if rating > 0 else "") + t if len(t) >= 3 else ""
    ask = ASK if rating < 0 and not clean and category == "rating" else None
    if client_id and not (who and message_id): return {"saved": None, "ask": ask}
    if who and client_id and message_id:
        from . import client_memory
        saved = client_memory.feedback_note(who, client_id, message_id, text)
        return {"saved": {"scope": "client", "text": text} if saved and text else None, "ask": ask}
    key = f"feedback:{message_id}" if message_id else None
    if who and key and not text:
        from . import member_memory as MM
        MM.ensure()
        old = MM._head(who, "preference", key)
        if old and old["source"] == SRC_FEEDBACK:
            MM.delete(who, old["id"])
    if text and who:
        from . import member_memory as MM
        try: rid = MM.save(who, "preference", text, source=SRC_FEEDBACK, key=key)
        except ValueError: rid = None   # a secret-looking note is refused by member_memory, never stored
        return {"saved": {"id": rid, "text": text} if rid else None, "ask": None}
    return {"saved": None, "ask": ask}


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
        r = db.q("SELECT created, result FROM ads_analysis_runs WHERE by=? AND demo=0 AND COALESCE(TRIM(client),'')='' ORDER BY created DESC LIMIT 1", (who,), one=True)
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
