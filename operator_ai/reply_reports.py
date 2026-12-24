"""C3: a thumbs-down leaves a record the platform owner can count, and a reported reply can become a regression case once a person has read it.

report()     one row for a reported reply: ids, a reason code and the build that wrote it. Never the member's words or their note.
candidate()  one question and answer with names, emails, phones, links, amounts and secrets taken out, for the owner to read.
review()     the owner keeps or dismisses it. export() returns kept ones only, so nothing unread can become a fixture.

The redaction is rules, not proof. That is why a person reads each one before it is exported, and again before anything is committed."""
import json
import re
import time

from . import guard_events

REASONS = {"made_up_number": "Made-up number", "wrong_person": "Wrong person or client", "said_it_did_something": "Said it did something it didn't",
           "wrong_language": "Wrong language", "cut_off": "Cut off", "other": "Something else"}
_FROM_CATEGORY = {"unsupported_claim": "made_up_number", "wrong_client": "wrong_person"}
STATES = ("new", "kept", "dismissed")
SCHEMA = ("CREATE TABLE IF NOT EXISTS reply_reports(id INTEGER PRIMARY KEY, ts REAL, tenant_id TEXT, thread_id INTEGER, message_id INTEGER, reason TEXT, "
          "category TEXT, build_sha TEXT, state TEXT DEFAULT 'new', reviewed REAL, UNIQUE(tenant_id, thread_id, message_id))",)
_ready = set()


def _db():
    from . import db
    return db.use(db.DB)


def _init():
    from . import db
    if db.prepared(_ready, "reply_reports"): return
    for s in SCHEMA: db.x(s)
    _ready.add(str(db.path()))


def reason_code(reason, category=""):
    return reason if reason in REASONS else _FROM_CATEGORY.get(category, "other")


def report(tid, mid, rating, reason="", category=""):
    """A thumbs-down adds or updates the row; taking it back or turning it into a thumbs-up removes it. Never breaks the rating itself."""
    from . import db
    try:
        tenant = guard_events._tenant()
        with _db():
            _init()
            if rating >= 0: db.x("DELETE FROM reply_reports WHERE tenant_id=? AND thread_id=? AND message_id=?", (tenant, tid, mid)); return
            guard_events._init()
            wrote = db.q("SELECT build_sha FROM guard_events WHERE tenant_id=? AND thread_id=? AND message_id=? AND guard=? ORDER BY id DESC LIMIT 1", (tenant, tid, mid, guard_events.TURN), one=True)
            sha = (wrote or {}).get("build_sha") or guard_events.build_sha(); code = reason_code(reason, category)
            db.x("INSERT INTO reply_reports(ts,tenant_id,thread_id,message_id,reason,category,build_sha) VALUES(?,?,?,?,?,?,?) "
                 "ON CONFLICT(tenant_id,thread_id,message_id) DO UPDATE SET ts=excluded.ts, category=excluded.category, reason=CASE WHEN excluded.reason='other' THEN reason ELSE excluded.reason END",
                 (time.time(), tenant, tid, mid, code, guard_events._code(category), sha))
        guard_events.line("reply_report", {"tenant_id": tenant, "thread_id": tid, "message_id": mid, "reason_code": code, "build_sha": sha})
    except Exception as e: guard_events.crashed("reply_report", e)


# ---- taking private details out
_KEEP = frozenset("""a about above act add after again all also always am an and any are as ask at avoid aim back be because been before best better big book both build but buy by call can change check choose click close
come could create cut day days did do does done don't each email end even every example explain few find first fix focus follow for from get give go goal good got great had has have hello help her here hey hi his hook how
i i'd i'll i'm i've if in include instead into is it it's its just keep know last later lead leave less let let's like list look make many may maybe me message might monday more most move my need never new next no not note nothing
now of off offer ok okay on once one only open option or our out over people pick plan please post put question quick read ready reply right run said same saved say sales see sell send set she should show since skip so some
something sorry start step still stop story sure take target tell test text thank thanks that that's the their them then there these they thing think this those three time to today tomorrow top track traffic try turn two under until up
us use used using very video want was watch way we we'll we're we've webinar week welcome well were what what's when where which while who why will with work would write yes yesterday yet you you'd you'll you're you've your
january february march april june july august september october november december tuesday wednesday thursday friday saturday sunday mbang ai vsl cta crm dm dms seo roas roi cpl cpa ctr pdf english swedish norwegian danish finnish german french
spanish facebook instagram meta google tiktok youtube linkedin whatsapp stripe canva powerpoint""".split())
_LINK = re.compile(r"\b(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|co|net|org|io|ai|uk|se|no|dk|fi|de|fr|es|me|app|shop|store|info|biz)(?:/\S*)?\b", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_HANDLE = re.compile(r"(?<!\w)[@#][\w.]{2,}")
_PHONE = re.compile(r"(?<![\w£$€])\+?\(?\d[\d ().-]{7,}\d\b")
_TOKEN = re.compile(r"\b(?=[A-Za-z_-]*\d)(?=[\w-]*[A-Za-z])[\w-]{16,}\b|\b(?:password|passcode|api key|secret|token)\b\s*(?:is|:|=)\s*\S+", re.I)
_AMOUNT = re.compile(r"[£$€]\s?\d[\d,.]*(?:\s?(?:k|m|bn|million|thousand)\b)?|\b\d[\d,.]*\s?(?:%|(?:k|m)\b|kr\b|sek\b|usd\b|gbp\b|eur\b|pounds?\b|dollars?\b|euros?\b)|\b\d[\d,.]*\d\b", re.I)
_CAP = re.compile(r"\b[^\W\d_][\w'’-]*\b")


class Redactor:
    """The same thing gets the same placeholder in the question and the answer, so a reader can still see that a figure came from nowhere."""
    def __init__(self, names=()):
        self.seen = {}
        self.names = sorted({n.strip() for n in names if n and len(n.strip()) > 1}, key=len, reverse=True)

    def _tag(self, kind, raw):
        key = (kind, re.sub(r"[\s,]+", "", raw).rstrip(".").casefold())
        if key not in self.seen: self.seen[key] = f"[{kind} {1 + sum(k == kind for k, _ in self.seen)}]"
        return self.seen[key]

    def __call__(self, text):
        out = str(text or ""); held = []
        def sub(rx, kind, s):
            def put(m): held.append(self._tag(kind, m[0])); return f"\x00{chr(0xE000 + len(held) - 1)}\x00"
            return rx.sub(put, s)
        for rx, kind in ((_TOKEN, "secret"), (_EMAIL, "email"), (_LINK, "link"), (_HANDLE, "handle"), (_PHONE, "phone")): out = sub(rx, kind, out)
        for n in self.names: out = sub(re.compile(rf"(?<!\w){re.escape(n)}(?!\w)", re.I), "name", out)
        out = sub(_AMOUNT, "amount", out)
        def name(m):
            w = m[0]; low = re.sub(r"['’]s$", "", w.casefold())
            if not w[0].isupper() or low in _KEEP: return w
            held.append(self._tag("name", w)); return f"\x00{chr(0xE000 + len(held) - 1)}\x00"
        out = _CAP.sub(name, out)
        return re.sub("\x00(.)\x00", lambda m: held[ord(m[1]) - 0xE000], out)


def _known_names(c, t):
    """Every name this workspace knows: its people, its business, its clients."""
    from . import owner_command as oc
    out = [t.get("name") or ""]
    for r in oc._q(c, "SELECT username, display FROM users"): out += [r["username"] or "", r["display"] or "", *(r["display"] or "").split()]
    if oc._has(c, "client_profiles"): out += [r["name"] or "" for r in oc._q(c, "SELECT name FROM client_profiles")]
    return [n for n in out if n.casefold() not in _KEEP]


def rows(state=None, limit=200):
    from . import db
    with _db():
        _init()
        return db.q("SELECT * FROM reply_reports" + (" WHERE state=?" if state else "") + " ORDER BY ts DESC LIMIT ?", ((state,) if state else ()) + (limit,))


def counts(days=30, now=None):
    from . import db
    with _db():
        _init()
        return [{"reason": r["reason"], "label": REASONS.get(r["reason"], r["reason"]), "count": r["n"]} for r in
                db.q("SELECT reason, COUNT(*) n FROM reply_reports WHERE ts>=? GROUP BY reason ORDER BY n DESC, reason", ((now or time.time()) - days * 86400,))]


def candidate(row):
    """The reported reply and the messages that led to it, redacted. None when the chat is gone."""
    from . import owner_command as oc, tenancy
    t = tenancy.get(row["tenant_id"]) if row["tenant_id"] not in ("", "owner") else next((x for x in tenancy.all_tenants() if x.get("kind") == "owner"), {"id": "owner", "legacy": True})
    if not t or not oc._path(t).exists(): return None
    with oc._ro(oc._path(t)) as c:
        got = oc._q(c, "SELECT id, role, text FROM messages WHERE thread_id=? AND id<=? ORDER BY id DESC LIMIT 5", (row["thread_id"], row["message_id"]))
        if not got or got[0]["id"] != row["message_id"]: return None
        hide = Redactor(_known_names(c, t))
    turns = [{"role": m["role"], "text": hide(m["text"])[:4000]} for m in reversed(got)]
    return {"id": row["id"], "reason": row["reason"], "build_sha": row["build_sha"], "state": row["state"], "earlier": turns[:-1], "reply": turns[-1]["text"]}


def review(rid, state):
    from . import db
    if state not in STATES: raise ValueError("state")
    with _db():
        _init()
        if not db.q("SELECT 1 FROM reply_reports WHERE id=?", (rid,), one=True): raise KeyError(rid)
        db.x("UPDATE reply_reports SET state=?, reviewed=? WHERE id=?", (state, time.time(), rid))
    return {"id": rid, "state": state}


def export():
    """Kept cases only: no workspace, thread or message id leaves with them."""
    keep = [c for c in map(candidate, rows("kept", 1000)) if c]
    return json.dumps({"note": "Redacted by rules and kept by a person. Read each one again, and make the details up, before committing it as a test.",
                       "cases": [{k: c[k] for k in ("reason", "build_sha", "earlier", "reply")} for c in keep]}, ensure_ascii=False, indent=1)
