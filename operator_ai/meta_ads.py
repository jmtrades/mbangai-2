"""Run ads in the workspace's Meta account: connect, plan, approve, launch, monitor, pause, scale.

Safety model (enforced here, not in the UI):
- Two modes. PRACTICE (default): a simulated Meta account inside the app (meta_graph.PracticeGraph), no network, no money.
  LIVE: only when this tenant has a token, a selected ad account, the owner switch live_meta_enabled ON and the account on
  the allowlist (live.meta.gates). Every card says which mode it is.
- Anything that can spend (launch, resume, raising a budget) is an *action* that waits for the workspace owner's one-tap
  approval, with the spend summary (daily budget, max total, end date) on the card and in the approval queue.
- Pausing is an approval card like every other change to the ad account (request_pause -> execute_pause).
- Standing spend cap (meta_auto_cap) is LOCKED off for launch (AUTO_LOCKED); pausing and raises are approval cards. Historically: with it on, the daily check pauses losers and scales winners by
  at most 20% a day on its own, as long as the account's total daily budget stays at or under the cap.
- Every object is created PAUSED first, then switched ACTIVE only after the whole structure exists; a failure part-way
  deletes what was created. Ads always end on a date, so the most a launch can spend is fixed up front.
Method (MBang's knowledge base): ABO "Thunder Dome" (one ad per ad set, budget on the ad set, CBO off), give an ad set at least
one target cost-per-result of spend before judging it, never switch off something profitable, CTR under 2% means rotate the
creative within 72h, scale by at most 20% a day."""
from __future__ import annotations
from . import plurals as _pl
import contextvars, datetime as dt, json, os, re, secrets, threading, time, urllib.parse
from . import db, settings
from .meta_graph import Graph, MetaError, practice_graph, practice_account_id, PRACTICE_PAGE, PRACTICE_PIXEL, minor, major, money, VERSION
from . import meta_graph
from . import spend_guard as SG
from . import ad_strategies as AS

SCOPES = ["ads_management", "ads_read", "business_management", "pages_show_list", "pages_read_engagement", "pages_manage_ads",
          "pages_manage_posts", "pages_messaging", "instagram_basic", "instagram_content_publish", "instagram_manage_messages"]   # last five: Instagram + Facebook posting and inbox (social_meta)
# Fix 13 Nov (billing P1 item 3): a FIRST connect asks for read-only permissions. The write set above is requested only when the
# member starts an approved action that needs it (access=write). OPERATOR_META_LOGIN_CONFIG_ID_READ (a read-only Login for Business
# configuration) is used for the first connect when set; with only the full config id, Meta decides the permissions from that config.
READ_SCOPES = ["ads_read", "pages_show_list", "pages_read_engagement", "instagram_basic", "read_insights"]
# connectors-live (2 Dec): the Instagram + Facebook Page card's Connect (access=social) asks for the read set plus Page posting + inbox,
# never ad spend (ads_management / pages_manage_ads stay behind access=write). A Page login never replaces the Meta Ads grant.
SOCIAL_SCOPES = READ_SCOPES + ["pages_manage_posts", "pages_messaging", "instagram_content_publish", "instagram_manage_messages"]
SYNC = False                     # tests: run approved launches inline
MAX_SCALE = 0.20
APPROVAL_TTL = 2 * 3600   # hardening2: a spend card lasts 2 hours (spend_guard.REQUEST_TTL), then ask again
KB = {"judge": "sop:thunderdome (let an ad set spend at least your cost per result before pulling the plug)",
      "keep": "sop:if_this_then_that (never turn off something that is profitable)",
      "ctr": "sop:if_this_then_that (good CTR is over 2%; under 2%, rotate new creatives every 72 hours)",
      "scale": "sop:if_this_then_that (scaling over 10-30% a day spikes CPA; scale 10-20% a day)",
      "abo": "sop:thunderdome (ABO: budget on the ad set, CBO and Advantage+ campaign budget off, one ad per ad set)"}

def kb_text(v):
    """'sop:name (rule)' -> 'rule' for people; the raw id stays in the audit log."""
    m = re.match(r"sop:\w+ \((.*)\)$", v or ""); return m.group(1) if m else (v or "")

SCHEMA = ["""CREATE TABLE IF NOT EXISTS meta_actions(id TEXT PRIMARY KEY, kind TEXT, status TEXT, mode TEXT, account TEXT, spec TEXT, summary TEXT,
             created REAL, by TEXT, thread_id INTEGER, decided REAL, decided_by TEXT, progress TEXT, result TEXT, error TEXT, qid INTEGER, auto INTEGER DEFAULT 0)""",
          """CREATE TABLE IF NOT EXISTS meta_campaigns(id INTEGER PRIMARY KEY, mode TEXT, account TEXT, campaign_id TEXT, name TEXT, objective TEXT,
             currency TEXT, objects TEXT, status TEXT, created REAL, launched REAL, ends REAL, action_id TEXT)""",
          "CREATE TABLE IF NOT EXISTS meta_budget_log(id INTEGER PRIMARY KEY, ts REAL, mode TEXT, adset_id TEXT, old INTEGER, new INTEGER, by TEXT, reason TEXT)",
          "CREATE TABLE IF NOT EXISTS meta_oauth(state TEXT PRIMARY KEY, by TEXT, redirect TEXT, created REAL)",
          """CREATE TABLE IF NOT EXISTS meta_campaign_strategy(campaign_id TEXT PRIMARY KEY, mode TEXT, strategy TEXT, stage TEXT, policy TEXT,
             manifest_fp TEXT, created REAL)"""]
def init():
    meta_graph.init()
    for s in SCHEMA: db.x(s)

def _conn():
    from . import connections
    try: return connections.get("meta_ads")
    except Exception: return {}

def _tenant():
    from . import tenancy
    return str((tenancy.current() or {}).get("id") or "owner")

# ------------------------------------------------------------------ mode + status
def live_gates():
    from .live import meta
    c = _conn(); g = meta.gates(c.get("ad_account_id"))
    reasons = list(g["reasons"])
    if not c.get("ad_account_id"): reasons.append("no ad account selected")
    if not c.get("page_id"): reasons.append("no Facebook Page selected")
    return {"ok": not reasons, "reasons": reasons}

def mode(): return "live" if live_gates()["ok"] else "practice"

def graph(force_mode=None):
    m = force_mode or mode()
    if m == "practice": return practice_graph()
    c = _conn()
    acct = c.get("ad_account_id")
    g = Graph(c["access_token"], c.get("app_secret"), account=acct, mode="live", tenant=_tenant())
    g.currency = settings.get("meta_currency", "GBP") or "GBP"
    return g

def page_pixel(m=None):
    m = m or mode()
    if m == "practice": return PRACTICE_PAGE["id"], PRACTICE_PIXEL["id"]
    c = _conn(); return c.get("page_id"), c.get("pixel_id")

def app_config():
    from .oauth_connect import env   # process env first, then the server secrets file
    i, s = env("OPERATOR_META_APP_ID"), env("OPERATOR_META_APP_SECRET")
    return {"app_id": i, "has_secret": bool(s), "config_id": env("OPERATOR_META_LOGIN_CONFIG_ID"),
            "config_id_read": env("OPERATOR_META_LOGIN_CONFIG_ID_READ"), "ready": bool(i and s)}

def _member_ws():
    """L-07: a member workspace gets plain words, never env names."""
    try:
        from . import tenancy
        return tenancy.is_client()
    except Exception: return False

def status():
    init(); c = _conn(); a = app_config(); g = live_gates()
    cap = auto_cap()
    return {"mode": mode(), "auto_locked": AUTO_LOCKED, "graph_version": VERSION, "oauth_ready": a["ready"], "login_for_business": bool(a["config_id"]),
            "connected": bool(c.get("access_token")), "token_source": c.get("token_source") or ("manual" if c.get("access_token") else None),
            "ad_account_id": c.get("ad_account_id"), "ad_account_name": settings.get("meta_account_name", None), "page_id": c.get("page_id"),
            "page_name": settings.get("meta_page_name", None), "pixel_id": c.get("pixel_id"), "pixel_name": settings.get("meta_pixel_name", None),
            "live_enabled": settings.get("live_meta_enabled", False) is True, "live_blockers": g["reasons"], "auto_cap": cap,
            "currency": settings.get("meta_currency", "GBP"), "target_cpr": target_cpr(),
            "setup_needed": [] if a["ready"] else ["Meta sign-in isn't set up on this platform yet."] if _member_ws() else ["OPERATOR_META_APP_ID", "OPERATOR_META_APP_SECRET"] + ([] if a["config_id"] else ["OPERATOR_META_LOGIN_CONFIG_ID (optional, Facebook Login for Business)"]),
            "practice": mode() != "live", "practice_label": "Practice account (no real spend, sample numbers)"}

def target_cpr():
    v = settings.get("meta_target_cpr", None)
    try: return float(v) if v else 30.0
    except (TypeError, ValueError): return 30.0

# ------------------------------------------------------------------ connect
class SetupNeeded(Exception): pass

def oauth_start(redirect_uri, by, write=False, social=False):
    a = app_config()
    if not a["ready"]: raise SetupNeeded("Meta app id/secret are not set on the server")
    init(); st = secrets.token_urlsafe(24)
    if social:
        from . import connections
        st = f"page.{connections.generation('social_meta')}.{st}"
    db.x("DELETE FROM meta_oauth WHERE created<?", (time.time() - 900,))
    db.x("INSERT INTO meta_oauth(state,by,redirect,created) VALUES(?,?,?,?)", (st, by, redirect_uri, time.time()))
    p = {"client_id": a["app_id"], "redirect_uri": redirect_uri, "state": st, "response_type": "code"}
    scopes = SOCIAL_SCOPES if social else SCOPES if write else READ_SCOPES
    # A Business Login configuration overrides scopes. Never use the ad-spend
    # configuration to connect an inbox.
    cfg = (os.environ.get("OPERATOR_META_LOGIN_CONFIG_ID_SOCIAL", "") if social
           else a["config_id"] if write else a.get("config_id_read") or a["config_id"])
    if cfg: p["config_id"] = cfg
    else: p["scope"] = ",".join(scopes)
    db.audit(by, "meta_oauth_started", "meta", ("write" if write else "social" if social else "read-only") + ": " + ("Facebook Login for Business" if cfg else "scopes: " + ",".join(scopes)))
    return f"https://www.facebook.com/{VERSION}/dialog/oauth?" + urllib.parse.urlencode(p)

def oauth_callback(code, state, by, transport=None):
    init()
    row = db.q("SELECT * FROM meta_oauth WHERE state=?", (state or "",), one=True)
    if not row or time.time() - row["created"] > 900: raise MetaError("That Meta sign-in link expired or was already used.", fix="Start Connect Meta again.", kind="auth")
    if row["by"] != by: raise MetaError("This Meta sign-in was started by a different user.", fix="Start Connect Meta again from your own login.", kind="auth")
    if not db.xn("DELETE FROM meta_oauth WHERE state=? AND by=?", (state, by)):
        raise MetaError("That Meta sign-in has already been used.", fix="Start Connect Meta again.", kind="auth")
    if not code: raise MetaError("Meta didn't return an authorisation code (sign-in cancelled?).", fix="Start Connect Meta again.", kind="auth")
    from .oauth_connect import env
    sec = env("OPERATOR_META_APP_SECRET"); app = env("OPERATOR_META_APP_ID")
    g = Graph("app", None, mode="oauth", transport=transport, tenant=_tenant())
    g._auth = lambda: {}
    short = g.request("GET", "oauth/access_token", op="oauth_exchange", params={"client_id": app, "client_secret": sec, "redirect_uri": row["redirect"], "code": code})
    long = g.request("GET", "oauth/access_token", op="oauth_long_lived", params={"grant_type": "fb_exchange_token", "client_id": app, "client_secret": sec, "fb_exchange_token": short.get("access_token", "")})
    tok = long.get("access_token") or short.get("access_token")
    if not tok: raise MetaError("Meta didn't return a token.", fix="Start Connect Meta again.", kind="auth")
    if state.startswith("page."):
        from . import social_connect
        graph = Graph(tok, sec, mode="connect", transport=transport, tenant=_tenant())
        return social_connect.stage(graph, by, row["created"], int(state.split(".")[1]))
    return _store_token(tok, sec, "oauth", by, transport)

def save_token(token, app_secret, by, transport=None):
    token = (token or "").strip(); app_secret = (app_secret or "").strip() or os.environ.get("OPERATOR_META_APP_SECRET", "")
    if len(token) < 20: raise MetaError("That doesn't look like a Meta access token.", fix="Paste the full system-user token from Business Settings.", kind="auth")
    if not app_secret: raise MetaError("The app secret is needed too (it signs every call with appsecret_proof).", fix="Paste the secret of the Meta app the token belongs to.", kind="auth")
    return _store_token(token, app_secret, "manual", by, transport)

def _store_token(tok, sec, source, by, transport):
    from . import connections
    me = Graph(tok, sec, mode="connect", transport=transport, tenant=_tenant()).me()        # validates the token before saving it
    from .oauth_connect import env as _env
    plat = bool(sec) and sec == _env("OPERATOR_META_APP_SECRET")   # the server's own app secret stays out of the workspace vault
    connections.save("meta_ads", {"access_token": tok, "app_secret": connections.platform_ref("OPERATOR_META_APP_SECRET") if plat else sec,
                                  "token_source": source}, by, platform=plat)
    db.audit(by, "meta_connected", "meta", f"{source} token for Meta user {me.get('id')}")
    if me.get("id"): settings.put("meta_user_id", str(me["id"]), by)   # app-scoped id: lets Meta's data-deletion callback find this workspace
    from . import test_accounts as TA
    if source == "oauth" and TA.in_scope():  # preserve initial sandbox setup only
        try:
            pages = Graph(tok, sec, mode="connect", transport=transport, tenant=_tenant()).request("GET", "me/accounts", op="pages",
                       params={"fields": "id,name,access_token,instagram_business_account"}).get("data") or []
            from . import test_accounts as TA
            if TA.in_scope():   # WIRING 2026-11-23: the owner / test workspace lands on the test Page and the sandbox ad account only
                want = TA.meta_page()
                pg = next((p for p in pages if p.get("access_token") and want and str(p.get("id")) == want), None)
                sb = TA.meta_ad_account()
                if sb and not (connections.get("meta_ads", "ad_account_id") or ""):
                    connections.save("meta_ads", {"ad_account_id": sb, "page_id": pg["id"] if pg else ""}, by)
                    db.audit(by, "meta_sandbox_selected", sb, "sandbox ad account + test Page (owner / test workspace)")
            else:
                pg = None
            if pg and "social_meta" in connections.CONN and not connections.get("social_meta", "page_id"):
                connections.save("social_meta", {"page_access_token": pg["access_token"], "page_id": pg["id"],
                                                 "ig_user_id": (pg.get("instagram_business_account") or {}).get("id", "")}, by)
                db.audit(by, "social_meta_connected", "meta", f"page {pg['id']} via Meta login")
        except Exception as e: db.audit(by, "social_meta_connect_skipped", "meta", type(e).__name__)
    return {"ok": True, "user": me.get("name"), "source": source}

def assets(transport=None):
    c = _conn()
    if not c.get("access_token"):
        g = practice_graph(); acc = g.ad_accounts(); return {"mode": "practice", "accounts": acc, "pages": g.pages(), "pixels": {a["id"]: g.pixels(a["id"]) for a in acc}}
    g = Graph(c["access_token"], c.get("app_secret"), mode="connect", transport=transport, tenant=_tenant())
    acc = g.ad_accounts()
    px = {}
    for a in acc[:25]:
        try: px[a["id"]] = g.pixels(a["id"])
        except MetaError: px[a["id"]] = []
    from . import test_accounts as TA
    return {"mode": "connect", "accounts": [{**a, "usable": a.get("account_status") == 1 and not TA.is_protected_meta(a.get("id")),
                                             **({"read_only": True, "note": TA.PROTECTED_META_MSG} if TA.is_protected_meta(a.get("id")) else {}),
                                             **({"sandbox": True} if a.get("id") == TA.meta_ad_account() and TA.in_scope() else {})} for a in acc],
            "pages": g.pages(), "pixels": px}

def select(account_id, page_id, pixel_id, by, names=None, currency=None):
    from . import connections
    if not re.fullmatch(r"act_\d+", account_id or ""): raise ValueError("ad account id must look like act_123")
    connections.save("meta_ads", {"ad_account_id": account_id, "page_id": page_id or "", "pixel_id": pixel_id or ""}, by)
    from . import test_accounts as TA
    al = list(settings.get("meta_allowlist", []) or [])
    if TA.is_protected_meta(account_id):   # WIRING 2026-11-23: Ramsey Ads can be read, never allowlisted for a write
        db.audit(by, "meta_protected_account_selected", account_id, "read-only: not added to the allowlist")
    elif account_id not in al: settings.put("meta_allowlist", al + [account_id], by)
    n = names or {}
    for k in ("account", "page", "pixel"): settings.put(f"meta_{k}_name", n.get(k), by)
    if currency: settings.put("meta_currency", currency, by)
    db.audit(by, "meta_assets_selected", account_id, f"page {page_id or '-'} pixel {pixel_id or '-'}")
    return status()

def set_live(on, by):
    settings.put("live_meta_enabled", bool(on), by); return status()

AUTO_LOCKED = True   # launch rule: anything touching ad spend waits for the owner's tap, so the standing cap stays off

def auto_cap():
    return 0.0 if AUTO_LOCKED else float(settings.get("meta_auto_cap", 0) or 0)

def set_auto_cap(amount, by):
    v = max(0.0, float(amount or 0))
    if v and AUTO_LOCKED:
        raise PermissionError("Auto-optimise is locked: pausing and every budget change on your ad account wait for your tap.")
    settings.put("meta_auto_cap", v, by)
    db.audit(by, "meta_auto_cap", "meta", f"standing daily cap {v}" if v else "auto-optimise OFF"); return status()

def disconnect(by):
    """Revoke the app's grant at Meta first (DELETE /me/permissions, best effort, one attempt), then wipe the vault entry
    whatever Meta says: a dead or already-revoked token must never block a disconnect."""
    from . import connections
    c = _conn(); revoked = False
    if c.get("access_token"):
        try:
            g = Graph(c["access_token"], c.get("app_secret"), mode="live", tenant=_tenant(), attempts=1)
            revoked = bool((g.request("DELETE", "me/permissions", op="revoke_permissions", write=True) or {}).get("success"))
        except Exception: revoked = False
    db.audit(by, "meta_revoked" if revoked else "meta_revoke_skipped", "meta", "permissions revoked at Meta" if revoked else "Meta did not confirm revoke; local token wiped")
    connections.clear("meta_ads", by); settings.put("live_meta_enabled", False, by); return status()

# ------------------------------------------------------------------ plan (no calls)
CTA = [(r"\bapply\b", "APPLY_NOW"), (r"\bbook\b", "BOOK_NOW"), (r"\b(sign ?up|join|register)\b", "SIGN_UP"), (r"\bdownload\b", "DOWNLOAD"),
       (r"\b(watch)\b", "WATCH_MORE"), (r"\b(contact|message)\b", "CONTACT_US")]
COUNTRIES = {"uk": "GB", "united kingdom": "GB", "britain": "GB", "england": "GB", "us": "US", "usa": "US", "america": "US", "united states": "US",
             "canada": "CA", "australia": "AU", "ireland": "IE", "new zealand": "NZ", "germany": "DE", "france": "FR", "spain": "ES", "netherlands": "NL"}

def parse_request(text):
    t = text or ""; out = {}
    m = re.search(r"(?:£|\$|€|\b(?:gbp|usd|eur)\s*)\s?(\d{1,6}(?:\.\d{1,2})?)\s*(?:/|a|per|each)?\s*(day|daily|d\b)", t, re.I) or \
        re.search(r"(\d{1,6}(?:\.\d{1,2})?)\s*(?:pounds|quid|dollars|euros|gbp|usd|eur)\s*(?:/|a|per)\s*day", t, re.I)
    if m: out["daily"] = float(m.group(1))
    m = re.search(r"\bfor\s+(\d{1,2})\s*(day|week)s?\b", t, re.I)
    if m: out["days"] = int(m.group(1)) * (7 if m.group(2).lower() == "week" else 1)
    m = re.search(r"\bages?\s*(\d{2})\s*(?:-|to|–)\s*(\d{2})", t, re.I)
    if m: out["age"] = (max(18, int(m.group(1))), min(65, int(m.group(2))))
    cs = []
    for k, v in COUNTRIES.items():
        if re.search(rf"\b(?:in|to|across|target(?:ing)?)\s+(?:the\s+)?{k}\b", t, re.I) and v not in cs: cs.append(v)
    if cs: out["countries"] = cs
    if re.search(r"\binstagram only\b|\bonly (?:on )?instagram\b", t, re.I): out["placements"] = ["instagram"]
    elif re.search(r"\bfacebook only\b|\bonly (?:on )?facebook\b", t, re.I): out["placements"] = ["facebook"]
    m = re.search(r"https?://[^\s)>\]]+", t)
    if m: out["link"] = m.group(0).rstrip(".,")
    st = start_date(t)
    if st: out["start"] = st
    return out

_DOW = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
def start_date(t, today=None):
    """t945: 'start on Monday' / 'starting 12 Dec' / 'from tomorrow' / 'schedule it for 2026-12-14' -> ISO date (future only, <= 60 days)."""
    today = today or dt.date.today(); t = (t or "").lower(); d = None
    if not re.search(r"\b(?:start|starting|from|schedule|scheduled|begin|go live|live)\b", t): return None
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", t)
    if m:
        try: d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError: d = None
    if not d and re.search(r"\btomorrow\b", t): d = today + dt.timedelta(days=1)
    if not d:
        m = re.search(r"\b(?:on|from|for|starting|start)\s+(?:next\s+)?(" + "|".join(_DOW) + r")\b", t)
        if m: d = today + dt.timedelta(days=(_DOW.index(m.group(1)) - today.weekday() - 1) % 7 + 1)
    if not d:
        m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(_MON) + r")[a-z]*\b|\b(" + "|".join(_MON) + r")[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", t)
        if m:
            day = int(m.group(1) or m.group(4)); mon = _MON.index((m.group(2) or m.group(3))[:3]) + 1
            try:
                d = dt.date(today.year, mon, day)
                if d < today: d = dt.date(today.year + 1, mon, day)
            except ValueError: d = None
    if not d or d <= today or (d - today).days > 60: return None
    return d.isoformat()

def _currency(m):
    if m == "practice": return "GBP"
    return settings.get("meta_currency", "GBP") or "GBP"

def _sites():
    from . import sites; return sites

def build_spec(user, text, creatives, profile=None):
    """creatives: [{kind:image|video, path, thumb?, headline, text, cta, preview_url, job}] -> a full launch spec. Makes no calls."""
    p = (profile or {}); r = parse_request(text); m = mode(); cur = _currency(m)
    page, pixel = page_pixel(m)
    daily = r.get("daily") or float(settings.get("meta_default_daily", 20) or 20)
    days = r.get("days") or 7
    cr = [c for c in creatives if c.get("path")][:6]
    n = max(1, len(cr))
    while n > 1 and daily / n < 5: n -= 1        # keep each ad set at >= 5/day so it can actually learn
    cr = cr[:n]
    per = round(daily / n, 2)
    link = r.get("link") or p.get("website") or _sites().landing_url(user) or ""
    if m == "practice" and not link: link = "https://example.com/your-landing-page"
    biz = (p.get("business_name") or "My business")[:40]
    lead = bool(pixel)
    spec = {"mode": m, "currency": cur, "daily_total": round(per * n, 2), "per_adset": per, "days": days, "link": link,
            "countries": r.get("countries") or ["GB"], "age": list(r.get("age") or (25, 65)), "placements": r.get("placements") or "advantage",
            "advantage_audience": True, "page_id": page, "pixel_id": pixel,
            "objective": "OUTCOME_LEADS" if lead else "OUTCOME_TRAFFIC", "optimization_goal": "OFFSITE_CONVERSIONS" if lead else "LANDING_PAGE_VIEWS",
            "event": "LEAD" if lead else None, "result_label": "leads" if lead else "landing page views",
            "start_date": r.get("start"),
            "name": f"AI Launch · {biz} · {time.strftime('%d %b %Y')}", "structure": "ABO Thunder Dome: one ad per ad set, budget on each ad set, CBO off",
            "strategy": "generic", "buying": "ABO",   # generic lead launcher: NOT a named-strategy proof (no exclusions, no stage/frequency policy); see spec_from_manifest
            "creatives": [{"kind": c.get("kind", "image"), "path": c["path"], "thumb": c.get("thumb"), "headline": AS.clip_words(c.get("headline") or biz),
                           "text": (c.get("text") or "")[:600], "cta": c.get("cta") or "LEARN_MORE", "preview_url": c.get("preview_url"), "job": c.get("job")} for c in cr]}
    spec["problems"] = problems(spec)
    return spec

def cta_type(words):
    for rx, t in CTA:
        if re.search(rx, words or "", re.I): return t
    return "LEARN_MORE"

def problems(spec):
    out = []
    if not spec["creatives"]: out.append("No finished ad creative to run yet. Say 'make me an ad' first, or 'make me ads and run them'.")
    if not spec.get("link") or not re.match(r"https://", spec["link"]): out.append("Needs your landing page link (https://...). Say 'run them to https://yoursite.com'.")
    if not spec.get("page_id"): out.append("No Facebook Page selected in Connect Meta.")
    if spec["per_adset"] < 1: out.append("Budget is below Meta's minimum (about 1 a day per ad set).")
    if spec["days"] > 60: out.append("Keep the first run to 60 days or less.")
    return out

def summary(spec):
    cur = spec["currency"]; start = dt.date.fromisoformat(spec["start_date"]) if spec.get("start_date") else dt.date.today(); end = start + dt.timedelta(days=spec["days"])
    return {"daily": spec["daily_total"], "daily_txt": money(spec["daily_total"], cur) + "/day", "days": spec["days"], "end_date": end.isoformat(),
            "end_txt": end.strftime("%a %d %b %Y"), "max_total": round(spec["daily_total"] * spec["days"], 2),
            "max_total_txt": money(round(spec["daily_total"] * spec["days"], 2), cur), "adsets": len(spec["creatives"]), "per_adset_txt": money(spec["per_adset"], cur) + "/day",
            "mode": spec["mode"], "currency": cur, **({"start_txt": start.strftime("%a %d %b %Y")} if spec.get("start_date") else {})}

def spec_from_manifest(manifest, account_state, member, stage_key=None, user=None):
    """Launch spec built from a named-strategy manifest (ad_strategies). validate() must be OK, else ad_strategies.Blocked is raised:
    a blocked manifest never becomes a weakened generic launch. One stage per launch (ABO stages: one creative per ad set, budget split;
    CBO: budget on the campaign). The spec carries the stage's targeting (includes, suppressions, own-video 3s exclusions when the
    audience already exists), its frequency policy and the reviewed special_ad_categories. If any exclusion audience does not exist yet,
    the launch is staged PAUSED (activate=False): the SOP's publish-first step is an explicit STOP, never skipped."""
    m = manifest; acc = account_state or {}
    v = AS.validate(m, member, acc)
    if v["status"] == "BLOCKED": raise AS.Blocked(v["reasons"], v["warnings"])
    st = m.stage(stage_key) if stage_key else sorted(m.stages, key=lambda s: s.order)[0]
    if st is None: raise AS.Blocked([f"stage {stage_key!r} not in manifest"])
    mo = mode(); cur = _currency(mo)
    from . import money as MN
    n = max(1, len(st.creatives))
    allocs = m.allocation(st) if st.buying == "ABO" else []
    # one per-ad-set figure for the launcher: the smallest exact share, so n x per never exceeds the approved stage budget
    per = float(min(allocs)) if allocs else MN.num(MN.q(MN.D(st.daily_budget or 0) / n, m.currency))
    crs = []
    for ref in st.creatives:
        c = m.creative(ref); ex = next((e for e in st.exclusions if e.creative_ref == ref), None)
        crs.append({"kind": c.kind, "path": c.path, "thumb": c.thumb, "headline": AS.clip_words(c.headline or ""), "text": (c.text or "")[:600], "cta": c.cta or "NO_BUTTON",
                    "post_id": c.post_id, "ref": c.ref, "exclusion": ({"audience_id": ex.audience_id, "video_ref": ex.video_ref, "event": ex.event, "identities": list(ex.identities),
                                                                       "binding": ex.key()} if ex else None)})
    t0 = AS._targeting(m, st, acc, None)
    pending = [c["ref"] for c in crs if c["exclusion"] and not c["exclusion"]["audience_id"]]
    spec = {"mode": mo, "currency": cur, "daily_total": MN.num(MN.q(MN.D(per) * n, m.currency)) if st.buying == "ABO" else MN.num(MN.q(st.daily_budget or 0, m.currency)), "per_adset": per,
            "allocation_exact": [str(a) for a in allocs], "days": int(m.days),
            "link": m.link, "countries": list(m.countries), "age": list(m.age), "placements": m.placements, "advantage_audience": bool(st.audience.get("expansion")),
            "page_id": m.page_id, "pixel_id": m.pixel_id, "objective": st.objective, "optimization_goal": st.optimization_goal, "event": st.event,
            "result_label": {"OFFSITE_CONVERSIONS": (st.event or "lead").lower() + "s", "THRUPLAY": "thruplays", "LANDING_PAGE_VIEWS": "landing page views"}.get(st.optimization_goal, "results"),
            "name": f"{m.strategy.title()} · {st.label} · {(member or {}).get('business_name') or m.member_id}"[:80],
            "structure": f"{m.strategy}: {st.buying}, one creative per ad set, stage {st.key}", "strategy": m.strategy, "stage": st.key, "buying": st.buying,
            "bid_strategy": m.bidding, "special_ad_categories": list(m.special_ad_categories), "frequency_policy": st.frequency.to_dict() if st.frequency else None,
            "custom_audiences": t0.get("custom_audiences"), "excluded_custom_audiences": t0.get("excluded_custom_audiences"), "lookalike_sources": t0.get("lookalike_sources"),
            "manifest_fp": m.fingerprint(), "tenant": m.tenant, "account_id": m.account_id, "creatives": crs,
            "activate": not pending, "staged_reason": ("" if not pending else f"3s-view exclusion audiences for {', '.join(pending)} do not exist yet: publish first, create them, attach, then approve activation (STOP for Builder)"),
            "warnings": v["warnings"]}
    spec["problems"] = problems(spec)
    return spec

# ------------------------------------------------------------------ actions (approval)
_AL = threading.Lock()
def _aid(): return "ma_" + secrets.token_hex(5)

def _risk(kind, spec, summ):
    """What a Meta action can do to spend, for the guard's caps and preview (amounts in the account currency, per day)."""
    if kind == "delete_test_objects":
        return {"risk": "reduce", "before": {"objects": spec.get("object_ids")}, "after": {"status": "DELETED"}, "text": summ.get("change_txt", "")}
    if kind == "launch":
        d = float(spec.get("daily_total") or 0)
        return {"risk": "spend", "amount_after": d, "delta": d, "pct": None, "before": {"daily": 0}, "after": {"daily": d, "days": spec.get("days")},
                "text": f"Launch at {summ.get('daily_txt')} for {summ.get('days')} days (most it can spend {summ.get('max_total_txt')})"}
    if kind == "scale":
        items = spec.get("items") or []
        new = sum(float(i.get("new") or 0) for i in items); old = sum(float(i.get("old") or 0) for i in items)
        pct = max([(float(i["new_minor"]) / float(i["old_minor"]) - 1) * 100 for i in items if i.get("old_minor")] or [None]) if items else None
        if not items or any(not i.get("old_minor") for i in items): return {"risk": "spend", "amount_after": None, "delta": None, "pct": None}
        return {"risk": "spend", "amount_after": round(new, 2), "delta": round(new - old, 2), "pct": round(pct, 2) if pct is not None else None,
                "before": {i["adset_id"]: i.get("old") for i in items}, "after": {i["adset_id"]: i.get("new") for i in items}, "text": summ.get("change_txt", "")}
    if kind == "pause":
        return {"risk": "reduce", "before": {"status": "ACTIVE"}, "after": {"status": "PAUSED", "adsets": spec.get("adset_ids")}, "text": summ.get("change_txt", "")}
    if kind == "resume" and spec.get("daily") is not None:   # t945: turning ad sets back on commits their known daily budgets again
        d = round(float(spec.get("daily") or 0), 2)
        return {"risk": "spend", "amount_after": d, "delta": d, "pct": None, "before": {"status": "PAUSED"}, "after": {"status": "ACTIVE", "daily": d},
                "text": summ.get("change_txt", "")}
    return {"risk": "spend", "amount_after": None, "delta": None, "pct": None}   # anything new: amount unknown -> the guard refuses

def _fp(r):
    return SG.fingerprint("meta", r["kind"], json.loads(r["spec"] or "{}"), r["account"], r["mode"])

def propose(kind, spec, summ, user, thread_id=None, by_rule=False):
    init()
    aid = _aid(); m = spec.get("mode") or mode()
    acct = practice_account_id() if m == "practice" else _conn().get("ad_account_id")
    who = user.get("username") or user.get("email") or "owner"
    spec = json.loads(json.dumps(spec))   # exactly what is stored is what the approval fingerprint covers
    from . import ad_policy as AP   # one classification for every ad write (pause/resume/spend = exact owner tap; unknown = blocked)
    pol = AP.classify(kind, spec, system="meta", account=acct or "", sandbox=(m == "practice"), by=who, ref=f"meta:{aid}")
    summ = {**summ, "ad_policy": pol["class"]}
    if pol["class"] == "protected" or (pol["allowed"] and pol["needs_tap"] and kind not in ("launch", "scale", "pause", "resume", "delete_test_objects")):
        err = {"kind": "ad_policy", "message": pol["reason"] if pol["class"] == "protected" else "That Meta change isn't supported here, so nothing was queued."}
        db.x("INSERT INTO meta_actions(id,kind,status,mode,account,spec,summary,created,by,thread_id,progress,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
             (aid, kind, "failed", m, acct, json.dumps(spec), json.dumps(summ), time.time(), who, thread_id, "[]", json.dumps(err)))
        db.audit("meta_ads", "meta_action_refused_policy", aid, f"{kind} {pol['class']}")
        return public(aid)
    try:
        summ = {**summ, "safety": SG.register("meta", aid, kind, spec, account=acct, mode=m, by=who, currency=spec.get("currency") or summ.get("currency") or "", **_risk(kind, spec, summ))}
    except SG.Blocked as e:   # frozen / over a cap / unknown amount: nothing is queued, the member is told why
        db.x("INSERT INTO meta_actions(id,kind,status,mode,account,spec,summary,created,by,thread_id,progress,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
             (aid, kind, "failed", m, acct, json.dumps(spec), json.dumps(summ), time.time(), who, thread_id, "[]", json.dumps(e.public())))
        db.audit("meta_ads", "meta_action_blocked", aid, f"{kind} {m} {e.kind}")
        return public(aid)
    db.x("INSERT INTO meta_actions(id,kind,status,mode,account,spec,summary,created,by,thread_id,progress) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
         (aid, kind, "awaiting", m, acct, json.dumps(spec), json.dumps(summ), time.time(), who, thread_id, "[]"))
    title = {"launch": f"Launch Meta ads at {summ.get('daily_txt')} for {summ.get('days')} days", "scale": f"{'Lower' if summ.get('direction') == 'down' else 'Raise'} Meta ad budget: {summ.get('change_txt', '')}",
             "resume": "Resume paused Meta ads",
             "pause": f"Pause Meta ad sets: {summ.get('change_txt', '')}",
             "delete_test_objects": f"Delete Meta test objects: {summ.get('change_txt', '')}"}.get(kind, kind)
    body = "\n".join(f"{k}: {v}" for k, v in [("Mode", "PRACTICE (simulated, no money)" if m == "practice" else "LIVE Meta ad account"),
                                                ("Daily budget", summ.get("daily_txt")), ("Most it can spend", summ.get("max_total_txt")),
                                                ("Starts", summ.get("start_txt")), ("Ends", summ.get("end_txt")), ("Change", summ.get("change_txt"))] if v)
    try:
        qid = db.enqueue(None, "meta_ads", f"meta-{kind}", "meta", acct or "", title, body, {"meta_action": aid, "prospect_facing": False}, demo=(m == "practice"))
        db.x("UPDATE meta_actions SET qid=? WHERE id=?", (qid, aid)); SG.link_queue("meta", aid, qid)
    except Exception: pass
    db.audit("meta_ads", "meta_action_proposed", aid, f"{kind} {m} {json.dumps(summ)[:300]}")
    return public(aid)

def public(aid):
    init()
    r = db.q("SELECT * FROM meta_actions WHERE id=?", (aid,), one=True)
    if not r: return None
    if r["status"] == "awaiting" and time.time() - r["created"] > APPROVAL_TTL:
        _close(r, "expired"); r["status"] = "expired"
    spec = json.loads(r["spec"] or "{}")
    for c in spec.get("creatives", []): c.pop("path", None); c.pop("thumb", None)
    return {"id": r["id"], "kind": r["kind"], "status": r["status"], "mode": r["mode"], "spec": spec, "summary": json.loads(r["summary"] or "{}"),
            "progress": json.loads(r["progress"] or "[]"), "result": json.loads(r["result"] or "null"), "error": json.loads(r["error"]) if (r["error"] or "").startswith("{") else r["error"],
            "created": r["created"], "decided_by": r["decided_by"], "auto": bool(r["auto"]), "safety": (json.loads(r["summary"] or "{}") or {}).get("safety"), "safety_status": (SG.get("meta", aid) or {}).get("status")}

def _close(r, why):
    """Awaiting -> expired/cancelled, and its approval-queue card with it (so nothing stale stays pending)."""
    n = db.x("UPDATE meta_actions SET status=? WHERE id=? AND status='awaiting'", (why, r["id"]))
    SG.close("meta", r["id"], why)
    if r.get("qid"):
        try: db.x("UPDATE queue SET status=?, decided=? WHERE id=? AND status='pending'", (why, time.time(), r["qid"]))
        except Exception: pass
    db.audit("meta_ads", f"meta_action_{why}", r["id"], r.get("kind") or "")
    return n

def expire_stale(now=None):
    init(); now = now or time.time()
    rows = db.q("SELECT * FROM meta_actions WHERE status='awaiting' AND created < ?", (now - APPROVAL_TTL,))
    for r in rows: _close(r, "expired")
    return len(rows)

def cancel_awaiting(why="cancelled"):
    init(); rows = db.q("SELECT * FROM meta_actions WHERE status='awaiting'")
    for r in rows: _close(r, why)
    return len(rows)

def can_approve(user): return (user or {}).get("role") == "owner"

def decide(aid, decision, user, wait=None):
    """The owner's tap. Approve runs the action (in a worker thread unless SYNC/wait)."""
    init()
    if not can_approve(user): raise PermissionError("Only the account owner can approve spend.")
    with _AL:
        r = db.q("SELECT * FROM meta_actions WHERE id=?", (aid,), one=True)
        if not r: raise KeyError(aid)
        pub = public(aid)
        if pub["status"] != "awaiting": return pub
        if decision == "approved":
            try: SG.approve("meta", aid, user, _fp(r))   # a person's tap, bound to this exact action + amount; single use
            except SG.Duplicate: return public(aid)
            except SG.Blocked as e:
                if e.kind in ("not_human", "not_owner"): raise PermissionError(str(e))
                db.x("UPDATE meta_actions SET status='failed', error=? WHERE id=? AND status='awaiting'", (json.dumps(e.public()), aid))
                if r["qid"]:
                    try: db.x("UPDATE queue SET status='failed', decided=? WHERE id=? AND status IN ('pending','approved')", (time.time(), r["qid"]))
                    except Exception: pass
                settle_message(aid); return public(aid)
        else: SG.reject("meta", aid, user)
        new = "running" if decision == "approved" else "rejected"
        db.x("UPDATE meta_actions SET status=?, decided=?, decided_by=? WHERE id=?", (new, time.time(), user.get("username") or "owner", aid))
    db.audit(user.get("username") or "owner", f"meta_action_{decision}", aid, r["kind"])
    try:   # S11: a goal step polling for this decision is due now
        from . import goals as _goals
        _goals.wake_after_decision()
    except Exception: pass
    if r["qid"]:
        try: db.x("UPDATE queue SET status=?, decided=?, decided_by=? WHERE id=? AND status='pending'", (decision, time.time(), user.get("username") or "owner", r["qid"]))
        except Exception: pass
    if decision != "approved": settle_message(aid); return public(aid)
    if SYNC or wait: _run(aid)
    else:
        ctx = contextvars.copy_context(); threading.Thread(target=ctx.run, args=(_run, aid), daemon=True).start()
    return public(aid)

def on_queue_decision(item, decision, by="owner"):
    """Approving/rejecting the meta-* item in the approval queue is the same tap as the card."""
    meta = json.loads(item.get("meta") or "{}"); aid = meta.get("meta_action")
    if aid:
        try: decide(aid, decision, {"role": "owner", "username": by})
        except (KeyError, PermissionError): pass

def _progress(aid, label, status="done", detail=""):
    r = db.q("SELECT progress FROM meta_actions WHERE id=?", (aid,), one=True); p = json.loads((r or {}).get("progress") or "[]")
    p.append({"label": label, "status": status, "detail": detail, "ts": time.time()})
    db.x("UPDATE meta_actions SET progress=? WHERE id=?", (json.dumps(p), aid))

def _run(aid):
    r = db.q("SELECT * FROM meta_actions WHERE id=?", (aid,), one=True); spec = json.loads(r["spec"])
    try:
        from . import tenancy
        t = tenancy.current()
        if t and not t.get("legacy") and (tenancy.get(t["id"]) or {}).get("status") != "active":
            raise MetaError("This workspace was suspended after the action was approved, so nothing was sent.", fix="Resume the workspace and propose again.", kind="gate")
        if r["mode"] == "live" and mode() != "live": raise MetaError("Live Meta was switched off after this was proposed, so nothing was sent.", fix="Switch it back on and propose again.", kind="gate")
        with SG.execute("meta", aid, _fp(r)):   # the choke point: single-use claim, fingerprint, expiry, caps, kill switch
            res = {"launch": execute_launch, "scale": execute_scale, "resume": execute_resume, "pause": execute_pause, "delete_test_objects": execute_delete_test_objects}[r["kind"]](aid, spec, r["mode"])
        db.x("UPDATE meta_actions SET status='done', result=? WHERE id=?", (json.dumps(res), aid))
        db.audit("meta_ads", "meta_action_done", aid, json.dumps(res)[:400])
    except SG.Duplicate:
        return   # already ran / running elsewhere: change nothing
    except SG.Blocked as e:
        _progress(aid, "Stopped: " + str(e), "failed", e.fix)
        db.x("UPDATE meta_actions SET status='failed', error=? WHERE id=?", (json.dumps(e.public()), aid))
        db.audit("meta_ads", "meta_action_blocked", aid, e.kind)
    except MetaError as e:
        _progress(aid, "Stopped: " + str(e), "failed", e.fix)
        db.x("UPDATE meta_actions SET status='failed', error=? WHERE id=?", (json.dumps(e.public()), aid))
        db.audit("meta_ads", "meta_action_failed", aid, f"{e.kind} code={e.code} trace={e.fbtrace}")
    except Exception as e:
        _progress(aid, "Stopped: unexpected error", "failed", type(e).__name__)
        db.x("UPDATE meta_actions SET status='failed', error=? WHERE id=?", (json.dumps({"message": f"Unexpected error ({type(e).__name__}).", "fix": "Nothing was left running. Try again."}), aid))
        db.audit("meta_ads", "meta_action_failed", aid, type(e).__name__)
    settle_message(aid)

PENDING_SAY = re.compile(r"(?:Tap Approve|The workspace owner needs to tap Approve \(it's also in the approval queue\)) and I'll (upload the creatives, build the campaign paused, check it, then switch it on|[^.]{0,160})\. Nothing has been created or spent yet\.")
def settle_message(aid):
    """After the tap, the chat reply under the launch card says what actually happened instead of still asking for Approve."""
    try:
        r = db.q("SELECT kind, status, thread_id, error, mode FROM meta_actions WHERE id=?", (aid,), one=True)
        if not r or r["status"] not in ("done", "failed", "rejected") or not r["thread_id"]: return
        from . import threads
        threads.messages(r["thread_id"])
        try: e = json.loads(r["error"] or "{}")
        except Exception: e = {}
        what = {"launch": "Uploaded the creatives, built the campaign paused, checked it and switched it on",
                "scale": "Raised the winning ad sets' budgets", "resume": "Switched it back on"}.get(r["kind"], "Done")
        sim = " (practice run: simulated, nothing real was created or spent)" if r["mode"] != "live" else ""
        now = {"done": f"Approved. {what}{sim}.", "rejected": "Not approved, so nothing was created or spent.",
               "failed": (f"Stopped: {e.get('message', '')}" if str(e.get("kind", "")).startswith("spend_guard:") else
                          f"Approved, but it stopped: {e.get('message', '')} {'' if e.get('kind') == 'setup' else e.get('fix', '')}".strip())}[r["status"]]
        for m in db.q("SELECT id, text FROM messages WHERE thread_id=? AND role='assistant' AND meta LIKE ?", (r["thread_id"], f"%{aid}%")):
            if PENDING_SAY.search(m["text"] or ""):
                db.x("UPDATE messages SET text=? WHERE id=?", (PENDING_SAY.sub(lambda _: now, m["text"], count=1), m["id"]))
    except Exception as ex:
        db.audit("meta_ads", "settle_failed", aid, type(ex).__name__)

LEFT_FIX = "Open Ads Manager now and pause or delete this campaign and its ad sets by hand, then try again."

def _targeting(spec, creative=None):
    """Generic spec: geo/age/Advantage+ audience. Manifest spec: + stage includes, suppression audiences (buyers/opt-outs/revoked) and
    the creative's OWN 3-second-view exclusion audience when it already exists (never another creative's)."""
    t = {"geo_locations": {"countries": spec["countries"]}, "age_min": int(spec["age"][0]), "age_max": int(spec["age"][1]),
         "targeting_automation": {"advantage_audience": 1 if spec.get("advantage_audience", True) else 0}}
    pl = spec.get("placements")
    if isinstance(pl, list) and pl:          # manual placements (v26: no Instagram Explore feed / Messenger Stories)
        t["publisher_platforms"] = pl
        if "facebook" in pl: t["facebook_positions"] = ["feed", "story", "facebook_reels"]
        if "instagram" in pl: t["instagram_positions"] = ["stream", "story", "reels"]
    if spec.get("custom_audiences"): t["custom_audiences"] = list(spec["custom_audiences"])
    exc = list(spec.get("excluded_custom_audiences") or [])
    ex = (creative or {}).get("exclusion") if creative else None
    if ex and ex.get("audience_id"): exc.append({"id": ex["audience_id"]})
    if exc: t["excluded_custom_audiences"] = exc
    if spec.get("lookalike_sources"): t["lookalike_sources"] = list(spec["lookalike_sources"])
    return t

def execute_launch(aid, spec, m):
    g = graph(m); cur = g.currency if m == "live" else "GBP"; tag = aid[-6:]
    page, pixel = spec["page_id"], spec.get("pixel_id")
    made = []                                # (kind, id) for rollback
    try:
        _progress(aid, f"Uploading {_pl.n(len(spec['creatives']), 'creative')} to the ad account")
        assets_ = []
        for i, c in enumerate(spec["creatives"]):
            if c["kind"] == "video":
                v = g.upload_video(c["path"], idem=f"{aid}-v{i}")
                if v.get("ready") is False:   # an ad built on a still-processing video is rejected by Meta (or runs blank)
                    raise MetaError("Meta is still processing one of the videos, so I stopped before creating anything.",
                                    fix="Approve again in a few minutes; the upload is kept, so it won't upload twice.", kind="upload")
                th = g.upload_image(c["thumb"], idem=f"{aid}-t{i}") if c.get("thumb") else None
                if not th: raise MetaError("A video ad needs a thumbnail image.", fix="Re-render the video so a thumbnail can be cut from it.", kind="upload")
                assets_.append({"video_id": v["id"], "hash": th["hash"]})
            else: assets_.append({"hash": g.upload_image(c["path"], idem=f"{aid}-i{i}")["hash"]})
        _progress(aid, "Creating the campaign (paused)")
        cbo = spec.get("buying") == "CBO"
        cd = {"name": f"{spec['name']} [{tag}]", "objective": spec["objective"], "status": "PAUSED",
              "special_ad_categories": list(spec["special_ad_categories"]) if spec.get("special_ad_categories") is not None else [],   # generic path: [] ; manifest: reviewed list
              "buying_type": "AUCTION"}
        if cbo: cd["daily_budget"] = minor(spec["daily_total"], cur); cd["bid_strategy"] = spec.get("bid_strategy") or "LOWEST_COST_WITHOUT_CAP"
        else: cd["is_adset_budget_sharing_enabled"] = False
        camp = g.create("campaigns", cd, idem=f"{aid}-c")
        made.append(("campaign", camp["id"]))
        start = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) + dt.timedelta(minutes=5)
        if spec.get("start_date"):   # t945: a scheduled launch: ad sets are created now, delivery starts on that day (09:00 UTC)
            sd = dt.datetime.combine(dt.date.fromisoformat(spec["start_date"]), dt.time(9, 0), tzinfo=dt.timezone.utc)
            if sd > start: start = sd
        end = start + dt.timedelta(days=int(spec["days"]))
        objs = []
        for i, (c, a) in enumerate(zip(spec["creatives"], assets_)):
            _progress(aid, f"Ad set {i + 1}: {money(spec['per_adset'], cur)}/day, {'Advantage+ audience' if spec.get('advantage_audience', True) else 'set audience'}, "
                           f"{'Advantage+ placements' if not isinstance(spec.get('placements'), list) else ' + '.join(spec['placements'])}")
            d = {"name": f"{spec['name']} · Test {i + 1} [{tag}]", "campaign_id": camp["id"], "billing_event": "IMPRESSIONS",
                 "optimization_goal": spec["optimization_goal"], "bid_strategy": spec.get("bid_strategy") or "LOWEST_COST_WITHOUT_CAP", "targeting": _targeting(spec, c),
                 "start_time": start.isoformat(), "end_time": end.isoformat(), "status": "PAUSED"}
            if not cbo: d["daily_budget"] = minor(spec["per_adset"], cur)
            if spec["optimization_goal"] == "OFFSITE_CONVERSIONS": d["promoted_object"] = {"pixel_id": pixel, "custom_event_type": spec.get("event") or "LEAD"}
            if spec.get("_practice_q") is not None: d["targeting"]["_practice_q"] = spec["_practice_q"][i % len(spec["_practice_q"])]
            s = g.create("adsets", d, idem=f"{aid}-s{i}"); made.append(("adset", s["id"]))
            cta = None if (c.get("cta") or "NO_BUTTON") == "NO_BUTTON" else {"type": c["cta"], "value": {"link": spec["link"]}}
            if c["kind"] == "existing_post":   # Hammer: promote the licensed post itself (crosspost-dependent; capability checked by the manifest)
                story = {"object_story_id": f"{page}_{c['post_id']}"}
            elif c["kind"] == "video":
                story = {"page_id": page, "video_data": {"video_id": a["video_id"], "image_hash": a["hash"], "title": c["headline"], "message": c["text"],
                                                          **({"call_to_action": cta} if cta else {})}}
            else:
                story = {"page_id": page, "link_data": {"image_hash": a["hash"], "link": spec["link"], "message": c["text"], "name": c["headline"],
                                                         "call_to_action": {"type": c["cta"], "value": {"link": spec["link"]}}}}
            cr = g.create("adcreatives", {"name": f"{spec['name']} · Creative {i + 1} [{tag}]", "object_story_spec": story}, idem=f"{aid}-k{i}")
            ad = g.create("ads", {"name": f"{spec['name']} · Ad {i + 1} [{tag}]", "adset_id": s["id"], "creative": {"creative_id": cr["id"]}, "status": "PAUSED"}, idem=f"{aid}-a{i}")
            made.append(("ad", ad["id"]))
            objs.append({"adset_id": s["id"], "ad_id": ad["id"], "creative_id": cr["id"], "headline": c["headline"], "preview_url": c.get("preview_url"),
                         "daily_budget": None if cbo else spec["per_adset"], "creative_ref": c.get("ref"), "exclusion": c.get("exclusion")})
        if spec.get("activate", True) is False:   # named strategy whose exclusion audiences don't exist yet: stays PAUSED, publish-first STOP
            _progress(aid, "Everything created PAUSED and left paused: " + (spec.get("staged_reason") or "activation needs a separate approval"), "done")
            status_ = "PAUSED"
        else:
            _progress(aid, "Everything created paused. Switching it on")
            for o in objs:
                g.update(o["ad_id"], "activate_ad", status="ACTIVE"); g.update(o["adset_id"], "activate_adset", status="ACTIVE")
            g.update(camp["id"], "activate_campaign", status="ACTIVE")
            chk = g.get(camp["id"], op="verify_campaign", fields="id,status,effective_status")
            if chk.get("status") != "ACTIVE": raise MetaError("Meta didn't confirm the campaign is on.", fix="Open Ads Manager to check it; nothing else was changed.", kind="verify")
            _progress(aid, "Live: Meta confirmed the campaign is ACTIVE" + (" (practice account)" if m == "practice" else ""))
            status_ = "ACTIVE"
    except (SG.Blocked, SG.Duplicate): raise   # refused before any write (no approved card): nothing to clean up
    except Exception as e:
        # t985u: ANY failure cleans up (a dropped connection mid-activation used to skip this and leave ad sets on), and the message only
        # says "nothing is left running" when every object was confirmed removed.
        left = []
        for kind, oid in reversed(made):
            try: g.update(oid, f"rollback_{kind}", status="DELETED")
            except Exception:
                try: g.update(oid, f"rollback_pause_{kind}", status="PAUSED")
                except Exception: left.append((kind, oid))
        if made and not left: _progress(aid, f"Rolled back: deleted the {_pl.n(len(made), 'object')} created before the error, so nothing is left running", "done")
        if left:
            _progress(aid, f"I couldn't confirm the clean-up of {len(left)} of the {_pl.n(len(made), 'object')} created before the error", "failed", LEFT_FIX)
            db.audit("meta_ads", "meta_rollback_incomplete", aid, json.dumps(left)[:400])
            raise MetaError("The launch stopped part-way and I couldn't confirm everything was switched off.", fix=LEFT_FIX, kind="rollback_incomplete") from e
        if isinstance(e, MetaError): raise
        raise MetaError("The launch stopped because the connection to Meta dropped part-way.",
                        fix="Everything created before the error was removed, so nothing is left running. Try again.", retryable=True, kind="network") from e
    db.x("INSERT INTO meta_campaigns(mode,account,campaign_id,name,objective,currency,objects,status,created,launched,ends,action_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
         (m, g.account, camp["id"], spec["name"], spec["objective"], cur, json.dumps(objs), status_, time.time(), time.time() if status_ == "ACTIVE" else None, end.timestamp(), aid))
    db.x("INSERT OR REPLACE INTO meta_campaign_strategy(campaign_id,mode,strategy,stage,policy,manifest_fp,created) VALUES(?,?,?,?,?,?,?)",
         (camp["id"], m, spec.get("strategy") or "generic", spec.get("stage"), json.dumps(spec.get("frequency_policy")), spec.get("manifest_fp"), time.time()))
    return {"campaign_id": camp["id"], "adsets": objs, "ends": end.isoformat(), "max_total": round(spec["daily_total"] * spec["days"], 2), "status": status_,
            "strategy": spec.get("strategy") or "generic", "buying": spec.get("buying") or "ABO", "staged_reason": spec.get("staged_reason") or ""}

# ------------------------------------------------------------------ monitor
def campaigns(m=None):
    init(); m = m or mode()
    return db.q("SELECT * FROM meta_campaigns WHERE mode=? AND status!='DELETED' ORDER BY id DESC", (m,))

def _num(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0

def performance(m=None):
    """Insights for every ad set this app launched, with a verdict per ad set from the KB rules."""
    m = m or mode(); cs = campaigns(m)
    if not cs:
        from .adapters.ads import practice_payload
        return practice_payload({"mode": m, "rows": [], "campaigns": [], "target": target_cpr()}, m != "live")
    g = graph(m); rows, camps = [], []
    for c in cs[:10]:
        pol = strategy_of(c["campaign_id"])
        st = g.get(c["campaign_id"], op="campaign_status", fields="id,name,status,effective_status")
        ins = {r["adset_id"]: r for r in g.paged(f"{c['campaign_id']}/insights", op="insights", level="adset", date_preset="maximum",
                                                 fields="adset_id,adset_name,spend,impressions,clicks,inline_link_clicks,actions,frequency")}
        lead = c["objective"] == "OUTCOME_LEADS"
        camps.append({"campaign_id": c["campaign_id"], "name": c["name"], "status": st.get("effective_status") or st.get("status"), "ends": c["ends"], "strategy": pol["strategy"], "stage": pol["stage"]})
        for o in json.loads(c["objects"] or "[]"):
            s = g.get(o["adset_id"], op="adset_status", fields="id,status,effective_status,daily_budget")
            i = ins.get(o["adset_id"], {})
            spend = _num(i.get("spend")); impr = int(_num(i.get("impressions"))); lc = int(_num(i.get("inline_link_clicks")))
            res = int(sum(_num(a.get("value")) for a in i.get("actions") or [] if a.get("action_type") in (("lead", "offsite_conversion.fb_pixel_lead") if lead else ("landing_page_view",))))
            if not lead and not res: res = lc
            row = {"campaign_id": c["campaign_id"], "adset_id": o["adset_id"], "name": o.get("headline") or i.get("adset_name"), "preview_url": o.get("preview_url"),
                   "status": s.get("effective_status") or s.get("status"), "daily_budget": major(s.get("daily_budget"), c["currency"]), "spend": round(spend, 2),
                   "impressions": impr, "ctr": round(lc / impr * 100, 2) if impr else 0.0, "results": res, "result_label": "leads" if lead else "landing page views",
                   "cpr": round(spend / res, 2) if res else None, "currency": c["currency"], "frequency": _num(i.get("frequency")), "strategy": pol["strategy"], "stage": pol["stage"]}
            row.update(verdict(row, target_cpr() if lead else float(settings.get("meta_target_cpc", 1.5) or 1.5), policy=pol["policy"]))
            rows.append(row)
    tot = {"spend": round(sum(r["spend"] for r in rows), 2), "results": sum(r["results"] for r in rows), "daily": round(sum(r["daily_budget"] or 0 for r in rows if r["status"] == "ACTIVE"), 2)}
    tot["cpr"] = round(tot["spend"] / tot["results"], 2) if tot["results"] else None
    from .adapters.ads import practice_payload   # G26: practice numbers are labelled sample numbers
    return practice_payload({"mode": m, "rows": rows, "campaigns": camps, "totals": tot, "target": target_cpr(), "currency": rows[0]["currency"] if rows else _currency(m)}, m != "live")

def strategy_of(campaign_id):
    """Which named strategy (and frequency policy) a launched campaign follows; generic launches have none (generic >3 fatigue rule)."""
    init(); r = db.q("SELECT strategy, stage, policy FROM meta_campaign_strategy WHERE campaign_id=?", (campaign_id,), one=True)
    if not r: return {"strategy": "generic", "stage": None, "policy": None}
    try: pol = json.loads(r["policy"] or "null")
    except Exception: pol = None
    return {"strategy": r["strategy"] or "generic", "stage": r["stage"], "policy": pol}

def verdict(r, target, policy=None):
    """KB verdict for one ad set. `policy` is the launch's strategy frequency policy (ad_strategies.FrequencyPolicy dict): a warm
    retargeting stage's high frequency is its target, not fatigue; with no policy the generic cold rule (frequency > 3) applies."""
    out = _verdict(r, target)
    if "frequency" in r: out["fatigue"] = AS.fatigue_check(policy, r.get("frequency"))
    return out

def _verdict(r, target):
    if r["status"] != "ACTIVE": return {"verdict": "paused", "why": "Not running.", "kb": ""}
    if r["spend"] < target: return {"verdict": "learning", "why": f"Spent {money(r['spend'], r['currency'])} of the {money(target, r['currency'])} it needs before it's judged.", "kb": KB["judge"]}
    if r["results"] == 0: return {"verdict": "loser", "why": f"No {r['result_label']} after {money(r['spend'], r['currency'])} (target {money(target, r['currency'])} each).", "kb": KB["judge"]}
    if r["cpr"] > 2 * target and r["spend"] >= 2 * target:
        return {"verdict": "loser", "why": f"{money(r['cpr'], r['currency'])} per result, over twice the {money(target, r['currency'])} target.", "kb": KB["judge"]}
    if r["cpr"] <= target and r["ctr"] >= 2: return {"verdict": "winner", "why": f"{money(r['cpr'], r['currency'])} per result, under target, CTR {r['ctr']}%.", "kb": KB["scale"]}
    if r["cpr"] <= target: return {"verdict": "keep", "why": f"Profitable at {money(r['cpr'], r['currency'])}, but CTR {r['ctr']}% is under 2%: refresh the creative within 72h, don't turn it off.", "kb": KB["keep"]}
    if r["ctr"] < 2: return {"verdict": "rotate", "why": f"CTR {r['ctr']}% is under 2%: rotate in a new creative within 72 hours.", "kb": KB["ctr"]}
    return {"verdict": "hold", "why": f"{money(r['cpr'], r['currency'])} per result, above target but not yet a loser. Watching.", "kb": KB["judge"]}

# ------------------------------------------------------------------ act
def pause(adset_ids, by, reason="owner asked", m=None):
    """Runs the pause. Only reached from an approved 'pause' action (execute_pause): callers use request_pause."""
    m = m or mode(); g = graph(m); done = []
    for a in adset_ids:
        g.update(a, "pause_adset", status="PAUSED"); done.append(a)
        db.audit(by, "meta_paused", a, f"{m}: {reason}")
    return done

def request_pause(rows, user, reason, m, thread_id=None):
    """Pausing touches the ad account, so it waits for the owner's tap like every other change. Returns the approval card."""
    if not rows: return None
    names = "; ".join(str(r.get("name") or r["adset_id"]) for r in rows)
    spec = {"mode": m, "adset_ids": [r["adset_id"] for r in rows], "reason": reason}
    summ = {"change_txt": names, "mode": m, "count": len(rows)}
    return propose("pause", spec, summ, user if isinstance(user, dict) else {"username": str(user)}, thread_id)

def rows_named(text, rows):
    """t945: the ad sets a request names ("pause Test 2", "the 'Glow' ad set", "everything"). [] when it names none of them."""
    t = (text or "").lower()
    if re.search(r"\b(?:everything|all(?: (?:my|the|of them))?(?: ad sets?| ads| campaigns?)?)\b", t): return list(rows)
    tw = set(re.findall(r"[a-z0-9']+", t)); out = []
    STOP = {"test", "launch", "with", "your", "this", "that", "from", "the", "and", "for", "a", "ad", "set", "ai"}
    toks = {id(r): {w for w in re.findall(r"[a-z0-9']+", str(r.get("name") or "").lower()) if w not in STOP and (len(w) >= 4 or w.isdigit())} for r in rows}
    common = set.intersection(*toks.values()) if toks else set()
    for r in rows:
        nm = str(r.get("name") or "").lower(); m = re.search(r"test (\d+)", nm)
        if m and re.search(rf"\btest\s*{m.group(1)}\b|\bad set\s*{m.group(1)}\b", t): out.append(r); continue
        own = toks[id(r)] - common   # what tells this ad set apart from the others ("1" in "Headline 1")
        hit = own & tw
        if hit and (any(not w.isdigit() for w in hit) or not common or common & tw): out.append(r)   # a bare number needs the shared name too
        elif not own and toks[id(r)] and toks[id(r)] <= tw and len(rows) == 1: out.append(r)
    return out

def request_budget(rows, daily, user, m, thread_id=None, each=False):
    """t945: set the daily budget of named ad sets. Every budget change (up or down) is an approval card checked by spend_guard; a
    rise over the 20%-a-day rule is still proposed exactly as asked and the guard's caps decide (it refuses rather than trims)."""
    rows = [r for r in rows if r.get("daily_budget")]
    if not rows: return None
    per = round(float(daily) if each or len(rows) == 1 else float(daily) / len(rows), 2)
    items = []
    for r in rows:
        cm = minor(r["daily_budget"], r["currency"]); nm = minor(per, r["currency"])
        if nm != cm: items.append({**_pick(r), "old": r["daily_budget"], "new": major(nm, r["currency"]), "old_minor": cm, "new_minor": nm})
    if not items: return {"status": "same"}
    cur = rows[0]["currency"]; now_total = sum(float(r["daily_budget"] or 0) for r in rows)
    after = round(now_total + sum(i["new"] - i["old"] for i in items), 2)
    up = any(i["new"] > i["old"] for i in items)
    plan = {"mode": m, "items": items, "go": items, "total_now": round(now_total, 2), "total_after": after, "currency": cur}
    summ = {**scale_summary(plan), "direction": "up" if up else "down"}
    return {"status": "approval", "up": up, "action": propose("scale", {"mode": m, "items": items}, summ, user, thread_id)}

def request_resume(rows, user, m, thread_id=None):
    """t945: turn paused ad sets back on. Restarts spend, so it is an approval card with the daily budgets it commits again."""
    rows = [r for r in rows if r.get("status") != "ACTIVE"]
    if not rows: return None
    d = round(sum(float(r.get("daily_budget") or 0) for r in rows), 2); cur = rows[0].get("currency") or "GBP"
    summ = {"change_txt": "; ".join(str(r.get("name") or r["adset_id"]) for r in rows), "daily_txt": money(d, cur) + "/day", "mode": m, "count": len(rows), "currency": cur}
    return propose("resume", {"mode": m, "adset_ids": [r["adset_id"] for r in rows], "daily": d, "currency": cur}, summ, user if isinstance(user, dict) else {"username": str(user)}, thread_id)

def execute_pause(aid, spec, m):
    done = pause(spec["adset_ids"], "approved", spec.get("reason") or "owner approved", m)
    _progress(aid, f"Paused {_pl.n(len(done), 'ad set')}"); return {"paused": done}

def _own_objects(m):
    """Every object id this workspace's own approved launches created in this mode. Clean-up can only ever name these."""
    ids = {}
    for c in db.q("SELECT campaign_id, objects, status FROM meta_campaigns WHERE mode=?", (m,)):
        ids[c["campaign_id"]] = ("campaign", c["status"])
        for o in json.loads(c["objects"] or "[]"):
            for k, kind in (("adset_id", "adset"), ("ad_id", "ad")):
                if o.get(k): ids[o[k]] = (kind, c["status"])
    return ids

def propose_delete(object_ids, user, reason="test objects", thread_id=None):
    """Clean-up of objects a test launch created: an exact list, the owner's own tap, and only objects this workspace created that aren't running."""
    init(); m = mode(); own = _own_objects(m); wanted = sorted({str(i) for i in object_ids or []})
    if not wanted: raise ValueError("Name the test objects to delete.")
    foreign = [i for i in wanted if i not in own]
    if foreign: raise ValueError(f"Only objects this workspace's own launches created can be deleted here. Not one of ours: {', '.join(foreign[:5])}")
    running = [i for i in wanted if own[i][1] == "ACTIVE"]
    if running: raise ValueError(f"Pause these first; a running object isn't deleted: {', '.join(running[:5])}")
    spec = {"mode": m, "object_ids": wanted, "reason": str(reason)[:200]}
    return propose("delete_test_objects", spec, {"change_txt": ", ".join(wanted), "mode": m, "count": len(wanted)}, user if isinstance(user, dict) else {"username": str(user)}, thread_id)

def execute_delete_test_objects(aid, spec, m):
    g = graph(m); gone, left = [], []
    for oid in spec["object_ids"]:
        g.update(oid, "delete_test_object", status="DELETED")
        chk = g.get(oid, op="verify_deleted", fields="id,status")
        (gone if chk.get("status") == "DELETED" else left).append(oid)
    _progress(aid, f"Deleted {_pl.n(len(gone), 'test object')}; read back from Meta" + (" (practice account)" if m == "practice" else ""))
    if left: raise MetaError(f"Meta didn't confirm these were deleted: {', '.join(left)}.", fix="Check them in Ads Manager; nothing is retried automatically.", kind="readback")
    return {"deleted": gone, "readback": "status DELETED on each"}

def event_diagnostics(pixel_id=None):
    """What Meta itself reports having received for this pixel. There is no server-side conversion sending in this product: the browser pixel is the only event source."""
    init(); m = mode(); g = graph(m); pid = str(pixel_id or (_conn().get("pixel_id") if m == "live" else "") or "")
    if not pid:
        rows = g.get(f"{g.account}/adspixels", op="pixels", fields="id,name").get("data") or []
        if not rows: return {"mode": m, "pixel_id": None, "events": [], "state": "no_pixel", "server_side_events": False, "note": "No pixel on this ad account, so Meta has no events to report."}
        pid = rows[0]["id"]
    rows = g.get(f"{pid}/stats", op="pixel_stats", aggregation="event").get("data") or []
    events = {}
    for b in rows:
        for e in b.get("data") or []: events[e.get("value")] = events.get(e.get("value"), 0) + int(e.get("count") or 0)
    return {"mode": m, "pixel_id": pid, "events": [{"event": k, "count": v} for k, v in sorted(events.items()) if k], "state": "reported" if events else "nothing_received", "server_side_events": False,
            "evidence": "the practice simulator's numbers, not Meta" if m == "practice" else "Meta's own pixel stats read-back",
            "note": "Meta's own counts for this pixel. A browser event a person blocked never appears here."}

def pause_losers(user, perf=None, auto=False, thread_id=None):
    """Proposes pausing the losers; nothing changes in Meta until the owner approves."""
    p = perf or performance(); losers = [r for r in p["rows"] if r["verdict"] == "loser"]
    a = request_pause(losers, user, "rule: loser (" + KB["judge"] + ")", p["mode"], thread_id)
    return {"paused": [], "proposed": losers, "action": a, "mode": p["mode"]}

def _scaled_24h(adset_id, m):
    r = db.q("SELECT old FROM meta_budget_log WHERE mode=? AND adset_id=? AND ts>? AND new>old ORDER BY ts ASC LIMIT 1", (m, adset_id, time.time() - 86400), one=True)
    return r["old"] if r else None

def scale_plan(perf=None, pct=MAX_SCALE):
    p = perf or performance(); m = p["mode"]; items = []
    pct = min(MAX_SCALE, max(0.01, pct))
    for r in p["rows"]:
        if r["verdict"] != "winner" or not r["daily_budget"]: continue
        cur_minor = minor(r["daily_budget"], r["currency"]); base = _scaled_24h(r["adset_id"], m) or cur_minor
        ceiling = int(base * (1 + MAX_SCALE)); new = min(int(round(cur_minor * (1 + pct))), ceiling)
        if new <= cur_minor:
            items.append({**_pick(r), "skip": "Already raised by 20% in the last 24 hours."}); continue
        items.append({**_pick(r), "old": r["daily_budget"], "new": major(new, r["currency"]), "old_minor": cur_minor, "new_minor": new})
    go = [i for i in items if "new" in i]
    total_now = p.get("totals", {}).get("daily", 0) or 0
    total_after = round(total_now + sum(i["new"] - i["old"] for i in go), 2)
    return {"mode": m, "items": items, "go": go, "total_now": total_now, "total_after": total_after, "currency": p.get("currency", "GBP")}

def _pick(r): return {k: r[k] for k in ("adset_id", "campaign_id", "name", "cpr", "ctr", "currency", "daily_budget")}

def scale_summary(plan):
    cur = plan["currency"]
    ends = [c["ends"] for c in campaigns(plan["mode"]) if c.get("ends")]
    left = max(1, int((max(ends) - time.time()) / 86400 + .999)) if ends else 7
    end_txt = time.strftime("%a %d %b %Y", time.localtime(max(ends))) if ends else ""
    ch = "; ".join(f"{i['name']}: {money(i['old'], cur)} → {money(i['new'], cur)}/day" for i in plan["go"])
    return {"daily": plan["total_after"], "daily_txt": money(plan["total_after"], cur) + "/day", "was_txt": money(plan["total_now"], cur) + "/day", "days": left,
            "max_total": round(plan["total_after"] * left, 2), "max_total_txt": money(round(plan["total_after"] * left, 2), cur), "end_txt": end_txt, "change_txt": ch,
            "mode": plan["mode"], "currency": cur}

def scale_winners(user, thread_id=None, perf=None, pct=MAX_SCALE, auto=False):
    plan = scale_plan(perf, pct)
    if not plan["go"]: return {"status": "nothing", "plan": plan}
    cap = auto_cap()   # hardening2: no automatic path exists any more; every raise is an approval card checked by spend_guard
    spec = {"mode": plan["mode"], "items": plan["go"]}
    return {"status": "approval", "action": propose("scale", spec, scale_summary(plan), user, thread_id), "plan": plan, "cap": cap}

def execute_scale(aid, spec, m):
    g = graph(m); out = []
    for i in spec["items"]:
        cur = g.get(i["adset_id"], op="adset_budget", fields="id,daily_budget,status")
        now_minor = int(cur.get("daily_budget") or 0)
        if now_minor != i["old_minor"]:
            _progress(aid, f"{i['name']}: budget changed since the proposal, skipped", "done"); continue
        g.update(i["adset_id"], "scale_adset", daily_budget=i["new_minor"])
        db.x("INSERT INTO meta_budget_log(ts,mode,adset_id,old,new,by,reason) VALUES(?,?,?,?,?,?,?)", (time.time(), m, i["adset_id"], i["old_minor"], i["new_minor"], aid, KB["scale"]))
        _progress(aid, f"{i['name']}: {money(i['old'], i['currency'])} → {money(i['new'], i['currency'])}/day"); out.append(i["adset_id"])
    return {"scaled": out}

def execute_resume(aid, spec, m):
    g = graph(m)
    for a in spec["adset_ids"]: g.update(a, "resume_adset", status="ACTIVE")
    _progress(aid, f"Resumed {_pl.n(len(spec['adset_ids']), 'ad set')}"); return {"resumed": spec["adset_ids"]}

def daily_check(user, thread_id=None):
    """The scheduled optimisation pass: reports and proposes (scale approval card). hardening2: it never changes the account
    by itself any more, whatever the standing cap says; every change is a card the owner taps (spend_guard)."""
    p = performance(); cap = auto_cap()
    out = {"perf": p, "auto": bool(cap), "paused": [], "scale": None}
    if not p["rows"]: return out
    out["auto"] = False   # hardening2: the scheduled pass only ever proposes (cards); nothing runs without the owner's tap
    out["scale"] = scale_winners(user, thread_id, p); out["perf"] = p
    db.audit("meta_ads", "meta_daily_check", p["mode"], f"rows={len(p['rows'])} paused={len(out['paused'])} scale={out['scale']['status']}")
    return out

def calls(limit=50):
    init(); return db.q("SELECT ts,mode,op,method,path,status,code,fbtrace,ms,attempt,idem,result_id,error FROM meta_calls ORDER BY id DESC LIMIT ?", (limit,))
