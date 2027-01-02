"""A6.1: whose figure is it? An agency member talks about their own business and about several clients in one chat. "We want to hit £427K with
this for Acme" is Acme's target. "This was for Acme, not me" and "no, our goal is 100k a month" are corrections.

A figure that belongs to someone else is written down with its owner (figure_owners). From then on it is left out of everything read for the
member's own business, or for another client: saved goals, the profile goal, earlier messages in the prompt, open cards, and the figures a reply
may state as theirs. It is still used when the work is for its owner. Only words the member typed get here. No model is called.

Only money and large figures are tracked (£427K, 100k, 12,000). "10 calls" for one client says nothing about 10 anywhere else."""
import json
import re
import time

from . import db

FIGURE = re.compile(r"(?<![\w.])(?:\d[\d,]*(?:\.\d+)?\s?[£$€]|[£$€]\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|bn|million|thousand|grand)\b)?|\d[\d,]*(?:\.\d+)?\s?(?:k|m|bn|million|thousand|grand)\b|\d{1,3}(?:,\d{3})+|\d{4,}(?!\s*(?:-|/)\d))", re.I)
_NAME = r"(?-i:[A-Z][\w&'’.-]*(?:\s+(?:[A-Z][\w&'’.-]*|&|and(?=\s+[A-Z])))*)"
# words after "for" that are a time, a place or a channel, never a business
_NOT_NAME = re.compile(r"^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Mon|Tue|Wed|Thu|Fri|Sat|Sun|Q[1-4]\b|Black Friday|Cyber|Christmas|Easter|Summer|Winter|Spring|Autumn|New Year|I\b|Me\b|My\b|Our\b|Us\b|The\b|This\b|That\b|A\b|"
                       r"Instagram|Facebook|Meta\b|Google|YouTube|TikTok|LinkedIn|Email|SMS|WhatsApp|UK\b|US\b|USA|EU\b|London|England|Britain|Europe|America|VSL|CRM|B2B|B2C|AI\b|Ads?\b|FY)", re.I)
_GOAL_VERB = r"(?:hit|reach|get to|make|do|grow to|scale to|target|goal|aim|turn over|revenue|bring in)"
_FOR = re.compile(rf"\b(?:for|with|at)\s+(?:my client\s+|our client\s+|the client\s+)?({_NAME})")
_POSS = re.compile(rf"\b({_NAME})['’]s\s+(?:\w+\s+){{0,2}}(?:goal|target|revenue|budget|price|offer|sales|turnover)\b|\b(?:goal|target|revenue|budget)\s+(?:for|of)\s+({_NAME})")
_CLIENTS = re.compile(r"\b(?:my|our|the|this|that|a)\s+(?:new\s+|other\s+|potential\s+)?(?:client|prospect|customer)['’]?s?\b", re.I)
_NOT_OURS = re.compile(r"\b(?:not|isn['’]?t|wasn['’]?t|aren['’]?t|never)\s+(?:actually\s+|really\s+)?(?:for\s+|about\s+)?(?:me|us|mine|ours|(?:my|our)\s+(?:own\s+)?(?:\w+\s+)?(?:goal|target|number|figure|revenue|price|offer|budget|business))\b", re.I)
_WAS_FOR = re.compile(rf"\b(?:that|this|it|those|these|the\s+[£$€]?\d[\d,.]*(?:\s?[kKmM]\b)?)(?:\s+(?:figure|number|goal|target|one))?\s*(?:['’]s|\s+(?:was|is|were|are))\s+(?:only\s+|just\s+)?(?:for|about)\s+(?:my client\s+|our client\s+)?({_NAME}|[a-z][\w&'’.-]*(?:\s+[a-z][\w&'’.-]*){{0,2}}?)(?=\s*(?:[,.;!]|$|\s(?:and\s+)?not\b))", re.I)
_OUR_GOAL = re.compile(r"\b(?:my|our)\s+(?:(?:own|personal|actual|real|main|\w+ly|\d+[- ]day)\s+){0,3}(?:goal|target)\s*(?:is|=|:|['’]s)\s*(?:actually\s+|to\s+(?:hit|reach|make|get to|do)\s+)?([^.?!\n;]{2,120})", re.I)
_PUSHBACK = re.compile(r"^\W*(?:no|nope|wrong|incorrect|actually|again|i said|i told you|as i said)\b|\bnot\b.{0,40}\b(?:me|us|mine|ours|our|my)\b", re.I)


def _init():
    db.x("CREATE TABLE IF NOT EXISTS figure_owners(id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, value REAL NOT NULL, raw TEXT, subject TEXT NOT NULL, name TEXT, thread_id TEXT, at REAL)")
    db.x("CREATE UNIQUE INDEX IF NOT EXISTS figure_owners_one ON figure_owners(username, value, subject)")


def _value(raw):
    m = re.match(r"[£$€]?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|bn|million|thousand|grand)?", str(raw).strip(), re.I)
    return float(m[1].replace(",", "")) * {"k": 1e3, "thousand": 1e3, "grand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9}.get((m[2] or "").lower(), 1) if m else None


def figures(text): return [(m[0].strip(), _value(m[0])) for m in FIGURE.finditer(text or "")]


def _client(user, text):
    try:
        from . import client_memory
        return client_memory.match_in_text(user, text)
    except Exception: return None


def owner(user, sentence):
    """None when the sentence is about the member's own business, else (subject, name): a saved client's id, or 'name:acme'."""
    s = re.sub(r"\s+", " ", sentence or "")
    c = _client(user, s) if user else None
    if c: return str(c["id"]), c["name"]
    for m in list(_POSS.finditer(s)) + list(_FOR.finditer(s)):
        n = next((g for g in m.groups() if g), "").strip(" .'’")
        if n and not _NOT_NAME.match(n): return "name:" + n.lower(), n
    if _CLIENTS.search(s): return "name:a client", "a client"
    return None


def _rows(user):
    if not user: return []
    try:
        _init(); return db.q("SELECT * FROM figure_owners WHERE username=?", (user,))
    except Exception:
        from . import guard_events
        guard_events.crashed("figure_owners"); return []


def _names_in(text, rows):
    low = (text or "").lower()
    return {r["subject"] for r in rows if r["name"] and r["name"] != "a client" and re.search(rf"(?<!\w){re.escape(r['name'].lower())}(?!\w)", low)}


def foreign(user, message="", client_id=None):
    """{value: name} of the figures that are not the current subject's: the picked client, else a client named in the message, else the member."""
    rows = _rows(user)
    if not rows: return {}
    mine = {str(client_id)} if client_id else _names_in(message, rows)
    if client_id:   # a figure given for "Acme" before Acme was saved as a client
        try:
            from . import client_memory
            n = (client_memory.get(user, client_id) or {}).get("name")
            if n: mine.add("name:" + n.lower())
        except Exception: pass
    keep = {r["value"] for r in rows if r["subject"] in mine}
    return {r["value"]: r["name"] or "someone else" for r in rows if r["value"] not in keep}


def holds(text, values):
    """Does the text state one of these figures?"""
    return bool(values) and any(v in values for _, v in figures(text))


def redact(text, values):
    """Earlier messages with another subject's figures taken out, so the model has nothing to repeat."""
    if not values or not text: return text
    return FIGURE.sub(lambda m: "[a figure for a different business]" if _value(m[0]) in values else m[0], text)


def _give(user, tid, figs, subject, name):
    for raw, v in figs:
        if v is None: continue
        db.x("INSERT OR REPLACE INTO figure_owners(username,value,raw,subject,name,thread_id,at) VALUES(?,?,?,?,?,?,?)", (user, v, raw[:40], subject, name[:80], str(tid or ""), time.time()))


def _forget(user, values):
    """The member's saved goals and money facts that state a disowned figure stop being live (kept in their history as superseded)."""
    from . import member_memory as MM
    for r in db.q(f"SELECT id, text FROM member_memory WHERE username=? AND kind IN ('goal','fact','progress') AND {MM.LIVE}", (user,)):
        if holds(r["text"], values):
            db.x("UPDATE member_memory SET superseded_by=0, superseded_at=? WHERE id=? AND username=?", (time.time(), r["id"], user))
            MM._audit(user, "corrected", f"memory:{r['id']}", json.dumps({"why": "the member said this figure is not theirs"}))


def _clean_card(tid, values):
    """An open funnel or webinar card must not keep the figure as this member's price, goal or result."""
    if not tid: return
    from . import vslfunnel, webinarrun
    for mod in (vslfunnel, webinarrun):
        try:
            table = {"vslfunnel": "vsl_intake", "webinarrun": "web_intake"}[mod.__name__.rsplit(".", 1)[-1]]
            if not db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,), one=True): continue
            r = db.q(f"SELECT prefill FROM {table} WHERE thread_id=?", (str(tid),), one=True)
            if not r: continue
            old = json.loads(r["prefill"] or "{}")
            new = {k: v for k, v in old.items() if not (isinstance(v, (str, int, float)) and holds(str(v), values))}
            if new != old: db.x(f"UPDATE {table} SET prefill=? WHERE thread_id=?", (json.dumps(new), str(tid)))
        except Exception:
            from . import guard_events
            guard_events.crashed("figure_owners")


def _sentences(text): return [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\n+|,?\s+but\s+(?=(?:my|our)\b)|,?\s+(?:and|while|whereas)\s+(?=(?:my|our)\s+(?:(?:own|personal|actual|real|main|business|monthly|annual|yearly|income|revenue)\s+){0,3}(?:goal|target)\b)|(?:,|\s[-–—])\s+(?=(?:and\s+|so\s+)?(?:what|how|which|where|who|why|when|can|could|should|would|is|are|do|does)\b[^.!?\n]*\?)", re.sub(r"\[Attached[^\]]*\][\s\S]*", "", text or "")) if s.strip()]


def learn(user, text, tid=None, client_id=None):
    """Read the member's new message before anything uses it. Returns what changed: {'given': {value: name}, 'goal': str}."""
    out = {"given": {}, "goal": "", "correction": False}
    if not user or not text or len(text) > 4000: return out
    from . import member_memory as MM
    if MM._EXAMPLE.search(text): return out
    _init(); MM.ensure()
    sents = _sentences(text); goal = None
    push = bool(_PUSHBACK.search(text)) or any(_NOT_OURS.search(s) or _WAS_FOR.search(s) for s in sents)
    for s in sents:
        g = _OUR_GOAL.search(s)
        if g and not s.endswith("?") and not client_id and not _CLIENTS.search(s) and not _FOR.search(s[g.start():]): goal = goal or g[1].strip(" ,;:")
    own = {v for _, v in figures(goal or "")}
    for s in sents:
        if s.endswith("?"): continue
        disown, was = _NOT_OURS.search(s), _WAS_FOR.search(s)
        said = [(r, v) for r, v in figures(s) if v not in own]
        who = owner(user, s) if not client_id else None
        if was and not who:
            n = was[1].strip(); who = ("name:" + n.lower(), n) if not re.match(r"(?i)(?:me|us|my|our|the|a|an|now|today|it|this|that)\b", n) and not _NOT_NAME.match(n) else None
        if disown or (was and who):
            out["correction"] = True
            if not said:   # "this was for Acme, not me": the figure is the one on the table
                recent = [r["text"] or "" for r in db.q("SELECT text FROM messages WHERE thread_id=? ORDER BY id DESC LIMIT 8", (tid,))] if tid else []
                live = [r["text"] for r in db.q(f"SELECT text FROM member_memory WHERE username=? AND kind='goal' AND {MM.LIVE} ORDER BY updated DESC", (user,))]
                shown = {v for t in recent for _, v in figures(t)}
                said = [(r, v) for t in live for r, v in figures(t) if v in shown and v not in own] or next(([(r, v) for r, v in figures(t) if v not in own] for t in recent if [1 for _, v in figures(t) if v not in own]), [])
            who = who or ("name:someone else", "someone else")
            _give(user, tid, said, *who); out["given"].update({v: who[1] for _, v in said})
        elif who and said and re.search(rf"\b{_GOAL_VERB}\b", s, re.I):
            _give(user, tid, said, *who); out["given"].update({v: who[1] for _, v in said})
    if own:   # "our goal is 100k a month": theirs, whatever was said before
        db.x(f"DELETE FROM figure_owners WHERE username=? AND value IN ({','.join('?' * len(own))})", (user, *own))
        for v in own: out["given"].pop(v, None)
    if out["given"]:
        _forget(user, set(out["given"])); _clean_card(tid, set(out["given"]))
        for v, name in out["given"].items():   # a saved client keeps the target as a note on their own record
            c = _client(user, name)
            if c:
                try:
                    from . import client_memory
                    raw = next((r["raw"] for r in _rows(user) if r["value"] == v), str(v))
                    if not any(raw in str(n.get("text")) for n in ((client_memory.get(user, c["id"]) or {}).get("profile") or {}).get("notes") or []): client_memory.add_note(user, c["id"], f"Figure they are working to: {raw}")
                except (KeyError, ValueError): pass
    if goal and push:   # a correction replaces every older goal at once, on the profile too
        out["goal"] = goal
        for r in db.q(f"SELECT id, key FROM member_memory WHERE username=? AND kind='goal' AND {MM.LIVE}", (user,)):
            if not str(r["key"] or "").startswith(("checkin:", "commitment:")): db.x("UPDATE member_memory SET superseded_by=0, superseded_at=? WHERE id=?", (time.time(), r["id"]))
        MM.save(user, "goal", f"Our goal is {goal}", "chat", tid, key="goal")
        try:
            from . import workers
            workers.put_profile(user, {"goal_90d": goal[:160]}, user)
        except Exception:
            from . import guard_events
            guard_events.crashed("figure_owners")
    return out


def _is_only_a_correction(text, goal=""):
    """Nothing else is asked for: a short message, no question, no request."""
    return (len(text.split()) <= 30 and "?" not in text
            and not re.search(r"\b(?:write|make|create|build|draft|give|send|show|tell|help|plan|redo|rewrite|update|change|fix|use|remove|review|what|how|why|which|can you|could you|please)\b", text, re.I)
            and all(_NOT_OURS.search(s) or _WAS_FOR.search(s) or _OUR_GOAL.search(s) or len(s.split()) <= 3 for s in _sentences(text)))


def acknowledge(turn, said, text):
    """The member's message was only a correction: say what changed, plainly. No model, no charge. False when the message asks for anything else."""
    if not said or not (said["correction"] or said["goal"]) or not _is_only_a_correction(text): return False
    if not said["given"] and not said["goal"]: return False
    bits = []
    if said["goal"]: bits.append(f"Your goal is {said['goal']}. I've replaced the old one.")
    names = {n for n in said["given"].values()}
    if names:
        whose = next(iter(names)) if len(names) == 1 else "a client"
        fig = " and ".join(sorted({r["raw"] for r in _rows(turn.user.get("username")) if r["value"] in said["given"]}))
        bits.append(f"{fig} isn't your figure, so I won't use it for you." if whose == "someone else" else f"{fig} belongs to {whose}, so I won't use it for you or anyone else.")
    turn.emit({"t": "plan", "how": "correction", "tools": []})
    turn.say("Got it. " + " ".join(bits) + " What would you like to do next?")
    return True


def typed(user, tid, value_text, message=""):
    """Every figure in value_text was typed by the member in this chat, and none belongs to someone else. A goal from anywhere else is not saved."""
    want = {v for _, v in figures(value_text)} | {float(n.replace(",", "")) for n in re.findall(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?(?![\w.])", value_text or "")}
    if not want: return True
    said = [message or ""] + ([r["text"] or "" for r in db.q("SELECT text FROM messages WHERE thread_id=? AND role='user'", (tid,))] if tid else [])
    have = {v for t in said for _, v in figures(t)} | {float(n.replace(",", "")) for t in said for n in re.findall(r"\d[\d,]*(?:\.\d+)?", t) if n.strip(",")}
    return want <= have and not (want & set(foreign(user)))
