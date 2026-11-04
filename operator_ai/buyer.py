"""Buyer accounts: what a coaching / course business sees when it buys the product (neutral "Operator" branding in their workspace).

Public (no session):
  POST /api/signup/request   ask for access (stored for the owner to review; nothing is sent anywhere)
  POST /api/signup           create a NEW, isolated client workspace with an invite code; the buyer sets their own password
  POST /api/join             a team member or student joins a workspace with a one-time join code from its owner
  POST /api/auth/sample      look around the clearly-labelled sample workspace (example data only) as one role
Client workspace (session bound to that workspace's own database, operator_ai/app.py):
  /api/tenant/setup          guided first-run wizard (business, voice, knowledge, integrations, team)
  /api/tenant/kb             the workspace's OWN knowledge (docs, transcripts, pasted pages); the course KB is never available
  /api/tenant/team           invite / remove team members and students
  /api/tenant/billing        plan status (payments not connected)
Owner (the course owner's real account only):
  /api/buyers                workspaces, access requests, invite codes

Isolation: every client workspace is its own SQLite file + directory (tenancy.py). Nothing here reads the owner database except
to check that a new username is not already taken."""
import base64, hashlib, json, re, secrets, threading, time
from pathlib import Path
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from . import auth, db, settings, tenancy

router = APIRouter()
USER_RX = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
EMAIL_RX = re.compile(r"^[a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")   # ux1: members sign in with their email
PW_MIN = 10
def _pw_ok(password, username):
    return isinstance(password, str) and PW_MIN <= len(password) <= 200 and password.lower() != username and len(set(password)) >= 5
SAMPLE_TID = "sample-studio"
SAMPLE_ROLES = ("owner", "setter", "coach", "student")
TEAM_ROLES = ("coach", "setter", "closer", "student")
KB_MAX_FILES, KB_MAX_CHARS = 200, 400_000
SIGNUP_ENABLED = lambda: __import__("os").environ.get("OPERATOR_BUYER_SIGNUP", "1") == "1"
STEPS = ("business", "voice", "knowledge", "integrations", "team")
INTEGRATIONS = ("meta_ads", "google_calendar", "ghl", "whatsapp", "telegram", "slack", "twilio", "voice", "mailbox", "stripe")

# ------------------------------------------------------------------ small helpers
_RL, _RLL = {}, threading.Lock()
def client_ip(request):
    """The connecting IP. X-Forwarded-For is only believed from loopback (the public proxy, which strips any client-sent value and adds
    the real one); a direct caller can't pick its own rate-limit bucket by sending the header."""
    ip = request.client.host if request.client else "?"
    if ip in ("127.0.0.1", "::1", "testclient"):
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[-1].strip()
        if fwd: return fwd[:64]
    return ip
def _limit(request, bucket, n, window=3600):
    key = (bucket, client_ip(request)); now = time.time()
    with _RLL:
        xs = [x for x in _RL.get(key, []) if now - x < window]
        if len(xs) >= n: raise HTTPException(429, "Too many attempts from this connection. Try again later.", headers={"Retry-After": str(int(window - (now - xs[0])) + 1)})
        xs.append(now); _RL[key] = xs
        if len(_RL) > 20000: _RL.clear()

def _h(code): return hashlib.sha256(("opai-invite|" + (code or "").strip()).encode()).hexdigest()
def _s(p, k, n=200): v = p.get(k, ""); return v.strip()[:n] if isinstance(v, str) else ""
def _set_cookie(resp, t, remember=True):
    resp.set_cookie("opai_session", t, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=int(auth.SESSION_TTL) if remember else None)

def _username_free(u):
    u = u.lower()
    if tenancy.reg_exec("SELECT 1 FROM logins WHERE username=?", (u,), one=True): return False
    import os
    reserved = {x.strip().lower() for x in os.environ.get("OPERATOR_PUBLIC_LOGIN_USERS", "owner-live").split(",") if x.strip()}
    if u in reserved or u.startswith(("owner", "demo", "sample", "admin")): return False
    for p in db.each():
        with db.use(p):
            try:
                if db.q("SELECT 1 FROM users WHERE lower(username)=?", (u,), one=True): return False
            except Exception: pass
    return True

def _check_new_account(p):
    """The sign-in name is the member's email (ux1), or a classic username when one is given."""
    username, password = _s(p, "username", 60).lower(), p.get("password", "")
    email = _s(p, "email", 120).lower()
    display = _s(p, "display", 80)
    if not display: raise HTTPException(400, "Enter your name")
    if not username and email:
        if not EMAIL_RX.match(email): raise HTTPException(400, "Enter a valid email address, like you@yourbusiness.com")
        username = email
    elif not username: raise HTTPException(400, "Enter your email address")
    elif not (USER_RX.match(username) or EMAIL_RX.match(username)):
        raise HTTPException(400, "Username: 3-40 characters, lower-case letters, numbers, dot, dash or underscore")
    if not isinstance(password, str) or len(password) < PW_MIN or len(password) > 200: raise HTTPException(400, f"Password: use at least {PW_MIN} characters")
    if not _pw_ok(password, username): raise HTTPException(400, "That password is too easy to guess. Mix in a few different characters.")
    if not _username_free(username): raise HTTPException(409, "There's already an account with that email. Sign in instead, or reset your password.")
    return username, password, display

def _slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:20].strip("-")
    if not s or not s[0].isalpha(): s = "ws-" + s
    s = s if len(s) >= 3 else s + "-ws"
    if s.startswith("sample"): s = "ws-" + s
    return f"{s[:22].rstrip('-')}-{secrets.token_hex(2)}"

def _session_in(t, u_row):
    with tenancy.use(t): return auth._session(u_row, prefix=f"T.{t['id']}.")

def _client():
    t = tenancy.current()
    if not t or t.get("kind") != "client": raise HTTPException(403, "Only inside a client workspace")
    return t
def _sample(): t = tenancy.current() or {}; return t.get("id") == SAMPLE_TID
def _no_sample_writes():
    if _sample(): raise HTTPException(403, "This is the shared sample workspace: settings, team and knowledge are read-only here. Create your own workspace to change them.")

R = auth.require

def init_team_tables():
    db.x("""CREATE TABLE IF NOT EXISTS team_invites(code_hash TEXT PRIMARY KEY, hint TEXT, role TEXT, display TEXT, email TEXT, created REAL,
            expires REAL, used_at REAL, used_by TEXT, revoked INTEGER DEFAULT 0, by TEXT)""")

# ------------------------------------------------------------------ public
@router.post("/api/signup/request")
def signup_request(request: Request, p: dict = Body(...)):
    _limit(request, "request", 5)
    name, email, business, msg = _s(p, "name", 80), _s(p, "email", 120), _s(p, "business", 120), _s(p, "message", 1000)
    if not name or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): raise HTTPException(400, "Enter your name and a valid email")
    ip = hashlib.sha256(client_ip(request).encode()).hexdigest()[:16]
    tenancy.reg_exec("INSERT INTO access_requests(name,email,business,message,created,status,ip_hash) VALUES(?,?,?,?,?,?,?)",
                     (name, email, business, msg, time.time(), "new", ip), write=True)
    return {"ok": True, "message": "Thanks. Your request is saved for review; you'll get an invite code if it's approved. Nothing has been charged."}

def _use_community(code):
    """Atomically take one use of a community code. Returns its hint, or None if the code isn't a live community code."""
    if not code: return None
    n = tenancy.reg_exec("UPDATE community_codes SET uses=uses+1 WHERE code_hash=? AND revoked=0 AND uses<max_uses AND (expires IS NULL OR expires>?)",
                         (_h(code), time.time()), write="rowcount")
    if not n: return None
    r = tenancy.reg_exec("SELECT hint FROM community_codes WHERE code_hash=?", (_h(code),), one=True)
    return (r or {}).get("hint") or "?"
def _unuse_community(code):
    tenancy.reg_exec("UPDATE community_codes SET uses=MAX(0,uses-1) WHERE code_hash=?", (_h(code),), write=True)

MEMBER_AI_BUDGET = lambda: int(__import__("os").environ.get("OPERATOR_MEMBER_AI_BUDGET", "500000") or 0)
def _new_recovery(username, kind="personal", days=None):
    code = ("RC-" if kind == "personal" else "RESET-") + secrets.token_urlsafe(12)
    tenancy.reg_exec("INSERT OR REPLACE INTO recovery(username,kind,code_hash,created,expires) VALUES(?,?,?,?,?)",
                     (username, kind, _h("rc|" + code), time.time(), time.time() + days * 86400 if days else None), write=True)
    return code

@router.post("/api/signup")
def signup(request: Request, resp: Response, p: dict = Body(...)):
    if not SIGNUP_ENABLED(): raise HTTPException(403, "Sign-up is closed right now. Request access instead.")
    _limit(request, "signup", int(__import__("os").environ.get("OPERATOR_SIGNUP_PER_IP_HOUR", "150")))   # a live workshop on one wifi can still all sign up
    code, business = _s(p, "invite", 80), _s(p, "business", 80)
    if not code: raise HTTPException(400, "Enter your invite code")
    if not p.get("accept_terms"): raise HTTPException(400, "Please confirm you've read the terms and privacy notice")
    if not business:   # ux1: the business name is asked in onboarding, not at the door
        business = (_s(p, "display", 60).split(" ")[0] or "My") + "'s business"
    if len(business) < 2: raise HTTPException(400, "Enter your business name")
    inv = tenancy.reg_exec("SELECT * FROM invites WHERE code_hash=?", (_h(code),), one=True)
    if inv and (inv.get("used_at") or (inv.get("expires") and inv["expires"] < time.time())): inv = None
    if not inv:
        c = tenancy.reg_exec("SELECT * FROM community_codes WHERE code_hash=?", (_h(code),), one=True)
        if not c or c["revoked"] or (c["expires"] and c["expires"] < time.time()) or c["uses"] >= c["max_uses"]:
            raise HTTPException(403, "That code isn't valid (or it's used up or expired). Check it with whoever shared it, or request access.")
    username, password, display = _check_new_account(p)
    hint = None
    if not inv:
        hint = _use_community(code)
        if not hint: raise HTTPException(403, "That community code has just been used up. Ask whoever shared it for a new one.")
    tid = _slug(business)
    try:
        t = tenancy.provision(tid, business, kind="client", kb_scope="own", owner_username=username, owner_password=password, brand=business, by="signup")
        with tenancy.use(t):
            from . import schema
            schema.init_bound(); init_team_tables()
            db.x("UPDATE users SET display=? WHERE username=?", (display, username))
            settings.put("setup_progress", {}, by=username); settings.put("business", {"name": business}, by=username)
            if MEMBER_AI_BUDGET() > 0: settings.put("ai_token_budget", MEMBER_AI_BUDGET(), by="signup")   # AI answers on; spend is capped by the credits wallet + daily limits
            try:
                from . import credits; credits.balance()   # opens the wallet: the plan's monthly credit allowance is granted now
            except Exception: pass
            u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
        if inv: tenancy.reg_exec("UPDATE invites SET used_at=?, used_tid=? WHERE code_hash=?", (time.time(), tid, _h(code)), write=True)
        tenancy.add_login(username, tid)
    except Exception:
        if hint: _unuse_community(code)
        raise
    tenancy.reg_exec("INSERT OR REPLACE INTO signups VALUES(?,?,?,?,?)", (username, tid, "community" if hint else "invite", hint or "", time.time()), write=True)
    rc = _new_recovery(username)
    _set_cookie(resp, _session_in(t, u))
    return {"ok": True, "tenant": {"id": tid, "name": business}, "recovery_code": rc,
            "recovery_note": "Save this recovery code somewhere safe. It's the only way to reset your password yourself (no email is used). It's shown only now."}

@router.post("/api/join")
def join(request: Request, resp: Response, p: dict = Body(...)):
    _limit(request, "join", 10)
    code = _s(p, "code", 120)
    tid, _, secret = code.partition(".")
    t = tenancy.get(tid) if tid and secret else None
    if not t or t.get("kind") != "client" or t.get("status") != "active" or tid == SAMPLE_TID: raise HTTPException(403, "That join code isn't valid. Ask your workspace owner for a new one.")
    username, password, display = _check_new_account(p)
    with tenancy.use(t):
        init_team_tables()
        inv = db.q("SELECT * FROM team_invites WHERE code_hash=?", (_h(code),), one=True)
        if not inv or inv["used_at"] or inv["revoked"] or (inv["expires"] and inv["expires"] < time.time()):
            raise HTTPException(403, "That join code isn't valid (used, revoked or expired). Ask your workspace owner for a new one.")
        sid = None
        if inv["role"] == "student":
            sid = db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,last_checkin,demo,profile) VALUES(?,?,?,?,?,?,?,?,0,?)",
                       (display, inv["email"] or "", "", "", time.strftime("%Y-%m-%d"), "onboarding", "", None, "{}"))
        auth.create_user(username, inv["role"], display, pw=password, student_id=sid, demo=False)
        db.x("UPDATE team_invites SET used_at=?, used_by=? WHERE code_hash=?", (time.time(), username, _h(code)))
        db.audit(username, "team_joined", f"user:{username}", inv["role"])
        u = db.q("SELECT * FROM users WHERE username=?", (username,), one=True)
    tenancy.add_login(username, tid)
    _set_cookie(resp, _session_in(t, u))
    return {"ok": True, "tenant": {"id": tid, "name": t["name"]}, "role": inv["role"], "recovery_code": _new_recovery(username),
            "recovery_note": "Save this recovery code somewhere safe. It's the only way to reset your password yourself (no email is used). It's shown only now."}

_RESET_FAILS = {}
@router.post("/api/auth/reset")
def reset_password(request: Request, resp: Response, p: dict = Body(...)):
    """Reset a member password WITHOUT email: the personal recovery code from sign-up, or a one-time reset code the course owner
    issued (24 h). Wrong codes are rate-limited per connection and per username. Every old session is signed out."""
    _limit(request, "reset", 10)
    username, code, password = (_s(p, "username", 120) or _s(p, "email", 120)).lower(), _s(p, "code", 80), p.get("password", "")
    now = time.time()
    with _RLL:
        fails = [x for x in _RESET_FAILS.get(username, []) if now - x < 3600]; _RESET_FAILS[username] = fails
        if len(fails) >= 5: raise HTTPException(429, "Too many wrong codes for this username. Try again in an hour or ask the programme owner for a reset code.")
    t = tenancy.login_tenant(username) if username else None
    row = None
    if t and code:
        for kind in ("personal", "owner"):
            r = tenancy.reg_exec("SELECT * FROM recovery WHERE username=? AND kind=?", (username, kind), one=True)
            if r and secrets.compare_digest(r["code_hash"], _h("rc|" + code)) and (not r["expires"] or r["expires"] > now): row = r; break
    if not row or t.get("kind") != "client" or t.get("status") != "active":
        with _RLL: _RESET_FAILS.setdefault(username, []).append(now)
        raise HTTPException(403, "That email (or username) and recovery code don't match. Check the code you saved at sign-up, or ask the programme owner for a reset code.")
    if not _pw_ok(password, username):
        raise HTTPException(400, f"Choose a stronger password: at least {PW_MIN} characters, with a few different ones")
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE username=? AND demo=0", (username,), one=True)
        if not u: raise HTTPException(403, "That username and recovery code don't match.")
        db.x("UPDATE users SET pw=? WHERE id=?", (auth.hashpw(password), u["id"])); db.x("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        db.audit(username, "password_reset", f"user:{username}", row["kind"])
        tok = auth._session(u, prefix=f"T.{t['id']}.")
    if row["kind"] == "owner": tenancy.reg_exec("DELETE FROM recovery WHERE username=? AND kind='owner'", (username,), write=True)
    auth.clear_failures(client_ip(request), username)
    _set_cookie(resp, tok)
    return {"ok": True, "recovery_code": _new_recovery(username),
            "recovery_note": "Your password is changed and other devices are signed out. Here's a NEW recovery code (the old one no longer works). Save it; it's shown only now."}

@router.post("/api/auth/sample")
def sample_login(request: Request, resp: Response, p: dict = Body(...)):
    _limit(request, "sample", 60)
    role = p.get("role", "owner")
    if role not in SAMPLE_ROLES: raise HTTPException(400, "role must be one of " + ", ".join(SAMPLE_ROLES))
    t = tenancy.get(SAMPLE_TID)
    if not t or t.get("status") != "active": raise HTTPException(404, "The sample workspace isn't set up on this server")
    with tenancy.use(t):
        u = db.q("SELECT * FROM users WHERE role=? AND username LIKE 'sample-%' ORDER BY id LIMIT 1", (role,), one=True)
    if not u: raise HTTPException(404, "No sample account for that role")
    try:   # tidy up: visitor builds older than the sample TTL are deleted (seeded examples are never touched)
        from . import sample_scope
        with tenancy.use(t): sample_scope.purge_expired()
    except Exception: pass
    _set_cookie(resp, _session_in(t, u)); return {"ok": True, "tenant": {"id": SAMPLE_TID, "name": t["name"]}, "role": role}

# ------------------------------------------------------------------ setup wizard
def _kb_dir():
    t = _client(); d = tenancy.tenant_dir(t["id"]) / "kb"; d.mkdir(exist_ok=True); return d

def _integrations():
    from . import connections
    st = {c["id"]: c for c in connections.status()}
    out = []
    for cid in INTEGRATIONS:
        c = st.get(cid)
        if not c: continue
        mode = "key saved" if c["ready"] else "practice mode"
        out.append({"id": cid, "label": c["label"], "mode": mode, "ready": c["ready"], "how": c["how"].replace("Junior's OK", "your OK").replace("Junior", "the workspace owner"),
                    "fields": c["fields"], "tested": bool((c.get("last_test") or {}).get("ok")),
                    "note": "Live sending stays switched off. Everything runs as practice drafts until you connect a key and approve each action."})
    return out

def _setup_state():
    from . import console
    prog = settings.get("setup_progress", {}) or {}
    biz = settings.get("business", {}) or {}
    pers = console.personality()
    kb = [x for x in _kb_dir().glob("**/*") if x.is_file() and x.suffix in (".md", ".txt")]
    team = db.q("SELECT COUNT(*) n FROM users WHERE demo=0", one=True)["n"]
    return {"steps": [{"key": k, "done": bool(prog.get(k))} for k in STEPS], "finished": bool(prog.get("done")),
            "business": {k: biz.get(k, "") for k in ("name", "offer", "icp", "audience", "price", "goal")},
            "voice": {k: pers.get(k) for k in ("assistant_name", "owner_display_name", "speaking_style", "instructions", "no_answer_message")},
            "voice_rules": pers.get("rules", []), "knowledge_docs": len(kb), "team_members": team, "integrations": _integrations(),
            "sample": _sample(), "ai": {"budget": int(settings.get("ai_token_budget", 0) or 0),
                                         "note": "Answers are rules-only (quoted straight from your own material, no AI writing) until an AI budget is switched on for your workspace."}}

@router.get("/api/tenant/setup")
def setup_get(u=Depends(R("setup"))): return _setup_state()

@router.post("/api/tenant/setup")
def setup_post(p: dict = Body(...), u=Depends(R("setup"))):
    _no_sample_writes()
    from . import console
    step = p.get("step"); data = p.get("data") or {}
    if step not in STEPS + ("done", "reopen"): raise HTTPException(400, "unknown step")
    prog = dict(settings.get("setup_progress", {}) or {})
    if step == "business":
        biz = {k: (_s(data, k, 600) if k in ("offer", "icp", "audience") else _s(data, k, 120)) for k in ("name", "offer", "icp", "audience", "price", "goal")}
        if len(biz["name"]) < 2: raise HTTPException(400, "Enter your business name")
        from .runtime import scrub
        biz = {k: scrub(v) for k, v in biz.items()}
        settings.put("business", biz, by=u["username"]); settings.put("brand", biz["name"], by=u["username"])
        tenancy.reg_exec("UPDATE tenants SET name=? WHERE id=?", (biz["name"], _client()["id"]), write=True)
        cur = console.personality()
        if cur.get("assistant_name", "").endswith(" assistant") or not (settings.get("personality", {}) or {}).get("assistant_name"):
            console.set_personality({"owner_display_name": biz["name"], "assistant_name": f"{biz['name'][:60]} assistant"}, u["username"])
    elif step == "voice":
        keep = {k: data[k] for k in ("assistant_name", "owner_display_name", "speaking_style", "instructions", "no_answer_message") if k in data}
        try: console.set_personality(keep, u["username"])
        except ValueError as e: raise HTTPException(400, str(e))
    if step == "reopen": prog.pop("done", None)
    else: prog[step] = time.time()
    settings.put("setup_progress", prog, by=u["username"]); db.audit(u["username"], "setup_step", f"setup:{step}", "")
    return _setup_state()

@router.post("/api/tenant/voice/reset")
def voice_reset(u=Depends(R("setup"))):
    _no_sample_writes()
    from . import console
    d = console.client_defaults(); console.set_personality({k: d[k] for k in ("assistant_name", "owner_display_name", "speaking_style", "instructions", "no_answer_message")}, u["username"])
    return _setup_state()

# ------------------------------------------------------------------ own knowledge
def _safe_name(title, ext=".md"):
    base = re.sub(r"[^\w\- ]", "", title or "").strip().replace(" ", "_")[:60] or f"doc_{secrets.token_hex(3)}"
    return base + ext

def _kb_list():
    d = _kb_dir(); out = []
    links = _links()
    for x in sorted(d.glob("*")):
        if not x.is_file() or x.suffix not in (".md", ".txt"): continue
        txt = x.read_text(errors="ignore")
        out.append({"name": x.name, "title": x.stem.replace("_", " "), "words": len(txt.split()), "added": x.stat().st_mtime, "preview": txt[:220]})
    return {"docs": sorted(out, key=lambda r: -r["added"]), "links": links, "limit": KB_MAX_FILES,
            "note": "Only you and your team's answers use this material. It never leaves your workspace and isn't shared with other customers."}

def _links():
    f = _kb_dir() / ".links.json"
    try: return json.loads(f.read_text())
    except Exception: return []

def _write_doc(title, text, src):
    d = _kb_dir()
    if len([x for x in d.glob("*") if x.suffix in (".md", ".txt")]) >= KB_MAX_FILES: raise HTTPException(400, f"Knowledge is limited to {KB_MAX_FILES} documents per workspace")
    from .runtime import scrub
    text = scrub(text or "").strip()[:KB_MAX_CHARS]
    if len(text.split()) < 12: raise HTTPException(400, "That's too short to be useful. Add at least a few sentences.")
    name = _safe_name(title); p = d / name
    if p.exists(): p = d / _safe_name(f"{title} {secrets.token_hex(2)}")
    p.write_text(f"# {title}\n\n{text}\n"); db.audit(tenancy.current()["id"], "kb_added", f"kb:{p.name}", f"{src} {len(text.split())} words")
    return {"ok": True, "name": p.name, "words": len(text.split())}

@router.get("/api/tenant/kb")
def kb_list(u=Depends(R("knowledge"))): _client(); return _kb_list()

@router.post("/api/tenant/kb/text")
def kb_text(p: dict = Body(...), u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    title = _s(p, "title", 80) or "Untitled note"; text = p.get("text", "")
    if not isinstance(text, str): raise HTTPException(400, "text must be text")
    return _write_doc(title, text, "pasted")

@router.post("/api/tenant/kb/upload")
def kb_upload(p: dict = Body(...), u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    from . import threads
    name = re.sub(r"[^\w.\- ]", "_", Path(_s(p, "name", 120) or "file").name)
    try: data = base64.b64decode(p.get("b64") or "", validate=False)
    except Exception: raise HTTPException(400, "Couldn't read that file")
    if not data: raise HTTPException(400, "Empty file")
    if len(data) > 10 * 1024 * 1024: raise HTTPException(400, "Files are limited to 10 MB")
    text, method = threads.parse(name, data)
    if not text: raise HTTPException(400, "No text found in that file. Supported: .txt .md .pdf .docx .srt .vtt .csv .html, or paste the text.")
    return {**_write_doc(Path(name).stem.replace("_", " "), text, method), "method": method}

@router.post("/api/tenant/kb/link")
def kb_link(p: dict = Body(...), u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    url, title, text = _s(p, "url", 500), _s(p, "title", 80), p.get("text") or ""
    if not re.match(r"^https?://[^\s]+$", url): raise HTTPException(400, "Enter a full link starting with https://")
    if isinstance(text, str) and text.strip(): return _write_doc(title or url, f"Source: {url}\n\n{text}", "link+text")
    links = _links(); links.insert(0, {"url": url, "title": title or url, "added": time.time(),
                                       "status": "Saved as a reminder only. Web reading is switched off, so paste the page text or transcript to use it in answers."})
    (_kb_dir() / ".links.json").write_text(json.dumps(links[:200])); return {"ok": True, "saved_link_only": True}

@router.delete("/api/tenant/kb/{name}")
def kb_delete(name: str, u=Depends(R("knowledge"))):
    _client(); _no_sample_writes()
    if u["role"] != "owner": raise HTTPException(403, "Only the workspace owner can remove knowledge")
    p = _kb_dir() / Path(name).name
    if p.suffix not in (".md", ".txt") or not p.exists(): raise HTTPException(404, "not found")
    p.unlink(); db.audit(u["username"], "kb_removed", f"kb:{p.name}", ""); return _kb_list()

# ------------------------------------------------------------------ team
@router.get("/api/tenant/team")
def team(u=Depends(R("team"))):
    _client(); init_team_tables()
    members = db.q("SELECT username, role, display FROM users WHERE demo=0 ORDER BY role, username")
    inv = db.q("SELECT hint, role, display, email, created, expires FROM team_invites WHERE used_at IS NULL AND revoked=0 AND (expires IS NULL OR expires>?) ORDER BY created DESC", (time.time(),))
    return {"members": members, "invites": inv, "roles": list(TEAM_ROLES), "sample": _sample()}

@router.post("/api/tenant/team/invite")
def team_invite(p: dict = Body(...), u=Depends(R("team"))):
    t = _client(); _no_sample_writes(); init_team_tables()
    role, display, email = p.get("role"), _s(p, "display", 80), _s(p, "email", 120)
    if role not in TEAM_ROLES: raise HTTPException(400, "role must be one of " + ", ".join(TEAM_ROLES))
    if db.q("SELECT COUNT(*) n FROM team_invites WHERE used_at IS NULL AND revoked=0", one=True)["n"] >= 100: raise HTTPException(400, "Too many open invites: revoke some first")
    code = f"{t['id']}.{secrets.token_urlsafe(12)}"; hint = code[-4:]
    db.x("INSERT INTO team_invites(code_hash,hint,role,display,email,created,expires,by) VALUES(?,?,?,?,?,?,?,?)",
         (_h(code), hint, role, display, email, time.time(), time.time() + 14 * 86400, u["username"]))
    db.audit(u["username"], "team_invited", f"invite:{hint}", role)
    return {"ok": True, "code": code, "hint": hint, "role": role, "expires_days": 14,
            "how": "Share this code yourself (nothing is emailed). They open the sign-in page, choose 'Join with a code', and set their own password. It works once and is shown only now."}

@router.post("/api/tenant/team/revoke")
def team_revoke(p: dict = Body(...), u=Depends(R("team"))):
    _client(); _no_sample_writes(); init_team_tables()
    hint = _s(p, "hint", 8)
    db.x("UPDATE team_invites SET revoked=1 WHERE hint=? AND used_at IS NULL", (hint,)); return team(u)

@router.post("/api/tenant/team/remove")
def team_remove(p: dict = Body(...), u=Depends(R("team"))):
    _client(); _no_sample_writes()
    name = _s(p, "username", 60).lower()
    if name == u["username"]: raise HTTPException(400, "You can't remove yourself")
    m = db.q("SELECT id, role FROM users WHERE username=? AND demo=0", (name,), one=True)
    if not m: raise HTTPException(404, "not found")
    if m["role"] == "owner": raise HTTPException(400, "Owners can't be removed here")
    db.x("DELETE FROM sessions WHERE user_id=?", (m["id"],)); db.x("DELETE FROM users WHERE id=?", (m["id"],))
    tenancy.reg_exec("DELETE FROM logins WHERE username=? AND tid=?", (name, _client()["id"]), write=True)
    db.audit(u["username"], "team_removed", f"user:{name}", m["role"]); return team(u)

# ------------------------------------------------------------------ plan
@router.get("/api/tenant/billing")
def billing(u=Depends(R("billing"))):
    _client()
    return {"status": "not connected", "plan": "Early access", "charged": False,
            "note": "Payments aren't connected yet, so nothing is charged and no card is stored. When billing goes live you'll see your plan, invoices and a way to cancel here.",
            "ai": {"budget": int(settings.get("ai_token_budget", 0) or 0), "mode": "rules-only answers" if not int(settings.get("ai_token_budget", 0) or 0) else "AI answers on"}}

@router.get("/api/tenant/tips")
def tips(u=Depends(R("help"))):
    """First-run checklist for the signed-in role (all roles)."""
    _client()
    role = u["role"]; kb = len([x for x in _kb_dir().glob("*") if x.suffix in (".md", ".txt")])
    prog = settings.get("setup_progress", {}) or {}
    return {"role": role, "sample": _sample(), "knowledge_docs": kb, "setup_finished": bool(prog.get("done")), "workspace": _client()["name"]}

# ------------------------------------------------------------------ owner (course owner's real account): buyers
def OWNER(request: Request):
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    if tenancy.is_client() or u["role"] != "owner" or u.get("demo", 1): raise HTTPException(403, "Owner account only")
    return u

def new_invite(note="", days=30, by="cli"):
    code = "OPAI-" + secrets.token_urlsafe(10)
    tenancy.reg_exec("INSERT INTO invites(code_hash,note,created,expires,by) VALUES(?,?,?,?,?)", (_h(code), note[:200], time.time(), time.time() + days * 86400, by), write=True)
    return code

@router.get("/api/buyers")
def buyers(u=Depends(OWNER)):
    ts = [t for t in tenancy.all_tenants() if t["kind"] == "client"]
    reqs = tenancy.reg_exec("SELECT id,name,email,business,message,created,status FROM access_requests ORDER BY created DESC LIMIT 200")
    inv = tenancy.reg_exec("SELECT note,created,expires,used_at,used_tid FROM invites ORDER BY created DESC LIMIT 200")
    return {"workspaces": ts, "requests": reqs, "invites": inv}

@router.post("/api/buyers/invite")
def buyers_invite(p: dict = Body(default={}), u=Depends(OWNER)):
    return {"code": new_invite(_s(p, "note", 200), int(p.get("days") or 30), u["username"]), "note": "Shown once. Share it yourself; nothing is sent."}


# ------------------------------------------------------------------ owner: community launch (codes, members, resets)
def new_community_code(note="", max_uses=500, days=30, by="cli"):
    code = "JOIN-" + secrets.token_urlsafe(9)
    tenancy.reg_exec("INSERT INTO community_codes(code_hash,hint,note,created,expires,max_uses,uses,revoked,by) VALUES(?,?,?,?,?,?,0,0,?)",
                     (_h(code), code[-4:], note[:200], time.time(), time.time() + days * 86400, int(max_uses), by), write=True)
    return code

@router.post("/api/buyers/community")
def community_create(p: dict = Body(default={}), u=Depends(OWNER)):
    mx = max(1, min(5000, int(p.get("max_uses") or 500))); days = max(1, min(365, int(p.get("days") or 30)))
    code = new_community_code(_s(p, "note", 200), mx, days, u["username"])
    path = f"/?invite={code}#/signup"
    try:
        from . import oauth_connect
        base = oauth_connect.public_base(None) or ""   # primary_url (Tailscale Funnel), then ngrok url; never the browser's origin
    except Exception: base = ""
    return {"code": code, "max_uses": mx, "expires_days": days, "link_path": path,
            "link_url": (base.rstrip("/") + path) if base.startswith("https://") else "",
            "note": "Shown once. Share the link yourself (nothing is sent). Each person who uses it gets their own private workspace."}

@router.get("/api/buyers/community")
def community_list(u=Depends(OWNER)):
    return {"codes": tenancy.reg_exec("SELECT hint,note,created,expires,max_uses,uses,revoked FROM community_codes ORDER BY created DESC LIMIT 100")}

@router.post("/api/buyers/community/revoke")
def community_revoke(p: dict = Body(...), u=Depends(OWNER)):
    tenancy.reg_exec("UPDATE community_codes SET revoked=1 WHERE hint=?", (_s(p, "hint", 8),), write=True); return community_list(u)

@router.post("/api/buyers/reset-code")
def owner_reset_code(p: dict = Body(...), u=Depends(OWNER)):
    name = _s(p, "username", 60).lower(); t = tenancy.login_tenant(name)
    if not t or t.get("kind") != "client": raise HTTPException(404, "No member with that username")
    code = _new_recovery(name, "owner", days=1); db.audit(u["username"], "member_reset_code", f"user:{name}", t["id"])
    return {"username": name, "code": code, "expires_hours": 24,
            "how": "Give this to the member yourself (nothing is sent). On the sign-in page they choose 'Forgot password?', enter their username, this code and a new password. It works once."}

@router.post("/api/buyers/suspend")
def owner_suspend(p: dict = Body(...), u=Depends(OWNER)):
    tid = _s(p, "tid", 40); t = tenancy.get(tid)
    if not t or t.get("kind") != "client" or tid == SAMPLE_TID: raise HTTPException(404, "not found")
    (tenancy.resume if p.get("resume") else tenancy.suspend)(tid, by=u["username"]); return {"ok": True, "tenant": tenancy.get(tid)}

_OV = {"t": 0, "v": None}
@router.get("/api/buyers/overview")
def buyers_overview(u=Depends(OWNER)):
    """Members admin: every member workspace with sign-up time, how it joined, last sign-in, credits left and today's AI use (cached 20 s)."""
    if _OV["v"] and time.time() - _OV["t"] < 20: return _OV["v"]
    sig = {r["tid"]: r for r in tenancy.reg_exec("SELECT * FROM signups")}
    rows, day = [], time.time() - 86400
    for t in tenancy.all_tenants():
        if t["kind"] != "client" or t["id"] == SAMPLE_TID: continue
        r = {"id": t["id"], "name": t["name"], "status": t["status"], "created": t["created"], "via": (sig.get(t["id"]) or {}).get("via", "cli"),
             "owner": (sig.get(t["id"]) or {}).get("username", "")}
        try:
            with tenancy.use(t) if t["status"] == "active" else _null():
                if t["status"] == "active":
                    r["users"] = db.q("SELECT COUNT(*) n FROM users WHERE demo=0", one=True)["n"]
                    r["last_login"] = (db.q("SELECT MAX(created) t FROM sessions", one=True) or {}).get("t")
                    try: r["tokens_24h"] = int((db.q("SELECT SUM(qty) n FROM usage_events WHERE kind='tokens' AND ts>?", (day,), one=True) or {}).get("n") or 0)
                    except Exception: r["tokens_24h"] = None
                    try:
                        from . import credits; b = credits.balance(); r["credits_left"] = b.get("balance"); r["plan"] = b.get("plan_label")
                    except Exception: r["credits_left"] = None
        except Exception as e: r["error"] = type(e).__name__
        rows.append(r)
    rows.sort(key=lambda r: -(r["created"] or 0))
    out = {"members": rows, "total": len(rows), "last_24h": sum(1 for r in rows if (r["created"] or 0) > day),
           "codes": tenancy.reg_exec("SELECT hint,note,created,expires,max_uses,uses,revoked FROM community_codes ORDER BY created DESC LIMIT 50"),
           "requests": tenancy.reg_exec("SELECT id,name,email,business,created,status FROM access_requests ORDER BY created DESC LIMIT 100")}
    _OV.update(t=time.time(), v=out); return out

import contextlib as _ctx
_null = _ctx.nullcontext
