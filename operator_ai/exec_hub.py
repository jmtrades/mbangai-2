"""Executor hub (31 Oct): one way for every outside system to actually do the work, beyond Meta.
Areas (operator_ai/areas/*.py) register ops. Each op builds REAL provider requests through `Http`; what answers them depends on the mode:
 - PRACTICE (default): the same requests are answered by the area's simulator, labelled "PRACTICE (simulated, nothing sent or spent)".
 - LIVE: only when the area's connection (connections.py vault, per workspace) is complete AND the owner switched that area live.
Gates: an op marked send/spend/post/publish goes on a one-tap owner approval card (and the approval queue) unless the owner turned on
that area's standing permission (OFF by default; spend areas also need a daily cap). Reads and internal CRM writes never wait; pausing ads (touches the ad account) and CRM tags (can fire the CRM's own automations) wait for the tap.
Every call is audited (names, never secret values), retried with backoff on 429/5xx, mapped to plain-English errors, and an identical
op proposed again within 15 minutes returns the first action instead of running twice (idempotency)."""
from __future__ import annotations
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import contextvars, hashlib, json, os, re, secrets, threading, time
from . import connections, db, settings
from . import spend_guard as SG

def _count_429():   # observability only: never changes the outcome of a call
    try:
        from . import metrics
        metrics.incr("provider_429s")
    except Exception: _sw.note("exec_hub._count_429")

SYNC = False                 # tests: run approved actions inline
SLEEP = time.sleep           # tests patch this so backoff costs nothing
APPROVAL_TTL = 7 * 86400
IDEM_WINDOW = 15 * 60
GATES = ("send", "spend", "post", "publish", "change", "write")   # change: edits to a live ad account (pause); write: any other write to a connected outside account (sheet rows, Stripe products/links)
AREAS: dict[str, dict] = {}
# Package 41: every external WRITE waits for the owner's tap (live or labelled PRACTICE; the card says which) and is bound to exactly
# what was shown. Unknown outcomes (the request went out, the answer never came) are held as status "unknown": no automatic retry,
# no invented ids; reconcile() only ever reads back.
CRED_SUPPLIER = "vault"      # the one credential supplier a live action may use: this workspace's own vault

class ExError(Exception):
    def __init__(self, msg, fix="", kind="provider", code=None, retry=False):
        super().__init__(msg); self.fix, self.kind, self.code, self.retry = fix, kind, code, retry
    def public(self): return {"message": str(self), "fix": self.fix, "kind": self.kind, "code": self.code, "retry": bool(self.retry)}

class SetupNeeded(ExError):
    def __init__(self, area):
        a = AREAS[area]; login = connections.CONN[a["conn"]]["login"]; login = login[:1].lower() + login[1:] if login[:4] == "Your" else login
        if not re.match(r"(?i)(your|the|a|an|any)\b", login): login = "the " + login   # t984u live: "needs Google account that owns..." read wrong
        note = _setup_note(a["conn"])
        if note:   # t947u: signed in, one step left (e.g. Whop: which business): say that, not "isn't connected"
            super().__init__(f"{a['label']} is signed in but not finished, so nothing ran. {note}", note, "setup"); return
        super().__init__(f"{a['label']} isn't connected yet, so nothing ran and nothing was sent, posted or charged. Setting it up needs {login}: "
                         f"say 'connect {a['label']}' and I'll show you exactly what to paste.", connections.needs(a["conn"]), "setup")

def _setup_note(cid):
    from . import oauth_connect as oc, swallowed as _sw
    try: return oc.setup_note(cid)
    except Exception: _sw.note("exec_hub.setup_note"); return ""

# ------------------------------------------------------------------ registry
def area(aid, label, conn, ops, practice, live_note="", spend=False, test=None, mode_fn=None, hidden=False, live_needs_test=False):
    """ops: {op: {"gate": None|send|spend|post|publish, "run": fn(h, payload, ctx) -> dict, "describe": fn(payload) -> str, "money": fn(payload)->float|None}}
    practice: fn(method, url, body) -> provider-shaped JSON for the simulator."""
    AREAS[aid] = {"id": aid, "label": label, "conn": conn, "ops": ops, "practice": practice, "live_note": live_note, "spend": spend, "test": test,
                  "mode_fn": mode_fn, "hidden": hidden, "live_needs_test": live_needs_test}   # mode_fn: area follows another switch (ads fixes follow the analysis source); hidden: not a card of its own

def _init():
    db.x("""CREATE TABLE IF NOT EXISTS ex_actions(id TEXT PRIMARY KEY, area TEXT, op TEXT, status TEXT, mode TEXT, payload TEXT, summary TEXT,
            idem TEXT, created REAL, by TEXT, thread_id INTEGER, qid INTEGER, decided REAL, decided_by TEXT, result TEXT, error TEXT, calls TEXT, auto INTEGER DEFAULT 0)""")
    db.x("CREATE INDEX IF NOT EXISTS ex_actions_idem ON ex_actions(idem)")
    add_columns("ex_actions", ("binding TEXT", "session TEXT"))   # binding: sha256 of tenant+actor+session+op+payload+connection generation+supplier; session: hash of the proposing sign-in

def add_columns(table, defs):
    """Idempotent, race-safe ALTER TABLE ... ADD COLUMN for the columns Package 41 added (two workers/threads may migrate at once)."""
    import sqlite3
    cols = {r["name"] for r in db.q(f"PRAGMA table_info({table})")}
    for c in defs:
        if c.split()[0] in cols: continue
        try: db.x(f"ALTER TABLE {table} ADD COLUMN {c}")
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e).lower(): raise

AREA_MODULES = ["google_ads", "tiktok_ads", "email_send", "sms_send", "social_meta", "ghl_full", "booking", "calendly", "stripe_pay", "sheets", "notify", "community_live", "publish_site", "social_schedule", "ads_fix", "clients", "domain_registrar", "webinar", "microsoft", "notion", "airtable", "clickup", "asana", "dropbox", "monday", "mailchimp", "klaviyo", "typeform", "kit", "close_crm", "salesforce", "pipedrive", "keap", "activecampaign", "clickfunnels", "community_discord", "pinterest", "linkedin", "paypal_pay", "square_pay", "whop", "quickbooks", "xero", "canva", "vimeo", "tiktok_content", "figma"]

def fmt_money(v, cur=""):
    """Every amount the hub shows: two decimals, thousands separators, optional ISO code ('GBP 97.00')."""
    try: n = f"{float(v):,.2f}"
    except (TypeError, ValueError): return str(v)
    return f"{str(cur).upper()} {n}".strip()
def load_areas():
    import importlib
    for n in AREA_MODULES:
        try: importlib.import_module(f".areas.{n}", __package__)
        except ModuleNotFoundError as e:
            if not (e.name or "").endswith(f"areas.{n}"): raise

# ------------------------------------------------------------------ mode, switches, standing permission
def connected(aid): return True if AREAS[aid]["conn"] is None else connections.has(AREAS[aid]["conn"])   # conn None: the app itself does the work (hosted pages)
def _real():
    from . import live_ops
    return live_ops.no_fakes()
def live_on(aid):
    """t1043u (11 Dec): a CONNECTED area is live for everyone (owner and member workspaces, demo flag or not) unless the owner switched
    it off, or its last connection test failed. Sends/spends/posts still wait for the approval tap. Never practice by default."""
    return _live_flag(aid, settings.get(f"ex_live_{aid}", None))


def _live_flag(aid, v):
    if v is False: return False
    if v is True: return True
    c = AREAS[aid].get("conn")
    if c is not None:
        try:
            t = connections.last_test(c)
            if t and not t.get("ok"): return False   # a FAILING test still blocks live (untested is fine: connected = live)
        except Exception:
            _sw.note("exec_hub.live_on")
    return True
def _test_passed(aid):
    c = AREAS[aid].get("conn")
    if c is None: return True
    t = connections.last_test(c); return bool(t and t.get("ok"))
def practice_on(aid): return settings.get(f"ex_practice_{aid}", False) is True
def mode(aid):
    """live | practice | setup. Real workspaces never fall back to the simulator silently: an unconnected area is 'setup'
    (it explains what to connect) unless the owner explicitly chose labelled practice for that area."""
    return _mode(aid, live_on, practice_on)


def _mode(aid, live, practice):
    fn = AREAS[aid].get("mode_fn")   # an area that decides its own mode (w2 ads analysis)
    if fn: return fn()
    if connected(aid) and live(aid): return "live"
    if practice(aid): return "practice"   # only when the owner explicitly chose labelled practice for this area
    if connected(aid): return "setup"        # connected but switched off / failing test: explains, never fakes
    return "setup" if _real() else "practice"   # the sample (demo) workspace with nothing connected keeps its labelled simulator


def display_switches(area_ids):
    """Read switches for one synchronous dashboard render. Never authorize work here."""
    settings._init()
    rows = db.q("SELECT k,v FROM settings WHERE k GLOB 'ex_live_*' OR k GLOB 'ex_practice_*'")
    flags = {}
    invalid = set()
    for row in rows:
        try:
            flags[row["k"]] = json.loads(row["v"])
        except (TypeError, ValueError):
            invalid.add(row["k"])
    out = {}
    for aid in area_ids:
        if f"ex_live_{aid}" in invalid or f"ex_practice_{aid}" in invalid:
            continue
        try:
            live = _live_flag(aid, flags.get(f"ex_live_{aid}"))
            practice = flags.get(f"ex_practice_{aid}") is True
            state = _mode(aid, lambda _, value=live: value, lambda _, value=practice: value)
            out[aid] = {"mode": state, "live_on": live, "practice_on": practice}
        except Exception:
            out[aid] = {"mode": "setup", "live_on": False, "practice_on": False}
    return out


def display_modes():
    """One view of switch state for the approval table. Never used by execution."""
    with connections.card_read():
        return {aid: row["mode"] for aid, row in display_switches(AREAS).items()}


MODE_LABEL = {"practice": "PRACTICE (simulated, nothing sent or spent)"}
def mode_label(aid, m=None):
    m = m or mode(aid)
    if m == "setup": return "SWITCHED OFF (nothing was sent or spent)" if connected(aid) else "NOT CONNECTED (nothing was sent or spent)"
    return MODE_LABEL.get(m) or f"LIVE {AREAS[aid]['label']}"

def set_practice(aid, on, user):
    """Owner-only, explicit: let an unconnected area answer from its labelled simulator (real workspaces only need this)."""
    if not can_approve(user): raise PermissionError("Only the workspace owner can turn practice mode on.")
    settings.put(f"ex_practice_{aid}", bool(on), _who(user)); db.audit(_who(user), "ex_practice", aid, "ON" if on else "OFF"); return area_status(aid)

def set_live(aid, on, user):
    if not can_approve(user): raise PermissionError("Only the workspace owner can switch an area live.")
    if on and not connected(aid): raise SetupNeeded(aid)
    if on and AREAS[aid].get("conn") is not None:   # N-5 / K-6: live only on a connection whose test passed (a failing test always blocks it)
        t = connections.last_test(AREAS[aid]["conn"])
        if (t and not t.get("ok")) or (AREAS[aid].get("live_needs_test") and not (t and t.get("ok"))):
            raise ExError(f"Test the {AREAS[aid]['label']} connection first: live can only be switched on after a test passes against "
                          f"{AREAS[aid]['label']} itself." + (f" Last test: {t.get('message')}" if t else ""), "Press Test connection on the card.", "setup")
    settings.put(f"ex_live_{aid}", bool(on), _who(user)); db.audit(_who(user), "ex_live", aid, "ON" if on else "OFF"); return area_status(aid)

LOCK_MSG = ("Locked to approval: anything that sends to a person, posts, books, or touches ad spend or money always waits "
            "for your tap. This can't be switched to automatic.")
def standing(aid):
    """Launch v2 CP-03: standing approval comes ONLY from the member's autonomy setup (autonomy.py) and ONLY in PRACTICE mode
    (labelled simulator, nothing sent or spent). Live accounts stay locked to the tap until Junior OKs production (AU-20)."""
    try:
        from . import autonomy, office
        if mode(aid) == "practice" and office.rule(aid) == "ask" and autonomy.allows(aid):
            return {"on": True, "locked": False, "practice_only": True, "daily_cap": round(float(autonomy.get()["ad_cap_month"] or 0) / 30.0, 2),
                    "why": "Standing approval from your autonomy setup (practice mode only: nothing is sent or spent)."}
    except Exception:
        _sw.note("exec_hub.standing")
    return {"on": False, "locked": True, "why": LOCK_MSG}

def set_standing(aid, on, user, daily_cap=None):
    """The owner's optional standing permission for one area. Spend areas need a daily cap; anything over it still asks."""
    if not can_approve(user): raise PermissionError("Only the workspace owner can give standing permission.")
    if on: raise PermissionError(LOCK_MSG)
    a = AREAS[aid]
    if on and a["spend"] and not (daily_cap and float(daily_cap) > 0): raise ValueError("Set a daily cap for standing spend permission.")
    v = {"on": bool(on), "daily_cap": float(daily_cap) if (on and daily_cap) else None, "by": _who(user), "at": time.time()}
    settings.put(f"ex_standing_{aid}", v if on else {"on": False}, _who(user))
    db.audit(_who(user), "ex_standing", aid, (f"ON cap {daily_cap}" if a["spend"] else "ON") if on else "OFF"); return area_status(aid)

# ------------------------------------------------------------------ binding (Package 41): an approval is for exactly one thing
VOLATILE_FIELDS = {"token"}   # rotated by oauth_connect.fresh() between proposal and run: not part of the account's identity

def generation(cid):
    """A read-only 'generation' of one connection: changes whenever the owner saves or clears its credentials (read from the vault,
    never written; the vault's own save/clear are the only writers). Rotating access tokens are ignored; the OAuth account id is not."""
    if cid is None: return "app"
    try: v = connections._load()
    except Exception: _sw.note("exec_hub.generation"); return "unreadable"
    cur = {k: x for k, x in (v.get(cid) or {}).items() if k not in VOLATILE_FIELDS}
    acct = ((v.get("_oauth") or {}).get(cid) or {}).get("account")
    return hashlib.sha256(json.dumps([cur, acct], sort_keys=True, default=str).encode()).hexdigest()[:16]

# ------------------------------------------------------------------ execution-time connection re-check (Package 41 x 46)
# An approval is for one account. Every executor step (exec_hub._run, every live Http call inside it, the scheduled social posts, the
# email-sequence worker, reconcile read-backs) re-checks, at the moment it would act, that the connection is still the same grant:
#   - not revoked / disconnected, not refresh_failed, not an expired grant with no refresh token;
#   - the vault's integer generation (connections.generation: +1 on every save/clear) is the one stamped at approval;
#   - the account id read back at connect time is the one stamped at approval (stored as a short hash, never the address itself).
# Any mismatch blocks the step with the reason; it is never executed and never silently re-bound to the new grant.
def _acct_fp(acct):
    return hashlib.sha256(str(acct).encode()).hexdigest()[:16] if acct else None

def conn_stamp(cid):
    """{gen, account} for one connection right now: integer generation + a hash of the account id (OAuth readback or verified
    identity). No values, no tokens."""
    if cid is None: return {"gen": None, "account": None}
    try: v = connections._load()
    except Exception: return {"gen": None, "account": None}
    ident = (v.get(connections.IDENT_KEY) or {}).get(cid) or {}
    acct = ((v.get("_oauth") or {}).get(cid) or {}).get("account") or (ident.get("account") if ident.get("verified") else None)
    return {"gen": int((v.get(connections.GEN_KEY) or {}).get(cid) or 0), "account": _acct_fp(acct)}

def conn_block(cid, stamp, mode="live", now=None):
    """None when a step may still act through connection `cid`, else the plain reason it may not. Only live steps touch an account;
    practice runs answer from the simulator (a reconnect there still moves the binding hash, see _binding_violation)."""
    if mode != "live" or cid is None: return None
    lab = (connections.CONN.get(cid) or {}).get("label") or cid
    try: v = connections._load()
    except Exception: return f"the {lab} connection could not be read"
    flag = ((v.get(connections.STATE_KEY) or {}).get(cid) or {}).get("state")
    if flag == "refresh_failed":   # t963u: retry the refresh (fresh() keeps its own back-off) instead of blocking until a reconnect
        try:
            from . import oauth_connect
            oauth_connect.fresh(cid, connections.get(cid)); v = connections._load()
            flag = ((v.get(connections.STATE_KEY) or {}).get(cid) or {}).get("state")
        except Exception: _sw.note("exec_hub.conn_block_refresh")
    if flag == "revoked": return f"the {lab} connection was revoked or disconnected after it was approved"
    if flag == "refresh_failed": return f"the {lab} sign-in expired after it was approved (the token refresh failed)"
    m = (v.get("_oauth") or {}).get(cid) or {}
    try: exp = float(m.get("expires_at") or 0)
    except (TypeError, ValueError): exp = 0
    if exp and not m.get("refresh_token") and exp <= (now or time.time()): return f"the {lab} sign-in has expired"
    if not stamp: return None   # proposed before stamps existed: the revocation/expiry checks above still apply
    cur = conn_stamp(cid)
    if stamp.get("gen") is not None and cur["gen"] != stamp.get("gen"):
        return f"the {lab} connection changed after it was approved (it was disconnected or reconnected)"
    if stamp.get("account") and cur["account"] != stamp.get("account"):
        return f"the {lab} account changed after it was approved (the connection now points at a different account)"
    return None

def _blocked_err(why):
    return ExError(f"Not run: {why}, so nothing was sent or changed.", "Reconnect the right account if needed, then ask again for a fresh card to approve.", "binding", 409)

def _tenant_id():
    from . import tenancy
    t = tenancy.current()
    return str(t["id"]) if t and not t.get("legacy") else "owner"

def _session_hash(user):
    tok = (user or {}).get("session") or (user or {}).get("token")
    return hashlib.sha256(str(tok).encode()).hexdigest()[:32] if tok else None

def _canon(payload):
    return json.dumps(payload if isinstance(payload, dict) else json.loads(payload or "{}"), sort_keys=True, default=str)

def payload_hash(payload):
    """S2: sha256 of the canonical payload. Stored on the action and on its approval card; execution re-checks both."""
    return hashlib.sha256(_canon(payload).encode()).hexdigest()

_RENDER_SKIP = {"token", "access_token", "password", "secret", "api_key"}
def render_payload(payload):
    """S2: the payload's own fields, one per line, exactly as they will be sent (no trimming, no rewriting): what the card shows under
    its one-line summary. Strings are shown raw; lists and objects as JSON. Secret-named fields never appear."""
    p = payload if isinstance(payload, dict) else json.loads(payload or "{}")
    out = []
    for k in sorted(p):
        if k.lower() in _RENDER_SKIP or p[k] in (None, "", [], {}): continue
        v = p[k]
        out.append(f"- {k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)}")
    return "\n".join(out)

def card_body(summ, payload):
    return f"Mode: {summ['mode_label']}\n{summ['text']}" + ("\n" + "\n".join(summ["shown"]) if summ.get("shown") else "") + (f"\n{summ['note']}" if summ.get("note") else "") + (f"\n\nExactly what will go out:\n{render_payload(payload)}" if render_payload(payload) else "")

def _card_drift(r):
    """S2: None when the approval card still shows exactly this payload, else why not (the card or the payload was changed)."""
    s = json.loads(r["summary"] or "{}")
    if s.get("payload_hash") and s["payload_hash"] != payload_hash(r["payload"]): return "what it would do no longer matches the card that was approved"
    if not r.get("qid") or not s.get("payload_hash"): return None
    try: q = db.q("SELECT body, meta FROM queue WHERE id=?", (r["qid"],), one=True)
    except Exception: _sw.note("exec_hub._card_drift"); return None
    if not q: return None
    if json.loads(q["meta"] or "{}").get("payload_hash") != s["payload_hash"] or card_body(s, r["payload"]) != (q["body"] or ""):
        return "the approval card no longer shows exactly what would go out"
    return None

def binding(aid, op, payload, by, session=None, tenant=None, gen=None):
    """sha256(tenant, actor, session, area, op, canonical payload incl. amount/currency/recipient/resource, connection generation, supplier)."""
    cid = AREAS[aid]["conn"]
    parts = [tenant if tenant is not None else _tenant_id(), str(by or ""), session or "", aid, op, _canon(payload),
             gen if gen is not None else generation(cid), f"{CRED_SUPPLIER}:{cid}"]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()

def _session_live(by, sh):
    """True when the sign-in that proposed the action still exists (no logout / password reset / member removal since)."""
    try:
        rows = db.q("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.username=?", (by,))
        # F-013: the table holds 's2$' + sha256(token); the proposal stored the first 32 hex of the same sha256
        return any((str(r["token"])[3:35] if str(r["token"]).startswith("s2$") else hashlib.sha256(str(r["token"]).encode()).hexdigest()[:32]) == sh for r in rows)
    except Exception: _sw.note("exec_hub._session_live"); return False   # no sessions table to check against: fail closed

def _binding_violation(r):
    """None when the action is still exactly what was proposed, else the plain reason it may not run."""
    s = json.loads(r["summary"] or "{}")
    if s.get("tenant") is not None and s["tenant"] != _tenant_id(): return "it belongs to a different workspace"
    # The owner can tighten a rule while a card is queued or while a worker
    # is waiting to run. A previous approval cannot override a current block.
    from . import office
    current = office.rule(r["area"])
    if current == "block":
        return "this tool is blocked by the current approval rules"
    if current == "always_ask" and r["status"] == "running" and not r.get("decided_by"):
        return "the current rule requires a new approval"
    if r.get("auto") and not r.get("decided_by") and (
            r["mode"] != "practice" or not standing(r["area"]).get("on")):
        return "automatic practice runs are paused or permission has changed"
    why = conn_block(AREAS[r["area"]]["conn"], s.get("conn"), r["mode"])   # revoked / expired / reconnected / different account
    if why: return why
    if not r.get("binding"): return None   # proposed before bindings existed (migrated row): the old checks still apply
    now = binding(r["area"], r["op"], r["payload"], r["by"], r.get("session"))
    if now != r["binding"]:
        if _tenant_id() != json.loads(r["summary"] or "{}").get("tenant", _tenant_id()): return "it belongs to a different workspace"
        if generation(AREAS[r["area"]]["conn"]) != json.loads(r["summary"] or "{}").get("conn_gen"): return f"the {AREAS[r['area']]['label']} connection changed after it was proposed"
        return "what it would do changed after it was proposed"
    if r.get("session") and not _session_live(r["by"], r["session"]): return "the sign-in that asked for it has since been signed out"
    return None

def _live_conn(aid):
    """Vault values for a live call, with an OAuth access token refreshed first when it's about to expire (Calendly, HighLevel)."""
    cid = AREAS[aid]["conn"]
    if cid is None: return {}
    c = connections.get(cid)
    try:
        from . import oauth_connect
        return oauth_connect.fresh(cid, c)
    except Exception: return c

def area_status(aid):
    a = AREAS[aid]
    st = (connections.status(a["conn"])[0] if a["conn"] is not None else
          {"ready": True, "label": a["label"], "login": "", "how": "", "fields": [], "last_test": None})
    return {"id": aid, "label": a["label"], "mode": mode(aid), "connected": st["ready"], "live_on": live_on(aid), "standing": standing(aid),
            "spend": a["spend"], "conn": a["conn"], "conn_label": st["label"], "login": st["login"], "how": st["how"],
            "fields": st["fields"], "last_test": st["last_test"], "live_note": a["live_note"],
            "practice_label": "PRACTICE (simulated, nothing sent or spent)", "practice_on": practice_on(aid), "mode_label": mode_label(aid),
            "gated_ops": sorted(k for k, o in a["ops"].items() if o.get("gate") and not setup_op(aid, k, o)),
            "setup_ops": sorted(k for k, o in a["ops"].items() if setup_op(aid, k, o)),
            "reconnect": (lambda m: {"needed": True, "text": f"Reconnect {a['label']} to allow MBang AI to do more here (new access: "
                                     f"{', '.join(x.rsplit('/', 1)[-1] for x in m)[:160]})."} if m else None)(missing_scopes(aid) if st["ready"] else []),
            "oauth": _oauth_info(aid), "connector": _member_view(a["conn"], st["ready"]), "health": _health(a["conn"]),
            "private": st.get("private"), "setup_note": st.get("setup_note") or "", "pick": st.get("pick")}

def _health(cid):
    """Phase H: proven-working state of the area's connection (None for areas the app runs itself)."""
    if cid is None: return None
    try:
        from . import connector_health
        return connector_health.health(cid)
    except Exception:
        _sw.note("exec_hub.health"); return None

def _note_conn_failure(aid, e, expected_gen=None):
    """Phase H: a live action stopped on the login or a permission: the card says so once (Needs reconnecting / Missing permission)."""
    try:
        from . import connector_health
        connector_health.note_failure(AREAS[aid]["conn"], getattr(e, "kind", None), getattr(e, "code", None), expected_gen=expected_gen)
    except Exception: _sw.note("exec_hub.note_conn_failure")

def _member_view(cid, connected=None):
    try:
        from . import connector_states
        return connector_states.member_view(cid, connected=connected)
    except Exception: return {"status": "available", "label": "Not connected", "text": ""}

def _is_member():
    """A member's own workspace (a client tenant): platform setup details (env names, redirect URIs, docs paths) are never shown."""
    from . import tenancy
    t = tenancy.current(); return bool(t) and t.get("kind") == "client"

def _oauth_info(aid):
    try:
        from . import oauth_connect
        i = oauth_connect.info(aid)
        if i: i["account"] = (oauth_connect.oauth_meta(AREAS[aid]["conn"]) or {}).get("account")
        if i and connections.crm_pending(AREAS[aid]["conn"]):
            i.update(ready=False, label="CRM")
        if i and _is_member(): i.update({"missing": [], "redirect_uri": "", "docs": ""})   # Phase 4: members see "Coming soon", not setup steps
        return i
    except Exception: _sw.note("exec_hub._oauth_info"); return None

def all_status(): load_areas(); return [area_status(k) for k in AREAS if not AREAS[k].get("hidden")]

# ------------------------------------------------------------------ HTTP (live) and simulator (practice)
def _not_sent(e):
    """True when the request provably never reached the provider (connect timeout / refused / DNS), so a retry can't duplicate it."""
    import requests
    if isinstance(e, requests.ConnectTimeout): return True
    t = repr(e)
    return any(k in t for k in ("NewConnectionError", "Failed to establish", "Name or service not known", "nodename nor servname", "Connection refused", "getaddrinfo"))

class Http:
    """Live: real HTTPS with retries on 429/5xx and error mapping. Practice: the area simulator answers; nothing leaves the box.
    Both record each call (method, url, no headers) for the audit trail and the card."""
    def __init__(self, aid, m, action=None, read_only=False, bound=None):
        self.aid, self.mode, self.calls, self.action, self.read_only = aid, m, [], action, read_only
        self.bound = bound   # the approval's conn_stamp: every live call re-checks it (a disconnect mid-action stops the next call)
        self.last = {"status": None, "headers": {}}   # the provider's last answer (status + headers): where a receipt id comes from, never invented
    def header(self, name):
        """A response header from the last live call, case-insensitively; None in practice mode or when the provider sent none."""
        for k, v in (self.last.get("headers") or {}).items():
            if str(k).lower() == name.lower(): return v
        return None
    def req(self, method, url, *, headers=None, json_body=None, data=None, params=None, auth=None, ok=(200, 201, 202, 204)):
        self.calls.append({"method": method, "url": re.sub(r"/bot[^/]+/", "/bot***/", url.split("?")[0])})   # Telegram puts the token in the path
        self.last = {"status": None, "headers": {}}
        if self.read_only and method.upper() not in ("GET", "HEAD", "OPTIONS"):
            raise ExError("Reconciling only reads back; it never sends again.", "Check the provider's dashboard before asking again.", "read_only")
        if self.mode == "setup": raise SetupNeeded(self.aid)
        if self.mode == "live" and self.bound is not None:
            why = conn_block(AREAS[self.aid]["conn"], self.bound or None, "live")
            if why: raise _blocked_err(why)
        if self.aid in AD_AREAS and method.upper() not in ("GET", "HEAD", "OPTIONS") and not _AD_READ.search(url):
            SG.require(f"{self.aid}:{method} {url.split('?')[0][-80:]}")   # no approved ticket -> nothing reaches the ad platform (or the simulator)
        if self.mode != "live":
            body = json_body if json_body is not None else (data if isinstance(data, dict) else {"_raw": True})
            self.last = {"status": 200, "headers": {}}   # the simulator never hands out a provider receipt
            return AREAS[self.aid]["practice"](method, url, body or {})
        from .live import ghl_http as _ghl   # S1: no live GoHighLevel request leaves here for a location this workspace may not touch
        _ghl.hub_check(self.aid, url, params, json_body if json_body is not None else data)
        import requests
        last = None; write = method.upper() not in ("GET", "HEAD", "OPTIONS"); headers = dict(headers or {})
        if write and self.action and "api.stripe.com" in url and "Idempotency-Key" not in headers:
            headers["Idempotency-Key"] = f"{self.action}-{len(self.calls)}"     # keyed on the action id: Stripe answers a replay with the first result instead of a second object
        for i in range(4):
            try:
                r = requests.request(method, url, headers=headers, json=json_body, data=data, params=params, auth=auth, timeout=30)
            except requests.ConnectionError as e:
                if write and not _not_sent(e): raise self._unknown(e)     # e.g. connection reset after the body went out
                last = ExError(f"Couldn't reach {AREAS[self.aid]['label']} ({type(e).__name__}).", "Try again in a minute.", "network", retry=True)
                SLEEP(2 ** i); continue
            except requests.RequestException as e:
                # The request may have reached the provider (read timeout): a blind retry could send / charge twice.
                if write: raise self._unknown(e)
                last = ExError(f"Couldn't reach {AREAS[self.aid]['label']} ({type(e).__name__}).", "Try again in a minute.", "network", retry=True)
                SLEEP(2 ** i); continue
            try: self.last = {"status": r.status_code, "headers": {str(k): str(v) for k, v in dict(getattr(r, "headers", {}) or {}).items()}}
            except Exception: self.last = {"status": r.status_code, "headers": {}}
            if r.status_code in ok:
                try: return r.json() if r.content else {}
                except ValueError: return {"_text": r.text[:500]}
            j = {}
            try: j = r.json()
            except ValueError: _sw.note("exec_hub.req")
            if r.status_code == 429: _count_429()
            if r.status_code >= 500 and method.upper() == "POST" and "Idempotency-Key" not in headers and not _SAFE_POST.search(url.split("?")[0]):
                # The provider may have acted before it failed, and nothing would stop a repeat: hold it for a readback, as with a timeout.
                lab = AREAS[self.aid]["label"]
                raise ExError(f"{lab} answered with a server error (HTTP {r.status_code}) after the request went out, so it's unknown whether this went through.",
                              f"Check {lab} before trying again, so nothing is sent or charged twice.", "unknown", r.status_code)
            if r.status_code == 429 or r.status_code >= 500:
                last = ExError(f"{AREAS[self.aid]['label']} is busy (HTTP {r.status_code}).", "It retried with backoff; try again shortly.", "rate_limit" if r.status_code == 429 else "provider", r.status_code, True)
                ra = r.headers.get("Retry-After"); SLEEP(min(float(ra), 30) if (ra or "").isdigit() else 2 ** i); continue
            raise map_error(self.aid, r.status_code, j, url, method)
        raise last
    def _unknown(self, e):
        lab = AREAS[self.aid]["label"]
        return ExError(f"{lab} didn't answer in time, so it's unknown whether this went through ({type(e).__name__}).",
                       f"Check {lab} before trying again, so nothing is sent or charged twice.", "unknown")

def _provider_msg(j):
    if not isinstance(j, dict): return ""
    e = j.get("error")
    if isinstance(e, dict): return str(e.get("message") or e.get("status") or "")[:240]
    if isinstance(e, str): return (j.get("error_description") or e)[:240]
    for k in ("message", "msg", "detail"):
        if j.get(k): return str(j[k])[:240]
    errs = j.get("errors")
    if isinstance(errs, list) and errs: return str(errs[0].get("message") if isinstance(errs[0], dict) else errs[0])[:240]
    return ""

def map_error(aid, code, j, url="", method="GET"):
    """S13: a 4xx quotes what the provider said, says what to do and whether a retry can help. Never 'something went wrong'."""
    lab = AREAS[aid]["label"]; pm = _provider_msg(j)
    try:
        from . import provider_errors as _PE
        from .live import ghl_http as _ghl
        from urllib.parse import urlsplit as _us
        pe = _PE.ghl(code, j, _us(url).path, method) if _ghl.is_ghl(url) else _PE.generic(lab, code, j)
        return ExError(pe.plain, pe.fix, pe.kind if pe.kind != "busy" else "provider", code, pe.retry)
    except Exception: _sw.note("exec_hub.map_error")
    if code == 401: return ExError(f"{lab} rejected the login (it may have expired or been revoked).", "Reconnect it on the setup card.", "auth", code)
    if code == 403: return ExError(f"{lab} says this login isn't allowed to do that{': ' + pm if pm else ''}.", "Grant the missing permission/scope, then reconnect.", "permission", code)
    if code == 404: return ExError(f"{lab} couldn't find that item{': ' + pm if pm else ''}.", "Check the account / id on the setup card.", "not_found", code)
    return ExError(f"{lab} refused the request{': ' + pm if pm else ''} (HTTP {code}).", "Nothing else was changed. Fix the detail above and try again.", "invalid", code)

# ------------------------------------------------------------------ actions
_L = threading.Lock()
def _who(user): return (user or {}).get("username") or (user or {}).get("email") or "owner"
def can_approve(user): return (user or {}).get("role") == "owner"

# ------------------------------------------------------------------ S9: the ONE GoHighLevel approval policy
# Every GoHighLevel op, whichever path proposes it (chat -> the ghl_full area; the goal engine and the voice setter -> adapters/ghl.py),
# is classified here and nowhere else. connections.GHL_POLICY_TEXT is this table in the owner's words (shown on the card).
#   read      runs straight away
#   internal  a change inside the CRM that reaches nobody: straight away in practice; on the live account one tap, unless the owner
#             turned on standing permission for internal CRM changes (settings ghl_internal_standing)
#   person    reaches a person: ALWAYS the owner's tap; no standing permission covers it
GHL_POLICY = {"read": ("pipeline", "contacts", "slots", "calendars", "search", "verify"),
              "internal": ("upsert_contact", "create_contact", "tag", "note", "add_note", "add_task", "opportunity", "move_stage", "custom_field", "create_crm_field"),
              "person": ("enroll", "message")}
GHL_INTERNAL_STANDING = "ghl_internal_standing"
def ghl_class(op, payload=None):
    """'read' | 'internal' | 'person' for a GoHighLevel op or adapter action. A booking is 'person' when it notifies the contact,
    'internal' when it notifies nobody. An op nobody classified is treated as reaching a person (fail closed)."""
    op = str(op or "")
    if op == "book":
        from . import booking_notify as BN
        return "person" if BN.resolve((payload or {}).get("notify")) else "internal"
    for cls, ops in GHL_POLICY.items():
        if op in ops: return cls
    return "person"
def ghl_internal_standing(): return settings.get(GHL_INTERNAL_STANDING, False) is True
def set_ghl_internal_standing(on, user):
    """Owner-only: let internal CRM changes (never anything that reaches a person) run on the live account without a tap each."""
    if not can_approve(user): raise PermissionError("Only the workspace owner can change this.")
    settings.put(GHL_INTERNAL_STANDING, bool(on), _who(user)); db.audit(_who(user), "ghl_internal_standing", "ghl", "ON" if on else "OFF")
    return {"on": bool(on), "covers": "internal CRM changes only", "never": "workflow enrolments, messages and notifying bookings"}
def ghl_gate(op, payload, m):
    """The gate the policy gives this op in mode `m`: None (run now), 'write' (one tap for an internal change) or 'send' (always a tap)."""
    cls = ghl_class(op, payload)
    if cls == "read": return None
    if cls == "person": return "send"
    return "write" if (m == "live" and not ghl_internal_standing()) else None

# t941u (Junior: "set everything up and actually do stuff in all of their accounts"): internal setup in the member's OWN tool (create or
# update a page, row, task, note, contact, deal, list, tag, form, design, draft...) runs straight away, no tap. Anything that reaches
# another person (send), spends (spend), goes public (post/publish), or changes a live ad account / deletes (change) still waits for
# the tap. "write" ops that create a money object or move money stay tapped: payment links, checkouts, orders, recorded payments.
SETUP_RUNS_NOW = True   # tests/conftest.py turns this off for the pre-t941u suites (they assert the old tap); t941u tests mark setup_runs_now
TAP_WRITES = frozenset({("stripe_pay", "payment_link"), ("square_pay", "create_payment_link"), ("paypal_pay", "create_order"),
                        ("quickbooks", "record_payment"), ("xero", "record_payment"), ("xero", "create_bank_transaction"),
                        ("whop", "create_checkout"), ("keap", "create_order"),
                        ("whop", "create_product")})   # t947u: a Whop product is something the member's customers see, so it waits for the tap
def setup_op(aid, op, o=None):
    """True when this op is an internal setup write in the member's own tool (gate 'write', not a money object): it runs without a tap."""
    o = o if o is not None else ((AREAS.get(aid) or {}).get("ops") or {}).get(op) or {}
    return SETUP_RUNS_NOW and o.get("gate") == "write" and (aid, op) not in TAP_WRITES and not o.get("money_object") and aid not in AD_AREAS
def effective_gate(aid, op, payload=None, m=None):
    """The gate propose() will apply: None (runs now) or send/spend/post/publish/change/write. Chat uses this to say 'done' vs 'tap'."""
    load_areas(); o = AREAS[aid]["ops"][op]
    if aid == "ghl_full":
        g = ghl_gate(op, payload or {}, m or mode(aid))
        return None if (g == "write" and SETUP_RUNS_NOW) else g
    return None if setup_op(aid, op, o) else o.get("gate")

def op_scopes(aid, op):
    """t945: the provider permissions one op declares it needs ("scopes" on the op), or None when it declares none."""
    o = (AREAS.get(aid) or {}).get("ops", {}).get(op) or {}
    return list(o["scopes"]) if o.get("scopes") else None

PARTIAL_GRANT_PROVIDERS = frozenset({"google", "microsoft", "slack", "whop"})   # the member can approve only part of the request there; Whop's token echo is the grant, so a scope added after connect (and missing from that echo) asks for Reconnect
def missing_scopes(aid, op=None):
    """t941u: permissions this area now asks for that the member's stored grant lacks (connected before the scope was added).
    [] when unknown (no identity record, a key-form connector, a provider that names no scopes) so nothing is blocked on a guess.
    t945: with an op, only what that op needs: its own declared scopes, or (when it declares none) the area's scopes that no op claims,
    so adding a new permission for one new op never stops the ops a member already used (a Slack post keeps working before Reconnect)."""
    try:
        from . import oauth_connect as oc
        p = oc.AREA_PROVIDER.get(aid)
        if not p or p == "meta": return []
        if p == "paypal" and (oc.oauth_meta(AREAS[aid]["conn"]) or {}).get("onboarding") == "partner": return []   # t947: permissions come from partner onboarding
        req = [x for x in (oc.requested_scopes(aid) or []) if x not in ("openid", "email", "profile", "offline_access")]
        if op is not None:
            own = op_scopes(aid, op)
            if own is not None: req = list(own)
            else:
                claimed = {x for k in (AREAS.get(aid) or {}).get("ops", {}) for x in (op_scopes(aid, k) or [])}
                req = [x for x in req if x not in claimed]
        if not req: return []
        ident = connections.identity(AREAS[aid]["conn"]) or {}
        granted, asked = list(ident.get("scopes_granted") or []), list(ident.get("scopes_requested") or [])
        have = granted or asked
        if not have: return []
        # t1040u (11 Dec): most providers grant all or nothing, and several don't echo every scope in the token answer (Discord leaves out
        # `bot` / `applications.commands`; others answer with a subset or none). A finished sign-in on those providers granted exactly what
        # it asked for, so what was asked at connect time counts as held. Only providers that let the member untick a permission (Google's
        # granular consent, Microsoft, Slack) are judged on the echoed grant alone. This was "one permission is missing" after every Reconnect.
        if p not in PARTIAL_GRANT_PROVIDERS: have = have + asked
        hv = {oc._norm(p, x) for x in have}
        return [x for x in req if oc._norm(p, x) not in hv]
    except Exception:
        return []

def _spent_today(aid):
    t0 = time.time() - 86400
    rows = db.q("SELECT summary FROM ex_actions WHERE area=? AND status='done' AND auto=1 AND created>?", (aid, t0))
    return sum(float(json.loads(r["summary"] or "{}").get("money") or 0) for r in rows)

# addendum-1 item 9: reads are free and are never labelled or charged as a send. An op is a read when it has no gate of its own
# and is not one of the few ungated ops that change something (listed here; tests/test_addendum1_reads.py fails on a new ungated op
# that nobody classified).
READ_KIND = "app_read"
# PR2 review: email_send.replies adds new bounces / unsubscribes to the suppression list (ex_email_suppress) and marks their queued
# sequence emails 'skipped'; calendly.link with single_use creates a one-time scheduling link on the member's Calendly. Both change
# something, so they are ungated writes (billed as before), not free reads.
UNGATED_WRITES = frozenset({("email_send", "suppress"), ("email_send", "replies"), ("social_schedule", "cancel")})
def _payload_write(aid, op, payload):
    return aid == "calendly" and op == "link" and bool((payload or {}).get("single_use"))
def is_read(aid, op, payload=None):
    """True when this connected-app op only reads (nothing sent, changed or spent). A gated op (send / spend / post / publish / change)
    is never a read, whatever a "read" key says."""
    o = ((AREAS.get(aid) or {}).get("ops") or {}).get(op)
    if o is None: return False
    if aid == "ghl_full": return ghl_class(op, payload) == "read" and o.get("gate") in (None, "read")
    if o.get("gate") is not None: return False
    if "read" in o: return bool(o["read"])
    return (aid, op) not in UNGATED_WRITES and not o.get("money_object") and not _payload_write(aid, op, payload)

def propose(aid, op, payload, user, thread_id=None):
    """Plan an op. Ungated ops (reads, pauses, internal writes) run now. Gated ones wait for the owner's tap unless standing permission covers them."""
    load_areas(); _init()
    a = AREAS[aid]; o = a["ops"][op]; m = mode(aid)
    if aid == "ghl_full":   # S9: the gate comes from the one policy table, not from the op's own entry
        o = {**o}
    if o.get("prepare"):   # S2: anything the op would add to what goes out (an SMS opt-out line) is added BEFORE the card is made, so the card shows it
        try: payload = o["prepare"](dict(payload or {}))
        except Exception: _sw.note("exec_hub.prepare")
    try:   # the owner's per-tool rule (Approval rules page). It can only tighten: block the tool, or ask before every action.
        from . import office as _office
        rule = _office.rule(aid)
    except Exception: rule = "block"
    if rule == "block":
        raise ExError(f"{a['label']} is blocked by your approval rules, so nothing ran.", "Change it on the Approval rules page if you want me to use it.", "rule", 403)
    idem = hashlib.sha256(json.dumps([aid, op, payload, m], sort_keys=True, default=str).encode()).hexdigest()[:24]
    dup = db.q("SELECT id FROM ex_actions WHERE idem=? AND created>? AND status IN ('awaiting','running','done','unknown') ORDER BY created DESC LIMIT 1",
               (idem, time.time() - IDEM_WINDOW), one=True)   # 'unknown': the same op asked again returns the held action, never a second send
    if dup: return {**public(dup["id"]), "duplicate": True}
    from . import usage as _um
    if not is_read(aid, op, payload):   # addendum-1 item 9: a read is free, so it is never refused for credits or the daily send limit
        try: _um.check("send")
        except _um.OutOfCredits as e: raise ExError(str(e), e.fix, "credits", 402) from None
        except _um.UsageLimit as e: raise ExError(str(e), "Wait for tomorrow (UTC) or ask the workspace owner to raise the limit.", "limit", 429) from None
    if aid == "ghl_full":   # S9 (after prepare: a booking's notify choice is on the payload by now)
        o["gate"] = ghl_gate(op, payload, m); o["always_ask"] = bool(o.get("always_ask")) or ghl_class(op, payload) == "person"
        if o["gate"] == "write" and SETUP_RUNS_NOW: o["gate"] = None; o["setup"] = True   # t941u: internal CRM change in the member's own HighLevel
    elif setup_op(aid, op, o):
        o = {**o, "gate": None, "setup": True}
    money = o.get("money", lambda p: None)(payload)
    summ = {"text": o["describe"](payload), "money": money, "gate": o.get("gate"), "setup": bool(o.get("setup")), "area_label": a["label"],
            "mode_label": mode_label(aid, m), "practice": m == "practice", "tenant": _tenant_id(), "conn_gen": generation(a["conn"]),
            "conn": conn_stamp(a["conn"]),   # integer generation + account hash this approval is for (re-checked at every execution step)
            "payload_hash": payload_hash(payload)}   # S2: the card is for exactly this payload
    if o.get("card_note"):   # S2/S3: what the provider or the app adds around the payload (a legal footer, a notification), in plain words
        try: summ["note"] = str(o["card_note"](payload) or "")
        except Exception: _sw.note("exec_hub.card_note")
    sess = _session_hash(user)
    def _refuse(err, audit_as):
        xid = "ex_" + secrets.token_hex(5)
        db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by,thread_id,calls,auto,error,binding,session) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
             (xid, aid, op, "failed", m, json.dumps(payload, default=str), json.dumps(summ), idem, time.time(), _who(user), thread_id, "[]", 0,
              json.dumps(err.public()), binding(aid, op, payload, _who(user), sess, summ["tenant"], summ["conn_gen"]), sess))
        db.audit("exec_hub", audit_as, xid, f"{aid}.{op}")
        return public(xid)
    if o.get("validate"):   # the op's own payload check (amount range, currency, address) runs before anything is queued or shown
        try: o["validate"](payload)
        except ExError as e: return _refuse(e, "ex_invalid")
    from . import recipients as _rcp   # audit 596beae5 item 3: an op addressed to a person names that person, or it is refused here
    _person, _to = _rcp.of_payload(payload)
    if o.get("gate") == "send" and _person and (not _to or all(_rcp.placeholder(x) for x in _to.split(", "))):
        return _refuse(ExError(f"{a['label']}: this needs a recipient (a real contact, email or number), so nothing was queued or sent.",
                               "Tell me who it is for, or add them as a contact first.", "recipient", 422), "ex_refused_no_recipient")
    if o.get("owner_only") and m == "live" and not can_approve(user):   # money / outside-account writes: only the owner may even propose them live
        return _refuse(ExError(f"{a['label']}: only the workspace owner can ask for this on the live account, so nothing ran.",
                               "Ask the owner to do it, or rehearse in practice mode.", "role", 403), "ex_refused_role")
    from . import test_accounts as _TA   # WIRING 2026-11-23: Ramsey Ads / a non-sandbox GHL location: refused, never queued
    _why = _TA.propose_block(aid, a.get("conn"), m, op, payload)
    if _why: return _refuse(ExError(_why, "Use the sandbox account for this workspace.", "blocked", 403), "ex_refused_protected")
    pol = None
    if aid in AD_AREAS:   # ad_policy: the one allow/deny list for ad writes (fail closed; audited)
        from . import ad_policy as AP
        pol = AP.classify(op, payload, system=f"ex:{aid}", account=str(payload.get("account") or ""), sandbox=(m == "practice"), by=_who(user), ref=f"ex:{aid}.{op}")
        summ["ad_policy"] = pol["class"]
        if pol["class"] == "protected":
            xid = "ex_" + secrets.token_hex(5)
            db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by,thread_id,calls,auto,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (xid, aid, op, "failed", m, json.dumps(payload, default=str), json.dumps(summ), idem, time.time(), _who(user), thread_id, "[]", 0,
                  json.dumps(ExError(pol["reason"], "Nothing was changed.", "ad_policy", 403).public())))
            db.audit("exec_hub", "ex_refused_protected", xid, f"{aid}.{op}")
            return public(xid)
    if o.get("shown") and m == "live":   # S3/S12: names read from the provider BEFORE a card exists (reads only); a missing contact / calendar refuses here
        try: summ["shown"] = [str(x) for x in (o["shown"](Http(aid, m, read_only=True), payload, {"conn": _live_conn(aid), "mode": m}) or [])]
        except ExError as e: return _refuse(e, "ex_invalid")
    if m == "live" and o.get("scopes"):   # t945: an op that needs a permission this server doesn't ask for yet is honestly unavailable
        try:
            from . import oauth_connect as _oc
            _ask = {_oc._norm(_oc.AREA_PROVIDER.get(aid), x) for x in (_oc.requested_scopes(aid) or [])}
            _not = [x for x in o["scopes"] if _oc._norm(_oc.AREA_PROVIDER.get(aid), x) not in _ask] if _oc.AREA_PROVIDER.get(aid) else []
        except Exception: _not = []
        if _not:
            return _refuse(ExError(f"{a['label']} can't do this yet: MBang AI doesn't ask {a['label']} for that permission on this server yet.",
                                   "Nothing was changed. Ask the MBang AI team to switch it on.", "unavailable", 409), "ex_refused_unavailable")
    if m == "live" and (o.get("gate") is not None or o.get("setup") or o.get("scopes")):   # t941u: a write needs the permissions the member granted
        _miss = missing_scopes(aid, op)
        if _miss:
            return _refuse(ExError(f"Reconnect {a['label']} to allow this: it was connected before MBang AI asked for permission to do it "
                                   f"({', '.join(x.rsplit('/', 1)[-1] for x in _miss)[:160]}).",
                                   f"Open Connections, press Reconnect on {a['label']} and approve the new access, then ask again.", "reconnect", 409), "ex_refused_reconnect")
    if m == "live" and (aid, op) not in UNGATED_WRITES:   # Phase H: a connection already known to be unhealthy is said up front, with the one fix, instead of failing halfway
        try:
            from . import connector_health as _ch
            _pf = _ch.preflight(aid)
        except Exception: _pf = None
        if _pf: return _refuse(ExError(_pf["message"], _pf["fix"], _pf["kind"], 409), "ex_refused_unhealthy")
    if m == "setup":   # real workspace, area not connected: say so, never simulate
        xid = "ex_" + secrets.token_hex(5)
        db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by,thread_id,calls,auto,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
             (xid, aid, op, "failed", m, json.dumps(payload, default=str), json.dumps(summ), idem, time.time(), _who(user), thread_id, "[]", 0,
              json.dumps((SetupNeeded(aid) if not connected(aid) else ExError(f"{a['label']} is connected but switched off, so nothing was sent.",
                                                                              "Switch it live on its card to use it.", "gate")).public())))
        db.audit("exec_hub", "ex_setup_needed", xid, f"{aid}.{op}")
        return public(xid)
    gate = o.get("gate") or ("rule" if rule == "always_ask" else None); st = standing(aid); auto = False   # a "write" gate waits in every mode; the card says PRACTICE or LIVE
    if pol and pol["needs_tap"] and not gate: gate = "rule"   # blocked class or a real-platform write with no gate of its own: wait for the tap
    if gate and not o.get("always_ask") and rule != "always_ask":   # uploads of new creatives always wait for the tap, standing permission or not
        if st.get("on") and st.get("practice_only") and m == "practice" and (not a["spend"] or (money or 0) + _spent_today(aid) <= float(st.get("daily_cap") or 0)): auto = True   # CP-03: sandbox only
    status = "awaiting" if gate and not auto else "running"
    xid = "ex_" + secrets.token_hex(5)
    if _guarded(aid, op):   # hardening2: every ad write is registered with spend_guard (caps, kill switch, dry-run preview)
        payload = json.loads(json.dumps(payload, default=str))
        summ["payload_hash"] = payload_hash(payload)
        try:
            summ["safety"] = SG.register("ex", xid, f"{aid}.{op}", payload, account=str(payload.get("account") or ""), mode=m, by=_who(user),
                                         **_ad_risk(aid, op, payload, money))
        except SG.Blocked as e:
            db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by,thread_id,calls,auto,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (xid, aid, op, "failed", m, json.dumps(payload), json.dumps(summ), idem, time.time(), _who(user), thread_id, "[]", 0, json.dumps(e.public())))
            db.audit("exec_hub", "ex_blocked", xid, f"{aid}.{op} {e.kind}")
            return public(xid)
        status = "awaiting"   # no standing permission, no auto path, ever, for ad writes
    db.x("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by,thread_id,calls,auto,binding,session) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (xid, aid, op, status, m, json.dumps(payload, default=str), json.dumps(summ), idem, time.time(), _who(user), thread_id, "[]", 1 if auto else 0,
          binding(aid, op, payload, _who(user), sess, summ["tenant"], summ["conn_gen"]), sess))
    db.audit("exec_hub", "ex_proposed", xid, f"{aid}.{op} {m} gate={gate} auto={auto}")
    if status == "awaiting":
        try:
            _shown_to = next((x[len("Contact: "):] for x in summ.get("shown") or [] if x.startswith("Contact: ") and "<" in x), None)   # S12: the resolved name and email, never a raw id alone
            qid = db.enqueue(None, "exec_hub", f"ex-{aid}", aid, _shown_to or _to or a["label"], f"{a['label']}: {summ['text'][:120]}",
                             card_body(summ, payload), {"ex_action": xid, "prospect_facing": bool(o["prospect_facing"](payload)) if o.get("prospect_facing") else False, "needs_person": bool(_person and o.get("gate") == "send"),
                                                        "verbatim": True, "payload_hash": summ["payload_hash"]},   # S2: stored byte-for-byte; hash re-checked at run
                             demo=(m == "practice"))
            db.x("UPDATE ex_actions SET qid=? WHERE id=?", (qid, xid))
            if _guarded(aid, op):
                SG.link_queue("ex", xid, qid)
        except Exception: _sw.note("exec_hub.propose")
        return public(xid)
    _run(xid); return public(xid)

_AD_READ = re.compile(r"(oauth2\.googleapis\.com/token|googleAds:searchStream$|:listAccessibleCustomers$|/oauth2/access_token/?$)")
AD_AREAS = {"google_ads", "tiktok_ads", "adsfix_meta", "adsfix_google", "adsfix_tiktok"}
# POSTs that read, sign in or overwrite the same record, so a repeat after a 5xx changes nothing extra. Every other POST without an Idempotency-Key is held instead.
_SAFE_POST = re.compile(r"(/token|/access_token/?|googleAds:searchStream|:listAccessibleCustomers|/freeBusy|/auth\.test|/ping|/contacts/upsert)$")
def _guarded(aid, op):
    """Every gated op in an ad-platform area (launch, budget, scale, hook test, pause, duplicate) goes through spend_guard."""
    return aid in AD_AREAS and bool((AREAS.get(aid, {}).get("ops", {}).get(op) or {}).get("gate"))

def _ad_risk(aid, op, p, money):
    gate = AREAS[aid]["ops"][op].get("gate")
    if gate != "spend":
        return {"risk": "reduce" if "pause" in op else "change", "before": None, "after": {"op": op, "target": p.get("id") or p.get("name")}}
    try: after = float(p.get("daily_budget")) if p.get("daily_budget") not in (None, "") else (float(money) if money is not None else None)
    except (TypeError, ValueError): after = None
    if op == "hook_test":
        try: after = float(p.get("per_adgroup") or 0) * len(p.get("ads") or [])
        except (TypeError, ValueError): after = None
    try: was = float(p["was"]) if p.get("was") not in (None, "") else None
    except (TypeError, ValueError): was = None
    delta = (after - was) if (after is not None and was is not None) else (after if op in ("launch", "hook_test", "switch_on") else None)   # S10: switching a paused campaign on starts its whole daily budget
    pct = ((after / was - 1) * 100) if (after is not None and was) else None
    return {"risk": "spend", "amount_after": after, "delta": delta, "pct": pct, "before": {"daily": was if was is not None else 0},
            "after": {"daily": after, "days": p.get("days")}, "text": f"{AREAS[aid]['label']}: {op}"}

def _fp(r):
    return SG.fingerprint("ex", f"{r['area']}.{r['op']}", json.loads(r["payload"] or "{}"), str(json.loads(r["payload"] or "{}").get("account") or ""), r["mode"])

def public(xid):
    _init()
    r = db.q("SELECT * FROM ex_actions WHERE id=?", (xid,), one=True)
    if not r: return None
    if r["status"] == "awaiting" and time.time() - r["created"] > APPROVAL_TTL:
        _expire(r); r["status"] = "expired"
    return {"id": r["id"], "area": r["area"], "op": r["op"], "status": r["status"], "mode": r["mode"], "payload": json.loads(r["payload"] or "{}"),
            "summary": json.loads(r["summary"] or "{}"), "result": json.loads(r["result"] or "null"),
            "error": json.loads(r["error"]) if (r["error"] or "").startswith("{") else r["error"], "calls": json.loads(r["calls"] or "[]"),
            "auto": bool(r["auto"]), "created": r["created"], "decided_by": r["decided_by"],
            "safety": (json.loads(r["summary"] or "{}") or {}).get("safety")}

def _workspace_active():
    from . import tenancy
    t = tenancy.current()
    if not t or t.get("legacy"): return True
    fresh = tenancy.get(t["id"]) or {}
    return fresh.get("status") == "active"

def _expire(r, why="expired"):
    """An approval nobody tapped in time (or whose workspace/client went away) is closed on both the action and its queue card,
    so a stale Approve button can never run it later."""
    db.x("UPDATE ex_actions SET status=? WHERE id=? AND status='awaiting'", (why, r["id"]))
    if r["area"] in AD_AREAS:
        SG.close("ex", r["id"], why)
    if r["qid"]:
        try: db.x("UPDATE queue SET status=?, decided=?, decided_by=? WHERE id=? AND status='pending'", (why, time.time(), "system", r["qid"]))
        except Exception: _sw.note("exec_hub._expire")
    db.audit("exec_hub", f"ex_{why}", r["id"], f"{r['area']}.{r['op']}")

def expire_stale(now=None):
    """Scheduler sweep: close every awaiting approval older than APPROVAL_TTL. Returns how many."""
    _init(); now = now or time.time()
    rows = db.q("SELECT * FROM ex_actions WHERE status='awaiting' AND created<?", (now - APPROVAL_TTL,))
    for r in rows: _expire(r)
    return len(rows)

def cancel_awaiting(why="cancelled"):
    """Close every pending approval in this workspace (workspace suspended / client removed). Nothing runs."""
    _init(); rows = db.q("SELECT * FROM ex_actions WHERE status='awaiting'")
    for r in rows: _expire(r, why)
    return len(rows)

def decide(xid, decision, user, wait=None):
    _init()
    if not can_approve(user): raise PermissionError("Only the workspace owner can approve this.")
    with _L:
        r = db.q("SELECT * FROM ex_actions WHERE id=?", (xid,), one=True)
        if not r: raise KeyError(xid)
        if public(xid)["status"] != "awaiting": return public(xid)   # a second tap on the same card (or on a held 'unknown' action) changes nothing
        why = _binding_violation(r)
        if why:   # the tap is for exactly what was shown: another tenant / payload / connection / a signed-out session may not run it
            _refuse_bound(r, why, _who(user)); return public(xid)
        if _guarded(r["area"], r["op"]):
            if decision == "approved":
                try: SG.approve("ex", xid, user, _fp(r))   # a person's tap, bound to this exact action + amount; single use
                except SG.Duplicate: return public(xid)
                except SG.Blocked as e:
                    if e.kind in ("not_human", "not_owner"): raise PermissionError(str(e))
                    db.x("UPDATE ex_actions SET status='failed', error=? WHERE id=? AND status='awaiting'", (json.dumps(e.public()), xid))
                    if r["qid"]:
                        try: db.x("UPDATE queue SET status='failed', decided=? WHERE id=? AND status IN ('pending','approved')", (time.time(), r["qid"]))
                        except Exception: _sw.note("exec_hub.decide")
                    settle_message(xid); return public(xid)
            else: SG.reject("ex", xid, user)
        db.x("UPDATE ex_actions SET status=?, decided=?, decided_by=? WHERE id=?", ("running" if decision == "approved" else "rejected", time.time(), _who(user), xid))
    db.audit(_who(user), f"ex_{decision}", xid, f"{r['area']}.{r['op']}")
    try:   # S11: a goal step polling for this decision (the ads goal's follow step) is due now
        from . import goals as _goals
        _goals.wake_after_decision()
    except Exception: _sw.note("exec_hub.decide.wake")
    if r["qid"]:
        try: db.x("UPDATE queue SET status=?, decided=?, decided_by=? WHERE id=? AND status='pending'", (decision, time.time(), _who(user), r["qid"]))
        except Exception: _sw.note("exec_hub.decide")
    if decision != "approved": settle_message(xid); return public(xid)
    if SYNC or wait: _run(xid)
    else:
        ctx = contextvars.copy_context(); threading.Thread(target=ctx.run, args=(_run, xid), daemon=True).start()
    return public(xid)

def on_queue_decision(item, decision, by="owner"):
    xid = json.loads(item.get("meta") or "{}").get("ex_action")
    if xid:
        try: decide(xid, decision, {"role": "owner", "username": by})
        except (KeyError, PermissionError): _sw.note("exec_hub.on_queue_decision")

def _refuse_bound(r, why, by="system"):
    """Close an action whose binding no longer matches: nothing runs, the card and the queue item say why."""
    err = ExError(f"Not run: {why}, so nothing was sent or changed.", "Ask again and I'll show you a fresh card to approve.", "binding", 409)
    db.x("UPDATE ex_actions SET status='failed', error=? WHERE id=? AND status IN ('awaiting','running')", (json.dumps(err.public()), r["id"]))
    if r["area"] in AD_AREAS: SG.close("ex", r["id"], "void")
    if r.get("qid"):
        try: db.x("UPDATE queue SET status='failed', decided=?, decided_by=? WHERE id=? AND status IN ('pending','approved')", (time.time(), by, r["qid"]))
        except Exception: _sw.note("exec_hub._refuse_bound")
    db.audit(by, "ex_refused_binding", r["id"], f"{r['area']}.{r['op']}: {why}")
    settle_message(r["id"])

def _run(xid):
    load_areas()
    r = db.q("SELECT * FROM ex_actions WHERE id=?", (xid,), one=True); aid, op = r["area"], r["op"]
    if r["status"] != "running": return   # only a claimed ('running') action runs; a repeat approval, a held 'unknown' or a closed one never re-sends
    stamp = (json.loads(r["summary"] or "{}") or {}).get("conn") or {}
    h = Http(aid, r["mode"], xid, bound=stamp)
    try:
        why = _binding_violation(r) or _card_drift(r)   # S2: the card and the payload must still be the same thing
        if why:   # re-checked here too: a worker restarted on a stale 'running' row re-checks before anything goes out
            _refuse_bound(r, why); return
        if not _workspace_active():
            raise ExError("This workspace was suspended after the action was approved, so nothing was sent.", "Ask the account owner to resume the workspace.", "gate")
        if r["mode"] == "live" and mode(aid) != "live":
            raise ExError("This area was switched off (or disconnected) after it was proposed, so nothing was sent.", "Switch it back on and ask again.", "gate")
        ctx = {"conn": _live_conn(aid) if r["mode"] == "live" else {}, "mode": r["mode"], "action": xid, "conn_stamp": stamp or conn_stamp(AREAS[aid]["conn"])}
        from . import usage as _um
        _payload = json.loads(r["payload"] or "{}")
        if is_read(aid, op, _payload):
            # addendum-1 item 9: a read-only op (whop.list_memberships) was billed 2 credits as an "Approved send" nobody approved.
            # Reads are free: no hold, no credits, not counted as a send. They are counted on their own as "Connected-app read".
            res = AREAS[aid]["ops"][op]["run"](h, _payload, ctx)
            _um.record(READ_KIND, 1, f"{aid}.{op} {r['mode']}", charge=False)
        else:
            try:
                with _um.hold("send", 1, f"{aid}.{op} {r['mode']}"):   # credits reserved before the send, spent only if it succeeds
                    if _guarded(aid, op):
                        with SG.execute("ex", xid, _fp(r)):   # the choke point: single-use claim, fingerprint, expiry, caps, kill switch
                            res = AREAS[aid]["ops"][op]["run"](h, _payload, ctx)
                    else:
                        res = AREAS[aid]["ops"][op]["run"](h, _payload, ctx)
            except _um.OutOfCredits as e:
                raise ExError(str(e), e.fix, "credits", 402)
        if r["mode"] == "live" and not is_read(aid, op, _payload):   # Phase H: never "done" on the provider's word alone when it can be read back
            res = _confirm(aid, op, h, _payload, res, ctx)
        db.x("UPDATE ex_actions SET status='done', result=?, calls=? WHERE id=?", (json.dumps(res, default=str), json.dumps(h.calls), xid))
        db.audit("exec_hub", "ex_done", xid, f"{aid}.{op} {r['mode']} calls={len(h.calls)}")
    except ExError as e:
        if e.kind == "unknown":   # the request went out and the answer never came: hold it. No timer retry, no invented id; reconcile() reads back.
            db.x("UPDATE ex_actions SET status='unknown', error=?, calls=? WHERE id=? AND status='running'", (json.dumps(e.public()), json.dumps(h.calls), xid))
            db.audit("exec_hub", "ex_unknown", xid, f"{aid}.{op} {r['mode']} calls={len(h.calls)}")
            try:
                from . import metrics
                metrics.incr("unknown_outcome_holds")
            except Exception: _sw.note("exec_hub._run")
        else:
            db.x("UPDATE ex_actions SET status='failed', error=?, calls=? WHERE id=?", (json.dumps(e.public()), json.dumps(h.calls), xid))
            db.audit("exec_hub", "ex_failed", xid, f"{aid}.{op} {e.kind} {e.code}")
            if r["mode"] == "live": _note_conn_failure(aid, e, stamp.get("gen"))
    except SG.Duplicate:
        _sw.note("exec_hub._run")
        return   # already ran / running elsewhere: change nothing
    except SG.Blocked as e:
        db.x("UPDATE ex_actions SET status='failed', error=?, calls=? WHERE id=?", (json.dumps(e.public()), json.dumps(h.calls), xid))
        db.audit("exec_hub", "ex_blocked", xid, f"{aid}.{op} {e.kind}")
    except Exception as e:
        db.x("UPDATE ex_actions SET status='failed', error=?, calls=? WHERE id=?",
             (json.dumps({"message": f"Unexpected error ({type(e).__name__}).", "fix": "Nothing else was changed. Try again.", "kind": "bug"}), json.dumps(h.calls), xid))
        db.audit("exec_hub", "ex_failed", xid, f"{aid}.{op} {type(e).__name__}")
    settle_message(xid)

CONFIRM_FLAG = "OPERATOR_CONNECTOR_READBACK"
NO_CHECK = object()   # a verify returns this when the op changed nothing at the provider, so there is nothing to read back

def readback_cover():
    """Phase H, part 2: every action that needs approval, and how its result is checked. -> [{area, op, gate, check: 'verify'|'none', why}]
    'verify' = read back from the provider before chat says done; 'none' = the op's own `no_verify` reason (no read exists)."""
    load_areas(); out = []
    for aid, a in sorted(AREAS.items()):
        for op, o in a["ops"].items():
            if not o.get("gate"): continue
            out.append({"area": aid, "op": op, "gate": o["gate"], "check": "verify" if callable(o.get("verify")) else "none", "why": str(o.get("no_verify") or "")})
    return out
def _confirm_on(): return (os.environ.get(CONFIRM_FLAG) or "1").strip().lower() not in ("0", "off", "false", "no")
_ID_KEY = re.compile(r"(?:^|_)(?:id|ids|url|link)$")
def _confirm(aid, op, h, payload, res, ctx):
    """Phase H: after a live write, read the result back from the provider (the op's own "verify": fn(h, payload, res, ctx) ->
    {"link": url} | None). The result gains confirmed=True (+ link) when the provider shows it. When the provider cannot show it, or its
    answer carried no id at all, the action is held as 'unknown' (never reported done, never retried): ExError kind 'unknown'."""
    if not _confirm_on() or not isinstance(res, dict): return res
    lab = AREAS[aid]["label"]; o = AREAS[aid]["ops"][op]
    ids = [k for k in res if _ID_KEY.search(str(k))]
    if ids and not any(res.get(k) for k in ids):   # the provider answered 2xx but gave back nothing to point at: that is not a confirmation
        raise ExError(f"{lab} accepted the request but didn't confirm anything was created, so it's unknown whether this went through.",
                      f"Check {lab} before asking again, so nothing is sent or created twice.", "unknown")
    v = o.get("verify")
    if not v: return res
    try:
        got = v(Http(aid, "live", h.action, read_only=True, bound=h.bound), payload, res, ctx)
    except ExError as e:
        if e.kind in ("not_found", "invalid"):
            raise ExError(f"{lab} accepted the request, but when I looked for it there it wasn't found, so it's unknown whether this went through.",
                          f"Check {lab} before asking again, so nothing is sent or created twice.", "unknown") from None
        return {**res, "confirmed": False}   # the read-back itself couldn't run (busy provider): say it was accepted, never claim it was checked
    except Exception:
        _sw.note("exec_hub._confirm"); return {**res, "confirmed": False}
    if got is NO_CHECK: return res   # the op did nothing at the provider (e.g. a skipped send): nothing to confirm, nothing claimed
    out = {**res, "confirmed": True}
    if isinstance(got, dict) and got.get("link") and str(got["link"]).startswith("https://"): out["link"] = str(got["link"])[:500]
    return out

def _done_say(a):
    """What chat says for a finished action: 'done' is only claimed with the provider's confirmation (a read-back), with a link when there is one."""
    res = a.get("result") if isinstance(a.get("result"), dict) else {}
    if a.get("mode") != "live" or not _confirm_on(): return "Approved and done."
    lab = (a.get("summary") or {}).get("area_label") or "the provider"
    link = res.get("link") or (res.get("url") if str(res.get("url") or "").startswith("https://") else "")
    if res.get("confirmed") is True: return f"Approved and done. I checked {lab} and it's there{': ' + link if link else '.'}"
    if res.get("confirmed") is False: return f"Approved and sent. {lab} accepted it, but I couldn't read it back to double-check{': ' + link if link else '.'}"
    return f"Approved and done. {lab} accepted it{': ' + link if link else '.'}"

PENDING_SAY = re.compile(r"(?:Tap Approve|The workspace owner needs to tap Approve \(it's also in the approval queue\)) and I'll do it\. Nothing has been sent or spent yet\.")
def settle_message(xid):
    """After the tap, rewrite the chat reply under the card so it says what actually happened (the card alone updated before)."""
    try:
        a = public(xid)
        if not a or a["status"] not in ("done", "failed", "rejected", "unknown") or not db.q("SELECT thread_id FROM ex_actions WHERE id=?", (xid,), one=True)["thread_id"]: return
        tid = db.q("SELECT thread_id FROM ex_actions WHERE id=?", (xid,), one=True)["thread_id"]
        from . import threads
        threads.messages(tid)            # materialise any lazily-stored reply text first
        e = a.get("error") if isinstance(a.get("error"), dict) else {"message": a.get("error") or "It stopped."}
        now = {"done": _done_say(a), "rejected": "Not approved, so nothing was done.",
               "unknown": f"Approved, but {e.get('message', 'the provider did not answer in time, so it is unknown whether it went through.')} It was not retried. {e.get('fix', '')}".strip(),
               "failed": f"Approved, but it stopped: {e.get('message', '')} {'' if e.get('kind') == 'setup' else e.get('fix', '')}".strip()}[a["status"]]
        for m in db.q("SELECT id, text FROM messages WHERE thread_id=? AND role='assistant' AND meta LIKE ?", (tid, f"%{xid}%")):
            if PENDING_SAY.search(m["text"] or ""):
                db.x("UPDATE messages SET text=? WHERE id=?", (PENDING_SAY.sub(lambda _: now, m["text"], count=1), m["id"]))
    except Exception as ex:
        db.audit("exec_hub", "settle_failed", xid, type(ex).__name__)

def _meta_expire(now):
    from . import meta_ads
    return meta_ads.expire_stale(now)
def _spend_sweep(now):
    return SG.sweep(now)
def _health_sweep(now):
    from . import connector_health
    return connector_health.sweep(now)
def _health_nightly(now):
    from . import connector_health
    return connector_health.nightly(now)
def _check_setter(now):
    from . import dm_setter
    return dm_setter.tick(now)


TICKS = [_check_setter, lambda now: expire_stale(now), _meta_expire, _spend_sweep, _health_sweep, _health_nightly]   # area functions run by the scheduler in each workspace: fn(now) -> int
def tick(now=None):
    load_areas(); now = now or time.time(); n = 0
    for f in TICKS:
        try: n += f(now) or 0
        except Exception as e: db.audit("exec_hub", "tick_failed", getattr(f, "__module__", "?"), f"{type(e).__name__}")
    return n

def ctx_for(aid, m, stamp=None):
    """Context for a step run outside _run (scheduled posts, sequence steps). With the approval's `stamp`, a live step re-checks the
    connection first and raises a 'binding' ExError instead of acting on a revoked / expired / re-connected / different account."""
    if m == "live" and stamp is not None:
        why = conn_block(AREAS[aid]["conn"], stamp or None, m)
        if why: raise _blocked_err(why)
    return {"conn": _live_conn(aid) if m == "live" else {}, "mode": m, "action": None, "conn_stamp": stamp}

def reconcile(xid, user=None):
    """For an action held as 'unknown': ask the provider what it has (GET only) through the area's `readback` op, if it offers one.
    Never re-sends, never runs on a timer. readback(h, payload, ctx, row) -> result dict when the provider shows the thing was created/sent,
    None when it shows nothing (the action stays 'unknown' until the owner checks the provider's own dashboard)."""
    load_areas(); _init()
    r = db.q("SELECT * FROM ex_actions WHERE id=?", (xid,), one=True)
    if not r: raise KeyError(xid)
    if user is not None and not can_approve(user): raise PermissionError("Only the workspace owner can reconcile an action.")
    if r["status"] != "unknown": return public(xid)
    aid, op = r["area"], r["op"]; rb = AREAS[aid]["ops"].get(op, {}).get("readback")
    if not rb:
        db.audit(_who(user), "ex_reconcile_no_readback", xid, f"{aid}.{op}"); return {**public(xid), "readback": "none"}
    why = conn_block(AREAS[aid]["conn"], (json.loads(r["summary"] or "{}") or {}).get("conn"), r["mode"])
    if why:   # reading back from another account (or a revoked grant) could never prove what the approved one did
        db.audit(_who(user), "ex_reconcile_blocked", xid, f"{aid}.{op}: {why}")
        return {**public(xid), "readback": "blocked", "readback_error": _blocked_err(why).public()}
    h = Http(aid, r["mode"], xid, read_only=True)
    try:
        ctx = {"conn": _live_conn(aid) if r["mode"] == "live" else {}, "mode": r["mode"], "action": xid}
        found = rb(h, json.loads(r["payload"] or "{}"), ctx, dict(r))
    except ExError as e:
        db.audit(_who(user), "ex_reconcile_failed", xid, f"{aid}.{op} {e.kind}"); return {**public(xid), "readback": "failed", "readback_error": e.public()}
    calls = json.loads(r["calls"] or "[]") + h.calls
    if found:
        db.x("UPDATE ex_actions SET status='done', result=?, calls=?, error=NULL WHERE id=? AND status='unknown'", (json.dumps({**found, "reconciled": True}, default=str), json.dumps(calls), xid))
        db.audit(_who(user), "ex_reconciled", xid, f"{aid}.{op} found at provider"); settle_message(xid)
        return {**public(xid), "readback": "found"}
    db.x("UPDATE ex_actions SET calls=? WHERE id=?", (json.dumps(calls), xid))
    db.audit(_who(user), "ex_reconcile_not_found", xid, f"{aid}.{op}")
    return {**public(xid), "readback": "not_found"}

def close_not_found(xid, user=None):
    """Close an 'unknown' action after a readback showed the provider has nothing for it, so the same op can be asked for again.
    Only for ops whose retry can't double up (a stable provider idempotency key). It sends nothing."""
    _init()
    n = db.xn("UPDATE ex_actions SET status='failed', error=? WHERE id=? AND status='unknown'",
              (json.dumps({"message": "The provider showed nothing for this after it failed to answer.", "fix": "It can be asked for again.", "kind": "not_found_after_readback", "code": None}), xid))
    if n: db.audit(_who(user), "ex_closed_not_found", xid, "")
    return public(xid)

def recent(aid=None, limit=20):
    _init()
    rows = db.q("SELECT id FROM ex_actions" + (" WHERE area=?" if aid else "") + " ORDER BY created DESC LIMIT ?", ((aid, limit) if aid else (limit,)))
    return [public(r["id"]) for r in rows]

def fake_id(prefix="p"): return f"practice_{prefix}_{secrets.token_hex(4)}"
