"""Optional sign-in for mini-apps ('build me a tool' pages at /s/<slug>/app), Viktor parity.

Off by default. The page owner turns it on per app and chooses who gets in:
  invite: only people the owner adds (each gets a one-time-shown access code the owner shares themselves; nothing is emailed)
  open:   anyone can create their own login on the app (name + email + password), e.g. a client portal tracker
Signed-in visitors' entries are tagged with their name and they see their own saved entries back (a KPI tracker keeps their days).
Session = an HMAC-signed cookie scoped to /s/<slug> with a per-app key kept server-side in site.json. Passwords/codes are PBKDF2-hashed.
The tool page itself stays in its CSP sandbox; identity reaches the submit via a signed hidden field, never a script."""
import hashlib, hmac, html, json, re, secrets, time
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from . import sites, auth
R = auth.require

router = APIRouter()
MODES = ("off", "invite", "open")
TTL = 30 * 86400
MAX_USERS = 500
E = html.escape

def state(m):
    lg = m.get("login") or {}
    return {"mode": lg.get("mode") if lg.get("mode") in MODES else "off", "users": [{"name": u["name"], "email": u.get("email") or "", "created": u.get("created"), "self": bool(u.get("self"))}
                                                                                for u in lg.get("users") or []]}

def on(m): return state(m)["mode"] != "off"

def _save(m):
    with sites._LOCK:
        (sites.root() / m["slug"] / "site.json").write_text(json.dumps(m))

def _key(m):
    lg = m.setdefault("login", {})
    if not lg.get("key"): lg["key"] = secrets.token_hex(32)
    return lg["key"]

def _norm(name): return re.sub(r"\s+", " ", str(name or "")).strip()[:60]

def sign(m, name, ttl=TTL):
    exp = int(time.time() + ttl); body = f"{name}|{exp}"
    return body + "|" + hmac.new(_key(m).encode(), body.encode(), hashlib.sha256).hexdigest()[:40]

def who(m, token):
    """The signed-in name for this app, or None."""
    try:
        name, exp, sig = str(token or "").rsplit("|", 2)
        good = hmac.new(((m.get("login") or {}).get("key") or "").encode(), f"{name}|{exp}".encode(), hashlib.sha256).hexdigest()[:40]
        if not (m.get("login") or {}).get("key") or not hmac.compare_digest(sig, good) or int(exp) < time.time(): return None
        if not any(u["name"].lower() == name.lower() for u in (m.get("login") or {}).get("users") or []): return None   # removed users lose access at once
        return name
    except (ValueError, AttributeError):
        return None

def cookie_name(slug): return f"ml_{slug}"

# ---------------- owner controls ----------------
def set_mode(m, mode):
    if mode not in MODES: raise ValueError("mode must be off, invite or open")
    m.setdefault("login", {})["mode"] = mode; _key(m); _save(m); return state(m)

def add_user(m, name, email=""):
    name = _norm(name)
    if len(name) < 2: raise ValueError("Give the person a name (2+ characters).")
    lg = m.setdefault("login", {}); us = lg.setdefault("users", [])
    if any(u["name"].lower() == name.lower() for u in us): raise ValueError(f"{name} already has a login on this app.")
    if len(us) >= MAX_USERS: raise ValueError("This app has the maximum number of logins.")
    code = "-".join(secrets.token_hex(2) for _ in range(3))
    us.append({"name": name, "email": str(email or "")[:120], "pw": auth.hashpw(code), "created": time.time()})
    if lg.get("mode", "off") == "off": lg["mode"] = "invite"
    _key(m); _save(m)
    return code

def remove_user(m, name):
    lg = m.setdefault("login", {}); n = _norm(name).lower()
    before = len(lg.get("users") or [])
    lg["users"] = [u for u in lg.get("users") or [] if u["name"].lower() != n]
    if len(lg["users"]) == before: raise ValueError("No login with that name on this app.")
    _save(m); return state(m)

@router.get("/api/mbang/sites/{slug}/access")
def access_get(slug: str, u=Depends(R("mbang"))):
    m = sites._own(slug, u)
    if m.get("kind") != "tool": raise HTTPException(400, "Sign-in is available on mini-apps (tools)")
    return {**state(m), "login_url": f"/s/{slug}/login"}

@router.post("/api/mbang/sites/{slug}/access")
def access_post(slug: str, p: dict = Body(...), u=Depends(R("mbang"))):
    m = sites._own(slug, u)
    if m.get("kind") != "tool": raise HTTPException(400, "Sign-in is available on mini-apps (tools)")
    try:
        out = {}
        if p.get("mode"): set_mode(m, p["mode"])
        if p.get("add"): out["code"] = add_user(m, (p["add"] or {}).get("name"), (p["add"] or {}).get("email"))
        if p.get("remove"): remove_user(m, p["remove"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    from . import db
    db.audit(u["username"], "miniapp_access", f"site:{slug}", json.dumps({k: p.get(k) for k in ("mode", "remove")} | ({"added": (p.get("add") or {}).get("name")} if p.get("add") else {})))
    return {**state(m), **out, "login_url": f"/s/{slug}/login",
            **({"how": "Share this code with them yourself (nothing is emailed). It's shown only now. They sign in on the app's link with their name and this code."} if out.get("code") else {})}

# ---------------- visitor pages ----------------
_CSS = sites_css = ("*{box-sizing:border-box;margin:0}body{font:16px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Inter,Roboto,sans-serif;background:#0e0f13;color:#f2f0ea;min-height:100vh;"
                    "display:flex;justify-content:center;align-items:center;padding:40px 16px}.wrap{width:100%;max-width:420px}.eyebrow{font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#cfa14a;font-weight:700}"
                    "h1{font:600 28px/1.2 Georgia,serif;margin:8px 0 6px}.sub{color:#a8a59c;font-size:15px}.card{background:#17181e;border:1px solid #262830;border-radius:18px;padding:22px;margin-top:18px}"
                    "label{display:block;font-size:13px;color:#a8a59c;margin:12px 0 6px}input{width:100%;background:#0e0f13;border:1px solid #2c2e37;border-radius:12px;color:#f2f0ea;padding:12px 14px;font:inherit}"
                    ".btn{display:block;width:100%;margin-top:18px;background:#cfa14a;color:#14120d;border:0;border-radius:999px;padding:13px 22px;font-weight:700;font-size:15px;cursor:pointer}"
                    ".err{background:#3a1d1d;color:#ffb4b4;border-radius:12px;padding:10px 14px;margin-top:14px;font-size:14px}.muted{color:#a8a59c;font-size:13px;margin-top:14px}a{color:#cfa14a}")
_HDR = {**sites._HDR, "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; font-src 'self' data:; form-action 'self'; frame-ancestors 'self'; base-uri 'none'"}

def _page(m, body):
    return HTMLResponse(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
                        f"<title>Sign in · {E(m['title'])}</title><style>{_CSS}</style></head><body><div class='wrap'><p class='eyebrow'>Sign in</p><h1>{E(m['title'])}</h1>{body}"
                        "<p class='muted'>Your entries are kept privately for the app's owner and shown back only to you. Nothing is emailed.</p></div></body></html>", headers=_HDR)

def _login_form(m, err="", signup=False):
    st = state(m)
    msg = f"<div class='err' role='alert'>{E(err)}</div>" if err else ""
    if signup:
        return _page(m, f"<p class='sub'>Create your login for this app.</p>{msg}<form class='card' method='post' action='/s/{m['slug']}/signup'>"
                        "<label for='n'>Your name</label><input id='n' name='name' required autocomplete='name'><label for='e'>Email</label><input id='e' name='email' type='email' required autocomplete='email'>"
                        "<label for='p'>Choose a password (8+ characters)</label><input id='p' name='password' type='password' minlength='8' required autocomplete='new-password'>"
                        f"<button class='btn'>Create login</button></form><p class='muted'>Already have one? <a href='/s/{m['slug']}/login'>Sign in</a></p>")
    hint = "Use the name and access code you were given." if st["mode"] == "invite" else "Use your name and password."
    extra = f"<p class='muted'>New here? <a href='/s/{m['slug']}/signup'>Create a login</a></p>" if st["mode"] == "open" else ""
    return _page(m, f"<p class='sub'>{hint}</p>{msg}<form class='card' method='post' action='/s/{m['slug']}/login'>"
                    "<label for='n'>Name</label><input id='n' name='name' required autocomplete='username'>"
                    f"<label for='p'>{'Access code' if st['mode'] == 'invite' else 'Password'}</label><input id='p' name='password' type='password' required autocomplete='current-password'>"
                    f"<button class='btn'>Sign in</button></form>{extra}")

def _form(raw):
    from urllib.parse import parse_qs
    return {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "ignore"), keep_blank_values=True).items()}

def _set(resp, request, m, name):
    resp.set_cookie(cookie_name(m["slug"]), sign(m, name), max_age=TTL, path=f"/s/{m['slug']}", httponly=True, samesite="lax",
                    secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https")
    return resp

_FAILS = {}
def _throttle(slug, request):
    from .buyer import client_ip   # G2: the leftmost X-Forwarded-For entry is the client's own choice; never key a limit on it
    ip = client_ip(request)
    k = (slug, ip); now = time.time()
    xs = [t for t in _FAILS.get(k, []) if t > now - 900]; _FAILS[k] = xs
    return len(xs) >= 10, k

@router.get("/s/{slug}/login", include_in_schema=False)
def login_page(slug: str):
    m = sites._meta(slug)
    if m.get("kind") != "tool" or not on(m): return RedirectResponse(f"/s/{slug}")
    return _login_form(m)

@router.post("/s/{slug}/login", include_in_schema=False)
async def login_post(slug: str, request: Request):
    m = sites._meta(slug)
    if m.get("kind") != "tool" or not on(m): return RedirectResponse(f"/s/{slug}", status_code=303)
    blocked, k = _throttle(slug, request)
    if blocked: return _login_form(m, "Too many tries. Wait 15 minutes and try again.")
    f = _form(await request.body()); name = _norm(f.get("name")); pw = str(f.get("password") or "")[:200]
    u = next((x for x in (m.get("login") or {}).get("users") or [] if x["name"].lower() == name.lower()), None)
    if not u or not auth.checkpw(pw, u["pw"]):
        _FAILS.setdefault(k, []).append(time.time())
        return _login_form(m, "That name and code don't match. Check them and try again.")
    return _set(RedirectResponse(f"/s/{slug}/app", status_code=303), request, m, u["name"])

@router.get("/s/{slug}/signup", include_in_schema=False)
def signup_page(slug: str):
    m = sites._meta(slug)
    if m.get("kind") != "tool" or state(m)["mode"] != "open": return RedirectResponse(f"/s/{slug}/login")
    return _login_form(m, signup=True)

@router.post("/s/{slug}/signup", include_in_schema=False)
async def signup_post(slug: str, request: Request):
    m = sites._meta(slug)
    if m.get("kind") != "tool" or state(m)["mode"] != "open": return RedirectResponse(f"/s/{slug}/login", status_code=303)
    f = _form(await request.body()); name = _norm(f.get("name")); email = str(f.get("email") or "").strip()[:120]; pw = str(f.get("password") or "")[:200]
    if len(name) < 2: return _login_form(m, "Add your name.", signup=True)
    if not re.match(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,}$", email, re.I): return _login_form(m, "That email doesn't look right.", signup=True)
    if len(pw) < 8: return _login_form(m, "Use at least 8 characters for the password.", signup=True)
    with sites._LOCK:
        m = sites._meta(slug); us = m.setdefault("login", {}).setdefault("users", [])
        if any(u["name"].lower() == name.lower() for u in us): return _login_form(m, "That name is taken on this app. Add a surname or initial.", signup=True)
        if len(us) >= MAX_USERS: return _login_form(m, "This app isn't taking new logins right now.", signup=True)
        us.append({"name": name, "email": email, "pw": auth.hashpw(pw), "created": time.time(), "self": True}); _key(m)
        (sites.root() / slug / "site.json").write_text(json.dumps(m))
    return _set(RedirectResponse(f"/s/{slug}/app", status_code=303), request, m, name)

@router.get("/s/{slug}/logout", include_in_schema=False)
def logout(slug: str):
    sites._meta(slug)
    r = RedirectResponse(f"/s/{slug}/login" if on(sites._meta(slug)) else f"/s/{slug}", status_code=303)
    r.delete_cookie(cookie_name(slug), path=f"/s/{slug}"); return r

# ---------------- hooks used by sites.py ----------------
def own_entries(m, name, limit=50):
    rows = []
    try:
        for l in (sites.root() / m["slug"] / "submissions.jsonl").read_text().splitlines()[-2000:]:
            r = json.loads(l)
            if (r.get("user") or "").lower() == name.lower(): rows.append(r)
    except OSError: pass
    return rows[-limit:]

def decorate(m, page_html, name):
    """Signed-in view: a 'signed in as' bar, a signed identity field on every form, and the visitor's own saved entries."""
    tok = E(sign(m, name, ttl=12 * 3600))
    h = page_html.replace("<input type='hidden' name='_page'", f"<input type='hidden' name='_who' value='{tok}'><input type='hidden' name='_page'")
    bar = (f"<div style='display:flex;justify-content:space-between;gap:10px;font-size:13px;color:#a8a59c;margin-bottom:14px'><span>Signed in as <b style='color:#f2f0ea'>{E(name)}</b></span>"
           f"<a href='/s/{m['slug']}/logout' style='color:#cfa14a'>Sign out</a></div>")
    h = h.replace("<div class='wrap'>", "<div class='wrap'>" + bar, 1)
    mine = own_entries(m, name)
    if m.get("tool") == "kpi":   # a signed-in tracker saves each day to the visitor's account instead of living only in the open page
        rows = [[r["fields"].get("date") or "-", *(int(re.sub(r"\D", "", r["fields"].get(k) or "0") or 0) for k in ("leads", "calls", "sales"))] for r in mine if r.get("page") == "app"]
        h = h.replace("<button class='btn' type='button' id='add'>Add day</button>",
                      f"<form method='post' action='/s/{m['slug']}/submit' id='kf'><input type='hidden' name='_who' value='{tok}'><input type='hidden' name='_page' value='app'>"
                      "<input type='hidden' name='date' id='fd'><input type='hidden' name='leads' id='fl'><input type='hidden' name='calls' id='fc'><input type='hidden' name='sales' id='fs'>"
                      "<button class='btn' type='button' id='add'>Save day to my account</button></form>")
        h = h.replace("var R=[];", f"var R={json.dumps(rows)};")
        h = h.replace("document.getElementById('add').onclick=function(){R.push([document.getElementById('d').value||'-',n('l'),n('c'),n('s')]);draw()};",
                      "document.getElementById('add').onclick=function(){document.getElementById('fd').value=document.getElementById('d').value||'';document.getElementById('fl').value=n('l');"
                      "document.getElementById('fc').value=n('c');document.getElementById('fs').value=n('s');document.getElementById('kf').submit()};draw();")
        h = h.replace("Kept on this page only while it's open: copy the CSV to save it.", "Saved to your account. Only you and the app's owner can see these.")
    elif m.get("tool") == "custom":   # fix5: a signed-in custom tracker saves every row to the visitor's account
        from . import tools_builder as _tb
        sp = (m.get("params") or {}).get("spec") or _tb.default_spec(); ids = [c["id"] for c in sp["columns"]]
        rows = [[str(r["fields"].get(i, "")) for i in ids] for r in own_entries(m, name, 500) if r.get("page") == "app"]
        hid = "".join(f"<input type='hidden' name='{E(i)}' id='h_{E(i)}'>" for i in ids)
        h = h.replace("<p class='foot'>", f"<form method='post' action='/s/{m['slug']}/submit' id='cf' style='display:none'><input type='hidden' name='_who' value='{tok}'><input type='hidden' name='_page' value='app'>{hid}</form><p class='foot'>", 1)
        h = h.replace("var R=[];", f"var R={_tb._j(rows)};", 1)
        h = h.replace("if(ed>=0)R[ed]=r;else R.push(r);reset();draw()};", "C.forEach(function(c,j){document.getElementById('h_'+c.id).value=r[j]});document.getElementById('cf').submit()};", 1)
        h = h.replace("This open page keeps rows while it's open. Copy the CSV to save them, or ask for sign-in on this tool so rows are saved to your account.",
                      "Saved to your account; only you and the tool's owner can see them. An edit is saved as a new row, so the newest row is the current one.")
    elif mine:
        lis = "".join(f"<tr><td>{E(time.strftime('%d %b %Y', time.localtime(r['at'])))}</td><td>{E(', '.join(f'{k}: {v}' for k, v in list(r.get('fields', {}).items())[:3])[:140])}</td></tr>" for r in mine[::-1][:10])
        h = h.replace("<p class='foot'>", f"<div class='card'><p class='eyebrow'>Your saved entries</p><table><tbody>{lis}</tbody></table></div><p class='foot'>", 1)
    return h
