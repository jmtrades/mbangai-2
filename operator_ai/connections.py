"""Credential vault + connection tests for every feature that needs a login (Junior, 21 Oct 21:13). Real owner only.

Each connection names the exact login, the fields it needs and a read-only connection test that only runs once the key exists.
Storage: data/secrets/vault.bin, encrypted at rest with a local key (data/secrets/vault.key): SHA-256 counter-mode keystream
plus an HMAC-SHA256 tag. Directory 700, files 600, both gitignored (data/). Values are never returned by the API, never logged,
never printed: the API only says which fields are set. Nothing here sends a message, posts, buys or writes to any account:
every test is a read (who-am-I / account lookup). Demo accounts cannot read or write the vault."""
import contextlib
import base64, hashlib, hmac, json, logging, os, re, secrets, time, threading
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
@contextlib.contextmanager
def writing():
    """Serialize brief read/modify/replace sections per workspace, across workers.
    Do not hold this over a provider request. Readers see the previous complete file.
    """
    with (_dir() / ".write.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield  # Closing the descriptor releases the lock, including on exceptions.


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
# Area mode checks call has() repeatedly while building a single response.
# Share only booleans and test status during the synchronous read, never credentials, and
# never propagate them to a background task or another tenant.
_CARD_READ = threading.local()


def _ready_in(v, cid):
    if _flag(cid, v) == "revoked": return False
    fields = v.get(cid, {})
    if cid == "ghl": fields = _alias_out(fields)
    return all(_resolve(fields.get(f["id"])) for f in CONN[cid]["fields"] if f.get("required", True))


def has(cid):
    """Every required field is set AND the grant is not marked revoked (a revoked grant never counts as connected)."""
    cid = canon(cid)
    snapshot = getattr(_CARD_READ, "ready", None)
    if snapshot is not None and snapshot[0] == _scope() and cid in snapshot[1]:
        return snapshot[1][cid]
    if _flag(cid) == "revoked": return False
    return all(get(cid, f["id"]) for f in CONN[cid]["fields"] if f.get("required", True))

# ---------------------------------------------------------------- read-only connection tests
def guard_host(host, port, ports):
    """Audit Dec 2026 (security 4): a connection test dials a server the member typed. Without this a member could aim it at this
    server's own network (a database, the cloud metadata address, another service's port) and read the answer from the error text.
    -> the cleaned host, or ValueError in the member's words. A name that doesn't resolve is left to fail at the connect."""
    import ipaddress, socket
    from . import browser_service as B
    h = str(host or "").strip().rstrip(".").lower()
    if not h or any(ch in h for ch in "/\\@ \r\n\t\x00"): raise ValueError("That isn't a valid server name.")
    try: p = int(port)
    except (TypeError, ValueError): raise ValueError("That isn't a valid port.")
    if p not in ports: raise ValueError("That port isn't one a mail server uses (" + ", ".join(str(x) for x in sorted(ports)) + ").")
    try: ipaddress.ip_address(h.strip("[]")); literal = True
    except ValueError: literal = False
    if literal or "." not in h or B.BLOCKED_HOSTS.search(h): raise ValueError("Use your provider's public server name (for example smtp.yourprovider.com).")
    try: ips = {i[4][0].split("%")[0] for i in socket.getaddrinfo(h, None)}
    except Exception: return h
    tunnel = False
    try: tunnel = bool(B._tunnel())
    except Exception: pass
    for i in ips:
        if tunnel and ipaddress.ip_address(i) in B.FAKE_IP: continue   # the egress tunnel answers every name with a placeholder address
        if B.ip_blocked(i): raise ValueError("That server name points at a private address, so it's refused.")
    return h

SMTP_PORTS, IMAP_PORTS = frozenset({25, 465, 587, 2525}), frozenset({143, 993})

def _http(method, url, headers=None, data=None, auth=None, timeout=15, redirects=True):
    import requests
    r = requests.request(method, url, headers=headers or {}, data=data, auth=auth, timeout=timeout, allow_redirects=redirects)
    return r.status_code, (r.json() if "json" in r.headers.get("content-type", "") else {})

def _confirmed(code, valid, success, item):
    """An HTTP success can still be a sign-in page, an error envelope or the wrong resource."""
    if code != 200: return False, f"HTTP {code}"
    if not valid: return False, f"The provider did not confirm {item}. Check this connection and test again."
    return True, success

def _t_meta(c):
    from .live import meta
    acct = meta.MetaClient(c["access_token"], c.get("app_secret") or None).ad_account(c["ad_account_id"])
    if str(acct.get("id") or "").removeprefix("act_") != str(c["ad_account_id"]).removeprefix("act_"):
        return False, "Meta did not return the selected ad account."
    return True, f"ad account readable ({acct.get('account_status_label', 'status ' + str(acct.get('account_status')))})"
def _t_gcal(c):
    from .live import gcal
    import datetime as _dt   # t943u: freeBusy works with calendar.freebusy; calendars.get (calendar_meta) needs a scope we never request
    now = _dt.datetime.now(_dt.timezone.utc); gcal.GoogleCalendar(c).busy(now, now + _dt.timedelta(hours=1)); return True, "calendar availability readable"
def _t_ghl(c):
    from .live import ghl_http   # S1: the Test button goes through the one guarded GHL chokepoint (refused before any request)
    try: code, data = ghl_http.call("GET", f"/locations/{c['location_id']}", token=c.get("private_token") or c.get("token"), location_id=c["location_id"], where="card_test")
    except ghl_http.Refused as e: return False, str(e)
    if code != 200:
        return False, f"HTTP {code}"
    if not ghl_http.matches_location(data, c["location_id"]):
        return False, "GoHighLevel did not confirm this location. Reconnect the correct sub-account."
    return True, "location readable"
def _t_whatsapp(c):
    code, j = _http("GET", f"https://graph.facebook.com/{GRAPH_VERSION}/{c['phone_number_id']}", {"Authorization": f"Bearer {c['access_token']}"})
    return _confirmed(code, isinstance(j, dict) and str(j.get("id") or "") == str(c["phone_number_id"]),
                      "phone number readable", "the selected phone number")
def _t_hubspot(c):
    code, j = _http("GET", "https://api.hubapi.com/account-info/v3/details", {"Authorization": f"Bearer {c['token']}"})
    return _confirmed(code, isinstance(j, dict) and j.get("portalId"), "HubSpot account readable", "the HubSpot account")
def _t_telegram(c):
    code, j = _http("GET", f"https://api.telegram.org/bot{c['bot_token']}/getMe")
    bot = j.get("result") if isinstance(j, dict) else None
    return _confirmed(code, isinstance(bot, dict) and bot.get("id") and j.get("ok") is True, "bot token valid", "the Telegram bot")
def _t_slack(c):
    code, j = _http("POST", "https://slack.com/api/auth.test", {"Authorization": f"Bearer {c['bot_token']}"})
    if isinstance(j, dict) and j.get("error"): return False, f"Slack said: {j['error']}"
    return _confirmed(code, isinstance(j, dict) and j.get("ok") is True and (j.get("user_id") or j.get("user")),
                      "bot token valid", "the Slack bot")
def _t_stripe(c):
    code, j = _http("GET", "https://api.stripe.com/v1/balance", {"Authorization": f"Bearer {c['restricted_key']}"})
    return _confirmed(code, stripe_balance(j), "restricted key valid (read)", "the Stripe balance")
def stripe_balance(j):
    return isinstance(j, dict) and j.get("object") == "balance" and isinstance(j.get("livemode"), bool)
def _t_twilio(c):
    code, j = _http("GET", f"https://api.twilio.com/2010-04-01/Accounts/{c['account_sid']}.json", auth=(c["account_sid"], c["auth_token"]))
    return _confirmed(code, isinstance(j, dict) and j.get("sid") == c["account_sid"],
                      "account readable", "the selected Twilio account")
def _t_voice(c):
    prov = (c.get("provider") or "elevenlabs").strip().lower()   # master I-4: blank means the default voice service
    if prov == "deepgram": code, j = _http("GET", "https://api.deepgram.com/v1/projects", {"Authorization": f"Token {c['api_key']}"})
    elif prov == "elevenlabs": code, j = _http("GET", "https://api.elevenlabs.io/v1/user", {"xi-api-key": c["api_key"]})
    else: return False, "that voice service isn't supported yet; leave it blank for the default"
    valid = isinstance(j, dict) and (isinstance(j.get("projects"), list) if prov == "deepgram" else
                bool(j.get("user_id") or j.get("subscription") or j.get("email")))
    return _confirmed(code, valid, "key valid", "the voice account")
def _t_drive(c):
    code, j = _http("GET", f"https://www.googleapis.com/drive/v3/files/{c['folder_id']}?fields=id,mimeType&supportsAllDrives=true", {"Authorization": f"Bearer {c['access_token']}"})
    return _confirmed(code, isinstance(j, dict) and j.get("id") and (c["folder_id"] == "root" or j["id"] == c["folder_id"])
                      and j.get("mimeType") == "application/vnd.google-apps.folder",
                      "folder readable", "the selected Google Drive folder")
def _t_mailbox(c):
    import imaplib
    try: host = guard_host(c["imap_host"], c.get("imap_port") or 993, IMAP_PORTS)
    except ValueError as e: return False, str(e)
    m = imaplib.IMAP4_SSL(host, int(c.get("imap_port") or 993), timeout=15)
    try:
        m.login(c["username"], c["password"]); typ, _ = m.select("INBOX", readonly=True); return typ == "OK", "inbox readable (read-only; sending stays under a full stop)"
    finally:
        try: m.logout()
        except Exception: pass
def _t_hosting(c):
    url = c["public_base_url"].rstrip("/")
    if not url.startswith("https://"): return False, "the public URL must be https://"
    try:
        from . import browser_service as _B
        _B.guard_url(url + "/api/health")                # public https name on the normal port only
    except Exception as e: return False, str(e) or "that address is refused"
    code, j = _http("GET", url + "/api/health", redirects=False)   # a redirect could point anywhere, so it is not followed
    return _confirmed(code, isinstance(j, dict) and j.get("ok") is True, "public URL reaches this app", "app health")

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
               how="Owner-only. Paste an access token from your OWN Google Cloud project (never MBang AI's production Google client: drive.readonly is a restricted scope), plus the folder id from the folder's URL.",
               fields=[F("access_token", "OAuth access token (drive.readonly)"), F("folder_id", "Folder id", False)], test=_t_drive),
 "mailbox": dict(label="Mailbox (email channel, inbound only)", rows=[18], login="Your mail service's admin login (IMAP read access)",
                 how="An app password with IMAP read access. SENDING IS UNDER A FULL STOP: inbound read only until the owner lifts it.",
                 fields=[F("imap_host", "IMAP host", False), F("imap_port", "IMAP port", False, False), F("username", "Mailbox username", False), F("password", "App password")], test=_t_mailbox),
 "hosting": dict(label="Hosting (public minis, embed, webhooks)", rows=[27, 33], login="Hosting account login + DNS (registrar) login",
                 how="Deploy the app to an HTTPS host and point a subdomain at it; paste the public URL. Publishing needs the owner's approval.",
                 fields=[F("public_base_url", "Public https:// URL", False)], test=_t_hosting),
}

def _health(cid, v=None):
    """Phase H: the connection's health record for its card (state, label, text, the one fix button). Never raises."""
    try:
        from . import connector_health as _ch
        return _ch.health(cid, v)
    except Exception: return None

def needs(cid):
    """'needs <exact login>' text for empty states."""
    c = CONN[canon(cid)]; return f"needs {c['login']}"

def _pending(k):
    """t947u: a sign-in that worked but isn't finished: {"setup_note": plain words, "pick": the choice to make} (both absent otherwise)."""
    if k != "whop": return {}
    try:
        from . import oauth_connect as oc
        note, pk = oc.setup_note(k), oc.pending_pick(k)
    except Exception: return {}
    return {**({"setup_note": note} if note else {}), **({"pick": pk} if pk else {})}

def status(cid=None, *, for_member=False):
    """Every card with the fields the Connections page shows. Bot fix on 0811935b:
    K-2 'badge': exactly one of Not connected / Saved, not tested yet / Connected · tested <time> / Error: <plain reason>;
    K-5 field 'display_label' says "(optional)" once; K-7 'title' tells look-alike cards apart, 'group' sorts them, and a client
    workspace (for_member, default: the current tenant is a client) doesn't list platform-only cards; K-6 'areas' carries each
    executor area's live / practice state for the switch on the page."""
    v = _load()
    with card_read(v):
        return _status_cards(cid, for_member, v, key_blocked())


@contextlib.contextmanager
def card_read(v=None):
    """Read-only, synchronous display pass. Never cache credentials or authorize actions here."""
    if v is None:
        v = _load()
    previous = getattr(_CARD_READ, "ready", None)
    try:
        _CARD_READ.ready = (_scope(), {k: _ready_in(v, k) for k in CONN},
                            {"_tests": v.get("_tests"), GEN_KEY: v.get(GEN_KEY)})
        yield
    finally:
        _CARD_READ.ready = previous


def _status_cards(cid, for_member, v, blocked):
    out = []; cid = canon(cid) if cid else cid
    member = _member_scope() if for_member is None else bool(for_member)   # None: decide from the current tenant
    wiring = _wiring_map()
    areas = _card_areas(cid, member)
    from .private_connections import HELP
    for k, c in CONN.items():
        if cid and k != cid: continue
        if member and not cid and k in PLATFORM_ONLY: continue
        have = v.get(k, {}); tested = v.get("_tests", {}).get(k)
        title = "CRM" if k == "ghl" else TITLES.get(k, c["label"])
        private = {"label": HELP[k][0], "help": HELP[k][1]} if k in HELP else None
        out.append({"id": k, "label": c["label"], "title": title, "private": private, "group": group_of(k), "platform": k in PLATFORM_ONLY,
                    "rows": c["rows"], "login": c["login"], "how": c["how"], "needs": needs(k),
                    "preview": will_do(k, TITLES.get(k, c["label"])),
                    "fields": [{**{x: f[x] for x in ("id", "label", "secret", "required")}, "display_label": display_label(f), "set": bool(have.get(f["id"])),
                                "hidden": bool(f.get("hidden"))} for f in c["fields"]],   # t947u: hidden = a fallback the card tucks away (Whop business id)
                    **_pending(k),
                    "ready": has(k), "last_test": tested, "badge": badge(k, have, tested), "health": _health(k, v), "vault_blocked": blocked, "areas": areas.get(k, []),
                    "connect": connect_info(k, wiring.get(k), member, v)})
    return out

# ---- one-click Connect on the Connections page (OAuth plan step 1) --------------------------------------------------------------
KEY_ONLY_GUIDED = ("sms", "twilio", "telegram", "whatsapp", "activecampaign", "email", "smtp", "mailbox", "notify", "community")
def _wiring_map():
    """{connection id: (provider, area)} for every connection an executor area signs in to with OAuth (one pass, not per card)."""
    out = {}
    try:
        from . import oauth_connect as oc, exec_hub as hub
        hub.load_areas()
        for aid, a in hub.AREAS.items():
            c = a.get("conn")
            if c and aid in oc.AREA_PROVIDER and c not in out and oc.AREA_PROVIDER[aid] in oc.EXCH: out[c] = (oc.AREA_PROVIDER[aid], aid)
    except Exception: pass
    if "meta_ads" in CONN: out["meta_ads"] = ("meta", None)   # Meta Ads has its own Facebook Login for Business flow (api_meta)
    # connectors-live (2 Dec, t867u "no add-key forms"): the same Facebook login also saves the Page token for Instagram + Facebook
    # posting (meta_ads._store_token). The card showed only a paste-the-token form; it now gets the one-click button (asking for the
    # Page posting + inbox permissions, access=social) like every other OAuth card. (The "Slack app" coach card stays a guided form:
    # Connect with Slack asks for chat:write + incoming-webhook only, not the event scopes that card needs.)
    if "social_meta" in CONN and "social_meta" not in out: out["social_meta"] = ("meta", None)
    # t940u: Stripe is an optional member integration (Whop takes payment). Members paste their own restricted
    # key; we never start platform Connect (the stored Connect client id is not MBang's).
    out.pop("stripe_pay", None)
    return out
MIXED = {"email_send": "Use SendGrid or SMTP instead", "notify": "Use Telegram or WhatsApp alerts instead"}   # OAuth for one provider, keys for the others
def provider_label(p):
    from . import oauth_connect as oc
    return str((oc.PROV.get(p) or {}).get("label") or p).split(" (")[0].strip()
def crm_pending(cid, *, member=None):
    """Pause new member installs only. A platform sandbox test or another tenant's
    successful sign-in must never release this connector to every workspace.
    Existing connections retain their normal health, refresh and disconnect paths.
    """
    if canon(cid) != "ghl" or not (_member_scope() if member is None else member):
        return False
    from . import connector_states as cs
    return "leadconnector" not in cs._confirmed() and not has("ghl")


def connect_info(cid, wiring, member, v=None):
    """How this card connects. kind 'oauth': one 'Connect with <Provider>' button (no key fields); when the platform's app credentials
    are missing (or the provider is still review-gated) a member sees the connector_states.COMING_SOON label and the owner 'Setup needed: <env names>'.
    kind 'key': a guided key form (providers with no OAuth for this, e.g. Twilio, Telegram, ActiveCampaign, SMTP)."""
    if crm_pending(cid, member=member):
        return {"kind": "oauth", "provider": "leadconnector", "provider_label": "CRM",
                "area": "ghl_full", "available": False, "connected": False, "status_text": "Coming soon",
                "reason": "We’re checking this CRM connection before opening it to new workspaces."}
    if member and not has(cid):
        from .api_oauth import _registered
        if not callable(CONN.get(cid, {}).get("test")):
            return {"kind": "key", "available": False, "status_text": "Coming soon",
                    "reason": "Connection checks are still being set up."}
        if not _registered(cid):
            return {"kind": "key", "available": False, "status_text": "Coming soon",
                    "reason": "This channel needs provider approval before you can connect it."}
    if not wiring:
        return {"kind": "key", "guided": True}
    p, aid = wiring
    from . import oauth_connect as oc, connector_states as cs
    miss = oc.missing(p) if p in oc.PROV else []
    rolling = bool(aid) and oc.google_rolling_out(aid)   # ui-search-fixes: Gmail/Calendar/Sheets/Ads need Google's verification first (start would 409)
    # Owners can retry CRM consent after a rejected location. Member start blocks still apply.
    owner_crm = not member and cid == "ghl" and p == "leadconnector" and aid == "ghl_full"
    blocked = bool(miss) or rolling or (not owner_crm and p != "meta" and cs.start_blocked(p))
    if member and p == "meta":
        from . import meta_ads
        blocked = blocked or not meta_ads.app_config()["ready"] or cs.start_blocked(p)
    hidden = False
    if member and not blocked:   # t939u: start answers 404 not_offered for a member_features-hidden connector, so never show a dead Connect
        try:
            from . import member_features as _mf
            hidden = _mf.connector_hidden(cid, p) or _mf.connector_hidden(aid or "", "")
        except Exception: hidden = True
        blocked = hidden
    label = "CRM" if cid == "ghl" else provider_label(p)
    out = {"kind": "oauth", "provider": p, "provider_label": label, "area": aid, "available": not blocked,
           "button": f"Connect with {label}", "connected": has(cid),
           "start": "meta" if p == "meta" else "oauth"}
    if cid in MIXED: out["alt_key"] = MIXED[cid]
    if cid == "social_meta": out["access"] = "social"   # connectors-live: Page posting + inbox permissions, not the ads set
    if blocked:
        out["reason"] = (f"{label} sign-in is being finished and checked on our side; it will switch on here once it's checked."
                         if hidden else soon_reason(p, miss, rolling, label))   # ui-search-fixes: every "Coming soon" row says why, in one line
        if rolling: out["rolling_out"] = True; out["alternative"] = oc.GOOGLE_ALTERNATIVE.get(aid, "")
        if member or rolling: out.update({"status_text": cs.COMING_SOON})
        else: out.update({"status_text": f"Setup needed: {label} app keys not added on the server yet" if miss else f"Setup needed: waiting on {label} app review",   # t984u: no setting names in the UI
                          "missing_env": miss})
    return out

def soon_reason(p, miss, rolling, label):
    """One plain line for a Coming soon row. Member-safe: no env names, no redirect addresses, no raw provider errors."""
    if rolling: return "Waiting on Google to verify the app for this access (Gmail, Calendar, Sheets and Ads); signing in with Google already works."
    if miss: return f"{label} isn't set up on this platform yet."
    from . import connector_states as cs
    st, _why = cs.provider_state(p)
    if st == "pending_provider_review": return f"Waiting on {label} to approve the app."
    if st in ("provider_rejected", "redirect_not_registered"): return f"We're finishing the app setup with {label}."
    return f"{label} isn't available yet."

# ---- ui-search-fixes (2 Dec live check): one row per provider ----------------------------------------------------------------
# Pinterest and LinkedIn showed under both Ads and Social, Microsoft 365 five times, Google four times. The cards stay separate
# connections (each OAuth area keeps its own scopes and its own Connect: the OAuth logic is unchanged); the page lists each
# provider once with what it unlocks.
WILL_DO = {
    "meta_ads": "Launch, monitor, and optimize your ad campaigns automatically.",
    "google_ads": "Launch, monitor, and optimize your Google ad campaigns.",
    "tiktok_ads": "Launch and read your TikTok ad campaigns from one place.",
    "ghl": "Auto-sync leads, book calls, and track pipeline revenue.",
    "close": "Sync leads and track every call and deal in your pipeline.",
    "hubspot": "Sync contacts and deals so follow-up stays current.",
    "salesforce": "Keep pipeline and opportunities in step with your CRM.",
    "pipedrive": "Sync deals and activities into your follow-up.",
    "keap": "Sync contacts and tags into your follow-up.",
    "clickfunnels": "Pull funnel leads into your pipeline as they opt in.",
    "typeform": "Send new form answers straight into your pipeline.",
    "calendly": "Book calls straight onto your calendar.",
    "google_calendar": "Book calls straight onto your calendar.",
    "square_pay": "Take payments and reconcile sales in one place.",
    "stripe_pay": "Create payment links and see paid invoices.",
    "paypal_pay": "Create payment links your buyers can pay.",
    "figma": "Pull design frames into your ad and page drafts.",
    "canva": "Pull designs into your ad and page drafts.",
    "slack": "Post updates into the channel you choose, after you approve.",
    "discord": "Post updates into the channel you choose, after you approve.",
    "email_send": "Send the emails you approve from your own address.",
    "sheets": "Read and update the spreadsheets you point at.",
    "notion": "Read the pages you connect and draft from them.",
    "whop": "See memberships and payments from your Whop account.",
}


def will_do(cid, label):
    if cid in WILL_DO:
        return WILL_DO[cid]
    name = str(label or "this tool").split("(")[0].strip() or "this tool"
    return f"Once this is connected, MBang AI can use {name} for the work you approve."


UNLOCKS = {
    "meta_ads": "Ads (launch, monitor, pause)", "social_meta": "Instagram and Facebook Page posts and DMs",
    "pinterest_ads": "Pinterest ads", "pinterest": "Pins and boards", "linkedin_ads": "LinkedIn ads", "linkedin": "Posts",
    "microsoft_calendar": "Outlook calendar", "microsoft_teams": "Teams", "microsoft_mail": "Outlook mail", "microsoft_files": "OneDrive and SharePoint files",
    "google_calendar": "Calendar bookings", "google_ads": "Google Ads", "sheets": "Sheets", "email_send": "Gmail sending", "drive": "Drive",
    "tiktok_ads": "TikTok ads", "tiktok_content": "TikTok posting",
}
def _unlock(c):
    if c["id"] in UNLOCKS: return UNLOCKS[c["id"]]
    t = str(c.get("title") or c.get("label") or "")
    m = re.search(r"\(([^)]+)\)\s*$", t)
    return (m.group(1) if m else t).strip()
def providers(cards):
    """[{key, title, group, unlocks, ids}] in page order: one entry per OAuth provider (its cards merged), one per key-only card."""
    out, by = [], {}
    for c in cards:
        k = c.get("connect") or {}
        key = f"oauth:{k['provider']}" if k.get("kind") == "oauth" and k.get("provider") else f"card:{c['id']}"
        if key in by: by[key]["ids"].append(c["id"]); by[key]["unlocks"].append(_unlock(c)); continue
        by[key] = {"key": key, "group": c.get("group") or "Other", "title": c.get("title") or c.get("label"), "ids": [c["id"]], "unlocks": [_unlock(c)],
                   "provider_label": k.get("provider_label")}
        out.append(by[key])
    for r in out:
        if len(r["ids"]) > 1: r["title"] = r.pop("provider_label") or r["title"]
        else: r.pop("provider_label", None)
    return out

# ---- bot fix on 0811935b: the Connections page (K-2, K-3, K-4, K-5, K-6, K-7) -------------------------------------------------
PLATFORM_ONLY = ("hosting", "mailbox", "drive", "voice", "hubspot", "stripe")   # MBang's own plumbing: never a client workspace's card
TITLES = {
    "stripe": "Stripe: member billing and webhooks for MBang (platform)",
    "stripe_pay": "Stripe: your payment links and invoices",
    "notify": "Notifications to you (Slack, Telegram or WhatsApp alerts)",
    "slack": "Slack app (members chat with the coach)",
    "telegram": "Telegram bot (members chat with the coach)",
    "whatsapp": "WhatsApp Cloud API (members message the coach)",
    "community": "Community group (Telegram or Slack)",
    "hubspot": "HubSpot (read-only export for migration, platform)",
}
GROUPS = (
    ("CRM", ("ghl", "hubspot", "close", "salesforce", "pipedrive", "keap", "activecampaign", "clickfunnels")),
    ("Ads", ("meta_ads", "google_ads", "tiktok_ads", "pinterest_ads", "linkedin_ads")),
    ("Payments", ("stripe_pay", "stripe", "paypal_pay", "square_pay", "whop", "quickbooks", "xero")),
    ("Calendar", ("google_calendar", "calendly", "microsoft_calendar")),
    ("Messaging", ("twilio", "whatsapp", "notify", "slack", "telegram", "community", "discord", "microsoft_teams")),
    ("Email", ("email_send", "mailchimp", "klaviyo", "kit", "microsoft_mail", "mailbox")),
    ("Social", ("social_meta", "pinterest", "linkedin", "tiktok_content")),
    ("Files and work", ("sheets", "notion", "airtable", "clickup", "asana", "monday", "dropbox", "microsoft_files", "typeform", "canva", "figma", "vimeo", "drive")),
    ("Publishing", ("netlify", "porkbun")),
    ("Platform", ("hosting", "voice")),
)
GROUP_ORDER = [g for g, _ in GROUPS] + ["Other"]
def group_of(cid):
    for g, ids in GROUPS:
        if cid in ids: return g
    return "Other"
def display_label(f):
    lab = str(f.get("label") or "")
    return lab if f.get("required", True) or "optional" in lab.lower() else lab + " (optional)"
def _member_scope():
    try:
        from . import tenancy
        t = tenancy.current(); return bool(t) and t.get("kind") == "client"
    except Exception: return False
def _hhmm(t):
    try: return time.strftime("%d %b %H:%M", time.localtime(float(t.get("ts")))) if t.get("ts") else str(t.get("at") or "")[:16].replace("T", " ")
    except Exception: return ""
def badge(cid, have=None, tested=None):
    """K-2: the one status a card shows. A test that ran always changes it: never 'not tested' after a test."""
    if tested is None and have is None:
        v = _load(); have = v.get(canon(cid), {}); tested = (v.get("_tests") or {}).get(canon(cid))
    if not has(cid):
        return {"state": "not_connected", "tone": "warn", "text": f"Not connected: {needs(cid)}"}
    try: expired = _flag(cid) == "refresh_failed"
    except Exception: expired = False
    if expired:   # sweep t981u: the sign-in could not be renewed; say so and offer Reconnect instead of a stale "Connected"
        return {"state": "reconnect", "tone": "warn", "text": "Sign-in expired: reconnect this account"}
    if not tested:
        return {"state": "untested", "tone": "neutral", "text": "Saved, not tested yet"}
    try:   # Phase H: one of Connected and working / Needs reconnecting / Missing permission / Provider problem, try later
        from . import connector_health as _ch
        _h = _ch.health(cid) if _ch.on() else None
    except Exception: _h = None
    if _h and _h["state"] in ("needs_reconnect", "missing_permission"):
        return {"state": "reconnect", "tone": "warn", "text": f"{_h['label']}: {_h['text']}"}
    if tested.get("ok"):
        return {"state": "connected", "tone": "ok", "text": f"Connected · tested {_hhmm(tested)}".strip()}
    return {"state": "error", "tone": "warn", "text": f"Error: {tested.get('message') or 'the test failed'} · {_hhmm(tested)}".strip(" ·")}
def _card_areas(cid, member):
    """Display modes once within the current card_read. Never retain a vault or settings map."""
    from . import exec_hub as hub
    visible = {aid: a for aid, a in hub.AREAS.items()
               if a.get("conn") in CONN and not a.get("hidden")
               and (not cid or a["conn"] == cid)
               and not (member and not cid and a["conn"] in PLATFORM_ONLY)}
    try:
        states = hub.display_switches(visible)
    except Exception:
        return {}
    grouped = {}
    for aid, area in visible.items():
        if aid in states:
            grouped.setdefault(area["conn"], []).append(
                {"id": aid, "label": area["label"], **states[aid]})
    return grouped


TEST_DEADLINE_S = float(os.environ.get("OPERATOR_CONNECTION_TEST_DEADLINE_S", "20"))   # K-4: every test answers within this
_BARE = __import__("re").compile(r"^\s*[A-Za-z_][\w.]*(?:Error|Exception|Refused|Timeout)\s*$")
def provider_name(cid):
    return str(CONN[canon(cid)]["label"]).split(" (")[0].strip()
def _scrub(text, values):
    """A detail string with every stored value and anything token-shaped removed (an exception can carry the key)."""
    import re as _re
    t = str(text or "")
    for val in (values or {}).values():
        if isinstance(val, str) and len(val.strip()) >= 4: t = t.replace(val.strip(), "•••")
    t = _re.sub(r"(?i)\bbearer\s+\S+", "Bearer •••", t)
    t = _re.sub(r"(?i)\b(token|key|secret|password|signature|access_token|client_secret)\s*[:=]\s*\S+", r"\1=•••", t)
    t = _re.sub(r"[A-Za-z0-9_\-]{28,}", "•••", t)
    return " ".join(t.split())[:180]
HTTP_WORDS = {401: "rejected these details (HTTP 401). Check the token or key you pasted, or paste a new one",
              403: "accepted the login but refused access (HTTP 403). Give the account the permissions listed on this card",
              404: "couldn't find that account or id (HTTP 404). Check the id you pasted",
              429: "is rate-limiting this server (HTTP 429). Wait a minute and test again"}
def plain_test_message(cid, ok, msg, exc=None, values=None):
    """K-3 (N-6): a plain sentence for every test outcome: what failed, the provider's status code if any, and the next step.
    Never a bare exception class name; never a stored value."""
    prov = provider_name(cid)
    if exc is not None:
        import socket
        name = type(exc).__name__
        detail = _scrub(getattr(exc, "public", lambda: {})().get("message") if hasattr(exc, "public") else str(exc), values)
        low = (name + " " + detail).lower()
        if isinstance(exc, TimeoutError) or "timeout" in low or "timed out" in low:
            return f"No answer from {prov} in time. Try the test again; if it keeps happening, {prov} may be down."
        if isinstance(exc, (ConnectionError, socket.gaierror)) or "connection" in low or "resolve" in low or "unreachable" in low or "refused" in low and "guard" not in low:
            return f"Couldn't reach {prov} from this server (the connection failed). Check the server's internet access, then test again."
        if isinstance(exc, KeyError):
            return f"{prov} test couldn't run: a required field is missing ({detail or 'see the card'}). Fill it in and save."
        if detail and not _BARE.match(detail) and detail.lower() != name.lower():
            return f"{prov} test failed: {detail.rstrip('.')}. Check the details on this card and test again."
        return f"{prov} test failed ({name.replace('Error', ' error').strip()}). Check the details on this card and test again."
    text = _scrub(msg, values) if msg else ""
    if ok: return text or f"{prov} answered: connected."
    import re as _re
    m = _re.fullmatch(r"HTTP (\d{3})", text)
    if m:
        code = int(m.group(1))
        if code in HTTP_WORDS: return f"{prov} {HTTP_WORDS[code]}."
        if code >= 500: return f"{prov} had an error on its side (HTTP {code}). Try the test again in a few minutes."
        return f"{prov} answered HTTP {code}. Check the details on this card and test again."
    if not text or _BARE.match(text): return f"{prov} test failed. Check the details on this card and test again."
    return text

GHL_CARDS = ("ghl", "ghl_full")   # both names of the one card
def _ghl_location_gate(cid, values, by):
    """S1: in the owner / test workspace a GoHighLevel card only ever stores an allowlisted sandbox location (fail closed)."""
    loc = (values or {}).get("location_id")
    if cid not in GHL_CARDS or not isinstance(loc, str) or not loc.strip(): return
    from . import test_accounts as TA
    if TA.ghl_location_reason(loc.strip()):
        from .live import ghl_http
        db.audit(by, "ghl_location_refused", f"location:{ghl_http.digest(loc.strip())}", f"connection:{cid} save")   # digest only
        if not TA.ghl_allowed():   # K-5 (N-7): the server has no sandbox location configured; say that, not "wrong location"
            raise ConnValueError(f"The test location isn't configured on this server ({TA.GHL_LOCATION}). Ask your admin to set it. Nothing was saved.")
        raise ConnValueError(TA.SANDBOX_ONLY_MSG)

def save_verified(cid, values, by, generation_before, *, provider, account, oauth=None,
                  requested=(), granted=(), started=None, page_revision=None):
    """Commit the verified identity, values, test and optional refresh grant in one vault replacement.
    Verification happens before acquiring this lock. A concurrent disconnect/replacement always wins.
    """
    from . import live_guard
    if cid in live_guard.PROTECTED_CONNECTIONS:
        live_guard.check(_path(), f"connection {cid}")
        live_guard.check_db(f"connection {cid}")
    _ghl_location_gate(cid, values, by)
    fields = {f["id"] for f in CONN[cid]["fields"]}
    if not values or set(values) - fields or any(
            not isinstance(x, str) or not x.strip() or x.strip().startswith(PLATFORM_PREFIX) for x in values.values()):
        raise ConnValueError("Invalid connection details. Nothing was saved.")
    with writing():
        v = _load()
        old = v.get(cid) or {}
        if page_revision is not None:
            pending = v.get("_pending_social_page") or {}
            if (cid != "social_meta" or pending.get("started") != page_revision
                    or pending.get("by") != by or pending.get("until", 0) <= time.time()):
                raise ConnValueError("This selection changed. Reopen Connections.")
        state = (v.get(STATE_KEY) or {}).get(cid) or {}
        identity_before = (v.get(IDENT_KEY) or {}).get(cid) or {}
        if (int((v.get(GEN_KEY) or {}).get(cid, 0)) != generation_before
                or (started and max(state.get("at") or 0, identity_before.get("at") or 0) > started)):
            raise ConnValueError("This connection changed. Open Connections and try again.")
        if cid == "ghl" and old.get("location_id") == values["location_id"]:
            values = {**{k: old[k] for k in ("calendar_id", "pipeline_id") if old.get(k)}, **values}
        v[cid] = values
        v.setdefault("_oauth", {}).pop(cid, None)
        if oauth: v["_oauth"][cid] = oauth
        v.setdefault(STATE_KEY, {}).pop(cid, None)
        gen = _bump(v, cid)
        now = time.time()
        v.setdefault(IDENT_KEY, {})[cid] = {"provider": provider, "account": str(account or UNKNOWN)[:180],
            "verified": True, "scopes_requested": sorted(set(requested)), "scopes_granted": sorted(set(granted)),
            "at": now, "by": by}
        v.setdefault("_tests", {})[cid] = {"ok": True, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "ts": now, "started_at": now, "gen": gen, "message": "Account access verified.", "health": "working"}
        _save(v)
    db.audit(by, "connection_saved", f"connection:{cid}", f"verified generation {gen}")


def save(cid, values, by, platform=False, bump=True):
    """platform=True only from oauth_connect (the server writing its own references); typed values can never be references.
    bump=False only for a rotated access token on the SAME grant (oauth_connect.fresh): the generation tracks grant changes."""
    if cid in ALIAS: values = _alias_in(cid, values); cid = canon(cid)   # S9: the second GoHighLevel card is the first one
    if cid not in CONN: raise KeyError(cid)
    from . import live_guard as _LG
    if cid in _LG.PROTECTED_CONNECTIONS: _LG.check(_path(), f"connection {cid}"); _LG.check_db(f"connection {cid}")   # Meta config: never from tests against live
    ids = {f["id"] for f in CONN[cid]["fields"]}
    _ghl_location_gate(cid, values, by)
    with writing():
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
        if bump and cur != before:
            _bump(v, cid)
            if cid == "ghl" and any(before.get(k) != cur.get(k) for k in ("private_token", "location_id")):
                v.setdefault("_oauth", {}).pop(cid, None)
                v.setdefault(IDENT_KEY, {}).pop(cid, None)
        v.setdefault(STATE_KEY, {}).pop(cid, None); _save(v)
    db.audit(by, "connection_saved", f"connection:{cid}", f"fields set: {sorted(k for k in cur)}; generation {(v.get(GEN_KEY) or {}).get(cid, 0)}")   # names only, never values
    return status(cid)[0]

def clear(cid, by):
    cid = canon(cid)
    from . import live_guard as _LG
    if cid in _LG.PROTECTED_CONNECTIONS: _LG.check(_path(), f"connection {cid}"); _LG.check_db(f"connection {cid}")   # Meta config: never from tests against live
    with writing():
        v = _load(); had = bool(v.get(cid)) or bool((v.get("_oauth") or {}).get(cid))
        local_only = cid == "airtable" and (v.get("_oauth", {}).get(cid) or {}).get("provider") == "airtable"
        v.pop(cid, None); v.setdefault("_tests", {}).pop(cid, None); v.setdefault("_oauth", {}).pop(cid, None); v.setdefault(IDENT_KEY, {}).pop(cid, None)
        _bump(v, cid)
        if had: v.setdefault(STATE_KEY, {})[cid] = {"state": "revoked", "at": time.time(), "by": by, "reason": "disconnected"}
        _save(v)
    if local_only:
        db.audit(by, "oauth_local_disconnect", "connection:airtable", "revoke not supported by provider · https://airtable.com/developers/web/api/oauth-reference")
    db.audit(by, "connection_cleared", f"connection:{cid}", f"generation {v[GEN_KEY][cid]}")
    return status(cid)[0]

def _health_kind(ok, message="", kind=None, code=None):
    try:
        from . import connector_health as _ch
        return _ch.kind_of(ok, message, kind, code)
    except Exception: return "working" if ok else "needs_setup"

def test(cid, by):
    """Runs the read-only connection test, only when every required field is set. K-4: it answers within TEST_DEADLINE_S, and
    K-3: the message is always a plain sentence (never a bare exception name, never a stored value)."""
    cid = canon(cid)
    if not has(cid): return {"ok": False, "ran": False, "message": needs(cid), "badge": badge(cid)}
    started_gen = generation(cid)
    started_at = time.time()

    def changed():
        return {"ok": False, "ran": False, "message": "The connection changed during this check. Test the current connection again.", "badge": badge(cid)}

    vals = get(cid)
    import concurrent.futures as _cf, contextvars as _cv
    import threading
    expired = threading.Event()

    def read_current():
        # The refresh belongs to the test deadline too. Never try stale values
        # if a failed/revoked refresh hands back an empty credential set.
        from . import oauth_connect as _oc
        current = _oc.fresh(cid, vals)
        if not current or expired.is_set() or generation(cid) != started_gen or not has(cid):
            return None
        ok, msg = CONN[cid]["test"](current)
        return ok, msg, current

    ex = _cf.ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"conn-test-{cid}")
    fut = ex.submit(_cv.copy_context().run, read_current)
    _hk = None   # Phase H: the health state this outcome maps to (working / needs_reconnect / missing_permission / provider_problem / needs_setup)
    try:
        result = fut.result(timeout=TEST_DEADLINE_S)
        if not result:
            return changed()
        ok, _raw, current = result
        msg = plain_test_message(cid, ok, _raw, values=current)
        _hk = _health_kind(ok, f"{_raw or ''} {msg or ''}")
    except _cf.TimeoutError:
        _hk = "provider_problem"
        ok, msg = False, f"No answer from {provider_name(cid)} in {int(TEST_DEADLINE_S)} s. Try the test again; if it keeps happening, {provider_name(cid)} may be down."
    except Exception as e:
        ok, msg = False, plain_test_message(cid, False, None, exc=e, values=vals)
        _hk = _health_kind(False, msg, getattr(e, "kind", None), getattr(e, "code", None))
    finally:
        expired.set()
        ex.shutdown(wait=False)
    with writing():
        v = _load()
        previous = (v.get("_tests") or {}).get(cid) or {}
        if (int((v.get(GEN_KEY) or {}).get(cid) or 0) != started_gen or _flag(cid, v) == "revoked"
                or (previous.get("started_at") or previous.get("ts") or 0) > started_at):
            return changed()
        v.setdefault("_tests", {})[cid] = {
            "ok": bool(ok), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ts": time.time(),
            "started_at": started_at, "message": msg, "health": _hk or ("working" if ok else "needs_setup"),
            "gen": started_gen,
        }
        _save(v)
    db.audit(by, "connection_test", f"connection:{cid}", "ok" if ok else "failed")
    return {"ok": bool(ok), "ran": True, "message": msg, "badge": badge(cid)}

def last_test(cid):
    """The stored result of the last test of this connection at its CURRENT generation, or None."""
    snapshot = getattr(_CARD_READ, "ready", None)
    v = snapshot[2] if snapshot is not None and snapshot[0] == _scope() else _load()
    cid = canon(cid); t = (v.get("_tests") or {}).get(cid)
    if not t or int(t.get("gen") or 0) != int((v.get(GEN_KEY) or {}).get(cid) or 0): return None
    return dict(t)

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
    if cid == "social_meta": v.pop("_pending_social_page", None)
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
    with writing():
        v = _load(); flags = v.setdefault(STATE_KEY, {})
        if state is None: flags.pop(cid, None)
        else: flags[cid] = {"state": state, "at": time.time(), "by": by, "reason": str(reason)[:200]}
        _save(v)
    db.audit(by, "connection_state", f"connection:{cid}", state or "cleared")
def set_identity(cid, provider, account, verified, scopes_requested=(), scopes_granted=(), by="oauth"):
    """Record who the grant belongs to. `verified` is True only when a separate authenticated readback answered; a token
    exchange alone never counts (a fake exchange must not look like a connected account)."""
    cid = canon(cid)
    with writing():
        v = _load()
        v.setdefault(IDENT_KEY, {})[cid] = {"provider": provider, "account": (str(account).strip() if account else "") or UNKNOWN, "verified": bool(verified),
                                           "scopes_requested": sorted({str(x) for x in scopes_requested or ()}), "scopes_granted": sorted({str(x) for x in scopes_granted or ()}),
                                           "at": time.time(), "by": by}
        _save(v)
    db.audit(by, "connection_identity", f"connection:{cid}", "verified" if verified else "unverified")
def identity(cid): return dict((_load().get(IDENT_KEY) or {}).get(canon(cid)) or {})

def add_notice(cid, kind, text, by="system"):
    """Owner notification about a grant (e.g. revoked by the provider). Stored in the vault (per tenant), bounded, no values."""
    with writing():
        v = _load(); ns = v.setdefault(NOTICE_KEY, [])
        ns.append({"cid": cid, "kind": kind, "text": str(text)[:300], "at": time.time(), "by": by, "read": False})
        del ns[:-50]; _save(v)
    db.audit(by, "connection_notice", f"connection:{cid}", kind)
def notices(cid=None, unread_only=False):
    return [dict(n) for n in (_load().get(NOTICE_KEY) or []) if (not cid or n.get("cid") == cid) and (not unread_only or not n.get("read"))]
def mark_notices_read(by):
    with writing():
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
