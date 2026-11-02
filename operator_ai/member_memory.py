"""Per-member long-term memory (agentic-v1, 1 Nov). Durable rows in the member's OWN workspace database (db.path() is bound to the
tenant for every request), never expiring, filtered by username as well, so one member never sees another's. Kinds:
  fact / preference / goal / progress  - things about the member's business ("remember…" or picked up automatically from what they say)
  coaching      - a short summary of each coaching answer (question + gist + lessons cited)
  deliverable   - each thing built for them (title + link)
  conversation  - one rolling summary per chat, so a new chat can recall past ones
Retrieval: block(user, text) returns a bounded, relevance-ranked prompt block (facts + goals + matching past chats/coaching/deliverables).
Auto-save: after_turn(turn) runs when a chat turn finishes. Zero AI: rule-based extraction, no extra spend. Nothing here is sent anywhere.
Privacy: the member can list, edit and delete any row (api_agent /api/mbang/agent/memory*). Secrets (keys, passwords, card numbers) are refused."""
import json, re, threading, time
from pathlib import Path
from . import db

KINDS = ("fact", "preference", "goal", "progress", "coaching", "deliverable", "conversation", "recommendation")   # fix4: recommendation = worked money/metric advice (advice_math)
ABOUT = ("fact", "preference", "goal", "progress")
LIMITS = {"fact": 300, "preference": 100, "goal": 50, "progress": 200, "coaching": 300, "deliverable": 500, "conversation": 500, "recommendation": 50}
_READY, _RL = set(), threading.Lock()
SCHEMA = ["CREATE TABLE IF NOT EXISTS member_memory(id INTEGER PRIMARY KEY, username TEXT NOT NULL, kind TEXT NOT NULL, key TEXT, text TEXT NOT NULL, "
          "source TEXT, thread_id INTEGER, created REAL, updated REAL)",
          "CREATE INDEX IF NOT EXISTS member_memory_uk ON member_memory(username, kind, updated)"]

def _secret(t):
    from .agent_memory import SECRETY
    return bool(SECRETY.search(t or ""))

def ensure():
    p = str(db.path())
    if p in _READY: return
    with _RL:
        if p in _READY: return
        for s in SCHEMA: db.x(s)
        _READY.add(p)

def _migrate(user):
    """One-time import of the old per-user JSON notes (agent_memory) into the database; the JSON is renamed, never deleted."""
    try:
        from . import agent_memory
        f = agent_memory._p(user)
        if not f.exists(): return
        for x in json.loads(f.read_text() or "[]"):
            if x.get("fact"): _insert(user, "fact", x["fact"], "remembered", None, at=x.get("at"))
        f.rename(f.with_suffix(".json.migrated"))
    except Exception: pass

def _clean(t, n=400): return re.sub(r"\s+", " ", str(t or "")).strip()[:n]
# Policy placeholders / template slots ("[rewrite without an outcome claim]", "[Proof: ...]", "[your niche]") are never member facts.
PLACEHOLDER = re.compile(r"\[(?:rewrite\b[^\[\]\n]*|proof:[^\[\]\n]*|(?:your|insert|add|enter|client|business|name|niche|price|offer|placeholder|tbd|todo|x)\b[^\[\]\n]{0,60})\](?!\()", re.I)
def echo(t):
    """A member's own saved line, shown back without any result/outcome clause (so the claim filter never turns it into a placeholder)."""
    from . import mbang
    t = str(t or "")
    if not mbang._outcome(t): return t
    m = re.match(r"^([\w ']{1,40}:)\s*(.*)$", t, re.S); lead, body = (m.group(1), m.group(2)) if m else ("", t)
    keep = [c for c in re.split(r",\s*|;\s*", body) if c.strip() and not mbang._outcome(c)]
    if keep: return (lead + " " if lead else "") + ", ".join(keep)
    return (lead[:-1] + " (saved)") if lead else "Saved (shown without the result claim)"

def placeholder_only(t):
    """True when, after removing template slots and a leading 'Label:', fewer than two real words are left."""
    rest = PLACEHOLDER.sub("", str(t or "")).strip()
    rest = re.sub(r"^[\s\-*>]*(?:\*\*)?[\w /]{1,40}:(?:\*\*)?", "", rest)
    return len(rest.strip(" -:;,.*").split()) < 2
def scrub(t):
    """Remove template slots; None if nothing real is left."""
    if not PLACEHOLDER.search(str(t or "")): return t
    if placeholder_only(t): return None
    return re.sub(r"\s{2,}", " ", PLACEHOLDER.sub("", t)).strip(" ;,")
def _row(r): return {"id": r["id"], "kind": r["kind"], "text": r["text"], "fact": r["text"], "source": r["source"], "thread_id": r["thread_id"],
                     "at": r["updated"] or r["created"], "created": r["created"]}

def _insert(user, kind, text, source, tid, key=None, at=None):
    now = at or time.time()
    db.x("INSERT INTO member_memory(username,kind,key,text,source,thread_id,created,updated) VALUES(?,?,?,?,?,?,?,?)", (user, kind, key, text, source, tid, now, now))
    lim = LIMITS.get(kind, 300)   # keep the newest N per kind (bounded growth; nothing expires by time)
    db.x("DELETE FROM member_memory WHERE username=? AND kind=? AND id NOT IN (SELECT id FROM member_memory WHERE username=? AND kind=? ORDER BY updated DESC, id DESC LIMIT ?)",
         (user, kind, user, kind, lim))

def save(user, kind, text, source="chat", tid=None, key=None):
    """Add or (when the same key already exists: 'my niche', one summary per chat) replace a memory. Returns the row id or None."""
    if not user or kind not in KINDS: raise ValueError("Unknown memory type.")
    ensure(); _migrate(user)
    text = _clean(text, 600 if kind in ("conversation", "coaching") else 300)
    text = scrub(text)
    if text is None: return None   # a policy placeholder / template slot, not something the member said
    if len(text) < 3: raise ValueError("Nothing to remember.")
    if _secret(text): raise ValueError("I don't store passwords, keys, card numbers or codes. Keep those in your password manager.")
    now = time.time()
    if key:
        r = db.q("SELECT id FROM member_memory WHERE username=? AND kind=? AND key=? ORDER BY id DESC LIMIT 1", (user, kind, key), one=True)
        if r:
            db.x("UPDATE member_memory SET text=?, source=?, thread_id=COALESCE(?, thread_id), updated=? WHERE id=? AND username=?", (text, source, tid, now, r["id"], user))
            return r["id"]
    dup = db.q("SELECT id FROM member_memory WHERE username=? AND kind=? AND lower(text)=lower(?) LIMIT 1", (user, kind, text), one=True)
    if dup:
        db.x("UPDATE member_memory SET updated=? WHERE id=? AND username=?", (now, dup["id"], user)); return dup["id"]
    _insert(user, kind, text, source, tid, key)
    r = db.q("SELECT max(id) id FROM member_memory WHERE username=? AND kind=?", (user, kind), one=True)
    return r and r["id"]

def list_(user, kinds=None, limit=500):
    ensure(); _migrate(user)
    kinds = [k for k in (kinds or KINDS) if k in KINDS]
    rows = db.q(f"SELECT * FROM member_memory WHERE username=? AND kind IN ({','.join('?' * len(kinds))}) ORDER BY updated DESC, id DESC LIMIT ?", (user, *kinds, limit))
    out = []
    for r in rows:   # never surface a template slot (rows saved before the save-time filter)
        x = _row(r); t = scrub(x["text"])
        if t is None: continue
        x["text"] = x["fact"] = t; out.append(x)
    return out

def get(user, mid):
    ensure(); r = db.q("SELECT * FROM member_memory WHERE id=? AND username=?", (mid, user), one=True)
    return _row(r) if r else None

def edit(user, mid, text):
    ensure()
    if not get(user, mid): return None   # someone else's (or a missing) row: same answer either way
    text = _clean(text, 600)
    if PLACEHOLDER.search(text): raise ValueError("That reads like a template slot, not something to remember. Write it in your own words.")
    if len(text) < 3: raise ValueError("Nothing to remember.")
    if _secret(text): raise ValueError("I don't store passwords, keys, card numbers or codes.")
    ensure()
    if not get(user, mid): return None
    db.x("UPDATE member_memory SET text=?, source='edited', updated=? WHERE id=? AND username=?", (text, time.time(), mid, user))
    return get(user, mid)

def delete(user, mid):
    ensure()
    if not get(user, mid): return False
    db.x("DELETE FROM member_memory WHERE id=? AND username=?", (mid, user)); return True

def delete_all(user, kinds=None):
    ensure(); n = len(list_(user, kinds, 100000))
    kinds = [k for k in (kinds or KINDS) if k in KINDS]
    db.x(f"DELETE FROM member_memory WHERE username=? AND kind IN ({','.join('?' * len(kinds))})", (user, *kinds)); return n

# ---------------- auto-save: rule-based, zero AI ----------------
_TOPIC = r"(niche|offer|price|pricing|close rate|closing rate|show rate|conversion rate|audience|market|business|company|brand|budget|ad budget|revenue|mrr|" \
         r"monthly revenue|goal|target|ideal client|client|clients|team|time zone|timezone|biggest problem|bottleneck|lead source|traffic source|website|product|service|programme|program|course)"
R_MY = re.compile(r"\b(?:my|our)\s+(?:main\s+|current\s+|monthly\s+|average\s+)?" + _TOPIC + r"\b\s*(?:is|are|=|:|'s|sits at|is about|is around)\s+[^.?!\n]{2,160}", re.I)
R_IAM = re.compile(r"\b(?:i|we)\s+(?:sell|help|coach|run|own|work with|serve|teach|offer|charge|am an?|'m an?|are an?)\s+[^.?!\n]{3,160}", re.I)
R_PREF = re.compile(r"\b(?:i|we)\s+(?:prefer|like|love|hate|don't like|do not like|want you to|always want|never want)\s+[^.?!\n]{3,160}|\b(?:please\s+)?(?:always|never)\s+(?:use|write|call|send|say|include|keep)\s+[^.?!\n]{3,160}", re.I)
R_GOAL = re.compile(r"\b(?:my|our)\s+(?:main\s+|big\s+|\d+[- ]day\s+)?goal\s+(?:is|for)\s+[^.?!\n]{3,160}|\b(?:i|we)\s+(?:want to|need to|plan to|am aiming to|'m aiming to|aim to)\s+(?:hit|reach|get to|make|close|book|sign|grow|scale|launch)\s+[^.?!\n]{3,160}", re.I)
R_PROG = re.compile(r"\b(?:i|we)\s+(?:just\s+|finally\s+)?(?:booked|closed|signed|hit|made|launched|landed|got|finished|completed)\s+[^.?!\n]{3,160}|\b(?:this|last)\s+week\s+(?:i|we)\s+[^.?!\n]{3,160}", re.I)
_Q = re.compile(r"^\s*(?:what|how|why|can|could|should|would|do|does|is|are|which|who|when|where|tell me|give me|show me|make|build|write|create|draft|review|find)\b", re.I)

def _sentences(t):
    t = re.sub(r"\[Attached[^\]]*\][\s\S]*", "", t or "")
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t) if 6 < len(s.strip()) < 260]

def extract(text):
    """[(kind, text, key)] picked up from what the member said about themselves. Questions and requests are skipped."""
    out = []
    if not text or len(text) > 4000: return out
    for s in _sentences(text):
        if s.endswith("?") or _Q.match(s) or _secret(s): continue
        for kind, rx in (("goal", R_GOAL), ("progress", R_PROG), ("preference", R_PREF), ("fact", R_MY), ("fact", R_IAM)):
            m = rx.search(s)
            if not m: continue
            frag = _clean(m.group(0).rstrip(" ,;:"), 240)
            key = None
            if kind == "fact" and rx is R_MY: key = "my " + re.sub(r"\s+", " ", m.group(1).lower())
            if kind == "goal": key = "goal"
            out.append((kind, frag[0].upper() + frag[1:], key)); break
    return out[:6]

def _summary(turn):
    msgs = db.q("SELECT role, text FROM messages WHERE thread_id=? ORDER BY id", (turn.tid,))
    us = [m["text"] for m in msgs if m["role"] == "user" and m["text"]]
    title = (db.q("SELECT title FROM threads WHERE id=?", (turn.tid,), one=True) or {}).get("title") or "Chat"
    first = _clean(re.sub(r"\[Attached[^\]]*\][\s\S]*", "", us[0] if us else turn.user_text or ""), 140)
    last = _clean(turn.user_text, 140)
    reply = _clean(re.sub(r"[*#>`_]", "", turn.text or ""), 160)
    d = time.strftime("%d %b %Y", time.localtime())
    s = f"Chat \"{_clean(title, 60)}\" ({d}, {len(us)} message{'s' if len(us) != 1 else ''} from you): you asked \"{first}\""
    if last and last != first: s += f"; latest: \"{last}\""
    if reply: s += f"; I answered: {reply}"
    return s

def after_turn(turn, status="done"):
    """Called when a chat turn finishes (agent.Turn.finish). Never raises."""
    try:
        u = (turn.user or {}).get("username") if isinstance(turn.user, dict) else None
        if not u or status == "stopped" or not getattr(turn, "tid", None): return
        txt = getattr(turn, "user_text", "") or ""
        if re.match(r"^\s*(?:remember|forget)\b", txt, re.I): return   # explicit memory commands are handled by agent_memory
        pasted = bool(re.match(r"^\s*(?:please\s+)?(?:review|critique|rate|score|audit|check|give me feedback on|qualify|rewrite|edit|improve)\b", txt, re.I)) or \
                 "[Attached " in txt or len(txt) > 1500   # their copy / a lead's details / a transcript: not facts about the member
        for kind, t, key in ([] if pasted else extract(txt)):
            try: save(u, kind, t, "auto", turn.tid, key)
            except ValueError: pass
        evs = getattr(turn, "events", []) or []
        tools = {e.get("tool") for e in evs if e.get("tool")}
        if "coach" in tools and turn.text:
            refs = []
            for e in evs:
                if e.get("t") == "card" and e.get("kind") == "sources":
                    refs = [_clean(i.get("title") or i.get("file") or "", 60) for i in (e.get("items") or [])][:3]
            gist = _clean(re.sub(r"\[[A-Z]{1,2}\d+\]|[*#>`_]", "", turn.text), 220)
            save(u, "coaching", f"Coaching ({time.strftime('%d %b %Y')}): you asked \"{_clean(txt, 140)}\". Gist: {gist}" + (f" Lessons: {'; '.join(r for r in refs if r)}." if refs else ""),
                 "auto", turn.tid)
        for e in evs:
            if e.get("t") == "deliverable" and e.get("id"):
                save(u, "deliverable", f"{_clean(e.get('title') or (str(e.get('skill') or 'deliverable').replace('_', ' ').title()), 90)} (deliverable #{e['id']}, /api/mbang/deliverables/{e['id']})",
                     "auto", turn.tid, key=f"dl:{e['id']}"); continue
            if e.get("t") != "card": continue
            if e.get("kind") == "site" and isinstance(e.get("site"), dict):
                s = e["site"]; link = ((s.get("published") or {}).get("url")) or s.get("url") or s.get("preview") or (f"/sites/{s['slug']}" if s.get("slug") else "")
                save(u, "deliverable", f"{s.get('kind') or 'Page'}: {_clean(s.get('title') or s.get('name') or s.get('slug') or 'funnel page', 80)} {link}".strip(), "auto", turn.tid,
                     key="site:" + str(s.get("slug") or link))
            elif e.get("kind") == "review":
                save(u, "deliverable", f"Review of your {e.get('type_label') or 'work'}: score {e.get('score')}/100. {_clean(e.get('summary'), 160)}", "auto", turn.tid)
        save(u, "conversation", _summary(turn), "auto", turn.tid, key=f"thread:{turn.tid}")
    except Exception:
        import traceback; traceback.print_exc()

# ---------------- retrieval ----------------
def _score(q, t):
    from .agent_memory import _toks
    return len(q & set(_toks(t)))

def relevant(user, text, kinds, k=4, exclude_tid=None, min_hits=1):
    from .agent_memory import _toks
    q = set(_toks(text))
    rows = [r for r in list_(user, kinds, 800) if not (exclude_tid and r["thread_id"] == exclude_tid and r["kind"] == "conversation")]
    sc = [(_score(q, r["text"]), r) for r in rows] if q else []
    sc = [x for x in sc if x[0] >= min_hits]
    sc.sort(key=lambda x: (-x[0], -x[1]["at"]))
    return [r for _, r in sc[:k]]

def block(user, text, tid=None, limit=1600):
    """Bounded prompt block: what the member told us (facts, preferences, goals, progress), plus the past chats, coaching and deliverables
    that match this message. '' when there's nothing. Each line is tagged so the model can say where it came from."""
    try:
        if not user: return ""
        about = relevant(user, text, ABOUT, k=6)
        goals = [r for r in list_(user, ["goal"], 2) if r not in about]
        prefs = [r for r in list_(user, ["preference"], 3) if r not in about]   # preferences apply to everything
        past = relevant(user, text, ["conversation", "coaching", "deliverable"], k=3, exclude_tid=tid, min_hits=2)   # fix3: a 1-word overlap pulled unrelated old answers in
        told = [f"- [{r['kind']}] {r['text']}" for r in about + goals + prefs]
        earlier = [f"- [past {r['kind']}, {time.strftime('%d %b', time.localtime(r['at']))}] {r['text']}" for r in past]
        if not told and not earlier: return ""
        def fit(ls, n0):
            out, n = [], n0
            for l in ls:
                if n + len(l) > limit: break
                out.append(l); n += len(l) + 1
            return out, n
        t_out, n = fit(told, 0); e_out, _ = fit(earlier, n)
        # fix3: past coaching gists are the ASSISTANT's earlier advice, not facts the member gave. Labelled apart, so answers stop saying
        # "from what you told me before, your offer is priced by working backwards..." (that was our own earlier answer).
        parts = []
        if t_out: parts.append("MEMBER MEMORY (what this member told you in earlier chats; true for them; use their exact figures; when you rely on one of "
                               "these say 'from what you told me before' at most once; never invent memories):\n" + "\n".join(t_out))
        if e_out: parts.append("EARLIER CHATS (context only: advice YOU gave or things you built before. Never present these as something the member told you, "
                               "don't repeat that advice unless asked; mention a past build only if it helps. The niche or audience named in a past build or chat "
                               "was for that one request only: it is NOT the member's own business, which comes from their profile and MEMBER MEMORY):\n" + "\n".join(e_out))
        return "\n\n".join(parts)
    except Exception:
        return ""

LAST_TIME = re.compile(r"\b(?:what did (?:we|i) (?:talk|chat) about|last (?:time|chat|session)|(?:our|my) (?:past|previous|last|earlier) (?:chats?|conversations?|sessions?)|what (?:do|did) you remember(?: about me)?|what have we (?:done|worked on))\b", re.I)
def recall_answer(user, tid=None):
    conv = [r for r in list_(user, ["conversation"], 6) if r["thread_id"] != tid][:4]
    about = list_(user, ABOUT, 8); coach = list_(user, ["coaching"], 2); dls = list_(user, ["deliverable"], 4)
    if not (conv or about or coach or dls or list_(user, ["recommendation"], 1)): return None
    parts = []
    if about: parts.append("**What you've told me:**\n" + "\n".join(f"- {echo(r['text'])}" for r in about))
    if conv: parts.append("**Our recent chats:**\n" + "\n".join(f"- {r['text']}" for r in conv))
    if coach: parts.append("**Recent coaching:**\n" + "\n".join(f"- {r['text']}" for r in coach))
    if dls: parts.append("**Things I've built for you:**\n" + "\n".join(f"- {r['text']}" for r in dls))
    recs = list_(user, ["recommendation"], 3)
    if recs: parts.append("**My recommendations for you:**\n" + "\n".join(f"- {r['text']}" for r in recs))
    return "\n\n".join(parts) + "\n\nYou can see, edit or delete any of this in your memory settings (Office > Memory)."
