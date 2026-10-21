"""Credential vault + connection tests for every feature that needs a login (Junior, 21 Oct 21:13). Real owner only.

Each connection names the exact login, the fields it needs and a read-only connection test that only runs once the key exists.
Storage: data/secrets/vault.bin, encrypted at rest with a local key (data/secrets/vault.key): SHA-256 counter-mode keystream
plus an HMAC-SHA256 tag. Directory 700, files 600, both gitignored (data/). Values are never returned by the API, never logged,
never printed: the API only says which fields are set. Nothing here sends a message, posts, buys or writes to any account:
every test is a read (who-am-I / account lookup). Demo accounts cannot read or write the vault."""
import base64, hashlib, hmac, json, os, secrets, time
from pathlib import Path
from . import config, db

def _dir():
    d = Path(config.DATA_DIR) / "secrets"; d.mkdir(parents=True, exist_ok=True); os.chmod(d, 0o700); return d
def _key():
    p = _dir() / "vault.key"
    if not p.exists():
        p.write_bytes(secrets.token_bytes(32)); os.chmod(p, 0o600)
    return p.read_bytes()
def _stream(key, nonce, n):
    out = b""; i = 0
    while len(out) < n: out += hashlib.sha256(key + nonce + i.to_bytes(8, "big")).digest(); i += 1
    return out[:n]
def _seal(obj):
    k = _key(); nonce = secrets.token_bytes(16); raw = json.dumps(obj).encode()
    ct = bytes(a ^ b for a, b in zip(raw, _stream(k, nonce, len(raw))))
    tag = hmac.new(k, nonce + ct, hashlib.sha256).digest()
    return base64.b64encode(nonce + tag + ct)
def _open(blob):
    k = _key(); b = base64.b64decode(blob); nonce, tag, ct = b[:16], b[16:48], b[48:]
    if not hmac.compare_digest(tag, hmac.new(k, nonce + ct, hashlib.sha256).digest()): raise ValueError("vault integrity check failed")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _stream(k, nonce, len(ct)))))
def _path(): return _dir() / "vault.bin"
def _load():
    try: return _open(_path().read_bytes())
    except (OSError, ValueError): return {}
def _save(v):
    p = _path(); tmp = p.with_suffix(".tmp"); tmp.write_bytes(_seal(v)); os.chmod(tmp, 0o600); os.replace(tmp, p)

def get(cid, field=None):
    """For the app's own wiring (never for API output)."""
    c = _load().get(cid, {}); return c.get(field) if field else dict(c)
def has(cid): return all(get(cid, f["id"]) for f in CONN[cid]["fields"] if f.get("required", True))

# ---------------------------------------------------------------- read-only connection tests
def _http(method, url, headers=None, data=None, auth=None, timeout=15):
    import requests
    r = requests.request(method, url, headers=headers or {}, data=data, auth=auth, timeout=timeout)
    return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else {})

def _t_meta(c):
    import requests
    r = requests.get(f"https://graph.facebook.com/v19.0/{c['ad_account_id']}", params={"fields": "name,account_status"},
                     headers={"Authorization": f"Bearer {c['access_token']}"}, timeout=15)
    return r.status_code == 200, "ad account readable" if r.status_code == 200 else f"HTTP {r.status_code}"
def _t_ghl(c):
    code, _ = _http("GET", f"https://services.leadconnectorhq.com/locations/{c['location_id']}",
                    {"Authorization": f"Bearer {c['private_token']}", "Version": "2021-07-28", "Accept": "application/json"})
    return code == 200, "location readable" if code == 200 else f"HTTP {code}"
def _t_telegram(c):
    code, j = _http("GET", f"https://api.telegram.org/bot{c['bot_token']}/getMe")
    return code == 200 and j.get("ok"), "bot token valid" if code == 200 else f"HTTP {code}"
def _t_slack(c):
    code, j = _http("POST", "https://slack.com/api/auth.test", {"Authorization": f"Bearer {c['bot_token']}"})
    return bool(j.get("ok")), "bot token valid" if j.get("ok") else f"Slack said: {j.get('error', code)}"
def _t_stripe(c):
    code, _ = _http("GET", "https://api.stripe.com/v1/balance", {"Authorization": f"Bearer {c['restricted_key']}"})
    return code == 200, "restricted key valid (read)" if code == 200 else f"HTTP {code}"
def _t_twilio(c):
    code, _ = _http("GET", f"https://api.twilio.com/2010-04-01/Accounts/{c['account_sid']}.json", auth=(c["account_sid"], c["auth_token"]))
    return code == 200, "account readable" if code == 200 else f"HTTP {code}"
def _t_voice(c):
    prov = (c.get("provider") or "").lower()
    if prov == "deepgram": code, _ = _http("GET", "https://api.deepgram.com/v1/projects", {"Authorization": f"Token {c['api_key']}"})
    elif prov == "elevenlabs": code, _ = _http("GET", "https://api.elevenlabs.io/v1/user", {"xi-api-key": c["api_key"]})
    else: return False, "provider must be deepgram or elevenlabs (others: add a reader first)"
    return code == 200, "key valid" if code == 200 else f"HTTP {code}"
def _t_drive(c):
    code, _ = _http("GET", f"https://www.googleapis.com/drive/v3/files/{c['folder_id']}?fields=id,name", {"Authorization": f"Bearer {c['access_token']}"})
    return code == 200, "folder readable" if code == 200 else f"HTTP {code}"
def _t_mailbox(c):
    import imaplib
    m = imaplib.IMAP4_SSL(c["imap_host"], int(c.get("imap_port") or 993), timeout=15)
    try:
        m.login(c["username"], c["password"]); typ, _ = m.select("INBOX", readonly=True); return typ == "OK", "inbox readable (read-only; sending stays under a full stop)"
    finally:
        try: m.logout()
        except Exception: pass
def _t_hosting(c):
    url = c["public_base_url"].rstrip("/")
    if not url.startswith("https://"): return False, "the public URL must be https://"
    code, _ = _http("GET", url + "/api/health")
    return code == 200, "public URL reaches this app" if code == 200 else f"HTTP {code} (is the app deployed there?)"

F = lambda i, label, secret=True, required=True: {"id": i, "label": label, "secret": secret, "required": required}
CONN = {
 "meta_ads": dict(label="Meta Ads (read-only insights)", rows=[10, 20], login="Meta Business Manager admin login",
                  how="Business Settings > System users > add a system user, assign the ad account, generate a token with ads_read.",
                  fields=[F("access_token", "System-user access token (ads_read)"), F("ad_account_id", "Ad account id (act_...)", False)], test=_t_meta),
 "ghl": dict(label="GoHighLevel (pipeline, contacts, calendar)", rows=[21], login="GHL agency or sub-account admin login",
             how="Sub-account Settings > Private Integrations > new token with contacts.readonly, opportunities.readonly, calendars.readonly.",
             fields=[F("private_token", "Private Integration token"), F("location_id", "Location id", False)], test=_t_ghl),
 "telegram": dict(label="Telegram bot", rows=[16], login="Any Telegram account (to talk to @BotFather)",
                  how="Message @BotFather, /newbot, copy the token. The webhook also needs the hosting connection.",
                  fields=[F("bot_token", "Bot token from @BotFather"), F("webhook_secret", "Webhook secret_token (you choose it; set with setWebhook)", True, False)], test=_t_telegram),
 "slack": dict(label="Slack app", rows=[17], login="Slack workspace admin login (api.slack.com/apps)",
               how="Create an app, scopes app_mentions:read, chat:write, im:history; install it; copy the bot token and signing secret.",
               fields=[F("bot_token", "Bot token (xoxb-...)"), F("signing_secret", "Signing secret")], test=_t_slack),
 "stripe": dict(label="Payments and member webhooks (Stripe)", rows=[29], login="Stripe account owner or admin login",
                how="Developers > API keys > restricted key (read customers, subscriptions, charges); Webhooks > signing secret.",
                fields=[F("restricted_key", "Restricted key (rk_...)"), F("webhook_secret", "Webhook signing secret (whsec_...)")], test=_t_stripe),
 "twilio": dict(label="SMS and phone (Twilio)", rows=[15], login="Twilio console login",
                how="Console > Account info: SID and auth token. A phone number is a paid item and needs Junior's OK.",
                fields=[F("account_sid", "Account SID", False), F("auth_token", "Auth token"), F("phone_number", "Phone number (E.164)", False, False)], test=_t_twilio),
 "voice": dict(label="Web voice (speech-to-text / text-to-speech)", rows=[14], login="Speech provider console login (Deepgram or ElevenLabs)",
               how="Create an API key in the provider console (paid per minute: needs a voice budget). Any voice likeness needs MBang's written consent.",
               fields=[F("provider", "Provider (deepgram or elevenlabs)", False), F("api_key", "API key")], test=_t_voice),
 "drive": dict(label="Google Drive source sync", rows=[25], login="Google account that owns the Drive folder",
               how="Create an OAuth client with drive.readonly and paste an access token, plus the folder id from the folder's URL.",
               fields=[F("access_token", "OAuth access token (drive.readonly)"), F("folder_id", "Folder id", False)], test=_t_drive),
 "mailbox": dict(label="Mailbox (email channel, inbound only)", rows=[18], login="Mail provider admin login (IMAP read access)",
                 how="An app password with IMAP read access. SENDING IS UNDER A FULL STOP: inbound read only until Junior lifts it.",
                 fields=[F("imap_host", "IMAP host", False), F("imap_port", "IMAP port", False, False), F("username", "Mailbox username", False), F("password", "App password")], test=_t_mailbox),
 "hosting": dict(label="Hosting (public minis, embed, webhooks)", rows=[27, 33], login="Hosting account login + DNS (registrar) login",
                 how="Deploy the app to an HTTPS host and point a subdomain at it; paste the public URL. Publishing needs Junior's approval.",
                 fields=[F("public_base_url", "Public https:// URL", False)], test=_t_hosting),
}

def needs(cid):
    """'needs <exact login>' text for empty states."""
    c = CONN[cid]; return f"needs {c['login']}"

def status(cid=None):
    v = _load(); out = []
    for k, c in CONN.items():
        if cid and k != cid: continue
        have = v.get(k, {}); tested = v.get("_tests", {}).get(k)
        out.append({"id": k, "label": c["label"], "rows": c["rows"], "login": c["login"], "how": c["how"], "needs": needs(k),
                    "fields": [{**{x: f[x] for x in ("id", "label", "secret", "required")}, "set": bool(have.get(f["id"]))} for f in c["fields"]],
                    "ready": has(k), "last_test": tested})
    return out

def save(cid, values, by):
    if cid not in CONN: raise KeyError(cid)
    ids = {f["id"] for f in CONN[cid]["fields"]}
    v = _load(); cur = v.setdefault(cid, {})
    for k, val in (values or {}).items():
        if k in ids and isinstance(val, str):
            if val.strip(): cur[k] = val.strip()
            else: cur.pop(k, None)
    v.setdefault("_tests", {}).pop(cid, None); _save(v)
    db.audit(by, "connection_saved", f"connection:{cid}", f"fields set: {sorted(k for k in cur)}")   # names only, never values
    return status(cid)[0]

def clear(cid, by):
    v = _load(); v.pop(cid, None); v.setdefault("_tests", {}).pop(cid, None); _save(v); db.audit(by, "connection_cleared", f"connection:{cid}", "")
    return status(cid)[0]

def test(cid, by):
    """Runs the read-only connection test, only when every required field is set."""
    if not has(cid): return {"ok": False, "ran": False, "message": needs(cid)}
    try: ok, msg = CONN[cid]["test"](get(cid))
    except Exception as e: ok, msg = False, f"{type(e).__name__}"      # never echo request details (they can carry the key)
    v = _load(); v.setdefault("_tests", {})[cid] = {"ok": bool(ok), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "message": msg}; _save(v)
    db.audit(by, "connection_test", f"connection:{cid}", "ok" if ok else "failed")
    return {"ok": bool(ok), "ran": True, "message": msg}
