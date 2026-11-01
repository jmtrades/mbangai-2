"""One-click "Connect with X" for every executor area: OAuth 2.0 authorisation-code flow per provider.

- One redirect URI per provider: {PUBLIC_URL}/api/oauth/callback/{provider}. PUBLIC_URL = env OPERATOR_PUBLIC_URL, else the tunnel URL
  written by scripts/public_prod.sh (data/public_prod/url), else the request's own host. Register exactly that URI in each developer app.
- state: 32 random bytes, stored server-side in THIS workspace's database with the user, area, redirect URI and (Google, Calendly) a
  PKCE verifier; single use, 15 minutes, and the callback must come back on the same signed-in user's session (no login-CSRF).
- Tokens go into the per-workspace encrypted vault (connections.py, AES-GCM) in the exact fields the areas already use; refresh tokens and
  expiry live beside them under "_oauth". Calendly and HighLevel access tokens are refreshed before use; Google areas refresh themselves.
- Disconnect revokes at the provider where the provider offers it, then wipes the vault entry.
- App credentials (client id / secret) are the server owner's, read from env or the secrets file, never printed or sent to the browser.
  When they're missing, start() raises SetupNeeded with the exact variable names, and the card shows an 'app credentials missing' box."""
import base64, hashlib, json, os, secrets, time, urllib.parse
import requests
from . import config, connections, db

class SetupNeeded(Exception):
    def __init__(self, provider, missing):
        super().__init__(f"{PROV[provider]['label']} app credentials are not set on the server"); self.provider, self.missing = provider, missing
class OAuthError(Exception):
    def __init__(self, msg, fix="Start the connection again.", kind="auth"): super().__init__(msg); self.fix, self.kind = fix, kind

G = "https://www.googleapis.com/auth/"
GOOGLE_SCOPES = {"google_ads": [G + "adwords"], "booking": [G + "calendar.events", G + "calendar.freebusy"],
                 "sheets": [G + "spreadsheets"], "email_send": [G + "gmail.send", G + "gmail.metadata"]}

PROV = {
 "google": dict(label="Google", env=("OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET"), pkce=True,
                auth="https://accounts.google.com/o/oauth2/v2/auth", token="https://oauth2.googleapis.com/token",
                extra={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"}, sep=" "),
 "tiktok": dict(label="TikTok for Business", env=("OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET"),
                auth="https://business-api.tiktok.com/portal/auth", token="https://business-api.tiktok.com/open_api/v1.3/oauth2/access_token/",
                id_param="app_id", no_response_type=True),
 "stripe": dict(label="Stripe", env=("OPERATOR_STRIPE_CONNECT_CLIENT_ID", "OPERATOR_STRIPE_PLATFORM_SECRET_KEY"),
                auth="https://connect.stripe.com/oauth/authorize", token="https://connect.stripe.com/oauth/token", scopes=["read_write"]),
 "netlify": dict(label="Netlify", env=("OPERATOR_NETLIFY_CLIENT_ID", "OPERATOR_NETLIFY_CLIENT_SECRET"),
                 auth="https://app.netlify.com/authorize", token="https://api.netlify.com/oauth/token"),
 "calendly": dict(label="Calendly", env=("OPERATOR_CALENDLY_CLIENT_ID", "OPERATOR_CALENDLY_CLIENT_SECRET"), pkce=True,
                  auth="https://auth.calendly.com/oauth/authorize", token="https://auth.calendly.com/oauth/token"),
 "leadconnector": dict(label="HighLevel", env=("OPERATOR_GHL_CLIENT_ID", "OPERATOR_GHL_CLIENT_SECRET"),
             auth="https://marketplace.gohighlevel.com/v2/oauth/chooselocation", token="https://services.leadconnectorhq.com/oauth/token", sep=" ",
             scopes=["contacts.readonly", "contacts.write", "opportunities.readonly", "opportunities.write", "workflows.readonly",
                     "conversations.readonly", "conversations.write", "conversations/message.write", "calendars.readonly", "calendars/events.write", "locations.readonly"]),
 "slack": dict(label="Slack", env=("OPERATOR_SLACK_CLIENT_ID", "OPERATOR_SLACK_CLIENT_SECRET"),
               auth="https://slack.com/oauth/v2/authorize", token="https://slack.com/api/oauth.v2.access", scopes=["chat:write", "incoming-webhook"]),
 "meta": dict(label="Meta (Facebook Login for Business)", env=("OPERATOR_META_APP_ID", "OPERATOR_META_APP_SECRET"), auth="", token=""),
}
AREA_PROVIDER = {"google_ads": "google", "booking": "google", "sheets": "google", "email_send": "google", "tiktok_ads": "tiktok",
                 "stripe_pay": "stripe", "publish_site": "netlify", "calendly": "calendly", "ghl_full": "leadconnector", "notify": "slack", "social_meta": "meta"}
CALLBACK = "/api/oauth/callback/"

def _secret_file():
    out = {}
    try:
        for line in config.SECRETS_FILE.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1); out[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    except Exception: pass
    return out
def env(name): return (os.environ.get(name) or "").strip() or _secret_file().get(name, "")
def creds(p):
    i, s = (env(n) for n in PROV[p]["env"]); return i, s
def missing(p): return [n for n in PROV[p]["env"] if not env(n)]

def public_base(request=None):
    b = env("OPERATOR_PUBLIC_URL").rstrip("/")
    if b: return b
    try:
        for f in ("primary_url", "url"):   # primary_url (optional, scripts/public_ts.sh make-primary): the member-facing Tailscale Funnel link
            pf = config.DATA_DIR / "public_prod" / f
            if pf.exists():
                u = pf.read_text().strip().rstrip("/")
                if u.startswith("https://"): return u
    except Exception: pass
    if request is not None:
        # Host-header fallback only for allowed hosts (redirect validation, W6): a spoofed Host / X-Forwarded-Host can't make us
        # build a redirect URI (or the stored per-state redirect) on someone else's domain. Forwarded headers count only behind a
        # proxy we were told to trust (OPERATOR_TRUST_PROXY=1).
        trust = env("OPERATOR_TRUST_PROXY") == "1"
        proto = (request.headers.get("x-forwarded-proto") if trust else None) or request.url.scheme
        host = ((request.headers.get("x-forwarded-host") if trust else None) or request.headers.get("host") or request.url.netloc or "").strip().lower()
        if proto in ("http", "https") and host_allowed(host): return f"{proto}://{host}"
    return "http://127.0.0.1:%d" % config.PORT
def allowed_hosts():
    hs = {"127.0.0.1", "localhost", f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}
    hs |= {h.strip().lower() for h in env("OPERATOR_ALLOWED_HOSTS").split(",") if h.strip()}
    return hs
def host_allowed(host):
    import re
    if not host or not re.fullmatch(r"[a-z0-9.\-]+(:\d{1,5})?", host): return False
    hs = allowed_hosts()
    return host in hs or host.split(":")[0] in hs
def redirect_uri(p, request=None): return public_base(request) + CALLBACK + p

def info(aid, request=None):
    """What the connect card needs: which provider, whether the app credentials exist, the exact redirect URI to register."""
    p = AREA_PROVIDER.get(aid)
    if not p: return None
    return {"provider": p, "label": PROV[p]["label"], "ready": not missing(p), "missing": missing(p),
            "redirect_uri": (public_base(request) + "/api/assistant/meta/oauth/callback") if p == "meta" else redirect_uri(p, request),
            "docs": "docs/CONNECT_SETUP.md#" + p}

# ------------------------------------------------------------------ state
def _init():
    db.x("CREATE TABLE IF NOT EXISTS oauth_states(state TEXT PRIMARY KEY, provider TEXT, area TEXT, by TEXT, redirect TEXT, verifier TEXT, created REAL)")

def start(p, aid, user, request=None):
    if p not in PROV or p == "meta": raise KeyError(p)
    if AREA_PROVIDER.get(aid) != p: raise ValueError("That area doesn't connect through " + PROV[p]["label"])
    if missing(p): raise SetupNeeded(p, missing(p))
    _init(); cid, _ = creds(p); cfg = PROV[p]; st = secrets.token_urlsafe(32); ru = redirect_uri(p, request)
    ver = secrets.token_urlsafe(64) if cfg.get("pkce") else ""
    db.x("DELETE FROM oauth_states WHERE created<?", (time.time() - 900,))
    db.x("INSERT INTO oauth_states(state,provider,area,by,redirect,verifier,created) VALUES(?,?,?,?,?,?,?)", (st, p, aid, user["username"], ru, ver, time.time()))
    q = {cfg.get("id_param", "client_id"): cid, "redirect_uri": ru, "state": st}
    if not cfg.get("no_response_type"): q["response_type"] = "code"
    sc = GOOGLE_SCOPES[aid] + ["openid", "email"] if p == "google" else cfg.get("scopes")
    if sc: q["scope"] = cfg.get("sep", ",").join(sc) if p != "stripe" else sc[0]
    if ver: q.update(code_challenge=base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).rstrip(b"=").decode(), code_challenge_method="S256")
    q.update(cfg.get("extra") or {})
    db.audit(user["username"], "oauth_started", p, f"area {aid}")
    return cfg["auth"] + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)

def _post(url, *, data=None, json_body=None, headers=None, auth=None):
    r = requests.request("POST", url, data=data, json=json_body, headers={"Accept": "application/json", **(headers or {})}, auth=auth, timeout=20)
    try: j = r.json()
    except ValueError: j = {}
    if r.status_code >= 400 or (isinstance(j, dict) and (j.get("error") or j.get("ok") is False)):
        e = j.get("error_description") or j.get("error") or j.get("message") or f"HTTP {r.status_code}"
        raise OAuthError(f"The provider refused the sign-in code ({str(e)[:120]}).", "Start the connection again; codes are single-use and expire quickly.")
    return j

def callback(p, params, user):
    """Validates state, exchanges the code, stores the tokens in the vault. Returns the area id."""
    _init()
    st = params.get("state") or ""
    row = db.q("SELECT * FROM oauth_states WHERE state=? AND provider=?", (st, p), one=True)
    if not row or time.time() - row["created"] > 900: raise OAuthError("That sign-in link expired or was already used.")
    db.x("DELETE FROM oauth_states WHERE state=?", (st,))
    if row["by"] != user.get("username"): raise OAuthError("This sign-in was started by a different user.", kind="csrf")
    if params.get("error"): raise OAuthError("The sign-in was cancelled.", kind="cancelled")
    code = params.get("code") or params.get("auth_code") or ""
    if p == "tiktok": code = params.get("auth_code") or code
    if not code: raise OAuthError("No authorisation code came back.")
    cid, sec = creds(p); ru = row["redirect"]; aid = row["area"]; by = user["username"]
    EXCH[p](code, cid, sec, ru, row, aid, by)
    db.audit(by, "oauth_connected", p, f"area {aid}")
    return aid

# ------------------------------------------------------------------ exchanges (each stores into the areas' existing fields)
def _meta(conn, **kw):
    v = connections._load(); m = v.setdefault("_oauth", {}).setdefault(conn, {}); m.update({k: x for k, x in kw.items() if x is not None}); connections._save(v)
def oauth_meta(conn): return (connections._load().get("_oauth") or {}).get(conn) or {}

def _google(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["google"]["token"], data={"code": code, "client_id": cid, "client_secret": sec, "redirect_uri": ru, "grant_type": "authorization_code",
                                             "code_verifier": row["verifier"]})
    rt = j.get("refresh_token")
    if not rt: raise OAuthError("Google didn't return a refresh token.", "Remove the app's access at myaccount.google.com/permissions, then connect again.")
    who = {}
    try: who = requests.request("GET", "https://openidconnect.googleapis.com/v1/userinfo", headers={"Authorization": f"Bearer {j.get('access_token')}"}, timeout=15).json()
    except Exception: pass
    base = {"client_id": cid, "client_secret": connections.platform_ref("OPERATOR_GOOGLE_CLIENT_SECRET"), "refresh_token": rt}
    conn = {"google_ads": "google_ads", "booking": "google_calendar", "sheets": "sheets", "email_send": "email_send"}[aid]
    if aid == "booking": base["calendar_id"] = "primary"
    if aid == "email_send": base.update(provider="gmail", from_email=who.get("email") or "", from_name=who.get("name") or "")
    if aid == "google_ads":
        dev = env("OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN")   # optional: Google retired developer tokens on 9 Sep 2026 (access is per Cloud project now)
        if dev: base["developer_token"] = connections.platform_ref("OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN")   # a reference, never the secret itself
        try:
            from .areas import google_ads as GA
            hd = {"Authorization": f"Bearer {j.get('access_token')}", **({"developer-token": dev} if dev else {})}
            r = requests.request("GET", f"{GA.BASE}/customers:listAccessibleCustomers", headers=hd, timeout=15).json()
            ids = [x.split("/")[-1] for x in r.get("resourceNames") or []]
            if len(ids) == 1: base["customer_id"] = ids[0]
            _meta(conn, accounts=ids)
        except Exception: pass
    connections.save(conn, base, by, platform=True); _meta(conn, provider="google", account=who.get("email"), scopes=j.get("scope"), at=time.time())

def _tiktok(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["tiktok"]["token"], json_body={"app_id": cid, "secret": sec, "auth_code": code})
    if j.get("code") not in (0, None): raise OAuthError(f"TikTok refused the code ({str(j.get('message'))[:100]}).")
    d = j.get("data") or {}; ids = [str(x) for x in d.get("advertiser_ids") or []]
    if not d.get("access_token"): raise OAuthError("TikTok didn't return a token.")
    connections.save("tiktok_ads", {"access_token": d["access_token"], **({"advertiser_id": ids[0]} if ids else {})}, by)
    _meta("tiktok_ads", provider="tiktok", accounts=ids, at=time.time())

def _stripe(code, cid, sec, ru, row, aid, by):
    # Documented exchange: platform secret key as HTTP Basic user; keep stripe_user_id and act via the Stripe-Account header
    # (the response's access_token / refresh_token are deprecated, so they're not used).
    j = _post(PROV["stripe"]["token"], data={"grant_type": "authorization_code", "code": code}, auth=(sec, ""))
    acct = j.get("stripe_user_id")
    if not acct: raise OAuthError("Stripe didn't return the connected account id.")
    connections.save("stripe_pay", {"secret_key": connections.platform_ref("OPERATOR_STRIPE_PLATFORM_SECRET_KEY"), "account_id": acct}, by, platform=True)
    _meta("stripe_pay", provider="stripe", account=acct, livemode=j.get("livemode"), at=time.time())

def _netlify(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["netlify"]["token"], data={"grant_type": "authorization_code", "code": code, "client_id": cid, "client_secret": sec, "redirect_uri": ru})
    if not j.get("access_token"): raise OAuthError("Netlify didn't return a token.")
    connections.save("netlify", {"token": j["access_token"]}, by); _meta("netlify", provider="netlify", at=time.time())

def _calendly(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["calendly"]["token"], data={"grant_type": "authorization_code", "code": code, "client_id": cid, "redirect_uri": ru,
                                               "code_verifier": row["verifier"]}, auth=(cid, sec))   # server apps: client id/secret as HTTP Basic
    if not j.get("access_token"): raise OAuthError("Calendly didn't return a token.")
    connections.save("calendly", {"token": j["access_token"]}, by)
    _meta("calendly", provider="calendly", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 7200), account=j.get("owner"), at=time.time())

def _ghl(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["leadconnector"]["token"], data={"grant_type": "authorization_code", "code": code, "client_id": cid, "client_secret": sec, "redirect_uri": ru, "user_type": "Location"})
    if not j.get("access_token") or not j.get("locationId"): raise OAuthError("HighLevel didn't return a sub-account token.", "Pick one sub-account (location) when HighLevel asks.")
    connections.save("ghl_full", {"token": j["access_token"], "location_id": j["locationId"]}, by)
    _meta("ghl_full", provider="leadconnector", refresh_token=j.get("refresh_token"), expires_at=time.time() + int(j.get("expires_in") or 86399), account=j.get("locationId"), at=time.time())

def _slack(code, cid, sec, ru, row, aid, by):
    j = _post(PROV["slack"]["token"], data={"code": code, "redirect_uri": ru}, auth=(cid, sec))
    tok = j.get("access_token"); hook = j.get("incoming_webhook") or {}
    if not tok: raise OAuthError("Slack didn't return a bot token.")
    connections.save("notify", {"channel": "slack", "token": tok, "target": hook.get("channel_id") or ""}, by)
    sig = env("OPERATOR_SLACK_SIGNING_SECRET")
    connections.save("slack", {"bot_token": tok, **({"signing_secret": sig} if sig else {})}, by)
    _meta("notify", provider="slack", account=(j.get("team") or {}).get("name"), channel=hook.get("channel"), at=time.time())

EXCH = {"google": _google, "tiktok": _tiktok, "stripe": _stripe, "netlify": _netlify, "calendly": _calendly, "leadconnector": _ghl, "slack": _slack}

# ------------------------------------------------------------------ refresh (before use) and revoke (on disconnect)
TOKEN_FIELD = {"calendly": ("calendly", "token"), "leadconnector": ("ghl_full", "token")}
def fresh(conn, values):
    """Called when an area runs live: swaps in a new access token if it expires within 5 minutes. Never raises (the call itself reports auth errors)."""
    m = oauth_meta(conn); p = m.get("provider")
    if p not in TOKEN_FIELD or not m.get("refresh_token") or (m.get("expires_at") or 0) > time.time() + 300: return values
    try:
        cid, sec = creds(p)
        d = {"grant_type": "refresh_token", "refresh_token": m["refresh_token"], "client_id": cid}
        if p == "leadconnector": d.update(client_secret=sec, user_type="Location")
        j = _post(PROV[p]["token"], data=d, auth=(cid, sec) if p == "calendly" else None)   # both rotate the refresh token: always keep the newest
        if not j.get("access_token"): return values
        connections.save(conn, {TOKEN_FIELD[p][1]: j["access_token"]}, "oauth-refresh")
        _meta(conn, refresh_token=j.get("refresh_token") or m["refresh_token"], expires_at=time.time() + int(j.get("expires_in") or 3600))
        db.audit("oauth-refresh", "oauth_refreshed", p, conn)
        return {**values, TOKEN_FIELD[p][1]: j["access_token"]}
    except Exception as e:
        db.audit("oauth-refresh", "oauth_refresh_failed", p, type(e).__name__); return values

def revoke(conn):
    """Best-effort revoke at the provider, then the caller clears the vault. Returns what happened (no token values)."""
    m = oauth_meta(conn); p = m.get("provider"); c = connections.get(conn) or {}
    if not p: return "no OAuth grant"
    try:
        cid, sec = creds(p)
        if p == "google":
            others = [k for k, x in (connections._load().get("_oauth") or {}).items() if k != conn and x.get("provider") == "google"]
            if others: return "kept the Google grant (other Google areas still use it)"
            requests.request("POST", "https://oauth2.googleapis.com/revoke", data={"token": c.get("refresh_token", "")}, timeout=15)
        elif p == "calendly": requests.request("POST", "https://auth.calendly.com/oauth/revoke", data={"client_id": cid, "client_secret": sec, "token": m.get("refresh_token") or c.get("token", "")}, timeout=15)
        elif p == "slack": requests.request("POST", "https://slack.com/api/auth.revoke", headers={"Authorization": f"Bearer {c.get('token', '')}"}, timeout=15)
        elif p == "tiktok": requests.request("POST", "https://business-api.tiktok.com/open_api/v1.3/oauth2/revoke_token/", json={"app_id": cid, "secret": sec, "access_token": c.get("access_token", "")}, timeout=15)
        elif p == "stripe": requests.request("POST", "https://connect.stripe.com/oauth/deauthorize", data={"client_id": cid, "stripe_user_id": m.get("account", "")}, headers={"Authorization": f"Bearer {sec}"}, timeout=15)
        else: return f"{PROV[p]['label']} has no revoke API; remove the app in its settings"
        return "revoked at " + PROV[p]["label"]
    except Exception as e: return f"revoke failed ({type(e).__name__}); remove the app in {PROV[p]['label']} settings"
