"""Durable typed progress for agentic work (addendum section 10): what the chat shows while a task runs.

One append-only log per tenant + member in the workspace's own database. Every event has a server-assigned, strictly increasing
`seq` (per tenant + member), the task and action it belongs to, timestamps, the actor and account context, a phase
(preparing | executing | waiting | confirmed | unknown | stopped) and a SAFE one-line summary. A small projection table
(task_progress) keeps each task's current state, heartbeat and known effects so the chat can show an honest live/final state.

Contract (each point is tested in tests/test_task_events.py):
- Event types are fixed (KINDS). Summaries are user-level sentences, never chain-of-thought: the emitter takes no free-form
  "reasoning" field, evidence keys that look like reasoning, frames, cookies or secrets are dropped, URL query strings and
  fragments are cut, key-/card-/code-shaped strings are redacted.
- Completion words ("sent", "published", "booked", "finished", "watched", "done", ...) are refused in any event that is not an
  `outcome_verified` carrying evidence, unless the word is negated or conditional ("nothing was sent", "before anything is sent").
- Duplicate delivery is harmless: an emitter passes a dedupe key; the same key returns the first event (duplicate=True) and never
  creates a second row. Late (out-of-order) events from the same source (lower source_seq) are kept as history but never move a
  task's state backwards; a final task (canceled / failed / verified) stays final, later effect reports only add to its effects.
- Replaying an event never replays an action: this module only records; it has no callbacks into executors.
- Liveness: a task in a working phase whose heartbeat is older than its TTL reads `stale`; older than STALE_UNKNOWN_FACTOR x TTL,
  reconcile_stale() records a non-final `outcome_unknown` ("stopped hearing from the worker"), so a dead worker can never leave
  the chat saying "still working". A worker that comes back moves the task on with its next real event.
- Reads are always scoped to (tenant, member): another member, the owner included, never reads them through this API."""
from __future__ import annotations
import contextvars, json, re, threading, time, uuid
from . import db

# The chat that started the work. Set for the turn (and copied into a browser task that outlives it).
CHAT_THREAD = contextvars.ContextVar("task_chat_thread", default=None)

KINDS = ("action_started", "milestone", "observation", "approval_requested", "intervention_needed", "blocker", "retry_disposition",
         "outcome_verified", "outcome_unknown", "canceled", "heartbeat", "failed")
PHASES = ("preparing", "executing", "waiting", "confirmed", "unknown", "stopped")
DEFAULT_PHASE = {"action_started": "executing", "milestone": "executing", "observation": "executing", "approval_requested": "waiting",
                 "intervention_needed": "waiting", "blocker": "waiting", "retry_disposition": "preparing", "outcome_verified": "confirmed",
                 "outcome_unknown": "unknown", "canceled": "stopped", "heartbeat": None, "failed": "stopped"}
FINAL_BY_DEFAULT = {"canceled", "failed"}
EFFECTS = ("submitted", "verified", "unknown", "none")
HB_TTL_S = 45.0
HB_EVENT_EVERY_S = 60.0
STALE_UNKNOWN_FACTOR = 3.0
WORKING = ("preparing", "executing")

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS task_events(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant TEXT NOT NULL, member TEXT NOT NULL,
       seq INTEGER NOT NULL, task_id TEXT NOT NULL, action_id TEXT, kind TEXT NOT NULL, phase TEXT, summary TEXT, actor TEXT, account TEXT,
       source TEXT, source_seq INTEGER, effect TEXT, evidence TEXT, final INTEGER DEFAULT 0, dedupe TEXT, occurred REAL, recorded REAL,
       UNIQUE(tenant, member, seq), UNIQUE(tenant, member, dedupe))""",
    "CREATE INDEX IF NOT EXISTS task_events_task ON task_events(tenant, member, task_id, seq)",
    """CREATE TABLE IF NOT EXISTS task_progress(tenant TEXT NOT NULL, member TEXT NOT NULL, task_id TEXT NOT NULL, title TEXT, source TEXT,
       phase TEXT, last_kind TEXT, last_summary TEXT, last_seq INTEGER, last_source_seq INTEGER, heartbeat REAL, hb_ttl REAL,
       final INTEGER DEFAULT 0, final_kind TEXT, effects TEXT, started REAL, updated REAL, PRIMARY KEY(tenant, member, task_id))""",
]
_ready: set = set(); _rl = threading.Lock()


class TaskEventError(ValueError):
    """A refused event (unknown kind, a completion claim without evidence, missing ids). Callers must fix the event, not retry it."""


def _ensure():
    p = str(db.path())
    if db.prepared(_ready, "task_progress"): return
    with _rl:
        if db.prepared(_ready, "task_progress"): return
        for s in SCHEMA: db.x(s)
        try: db.x("ALTER TABLE task_progress ADD COLUMN thread_id TEXT")
        except Exception: pass
        _ready.add(p)


def _tenant(t):
    if t: return str(t)
    try:
        from .agentpc import sandbox as sb
        return sb.who()
    except Exception: return "owner"


# ------------------------------------------------------------------ safe text
_CLAIM = re.compile(r"\b(sent|send(?:ing)? complete|published|booked|finished|watched|delivered|posted|paid|purchased|confirmed|completed|done|succeeded)\b", re.I)
_NEG = re.compile(r"(?:\b(?:not|never|nothing|no|none|without|before|until|unless|if|once|when|will|would|can't|cannot|isn't|wasn't|hasn't|haven't|"
                  r"won't|didn't|aren't|weren't|nor|pending|awaiting|after approval|to be)\b|n't)[^.;:!?]{0,40}$", re.I)
_REDACT = [
    (re.compile(r"(https?://[^\s?#]+)[?#]\S*", re.I), r"\1"),
    (re.compile(r"\b(?:xai|sk|hf|pk|rk|ghp|gho|xox[abp]|AKIA)[-_][A-Za-z0-9_\-]{8,}", re.I), "[redacted]"),
    (re.compile(r"(?i)\b(password|passcode|pass|pin|otp|one-time code|code|token|secret|cookie|api key|key)\s*[:=]\s*\S+"), r"\1: [redacted]"),
    (re.compile(r"(?i)\bbearer\s+\S+"), "Bearer [redacted]"),
    (re.compile(r"\b\d(?:[ -]?\d){11,18}\b"), "[redacted number]"),
    (re.compile(r"\b\d{6,8}\b"), "[redacted code]"),
    (re.compile(r"\b[A-Za-z0-9+/_\-]{32,}={0,2}"), "[redacted]"),
]
_BAD_EVIDENCE_KEY = re.compile(r"pass|otp|token|secret|cookie|frame|screenshot|png|jpe?g|thought|reason|chain|prompt|key|cvv|card|lease", re.I)


def safe_text(s, cap=240) -> str:
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or ""))
    for rx, rep in _REDACT: s = rx.sub(rep, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:cap]


_QUOTED = re.compile(r'"[^"]{0,300}"|“[^”]{0,300}”')

def claims_unevidenced(summary) -> list[str]:
    """Completion words in `summary` that are neither negated nor conditional (the words an event may only use with evidence).
    Text in double quotes is the member's own words (a goal like "get me 3 booked calls"), not a claim, and is skipped."""
    out = []
    summary = _QUOTED.sub('""', summary or "")
    for m in _CLAIM.finditer(summary):
        pre = summary[max(0, m.start() - 48):m.start()]
        if not _NEG.search(pre): out.append(m.group(1).lower())
    return out


def _evidence(ev) -> dict:
    if not isinstance(ev, dict): return {}
    out = {}
    for k, v in list(ev.items())[:10]:
        k = re.sub(r"[^a-zA-Z0-9_]", "", str(k))[:40]
        if not k or _BAD_EVIDENCE_KEY.search(k): continue
        if isinstance(v, bool) or isinstance(v, (int, float)) or v is None: out[k] = v
        else: out[k] = safe_text(v, 200)
    return out


# ------------------------------------------------------------------ write
def _chat_thread(explicit):
    if explicit not in (None, ""): return str(explicit)[:40]
    cur = CHAT_THREAD.get()
    return str(cur)[:40] if cur not in (None, "") else None

def emit(kind, *, task_id, member, summary, tenant=None, action_id=None, phase=None, actor="agent", account=None, source="",
         source_seq=None, effect=None, evidence=None, final=None, dedupe=None, title=None, occurred=None, hb_ttl=None, thread_id=None) -> dict:
    """Record one progress event. Returns the stored event (with duplicate=True when the dedupe key was already used)."""
    if kind not in KINDS: raise TaskEventError(f"unknown event kind {kind!r}")
    if not task_id or not member: raise TaskEventError("an event needs task_id and member")
    if phase is not None and phase not in PHASES: raise TaskEventError(f"unknown phase {phase!r}")
    if effect is not None and effect not in EFFECTS: raise TaskEventError(f"unknown effect {effect!r}")
    _ensure()
    tenant = _tenant(tenant); member = str(member)[:80]; task_id = str(task_id)[:120]
    text = safe_text(summary)
    if not text and kind != "heartbeat": raise TaskEventError("an event needs a summary")
    ev = _evidence(evidence)
    if kind == "outcome_verified" and not ev: raise TaskEventError("outcome_verified needs evidence (what was observed)")
    if kind != "outcome_verified" or not ev:
        bad = claims_unevidenced(text)
        if bad: raise TaskEventError(f"'{bad[0]}' claims an outcome; only an outcome_verified event with evidence may say that")
    if effect == "verified" and kind != "outcome_verified": raise TaskEventError("effect=verified only on outcome_verified")
    final = (kind in FINAL_BY_DEFAULT) if final is None else bool(final)
    phase = phase or DEFAULT_PHASE.get(kind)
    now = time.time(); occurred = float(occurred or now)
    dd = str(dedupe)[:200] if dedupe else "u:" + uuid.uuid4().hex
    # seq = max + 1 inside the same INSERT statement: SQLite runs it under its write lock, so concurrent writers never share a seq
    n = db.xn("INSERT OR IGNORE INTO task_events(tenant,member,seq,task_id,action_id,kind,phase,summary,actor,account,source,source_seq,effect,"
              "evidence,final,dedupe,occurred,recorded) SELECT ?,?,COALESCE(MAX(seq),0)+1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,? FROM task_events "
              "WHERE tenant=? AND member=?",
              (tenant, member, task_id, (str(action_id)[:160] if action_id else None), kind, phase, text, safe_text(actor, 80),
               safe_text(account, 120) if account else None, str(source or "")[:40], int(source_seq) if source_seq is not None else None,
               effect, json.dumps(ev) if ev else None, int(final), dd, occurred, now, tenant, member))
    if n != 1:
        row = db.q("SELECT * FROM task_events WHERE tenant=? AND member=? AND dedupe=?", (tenant, member, dd), one=True)
        if row is None: raise TaskEventError("event was not stored")
        out = _row(row); out["duplicate"] = True; return out
    row = db.q("SELECT * FROM task_events WHERE tenant=? AND member=? AND dedupe=?", (tenant, member, dd), one=True)
    _project(row, title=title, hb_ttl=hb_ttl, thread_id=_chat_thread(thread_id))
    out = _row(row); out["duplicate"] = False; return out


def safe_emit(kind, **kw):
    """emit() that never raises into the caller's work (progress must not break execution). Returns the event or None."""
    try: return emit(kind, **kw)
    except Exception: return None


def _project(row, title=None, hb_ttl=None, thread_id=None):
    t, m, tid = row["tenant"], row["member"], row["task_id"]
    cur = db.q("SELECT * FROM task_progress WHERE tenant=? AND member=? AND task_id=?", (t, m, tid), one=True)
    now = time.time()
    if cur is None:
        db.x("INSERT OR IGNORE INTO task_progress(tenant,member,task_id,title,source,phase,last_kind,last_summary,last_seq,last_source_seq,heartbeat,"
             "hb_ttl,final,final_kind,effects,started,updated,thread_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
             (t, m, tid, safe_text(title or row["summary"], 160), row["source"], row["phase"] or "preparing", row["kind"], row["summary"], row["seq"],
              row["source_seq"], now, float(hb_ttl or HB_TTL_S), row["final"], row["kind"] if row["final"] else None,
              json.dumps(_effects_add({}, row)), now, now, thread_id))
        return
    if thread_id and not (cur["thread_id"] if "thread_id" in cur.keys() else None):
        db.x("UPDATE task_progress SET thread_id=? WHERE tenant=? AND member=? AND task_id=? AND (thread_id IS NULL OR thread_id='')",
             (thread_id, t, m, tid))
    effects = _effects_add(json.loads(cur["effects"] or "{}"), row)
    late = (row["source_seq"] is not None and cur["last_source_seq"] is not None and row["source_seq"] < cur["last_source_seq"])         or (cur["last_seq"] is not None and row["seq"] < cur["last_seq"])
    if cur["final"] or late or row["kind"] == "heartbeat":
        # final stays final; a late event never moves the state backwards; a heartbeat only proves liveness
        hb = now if (row["kind"] == "heartbeat" or not late) and not cur["final"] else cur["heartbeat"]
        db.x("UPDATE task_progress SET effects=?, heartbeat=?, updated=? WHERE tenant=? AND member=? AND task_id=?", (json.dumps(effects), hb, now, t, m, tid))
        return
    db.x("UPDATE task_progress SET phase=COALESCE(?, phase), last_kind=?, last_summary=?, last_seq=?, last_source_seq=COALESCE(?, last_source_seq), "
         "heartbeat=?, hb_ttl=COALESCE(?, hb_ttl), final=?, final_kind=?, effects=?, updated=?, title=COALESCE(?, title) WHERE tenant=? AND member=? AND task_id=?",
         (row["phase"], row["kind"], row["summary"], row["seq"], row["source_seq"], now, float(hb_ttl) if hb_ttl else None, row["final"],
          row["kind"] if row["final"] else None, json.dumps(effects), now, safe_text(title, 160) if title else None, t, m, tid))


def _effects_add(effects: dict, row) -> dict:
    eff = row["effect"]
    if row["action_id"] and eff and eff != "none":
        prev = effects.get(row["action_id"], {})
        rank = {"submitted": 1, "unknown": 2, "verified": 3}
        if rank.get(eff, 0) >= rank.get(prev.get("effect"), 0):
            effects[row["action_id"]] = {"effect": eff, "summary": row["summary"], "seq": row["seq"]}
    return effects


def heartbeat(*, task_id, member, tenant=None, source="", ttl=None, summary="Still working", now=None):
    """Liveness for a working task: updates the projection; appends a heartbeat event at most every HB_EVENT_EVERY_S."""
    _ensure()
    tenant = _tenant(tenant); now = now or time.time()
    cur = db.q("SELECT * FROM task_progress WHERE tenant=? AND member=? AND task_id=?", (tenant, str(member), str(task_id)), one=True)
    if cur is None or cur["final"]: return None
    last = db.q("SELECT MAX(recorded) t FROM task_events WHERE tenant=? AND member=? AND task_id=? AND kind='heartbeat'", (tenant, str(member), str(task_id)), one=True)["t"]
    if last and now - last < HB_EVENT_EVERY_S:
        db.x("UPDATE task_progress SET heartbeat=?, hb_ttl=COALESCE(?, hb_ttl) WHERE tenant=? AND member=? AND task_id=?", (now, ttl, tenant, str(member), str(task_id)))
        return None
    return safe_emit("heartbeat", task_id=task_id, member=member, tenant=tenant, summary=summary, source=source, hb_ttl=ttl, actor="system")


# ------------------------------------------------------------------ read
def _row(r) -> dict:
    d = dict(r); d["final"] = bool(d.get("final"))
    d["evidence"] = json.loads(d["evidence"]) if d.get("evidence") else {}
    d.pop("id", None)
    return d


def events(tenant, member, after=0, task_id=None, limit=200, include_heartbeats=False) -> list[dict]:
    _ensure()
    sql = "SELECT * FROM task_events WHERE tenant=? AND member=? AND seq>?"
    args: list = [_tenant(tenant), str(member), int(after or 0)]
    if task_id: sql += " AND task_id=?"; args.append(str(task_id))
    if not include_heartbeats: sql += " AND kind!='heartbeat'"
    sql += " ORDER BY seq LIMIT ?"; args.append(max(1, min(int(limit or 200), 500)))
    return [_row(r) for r in db.q(sql, tuple(args))]


def last_seq(tenant, member) -> int:
    _ensure()
    r = db.q("SELECT COALESCE(MAX(seq),0) s FROM task_events WHERE tenant=? AND member=?", (_tenant(tenant), str(member)), one=True)
    return int(r["s"])


LABELS = {"preparing": "Preparing", "executing": "Working", "waiting": "Waiting", "confirmed": "Confirmed", "unknown": "Outcome unknown", "stopped": "Stopped"}


def display(p: dict, now=None) -> dict:
    """The chat's rendering contract for one task: label, stale flag, honest final sentence with effects already submitted/unknown."""
    now = now or time.time()
    eff = json.loads(p.get("effects") or "{}") if isinstance(p.get("effects"), str) else (p.get("effects") or {})
    verified = [v["summary"] for v in eff.values() if v["effect"] == "verified"]
    unknown = [v["summary"] for v in eff.values() if v["effect"] in ("unknown", "submitted")]
    phase = p.get("phase") or "preparing"
    age = now - float(p.get("heartbeat") or p.get("updated") or now); ttl = float(p.get("hb_ttl") or HB_TTL_S)
    stale = (not p.get("final")) and phase in WORKING and age > ttl
    label = LABELS.get(phase, phase)
    if p.get("final"):
        fk = p.get("final_kind")
        label = {"canceled": "Cancelled", "failed": "Stopped", "outcome_verified": "Confirmed", "outcome_unknown": "Outcome unknown"}.get(fk, label)
    elif stale: label = "No recent activity"
    elif phase == "waiting":
        label = "Needs you" if p.get("last_kind") in ("intervention_needed", "approval_requested") else "Waiting"
    parts = []
    if p.get("final") and p.get("final_kind") in ("canceled", "failed"):
        if verified: parts.append("Confirmed before it stopped: " + "; ".join(verified[:3]) + ".")
        if unknown: parts.append("Submitted but not confirmed (check before trying again): " + "; ".join(unknown[:3]) + ".")
        if not verified and not unknown: parts.append("Nothing had been submitted.")
    elif stale:
        parts.append(f"No heartbeat for {int(age)}s: the worker may have stopped. Nothing new is being done until it reports again.")
    return {"label": label, "phase": phase, "stale": stale, "final": bool(p.get("final")), "working": (not p.get("final")) and phase in WORKING and not stale,
            "effects_note": " ".join(parts), "verified": verified, "unverified": unknown}


def tasks(tenant, member, limit=20, now=None, reconcile=True) -> list[dict]:
    _ensure()
    tenant = _tenant(tenant); now = now or time.time()
    if reconcile: reconcile_stale(tenant, member, now)
    rows = db.q("SELECT * FROM task_progress WHERE tenant=? AND member=? ORDER BY updated DESC LIMIT ?", (tenant, str(member), max(1, min(int(limit), 100))))
    out = []
    for r in rows:
        d = dict(r); d["final"] = bool(d["final"]); d["effects"] = json.loads(d["effects"] or "{}")
        d["display"] = display(r, now)
        d["thread_id"] = d.get("thread_id") or _goal_thread(d.get("task_id"), d.get("source"))
        out.append(d)
    return out

def _goal_thread(task_id, source):
    """The chat that started a goal, or None. Other chats must not show its live progress."""
    if (source or "") not in ("goal", "goal_engine") and not str(task_id or "").startswith("goal:"): return None
    key = str(task_id or "")
    key = key.split(":", 1)[1] if key.startswith("goal:") else key
    if not key: return None
    try:
        row = db.q("SELECT thread_id FROM goal_runs WHERE id=? OR goal_id=? ORDER BY created DESC LIMIT 1", (key, key), one=True)
    except Exception: return None
    return (row or {}).get("thread_id")


def reconcile_stale(tenant, member=None, now=None) -> int:
    """A working task whose heartbeat stopped for STALE_UNKNOWN_FACTOR x TTL gets ONE non-final outcome_unknown. Never replays anything."""
    _ensure()
    now = now or time.time(); n = 0
    sql = "SELECT * FROM task_progress WHERE tenant=? AND final=0 AND phase IN ('preparing','executing')"
    args: list = [_tenant(tenant)]
    if member is not None: sql += " AND member=?"; args.append(str(member))
    for r in db.q(sql, tuple(args)):
        ttl = float(r["hb_ttl"] or HB_TTL_S)
        if now - float(r["heartbeat"] or r["updated"] or now) <= STALE_UNKNOWN_FACTOR * ttl: continue
        e = safe_emit("outcome_unknown", task_id=r["task_id"], member=r["member"], tenant=r["tenant"], actor="system", source="reconcile",
                      summary="Stopped hearing from the worker. Anything it was in the middle of may or may not have happened; nothing is retried automatically.",
                      dedupe=f"stale:{r['task_id']}:{r['last_seq']}", final=False)
        if e and not e.get("duplicate"): n += 1
    return n


def forget_member(tenant, member) -> int:
    """Delete one member's progress history (the member's own deliberate deletion)."""
    _ensure()
    t = _tenant(tenant)
    n = db.xn("DELETE FROM task_events WHERE tenant=? AND member=?", (t, str(member)))
    db.x("DELETE FROM task_progress WHERE tenant=? AND member=?", (t, str(member)))
    return n
