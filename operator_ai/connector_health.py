"""Phase H (15 Dec 2026): connector health. "Connected" means PROVEN working: a real read-only call to the provider passed for the
connection as it is stored now. Anything else says exactly what is missing and names the one button that fixes it.

  health(cid)          the one health record a card shows: {state, label, text, fix, checked_at}. No network call.
  check(cid, by)       run the read-only test now (connections.test) and return health(cid).
  sweep(now)           scheduler tick: re-test connections whose last check is older than RECHECK_S, a few per tick.
  note_failure(...)    an action failed at the provider for a login/permission reason: record it once, so the card says
                       "Needs reconnecting" instead of a silent failure or a loop.
  preflight(aid)       what to tell the member BEFORE a job uses a connector that is known to be unhealthy (None = go ahead).
  overview()           owner view: every connected connector in every workspace, names and states only.
  capabilities(aid)    what chat can really do through a connector (reads / writes), from the area's own op table.

Switch: OPERATOR_CONNECTOR_HEALTH=0 turns the new behaviour off (cards and jobs behave as before this phase). Values, tokens and
raw provider errors never appear in anything this module returns."""
import os, re, time
from . import connections, db

FLAG = "OPERATOR_CONNECTOR_HEALTH"
def on(): return (os.environ.get(FLAG) or "1").strip().lower() not in ("0", "off", "false", "no")

RECHECK_S = float(os.environ.get("OPERATOR_CONNECTOR_RECHECK_S", str(6 * 3600)))   # scheduled re-test of a healthy connection
RETRY_S = float(os.environ.get("OPERATOR_CONNECTOR_RETRY_S", str(30 * 60)))        # re-test after a provider-side problem
SWEEP_MAX = 2                                                                       # connections re-tested per workspace per tick
SWEEP_EVERY_S = 300                                                                 # the sweep looks at a workspace at most this often

STATES = ("working", "needs_reconnect", "missing_permission", "provider_problem", "needs_setup", "not_tested", "not_connected")
LABEL = {"working": "Connected and working", "needs_reconnect": "Needs reconnecting", "missing_permission": "Missing permission",
         "provider_problem": "Provider problem, try later", "needs_setup": "One step left", "not_tested": "Checking the connection",
         "not_connected": "Not connected"}
FIX = {"working": None,
       "needs_reconnect": {"action": "reconnect", "label": "Reconnect"},
       "missing_permission": {"action": "reconnect", "label": "Grant permission"},
       "provider_problem": {"action": "test", "label": "Check again"},
       "needs_setup": {"action": "reconnect", "label": "Finish setup"},
       "not_tested": {"action": "test", "label": "Check now"},
       "not_connected": {"action": "connect", "label": "Connect"}}
TEXT = {"working": "",
        "needs_reconnect": "The sign-in has expired or was removed. Press Reconnect and sign in again.",
        "missing_permission": "A permission is missing. Press Grant permission and approve everything it asks for.",
        "provider_problem": "The provider isn't answering right now. Nothing is wrong on your side; try again in a few minutes.",
        "needs_setup": "One more step is needed before this can be used.",
        "not_tested": "The first check hasn't run yet. Press Check now.",
        "not_connected": ""}

# A failed test's plain sentence (connections.plain_test_message) or an action's error kind / HTTP code -> one health state.
_AUTH = re.compile(r"\b401\b|rejected (?:these details|the login)|expired|revoked|invalid[_ ]grant|invalid[_ ]token|unauthori[sz]ed|sign[- ]in again|reconnect", re.I)
_PERM = re.compile(r"\b403\b|refused access|permission|scope|not allowed|forbidden|missing access", re.I)
_PROV = re.compile(r"\b(?:429|5\d\d)\b|rate[- ]limit|no answer|in time|timed out|timeout|couldn't reach|error on its side|may be down|busy|try (?:the test )?again in", re.I)
def kind_of(ok, message="", kind=None, code=None):
    """working | needs_reconnect | missing_permission | provider_problem | needs_setup for one test or action outcome."""
    if ok: return "working"
    try: code = int(code) if code is not None else None
    except (TypeError, ValueError): code = None
    if kind in ("auth",) or code == 401: return "needs_reconnect"
    if kind in ("permission", "reconnect") or code == 403: return "missing_permission"
    if kind in ("network", "rate_limit", "provider", "unknown") or code == 429 or (code or 0) >= 500: return "provider_problem"
    m = str(message or "")
    if _PROV.search(m): return "provider_problem"
    if _AUTH.search(m): return "needs_reconnect"
    if _PERM.search(m): return "missing_permission"
    return "needs_setup"

def _areas(cid):
    try:
        from . import exec_hub as hub
        hub.load_areas()
        return [aid for aid, a in hub.AREAS.items() if a.get("conn") == cid]
    except Exception: return []

def _missing_scopes(cid):
    try:
        from . import exec_hub as hub
        for aid in _areas(cid):
            if hub.missing_scopes(aid): return True
    except Exception: pass
    return False

def _rec(state, text="", at=None):
    return {"state": state, "label": LABEL[state], "text": (text or TEXT[state])[:240], "fix": FIX[state], "checked_at": at, "ok": state == "working"}

def health(cid, v=None):
    """The one health record for a connection as stored now. No network call. With the switch off: 'working' whenever the details are saved."""
    cid = connections.canon(cid)
    if cid not in connections.CONN or not connections.has(cid): return _rec("not_connected")
    if not on(): return _rec("working")
    v = connections._load() if v is None else v
    flag = connections._flag(cid, v)
    if connections.refresh_unavailable(cid, v): return _rec("provider_problem")
    if flag in ("refresh_failed", "revoked"): return _rec("needs_reconnect")
    t = (v.get("_tests") or {}).get(cid)
    gen = int((v.get(connections.GEN_KEY) or {}).get(cid) or 0)
    if not t or int(t.get("gen") or 0) != gen: return _rec("not_tested")
    at = t.get("ts") if isinstance(t.get("ts"), (int, float)) else None
    if t.get("ok"):
        if _missing_scopes(cid): return {**_rec("missing_permission", at=at), "source": "scopes"}   # per-op checks decide what still runs
        return _rec("working", at=at)
    st = t.get("health") if t.get("health") in STATES else kind_of(False, t.get("message"))
    # a setup step is specific to the connector ("No server picked: press Connect again..."): show the test's own plain sentence
    return _rec(st, _plain(t.get("message")) if st == "needs_setup" else "", at)

_RAW = re.compile(r"Traceback|\b[A-Z][A-Za-z]+(?:Error|Exception)\b|\{.*\}|OPERATOR_[A-Z0-9_]+|https?://\S+")
def _plain(msg):
    """A test's sentence, safe for a member: no exception names, JSON, env names or URLs. Empty when nothing safe is left."""
    m = str(msg or "").strip()
    if not m or _RAW.search(m): return ""
    try:
        from . import provider_scrub
        m = provider_scrub.scrub(m) if hasattr(provider_scrub, "scrub") else m
    except Exception: pass
    return m

def check(cid, by="system"):
    """Run the read-only test now and return the health record (plus the test's own result under 'test')."""
    cid = connections.canon(cid)
    if not connections.has(cid): return {**_rec("not_connected"), "test": None}
    res = connections.test(cid, by)
    return {**health(cid), "test": {"ok": bool(res.get("ok")), "ran": bool(res.get("ran")), "message": res.get("message")}}

def note_failure(cid, kind=None, code=None, message="", by="exec_hub", *, expected_gen=None):
    """An action just failed at the provider because of the login or a permission: store that as the connection's latest check, once.
    Only auth / permission failures are recorded (a busy provider or a bad id says nothing about the connection)."""
    if not on() or not cid: return None
    st = kind_of(False, "", kind, code)
    if st not in ("needs_reconnect", "missing_permission"): return None
    cid = connections.canon(cid)
    try:
        with connections.writing():
            v = connections._load()
            t = (v.get("_tests") or {}).get(cid) or {}
            gen = int((v.get(connections.GEN_KEY) or {}).get(cid) or 0)
            if expected_gen is not None and expected_gen != gen: return None
            if t and not t.get("ok") and int(t.get("gen") or 0) == gen and t.get("health") == st: return st   # already recorded: never a loop of notices
            v.setdefault("_tests", {})[cid] = {"ok": False, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ts": time.time(), "gen": gen, "health": st,
                                              "message": TEXT[st]}
            connections._save(v)
        connections.add_notice(cid, st, f"{connections.CONN[cid]['label']}: {LABEL[st].lower()}. {TEXT[st]}", by)
        db.audit(by, "connection_health", f"connection:{cid}", st)
    except Exception: return None
    return st

_rechecked = {}
RECHECK_GAP_S = 60
def preflight(aid):
    """Before a job uses a connector: None when it may go ahead, else {message, fix, kind} in plain words. A healthy or untested
    connection costs no call here. One already known to be bad gets ONE fresh read-only check (at most once a minute) so a login that
    works again is never left blocked; if it is still bad the job stops here with the fix. A provider-side blip never blocks."""
    if not on(): return None
    try:
        from . import exec_hub as hub
        a = hub.AREAS[aid]; cid = a.get("conn")
    except Exception: return None
    if not cid or not connections.has(cid): return None
    h = health(cid)
    if h["state"] not in ("needs_reconnect", "missing_permission") or h.get("source") == "scopes": return None
    key = (_ws_key(), connections.canon(cid), connections.generation(cid))
    if connections._flag(cid) not in ("refresh_failed", "revoked") and time.time() - _rechecked.get(key, 0) >= RECHECK_GAP_S:
        _rechecked[key] = time.time()
        try:
            connections.test(cid, "health-check"); h = health(cid)
        except Exception: pass
        if h["state"] not in ("needs_reconnect", "missing_permission"): return None
    lab = a["label"]
    return {"message": f"{lab} needs attention before I can use it, so nothing ran and nothing was sent. {h['text']}".strip(),
            "fix": f"Open Connections and press {h['fix']['label']} on {lab}, then ask again.", "kind": "reconnect", "state": h["state"]}

def _ws_key():
    try:
        from . import tenancy
        return (tenancy.current() or {}).get("id") or "_owner"
    except Exception: return "_owner"

_last_sweep = {}
def sweep(now=None, force=False):
    """Scheduler tick (per workspace): re-test up to SWEEP_MAX connections whose last check is stale. Returns how many were re-tested.
    On its own it only runs on the hosted server (never from a test or a local run); force=True runs it anywhere."""
    if not on(): return 0
    if not force and (not os.environ.get("RENDER") or os.environ.get("PYTEST_CURRENT_TEST")): return 0
    now = now or time.time()
    try:
        from . import tenancy
        key = (tenancy.current() or {}).get("id") or "_owner"
    except Exception: key = "_owner"
    if not force and now - _last_sweep.get(key, 0) < SWEEP_EVERY_S: return 0
    _last_sweep[key] = now
    try: v = connections._load()
    except Exception: return 0
    due = []
    for cid, c in list(connections.CONN.items()):
        if not c.get("test") or not connections.has(cid): continue
        retry = connections.refresh_unavailable(cid, v)
        if not retry and connections._flag(cid, v) in ("refresh_failed", "revoked"): continue
        t = (v.get("_tests") or {}).get(cid) or {}
        gen = int((v.get(connections.GEN_KEY) or {}).get(cid) or 0)
        ts = t.get("ts") if isinstance(t.get("ts"), (int, float)) and int(t.get("gen") or 0) == gen else 0
        st = "working" if t.get("ok") else (t.get("health") or kind_of(False, t.get("message"))) if ts else "not_tested"
        if retry: st = "provider_problem"
        if st in ("needs_reconnect", "missing_permission", "needs_setup"): continue  # waits for the member's fix; re-testing can't change it
        if now - ts >= (RECHECK_S if st == "working" else RETRY_S): due.append((ts, cid))
    n = 0
    for _ts, cid in sorted(due)[:SWEEP_MAX]:
        try: connections.test(cid, "health-check"); n += 1
        except Exception: pass
    return n

# ------------------------------------------------------------------ the nightly check (Phase H, part 2)
NIGHT_FROM, NIGHT_TO = 2, 5     # UK clock hours: the nightly pass starts on the first scheduler tick in this window
NIGHT_MAX = 40                  # connections checked per workspace per night (every one a single read-only call)
NIGHT_KEY = "_nightly"          # reserved vault key: {"day": "YYYY-MM-DD", "at": ts, "checked": n, "flags": {cid: state}}
FLAG_STATES = ("needs_reconnect", "missing_permission", "provider_problem")

def _uk(now):
    import datetime as _dt
    from zoneinfo import ZoneInfo
    return _dt.datetime.fromtimestamp(now, ZoneInfo("Europe/London"))

def _ws_name():
    try:
        from . import tenancy
        cur = tenancy.current() or {}
        return str(cur.get("name") or cur.get("id") or "Owner workspace")[:60]
    except Exception: return "Owner workspace"

def nightly(now=None, force=False):
    """Once a night per workspace: ONE read-only check of every connected connector, then flag the ones that are not working.
      - the workspace owner gets one notice per connector when it turns bad (never one a night for the same problem);
      - the platform owner gets one alert per bad connector through the ops alert sink (when one is set up), cleared when it works again;
      - the result is kept (names and states only) for the owner's health page: last_nightly().
    A busy provider is only flagged when it was also unreachable the night before. Nothing is written to any provider. Returns how many
    connections were checked. On its own this runs only on the hosted server, in the night window; force=True runs it now, anywhere."""
    if not on(): return 0
    if not force and (not os.environ.get("RENDER") or os.environ.get("PYTEST_CURRENT_TEST")): return 0
    now = now or time.time(); t = _uk(now); day = t.strftime("%Y-%m-%d")
    if not force and not (NIGHT_FROM <= t.hour < NIGHT_TO): return 0
    try:
        with connections.writing():
            v = connections._load()
            prev = v.get(NIGHT_KEY) if isinstance(v.get(NIGHT_KEY), dict) else {}
            if not force and prev.get("day") == day: return 0
            v[NIGHT_KEY] = {**prev, "day": day, "at": now}
            connections._save(v)
    except Exception: return 0
    before = prev.get("flags") if isinstance(prev.get("flags"), dict) else {}
    flags, n, ws = {}, 0, _ws_name()
    for cid, c in list(connections.CONN.items()):
        if not c.get("test") or not connections.has(cid): continue
        if n < NIGHT_MAX and (connections._flag(cid) not in ("refresh_failed", "revoked") or connections.refresh_unavailable(cid)):   # one already marked for reconnecting is not asked again
            try: connections.test(cid, "nightly-check"); n += 1
            except Exception: pass
        st = health(cid)["state"]
        if st not in FLAG_STATES: continue
        if st == "provider_problem" and before.get(cid) not in FLAG_STATES and before.get(f"~{cid}") != "provider_problem":
            flags[f"~{cid}"] = "provider_problem"; continue   # first night unreachable: remembered, not flagged yet
        flags[cid] = st
    for cid, st in flags.items():
        if cid.startswith("~"): continue
        lab = connections.CONN[cid]["label"]
        if before.get(cid) != st:   # turned bad (or changed kind) since last night: tell the workspace owner once
            try: connections.add_notice(cid, st, f"{lab}: {LABEL[st].lower()}. {TEXT[st]}", "nightly-check")
            except Exception: pass
        _owner_alert(f"connector:{ws}:{cid}", f"Nightly connector check: {lab} in '{ws}' is '{LABEL[st]}'. {TEXT[st]}")
    for cid in before:
        if not cid.startswith("~") and cid not in flags: _owner_clear(f"connector:{ws}:{cid}")
    try:
        with connections.writing():
            v = connections._load(); v[NIGHT_KEY] = {"day": day, "at": now, "checked": n, "flags": flags}; connections._save(v)
    except Exception: pass
    try: db.audit("nightly-check", "connector_nightly", f"workspace:{ws}", f"checked={n} flagged={sum(1 for k in flags if not k.startswith('~'))}")
    except Exception: pass
    return n

def _owner_alert(key, text):
    try:
        from . import ops_alerts
        return ops_alerts.alert(key, text)
    except Exception: return None

def _owner_clear(key):
    try:
        from . import ops_alerts
        return ops_alerts.clear(key)
    except Exception: return None

def last_nightly():
    """This workspace's last nightly check: {day, checked_at, checked, flagged: [{id, connector, state, status, fix}]}. Names and states only."""
    try: v = connections._load(); r = v.get(NIGHT_KEY)
    except Exception: v, r = {}, None
    if not isinstance(r, dict) or not r.get("day"): return {"day": None, "checked_at": None, "checked": 0, "flagged": []}
    kept = lambda cid: bool(v.get(cid)) or bool((v.get("_oauth") or {}).get(cid))   # a connection the member has since removed is not still flagged
    fl = [{"id": cid, "connector": connections.CONN[cid]["label"], "state": st, "status": LABEL[st], "fix": (FIX[st] or {}).get("label")}
          for cid, st in sorted((r.get("flags") or {}).items()) if not cid.startswith("~") and cid in connections.CONN and st in LABEL and kept(cid)]
    return {"day": r.get("day"), "checked_at": r.get("at"), "checked": int(r.get("checked") or 0), "flagged": fl}

def nightly_overview():
    """Owner view of the last nightly check in every workspace (a member: their own only): [{workspace, day, checked, flagged}]."""
    rows = []
    def _here(ws): rows.append({"workspace": ws, **last_nightly()})
    try:
        from . import tenancy
        cur = tenancy.current()
        if cur and cur.get("kind") == "client": _here(cur.get("name") or cur.get("id") or "This workspace"); return rows
        _here("Owner workspace")
        for t in tenancy.all_tenants() or []:
            try:
                with tenancy.use(t["id"]): _here(t.get("name") or t["id"])
            except Exception: continue
    except Exception: _here("This workspace")
    return rows

def overview():
    """Owner dashboard: one row per connected connector per workspace: {workspace, id, label, state, label_text, checked_at}. Names only."""
    rows = []
    def _here(ws):
        try: v = connections._load()
        except Exception: return
        for cid, c in list(connections.CONN.items()):
            if not connections.has(cid): continue
            h = health(cid, v)
            rows.append({"workspace": ws, "id": cid, "connector": c["label"], "state": h["state"], "status": h["label"], "checked_at": h["checked_at"]})
    try:
        from . import tenancy
        cur = tenancy.current()
        if cur and cur.get("kind") == "client":   # a member only ever sees their own workspace
            _here(cur.get("name") or cur.get("id") or "This workspace"); return rows
        _here("Owner workspace")
        for t in tenancy.all_tenants() or []:
            try:
                with tenancy.use(t["id"]): _here(t.get("name") or t["id"])
            except Exception: continue
    except Exception: _here("This workspace")
    return rows

def capabilities(aid=None):
    """What chat can really do through each connector, from the op table itself: {area: {label, reads: [...], writes: [...]}}."""
    from . import exec_hub as hub
    hub.load_areas(); out = {}
    for k, a in hub.AREAS.items():
        if aid and k != aid: continue
        if a.get("hidden"): continue
        reads, writes = [], []
        for op, o in a["ops"].items():
            try: text = str(o["describe"]({}))[:120]
            except Exception: text = op.replace("_", " ")
            (reads if not o.get("gate") and not o.get("setup") and hub.is_read(k, op, {}) else writes).append({"op": op, "what": text})
        out[k] = {"label": a["label"], "reads": reads, "writes": writes}
    return out
