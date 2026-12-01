"""Credential vault + connection tests for every feature that needs a login (Junior, 21 Oct 21:13). Real owner only.

Each connection names the exact login, the fields it needs and a read-only connection test that only runs once the key exists.
Storage: data/secrets/vault.bin, encrypted at rest with a local key (data/secrets/vault.key): SHA-256 counter-mode keystream
plus an HMAC-SHA256 tag. Directory 700, files 600, both gitignored (data/). Values are never returned by the API, never logged,
never printed: the API only says which fields are set. Nothing here sends a message, posts, buys or writes to any account:
every test is a read (who-am-I / account lookup). Demo accounts cannot read or write the vault."""
import base64, hashlib, hmac, json, logging, os, secrets, time
from pathlib import Path
from . import config, db

GRAPH_VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")   # Meta retires Graph versions ~2 years after release

class VaultError(Exception): pass

def _scope():
    """Which vault this context uses: a client tenant's own vault, or the original owner vault (data/secrets)."""
    from . import tenancy
    t = tenancy.current()
    return t["id"] if t and not t.get("legacy") else "owner"
def _dir():
    from . import tenancy
    sc = _scope()
    d = (tenancy.tenant_dir(sc) / "secrets") if sc != "owner" else (Path(config.DATA_DIR) / "secrets")
    return tenancy.private_dir(d)
def key_blocked():
    """True when this scope has a vault file but no key for it (typically a restored host before the escrowed key is back)."""
    d = _dir(); return (d / "vault.bin").exists() and not (d / "vault.key").exists()
def _key():
    """The key is generated only for a scope with no vault yet. A new key beside an existing vault would make every stored credential
    unreadable with no warning, so that case raises. O_EXCL: several processes first using the vault must end up sharing one key."""
    p = _dir() / "vault.key"
    if not p.exists():
        if p.with_name("vault.bin").exists(): raise VaultKeyMissing(KEY_MISSING_TEXT)
        try: fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        except FileExistsError: pass
        else:
            with os.fdopen(fd, "wb") as f: f.write(secrets.token_bytes(32))
            os.chmod(p, 0o600)
    return p.read_bytes()
def _stream(key, nonce, n):
    out = b""; i = 0
    while len(out) < n: out += hashlib.sha256(key + nonce + i.to_bytes(8, "big")).digest(); i += 1
    return out[:n]
_V2 = b"v2:"
def _aad(): return b"opai-vault|" + _scope().encode()
def _seal(obj):
    """AES-256-GCM, a fresh 96-bit nonce per write, the vault scope (tenant id) as associated data: a blob copied into
    another tenant's directory fails authentication instead of decrypting."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    return _V2 + base64.b64encode(nonce + AESGCM(_key()).encrypt(nonce, json.dumps(obj).encode(), _aad()))
def _open(blob):
    if blob.startswith(_V2):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.exceptions import InvalidTag
        b = base64.b64decode(blob[len(_V2):])
        try: return json.loads(AESGCM(_key()).decrypt(b[:12], b[12:], _aad()))
        except InvalidTag: raise VaultError("vault integrity check failed")
    # legacy format (before 24 Oct): SHA-256 keystream + HMAC tag. Read once; the next save rewrites it as v2.
    k = _key(); b = base64.b64decode(blob); nonce, tag, ct = b[:16], b[16:48], b[48:]
    if not hmac.compare_digest(tag, hmac.new(k, nonce + ct, hashlib.sha256).digest()): raise VaultError("vault integrity check failed")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _stream(k, nonce, len(ct)))))
def _path(): return _dir() / "vault.bin"
def _load():
    """A missing vault is empty. A vault that fails authentication raises: it is never silently treated as empty
    (that used to let the next save overwrite every stored key). A vault whose key is missing reads as empty so connections
    show as unavailable instead of failing startup and every page; every write still refuses (_seal -> _key raises
    VaultKeyMissing), so the stored vault can't be overwritten, and it reads normally as soon as the key is back."""
    p = _path()
    if not p.exists(): return {}
    if key_blocked():
        sc = _scope()
        if sc not in _KEY_WARNED:
            _KEY_WARNED.add(sc); logging.getLogger("operator.connections").error("vault key missing for scope %s: stored connections are unavailable until it is restored", sc)
        return {}
    return _one_ghl_card(_practice_migrate(_open(p.read_bytes())))

# S9 (sandbox wiring run): ONE GoHighLevel card. There used to be two for the same thing: "ghl" (private_token, location_id,
# calendar_id, pipeline_id: the goal engine, the voice setter) and "ghl_full" (token, location_id: chat and the executor hub), so the
# owner pasted the token twice. The card is "ghl"; "ghl_full" is only another name for it (ALIAS), with `token` read and written as
# `private_token`. A vault that still holds both is merged the first time it is read: the values of the old second card are carried
# over (nothing is lost), its OAuth grant / identity / state move with them, and the generation moves ONCE so an approval made on
# either old card is not silently re-bound. The merged shape is written back by the next save.
ALIAS = {"ghl_full": "ghl"}
ALIAS_FIELDS = {"ghl_full": {"token": "private_token"}}
def canon(cid): return ALIAS.get(cid, cid)
def _alias_in(cid, values):
    m = ALIAS_FIELDS.get(cid) or {}
    return {m.get(k, k): v for k, v in (values or {}).items()}
def _alias_out(d):
    """The one card's values under both spellings, for code that still reads `token`."""
    out = dict(d or {})
    if out.get("private_token") and not out.get("token"): out["token"] = out["private_token"]
    return out
def _one_ghl_card(v):
    if not isinstance(v, dict): return v
    old = v.get("ghl_full") if isinstance(v.get("ghl_full"), dict) else None
    had = bool(old)
    if had:
        cur = v.setdefault("ghl", {})
        for k, val in old.items():
            if val not in (None, ""): cur[ALIAS_FIELDS["ghl_full"].get(k, k)] = val
    moved = had
    for key in ("_oauth", "_identity", "_state"):
        d = v.get(key)
        if isinstance(d, dict) and "ghl_full" in d:
            if had: d["ghl"] = d["ghl_full"]; moved = True
            d.pop("ghl_full", None)
    if isinstance(v.get("_tests"), dict): v["_tests"].pop("ghl_full", None)
    g = v.get("_gen")
    if "ghl_full" in v or (isinstance(g, dict) and "ghl_full" in g):
        g = v.setdefault("_gen", {})
        g["ghl"] = max(int(g.get("ghl") or 0), int(g.get("ghl_full") or 0)) + (1 if moved else 0)
        g.pop("ghl_full", None)
    v.pop("ghl_full", None)
    return v

def _practice_migrate(v):
    """v4 N-9 (LT-176): provisioning used to store the per-tenant practice webhook token as meta_ads.verify_token, so the member's
    "you choose it" field read Saved. In a workspace that never connected Meta (no app secret, no access token), that token is read
    as practice_verify_token; the webhook falls back to it (chain.webhook_secrets), so nothing changes for signing.
    Corrections 67849aa4: only the token PROVISIONING made is moved, never one the member typed before finishing the Meta connect.
    Provisioning now records the hash of its token (practice_token_sha); a workspace older than that marker has only the token's
    shape to go on (secrets.token_urlsafe(24): exactly 32 url-safe characters)."""
    m = (v or {}).get("meta_ads")
    if isinstance(m, dict) and m.get("practice_app_secret") and m.get("verify_token") and not m.get("practice_verify_token") \
            and not m.get("app_secret") and not m.get("access_token") and _is_practice_token(m):
        m["practice_verify_token"] = m.pop("verify_token")
    return v
def practice_token_sha(tok):
    import hashlib as _hl
    return _hl.sha256(str(tok).encode("utf-8", "ignore")).hexdigest()
def _is_practice_token(m):
    tok, mark = str(m.get("verify_token") or ""), m.get("practice_token_sha")
    if mark: return practice_token_sha(tok) == str(mark)
    return len(tok) == 32 and all(ch.isascii() and (ch.isalnum() or ch in "_-") for ch in tok)
def _save(v):
    p = _path(); tmp = p.with_suffix(".tmp"); tmp.write_bytes(_seal(v)); os.chmod(tmp, 0o600); os.replace(tmp, p)

# Platform secrets (the server's own OAuth app secret / Stripe platform key) are NOT copied into a workspace's vault: the OAuth
# exchange stores a reference "@platform:<ENV NAME>" and it is resolved here, at use time, from a fixed allowlist of names (W6
# security pass, docs/SECURITY_CONNECT.md). A workspace can never write a reference itself (save() refuses it).
PLATFORM_PREFIX = "@platform:"
PLATFORM_REFS = {"OPERATOR_META_APP_SECRET", "OPERATOR_GOOGLE_CLIENT_SECRET", "OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "OPERATOR_GOOGLE_ADS_DEVELOPER_TOKEN"}
# Fields that an OAuth grant pins when the secret beside them is the platform's: changing them by hand would point the platform's
# key at someone else's account (e.g. another workspace's Stripe connected account).
PINNED_WITH_PLATFORM = {"stripe_pay": {"account_id"}}
def platform_ref(name): return PLATFORM_PREFIX + name
class ConnValueError(ValueError): pass
class VaultKeyMissing(VaultError, ConnValueError): pass   # a ConnValueError so the API answers 400 with this text instead of a 500
KEY_MISSING_TEXT = ("Stored connections can't be read: this server has the connection vault but not its key. "
                    "Put the escrowed vault.key back (mode 600); nothing was changed.")
_KEY_WARNED = set()
def _resolve(v):
    if isinstance(v, str) and v.startswith(PLATFORM_PREFIX):
        name = v[len(PLATFORM_PREFIX):]
        if name not in PLATFORM_REFS: return ""
        from . import oauth_connect
        return oauth_connect.env(name)
    return v
def get(cid, field=None):
    """For the app's own wiring (never for API output)."""
    cid = canon(cid)
    c = _load().get(cid, {})
    if cid == "ghl": c = _alias_out(c)   # S9: the one GoHighLevel card answers to `token` as well as `private_token`
    if field: return _resolve(c.get(field))
    return {k: _resolve(v) for k, v in c.items()}
def has(cid):
    """Every required field is set AND the grant is not marked revoked (a revoked grant never counts as connected)."""
    cid = canon(cid)
    if _flag(cid) == "revoked": return False
    return all(get(cid, f["id"]) for f in CONN[cid]["fields"] if f.get("required", True))

# ---------------------------------------------------------------- read-only connection tests
def _http(method, url, headers=None, data=None, auth=None, timeout=15):
    import requests
    r = requests.request(method, url, headers=headers or {}, data=data, auth=auth, timeout=timeout)
    return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else {})

def _t_meta(c):
    from .live import meta
    acct = meta.MetaClient(c["access_token"], c.get("app_secret") or None).ad_account(c["ad_account_id"])
    return True, f"ad account readable ({acct.get('account_status_label', 'status ' + str(acct.get('account_status')))})"
def _t_gcal(c):
    from .live import gcal
    cal = gcal.GoogleCalendar(c).calendar_meta(); return True, f"calendar readable ({cal.get('timeZone', '?')})"
def _t_ghl(c):
    from .live import ghl_http   # S1: the Test button goes through the one guarded GHL chokepoint (refused before any request)
    try: code, _ = ghl_http.call("GET", f"/locations/{c['location_id']}", token=c.get("private_token") or c.get("token"), location_id=c["location_id"], where="card_test")
    except ghl_http.Refused as e: return False, str(e)
    return code == 200, "location readable" if code == 200 else f"HTTP {code}"
def _t_whatsapp(c):
    code, _ = _http("GET", f"https://graph.facebook.com/{GRAPH_VERSION}/{c['phone_number_id']}", {"Authorization": f"Bearer {c['access_token']}"})
    return code == 200, "phone number readable" if code == 200 else f"HTTP {code}"
def _t_hubspot(c):
    code, j = _http("GET", "https://api.hubapi.com/account-info/v3/details", {"Authorization": f"Bearer {c['token']}"})
    return code == 200, f"token valid (account {j.get('portalId')})" if code == 200 else f"HTTP {code}"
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
    prov = (c.get("provider") or "elevenlabs").strip().lower()   # master I-4: blank means the default voice service
    if prov == "deepgram": code, _ = _http("GET", "https://api.deepgram.com/v1/projects", {"Authorization": f"Token {c['api_key']}"})
    elif prov == "elevenlabs": code, _ = _http("GET", "https://api.elevenlabs.io/v1/user", {"xi-api-key": c["api_key"]})
    else: return False, "that voice service isn't supported yet; leave it blank for the default"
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
# S9: the one written approval policy for GoHighLevel. exec_hub.GHL_POLICY applies it; this is the same table in the owner's words.
GHL_POLICY_TEXT = ("How approvals work here: reads (pipeline, contacts, free slots) run straight away. Internal CRM changes (add or update a contact, "
                   "tags, notes, creating or moving a deal, custom fields, a booking that notifies nobody) run straight away in practice; on your live "
                   "account each waits for one tap unless you turn on standing permission for internal CRM changes. Anything that reaches a person "
                   "(a workflow enrolment, an SMS or email, a booking that notifies the contact) ALWAYS waits for your tap; standing permission never covers it.")
CONN = {
 "meta_ads": dict(label="Meta Ads (run ads: launch, monitor, pause, scale)", rows=[10, 20], login="Meta Business Manager admin login",
                  how="Business Settings > System users > add a system user, assign the ad account, generate a token with ads_read.",
                  fields=[F("access_token", "System-user or Facebook Login access token (ads_management + ads_read; pages_manage_ads for the Page; leads_retrieval for lead ads)"),
                          F("ad_account_id", "Ad account id (act_...)", False),
                          F("app_secret", "Meta app secret (signs webhooks + appsecret_proof)", True, False),
                          F("verify_token", "Webhook verify token (you choose it)", True, False),
                          F("page_id", "Facebook Page id the ads run from", False, False),
                          F("pixel_id", "Meta pixel / dataset id for the conversion event", False, False),
                          F("token_source", "How the token was added (oauth / manual)", False, False)], test=_t_meta),
 "google_calendar": dict(label="Google Calendar (bookings + invites)", rows=[22], login="Google account that owns the booking calendar",
                  how="Google Cloud project > OAuth client (Web) with calendar.events + calendar.freebusy; consent once to get a refresh token. "
                      "Invites only go out after an approval tap.",
                  fields=[F("client_id", "OAuth client id", False), F("client_secret", "OAuth client secret"), F("refresh_token", "OAuth refresh token"),
                          F("calendar_id", "Calendar id (e.g. bookings@yourdomain or the calendar's id)", False)], test=lambda c: _t_gcal(c)),
 "ghl": dict(label="GoHighLevel", rows=[21], login="GHL agency or sub-account admin login",
             how="In the sub-account: Settings > Private Integrations > Create, tick contacts, opportunities, workflows, conversations/message, "
                 "calendars, calendars/events and locations (read-only scopes are enough until you want approved changes). Copy the token; the "
                 "location id is in Settings > Business Profile. One card for everything: chat, goals and the voice setter all use it. " + GHL_POLICY_TEXT,
             fields=[F("private_token", "Private Integration token"), F("location_id", "Location id", False),
                     F("calendar_id", "Booking calendar id (optional)", False, False), F("pipeline_id", "Sales pipeline id (optional)", False, False)], test=_t_ghl),
 "hubspot": dict(label="HubSpot (read-only export for migration)", rows=[], login="HubSpot super admin login",
                 how="Settings > Integrations > Private Apps > new app with READ scopes only: crm.objects.contacts.read, crm.objects.deals.read, crm.schemas.contacts.read, forms. "
                     "This workspace only ever reads from HubSpot, and only after the owner's box switch is on.",
                 fields=[F("token", "Private app access token")], test=_t_hubspot),
 "whatsapp": dict(label="WhatsApp (Cloud API)", rows=[16], login="Meta Business Manager admin login (WhatsApp Manager)",
                  how="Meta for Developers > your app > WhatsApp > API setup: phone number id + a permanent system-user token; "
                      "Webhooks: callback URL + a verify token you choose; app secret signs the webhook. A business number is a paid item: needs the owner's OK.",
                  fields=[F("phone_number_id", "Phone number id", False), F("access_token", "System-user access token (whatsapp_business_messaging)"),
                          F("app_secret", "App secret (checks X-Hub-Signature-256)"), F("verify_token", "Webhook verify token (you choose it)")], test=_t_whatsapp),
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
                how="Console > Account info: SID and auth token. A phone number is a paid item and needs the owner's OK.",
                fields=[F("account_sid", "Account SID", False), F("auth_token", "Auth token"), F("phone_number", "Phone number (E.164)", False, False)], test=_t_twilio),
 "voice": dict(label="Web voice (speech-to-text / text-to-speech)", rows=[14], login="Your speech service account", tech="Deepgram or ElevenLabs (owner-only detail; shown only if the owner decides D12)",
               how="Create an API key in your speech service's console (paid per minute: needs a voice budget). A cloned voice is only ever the workspace owner's own, with their typed consent.",
               fields=[F("provider", "Voice service (optional; leave blank for the default)", False), F("api_key", "API key")], test=_t_voice),
 "drive": dict(label="Google Drive source sync", rows=[25], login="Google account that owns the Drive folder",
               how="Create an OAuth client with drive.readonly and paste an access token, plus the folder id from the folder's URL.",
               fields=[F("access_token", "OAuth access token (drive.readonly)"), F("folder_id", "Folder id", False)], test=_t_drive),
 "mailbox": dict(label="Mailbox (email channel, inbound only)", rows=[18], login="Your mail service's admin login (IMAP read access)",
                 how="An app password with IMAP read access. SENDING IS UNDER A FULL STOP: inbound read only until the owner lifts it.",
                 fields=[F("imap_host", "IMAP host", False), F("imap_port", "IMAP port", False, False), F("username", "Mailbox username", False), F("password", "App password")], test=_t_mailbox),
 "hosting": dict(label="Hosting (public minis, embed, webhooks)", rows=[27, 33], login="Hosting account login + DNS (registrar) login",
                 how="Deploy the app to an HTTPS host and point a subdomain at it; paste the public URL. Publishing needs the owner's approval.",
                 fields=[F("public_base_url", "Public https:// URL", False)], test=_t_hosting),
}

def needs(cid):
    """'needs <exact login>' text for empty states."""
    c = CONN[canon(cid)]; return f"needs {c['login']}"

def status(cid=None):
    v = _load(); out = []; cid = canon(cid) if cid else cid
    for k, c in CONN.items():
        if cid and k != cid: continue
        have = v.get(k, {}); tested = v.get("_tests", {}).get(k)
        out.append({"id": k, "label": c["label"], "rows": c["rows"], "login": c["login"], "how": c["how"], "needs": needs(k),
                    "fields": [{**{x: f[x] for x in ("id", "label", "secret", "required")}, "set": bool(have.get(f["id"]))} for f in c["fields"]],
                    "ready": has(k), "last_test": tested, "vault_blocked": key_blocked()})
    return out

GHL_CARDS = ("ghl", "ghl_full")   # both names of the one card
def _ghl_location_gate(cid, values, by):
    """S1: in the owner / test workspace a GoHighLevel card only ever stores an allowlisted sandbox location (fail closed)."""
    loc = (values or {}).get("location_id")
    if cid not in GHL_CARDS or not isinstance(loc, str) or not loc.strip(): return
    from . import test_accounts as TA
    if TA.ghl_location_reason(loc.strip()):
        from .live import ghl_http
        db.audit(by, "ghl_location_refused", f"location:{ghl_http.digest(loc.strip())}", f"connection:{cid} save")   # digest only
        raise ConnValueError(TA.SANDBOX_ONLY_MSG)

def save(cid, values, by, platform=False, bump=True):
    """platform=True only from oauth_connect (the server writing its own references); typed values can never be references.
    bump=False only for a rotated access token on the SAME grant (oauth_connect.fresh): the generation tracks grant changes."""
    if cid in ALIAS: values = _alias_in(cid, values); cid = canon(cid)   # S9: the second GoHighLevel card is the first one
    if cid not in CONN: raise KeyError(cid)
    from . import live_guard as _LG
    if cid in _LG.PROTECTED_CONNECTIONS: _LG.check(_path(), f"connection {cid}"); _LG.check_db(f"connection {cid}")   # Meta config: never from tests against live
    ids = {f["id"] for f in CONN[cid]["fields"]}
    _ghl_location_gate(cid, values, by)
    v = _load(); cur = v.setdefault(cid, {})
    if not platform:
        if any(isinstance(x, str) and x.strip().startswith(PLATFORM_PREFIX) for x in (values or {}).values()):
            raise ConnValueError("That value isn't allowed here.")
        if any(isinstance(x, str) and x.startswith(PLATFORM_PREFIX) for x in cur.values()):
            pinned = [k for k in PINNED_WITH_PLATFORM.get(cid, ()) if k in (values or {}) and (values[k] or "").strip() != cur.get(k)]
            if pinned: raise ConnValueError("This account was connected with one-click sign-in; disconnect and connect again to change it.")
    before = dict(cur)   # an identical re-save is not a new grant: the generation only moves when a stored value changes
    for k, val in (values or {}).items():
        if k in ids and isinstance(val, str):
            if val.strip(): cur[k] = val.strip()
            else: cur.pop(k, None)
    v.setdefault("_tests", {}).pop(cid, None)
    if bump and cur != before: _bump(v, cid)
    v.setdefault(STATE_KEY, {}).pop(cid, None); _save(v)
    db.audit(by, "connection_saved", f"connection:{cid}", f"fields set: {sorted(k for k in cur)}; generation {(v.get(GEN_KEY) or {}).get(cid, 0)}")   # names only, never values
    return status(cid)[0]

def clear(cid, by):
    cid = canon(cid)
    from . import live_guard as _LG
    if cid in _LG.PROTECTED_CONNECTIONS: _LG.check(_path(), f"connection {cid}"); _LG.check_db(f"connection {cid}")   # Meta config: never from tests against live
    v = _load(); had = bool(v.get(cid)) or bool((v.get("_oauth") or {}).get(cid))
    v.pop(cid, None); v.setdefault("_tests", {}).pop(cid, None); v.setdefault("_oauth", {}).pop(cid, None); v.setdefault(IDENT_KEY, {}).pop(cid, None)
    _bump(v, cid)
    if had: v.setdefault(STATE_KEY, {})[cid] = {"state": "revoked", "at": time.time(), "by": by, "reason": "disconnected"}
    _save(v); db.audit(by, "connection_cleared", f"connection:{cid}", f"generation {v[GEN_KEY][cid]}")
    return status(cid)[0]

def test(cid, by):
    """Runs the read-only connection test, only when every required field is set."""
    cid = canon(cid)
    if not has(cid): return {"ok": False, "ran": False, "message": needs(cid)}
    try: ok, msg = CONN[cid]["test"](get(cid))
    except Exception as e: ok, msg = False, f"{type(e).__name__}"      # never echo request details (they can carry the key)
    v = _load(); v.setdefault("_tests", {})[cid] = {"ok": bool(ok), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ts": time.time(), "message": msg,
                                                   "gen": int((v.get(GEN_KEY) or {}).get(cid) or 0)}; _save(v)   # readiness binds a pass to this time and generation
    db.audit(by, "connection_test", f"connection:{cid}", "ok" if ok else "failed")
    return {"ok": bool(ok), "ran": True, "message": msg}

# ---------------------------------------------------------------- connection lifecycle (Package 46)
# Reserved keys inside the encrypted vault blob (never connection ids; every connection id is a plain name):
#   _gen      {cid: int}      generation counter: +1 on every save()/clear() for that cid. An action binds the generation it started
#                             with; after a disconnect/reconnect the number moved, so the action's check fails instead of running on
#                             a grant the owner no longer holds. Readers (Package 41) may read it from _load() read-only.
#   _identity {cid: {...}}    account identity captured at connect time by a separate authenticated readback (email / account id),
#                             the scopes requested and granted, and whether that readback succeeded. Never tokens.
#   _state    {cid: {...}}    explicit lifecycle flags: revoked (disconnected, or the provider said invalid_grant) / refresh_failed.
#   _notices  [...]           owner notifications about grants (revoked, refresh failed); bounded; no secret values.
GEN_KEY, IDENT_KEY, STATE_KEY, NOTICE_KEY = "_gen", "_identity", "_state", "_notices"
STATES = ("not_configured", "setup_required", "connected", "revoked", "refresh_failed")
CAPABILITIES = ("available", "unsupported", "access_blocked", "unverified")
UNKNOWN = "unknown"

def _bump(v, cid):
    g = v.setdefault(GEN_KEY, {}); g[cid] = int(g.get(cid) or 0) + 1; return g[cid]
def generation(cid):
    """Integer that moves on every save()/clear() of this connection in THIS tenant's vault (0 = never saved)."""
    return int((_load().get(GEN_KEY) or {}).get(canon(cid)) or 0)
def _flag(cid, v=None):
    st = ((v if v is not None else _load()).get(STATE_KEY) or {}).get(canon(cid)) or {}
    return st.get("state")
def set_state(cid, state, by, reason=""):
    """Mark a lifecycle flag (revoked / refresh_failed) or clear it (state=None). Flags never carry values."""
    if state is not None and state not in ("revoked", "refresh_failed"): raise ValueError(state)
    cid = canon(cid)
    v = _load(); flags = v.setdefault(STATE_KEY, {})
    if state is None: flags.pop(cid, None)
    else: flags[cid] = {"state": state, "at": time.time(), "by": by, "reason": str(reason)[:200]}
    _save(v); db.audit(by, "connection_state", f"connection:{cid}", state or "cleared")
def set_identity(cid, provider, account, verified, scopes_requested=(), scopes_granted=(), by="oauth"):
    """Record who the grant belongs to. `verified` is True only when a separate authenticated readback answered; a token
    exchange alone never counts (a fake exchange must not look like a connected account)."""
    cid = canon(cid)
    v = _load()
    v.setdefault(IDENT_KEY, {})[cid] = {"provider": provider, "account": (str(account).strip() if account else "") or UNKNOWN, "verified": bool(verified),
                                       "scopes_requested": sorted({str(x) for x in scopes_requested or ()}), "scopes_granted": sorted({str(x) for x in scopes_granted or ()}),
                                       "at": time.time(), "by": by}
    _save(v); db.audit(by, "connection_identity", f"connection:{cid}", "verified" if verified else "unverified")
def identity(cid): return dict((_load().get(IDENT_KEY) or {}).get(canon(cid)) or {})

def add_notice(cid, kind, text, by="system"):
    """Owner notification about a grant (e.g. revoked by the provider). Stored in the vault (per tenant), bounded, no values."""
    v = _load(); ns = v.setdefault(NOTICE_KEY, [])
    ns.append({"cid": cid, "kind": kind, "text": str(text)[:300], "at": time.time(), "by": by, "read": False})
    del ns[:-50]; _save(v); db.audit(by, "connection_notice", f"connection:{cid}", kind)
def notices(cid=None, unread_only=False):
    return [dict(n) for n in (_load().get(NOTICE_KEY) or []) if (not cid or n.get("cid") == cid) and (not unread_only or not n.get("read"))]
def mark_notices_read(by):
    v = _load()
    for n in v.get(NOTICE_KEY) or []: n["read"] = True
    _save(v)

def _wiring(cid):
    """(provider, area id) for a connection that an executor area connects through one-click sign-in; (None, None) otherwise."""
    try:
        from . import oauth_connect, exec_hub as hub
        hub.load_areas()
        for aid, a in hub.AREAS.items():
            if a.get("conn") == cid and aid in oauth_connect.AREA_PROVIDER: return oauth_connect.AREA_PROVIDER[aid], aid
    except Exception: pass
    return None, None

def connection_state(cid, v=None):
    """not_configured | setup_required | connected | revoked | refresh_failed (see STATES)."""
    if cid not in CONN: return "not_configured"
    v = _load() if v is None else v
    flag = _flag(cid, v)
    if flag in ("revoked", "refresh_failed"): return flag
    have = v.get(cid) or {}; req = [f["id"] for f in CONN[cid]["fields"] if f.get("required", True)]
    p, _aid = _wiring(cid)
    if not any(have.get(k) for k in req):   # optional-only values (e.g. the practice verify token seeded at provisioning) are not a configuration
        if p:
            from . import oauth_connect
            if p in oauth_connect.EXCH and oauth_connect.missing(p): return "setup_required"   # the server's app credentials are missing
        return "not_configured"
    if not all(have.get(k) for k in req): return "setup_required"
    if (v.get("_oauth") or {}).get(cid) and not (v.get(IDENT_KEY) or {}).get(cid, {}).get("verified"): return "setup_required"   # one-click grant without an account readback
    return "connected"

def capability(cid, v=None):
    """Can Operator act through this integration right now? available | unsupported | access_blocked | unverified."""
    if cid not in CONN: return "unsupported"
    if key_blocked(): return "access_blocked"
    v = _load() if v is None else v
    st = connection_state(cid, v)
    p, _aid = _wiring(cid)
    if st in ("revoked", "refresh_failed"): return "access_blocked"
    have = v.get(cid) or {}
    if st == "setup_required" and have and all(have.get(f["id"]) for f in CONN[cid]["fields"] if f.get("required", True)):
        return "unverified"   # every field is there (e.g. a one-click grant) but no account readback / passing test proved it
    if st in ("not_configured", "setup_required"):
        if p:
            from . import oauth_connect
            if p not in oauth_connect.EXCH and st == "not_configured": return "unsupported"   # no one-click flow implemented here, nothing typed
        return "access_blocked"
    ident = (v.get(IDENT_KEY) or {}).get(cid) or {}
    tested = ((v.get("_tests") or {}).get(cid) or {}).get("ok")
    if ident.get("verified") or tested: return "available"
    return "unverified"

def inventory():
    """Every supported integration for THIS tenant: provider, exact scopes requested, account identity (or 'unknown'), lifecycle
    state, capability, generation and which fields are set. Values never appear (names and booleans only)."""
    v = _load(); out = []
    try:
        from . import oauth_connect
    except Exception: oauth_connect = None
    for cid, c in list(CONN.items()):
        p, aid = _wiring(cid)
        ident = (v.get(IDENT_KEY) or {}).get(cid) or {}
        flag = (v.get(STATE_KEY) or {}).get(cid) or {}
        have = v.get(cid) or {}
        requested = list(oauth_connect.requested_scopes(aid)) if (oauth_connect and aid) else []
        out.append({"id": cid, "label": c["label"], "area": aid, "provider": p or ("manual" if have else None),
                    "oneclick": ("supported" if (oauth_connect and p in oauth_connect.EXCH) else "unsupported") if p else "manual_only",
                    "scopes_requested": requested, "scopes_granted": list(ident.get("scopes_granted") or []),
                    "account": ident.get("account") if ident.get("verified") else UNKNOWN, "identity_verified": bool(ident.get("verified")),
                    "state": connection_state(cid, v), "capability": capability(cid, v), "generation": int((v.get(GEN_KEY) or {}).get(cid) or 0),
                    "state_reason": flag.get("reason") or (KEY_MISSING_TEXT if key_blocked() else ""), "fields_set": sorted(f["id"] for f in c["fields"] if have.get(f["id"])),   # declared fields only, names only
                    "last_test": (v.get("_tests") or {}).get(cid),
                    "notices": [n for n in (v.get(NOTICE_KEY) or []) if n.get("cid") == cid and not n.get("read")][-3:]})
        try:
            from . import connector_states as _cs
            ls = _cs.launch_state(cid, v); out[-1].update({"launch_state": ls["state"], "launch_reason": ls["reason"], "missing_env": ls["missing_env"], "last_read": ls["last_read"]})
        except Exception: out[-1].update({"launch_state": "setup_required", "launch_reason": "state check failed", "missing_env": [], "last_read": None})
    return out
