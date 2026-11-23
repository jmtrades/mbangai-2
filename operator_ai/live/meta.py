"""Meta Graph / Marketing API: the client that runs live, its per-tenant gates, and the lead-ads webhook.

Gates (all must hold, checked on every construction, per tenant):
  1. owner setting live_meta_enabled == True                                  (default False)
  2. ad-account allowlist non-empty (setting meta_allowlist + legacy env)    (default empty); the account used must be on it
  3. tenant vault slot meta_ads has access_token AND app_secret              (no env tokens, no token files)
Writes: only create_* (forced status=PAUSED, re-checked on the response) and approved status/budget changes, and only via
operator_ai.actions after an owner approval. Spend or activation is never automatic.

Requests carry appsecret_proof (HMAC-SHA256 of the token with the app secret) so a leaked token alone is not enough to
call the API for this app. Lead webhooks are verified with X-Hub-Signature-256 over the raw body before anything is parsed."""
from __future__ import annotations
import hashlib, hmac, json, os, time
from . import net

GRAPH_VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")
BASE = "https://graph.facebook.com"
RATE_LIMIT_CODES = {4, 17, 32, 613, 80000, 80003, 80004, 80014}
ACCOUNT_STATUS = {1: "active", 2: "disabled", 3: "unsettled", 7: "pending risk review", 8: "pending settlement", 9: "in grace period",
                  100: "pending closure", 101: "closed", 201: "any active", 202: "any closed"}
LEAD_ACTIONS = ("lead", "onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_lead", "leadgen_grouped")

class MetaDisabled(Exception):
    def __init__(self, reasons): self.reasons = list(reasons); super().__init__("Meta live is off: " + "; ".join(self.reasons))

# ------------------------------------------------------------------ gates
def allowlist():
    from .. import settings
    from ..adapters import ads as ads_mod
    from .. import test_accounts as TA   # WIRING 2026-11-23: sandbox ad account in the owner / test workspace; Ramsey Ads never
    return sorted(a for a in {*(settings.get("meta_allowlist", []) or []), *ads_mod.ALLOWLIST, *TA.allowlist_extra()} if not TA.is_protected_meta(a))

def gates(account_id=None):
    """Return {'ok': bool, 'reasons': [...]} for the bound tenant. Never raises; never returns secret values."""
    from .. import settings, connections
    r = []
    if settings.get("live_meta_enabled", False) is not True: r.append("owner switch live_meta_enabled is OFF")
    al = allowlist()
    if not al: r.append("ad-account allowlist is empty")
    elif account_id and account_id not in al: r.append(f"account {account_id} is not on the allowlist")
    try:
        if not connections.get("meta_ads", "access_token"): r.append("no Meta system-user token in this tenant's vault")
        if not connections.get("meta_ads", "app_secret"): r.append("no Meta app secret in this tenant's vault")
    except connections.VaultError: r.append("tenant vault failed its integrity check")
    return {"ok": not r, "reasons": r, "allowlist_size": len(al)}

def read_only():
    """Meta connections are READ-ONLY until the owner switches writes on (setting meta_read_only, default True): insights and
    analysis reads work; every create/pause/scale/launch/budget call is refused here, before any request leaves the box. With writes
    switched on they still run only from an owner-approved action (operator_ai.actions / meta_ads approvals); nothing spends on its own."""
    try:
        from .. import settings
        return settings.get("meta_read_only", True) is not False
    except Exception: return True

class MetaReadOnly(Exception):
    def __init__(self): super().__init__("Meta is connected read-only: I can read and analyse the account, but changes are switched off. "
                                         "Turn on Meta changes in Settings (each change still waits for your one-tap approval).")

def client_for_tenant(account_id=None):
    from .. import connections, tenancy
    g = gates(account_id)
    if not g["ok"]: raise MetaDisabled(g["reasons"])
    t = tenancy.current()
    return MetaClient(connections.get("meta_ads", "access_token"), connections.get("meta_ads", "app_secret"), tenant=(t or {}).get("id", "owner"))

# ------------------------------------------------------------------ client
class MetaClient:
    def __init__(self, token, app_secret=None, version=GRAPH_VERSION, tenant="-", attempts=4):
        if not token: raise MetaDisabled(["no token"])
        self._token, self._secret, self.version, self.tenant, self.attempts = token, app_secret, version, tenant, attempts
    def _auth(self):
        a = {"access_token": self._token}
        if self._secret: a["appsecret_proof"] = hmac.new(self._secret.encode(), self._token.encode(), hashlib.sha256).hexdigest()
        return a
    def _url(self, path): return f"{BASE}/{self.version}/{path.lstrip('/')}"

    def _call(self, method, url, params=None, data=None):
        last = None
        for i in range(self.attempts):
            try:
                r = net.request(method, url, tenant=self.tenant, params=params, data=data, rate=10.0, attempts=3 if method == "GET" else 1,
                                idempotent=(method == "GET"))
                self._throttle(r)
                return r.json()
            except net.LiveError as e:
                code = _meta_code(str(e))
                e.code = code
                # Meta reports throttling as HTTP 400/403 with an error code; retry reads, and writes only when Meta says throttled
                if code in RATE_LIMIT_CODES and i < self.attempts - 1:
                    net._SLEEP(min(60, 2 ** i * 2)); last = e; continue
                if code == 190: raise net.LiveError("Meta token invalid or expired (code 190): reconnect Meta in Connections", e.status, 190)
                raise
        raise last
    def _throttle(self, r):
        """Meta reports usage as a percentage of the cap in x-app-usage / x-business-use-case-usage. Slow down near 90%."""
        h = r.headers.get("x-business-use-case-usage") or r.headers.get("x-app-usage")
        if not h: return
        def nums(v):
            if isinstance(v, bool): return []
            if isinstance(v, (int, float)): return [v]
            if isinstance(v, dict): return [n for k, x in v.items() if k in ("call_count", "total_time", "total_cputime") or isinstance(x, (dict, list)) for n in nums(x)]
            if isinstance(v, list): return [n for x in v for n in nums(x)]
            return []
        try: vals = nums(json.loads(h))
        except ValueError: return
        if vals and max(vals) >= 90: net._SLEEP(5)
    def get(self, path, **params): return self._call("GET", self._url(path), params={**params, **self._auth()})
    def paged(self, path, max_pages=20, **params):
        out, j = [], self.get(path, **params)
        for _ in range(max_pages):
            out += j.get("data", [])
            nxt = (j.get("paging") or {}).get("cursors", {}).get("after") if (j.get("paging") or {}).get("next") else None
            if not nxt: break
            j = self.get(path, **{**params, "after": nxt})
        return out
    def post(self, path, **data):
        from .. import test_accounts as TA
        why = TA.meta_write_ok(path=f"{path} {json.dumps(data, default=str)[:2000]}")
        if why: raise MetaDisabled([why])   # Ramsey Ads: never written, whatever called this
        if read_only(): raise MetaReadOnly()
        from .. import spend_guard as _SG
        _SG.require(f"live_meta:POST {str(path)[-60:]}", spends=_SG.write_spends(data))   # hardening2: approved ticket or nothing
        return self._call("POST", self._url(path), data={**{k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in data.items()}, **self._auth()})

    # ---- reads
    def me(self): return self.get("me", fields="id,name")
    def ad_account(self, account_id):
        a = self.get(account_id, fields="id,name,currency,account_status,timezone_name,amount_spent")
        a["account_status_label"] = ACCOUNT_STATUS.get(a.get("account_status"), str(a.get("account_status"))); return a
    def objects(self, account_id, level="campaign"):
        edge = {"campaign": "campaigns", "adset": "adsets", "ad": "ads"}[level or "campaign"]
        fields = {"campaign": "id,name,status,effective_status,objective,daily_budget,lifetime_budget,buying_type",
                  "adset": "id,name,status,effective_status,campaign_id,daily_budget,optimization_goal,targeting",
                  "ad": "id,name,status,effective_status,adset_id,campaign_id,creative{id}"}[level or "campaign"]
        return [_norm_obj(o, level) for o in self.paged(f"{account_id}/{edge}", fields=fields, limit=200)]
    def insights(self, account_id, level="adset", date_preset="last_7d"):
        idf = {"campaign": "campaign_id,campaign_name", "adset": "adset_id,adset_name,campaign_id", "ad": "ad_id,ad_name,adset_id,campaign_id"}[level]
        rows = self.paged(f"{account_id}/insights", level=level, date_preset=date_preset, limit=500,
                          fields=f"{idf},spend,impressions,clicks,inline_link_clicks,cpm,frequency,actions,cost_per_action_type,account_currency")
        return [normalize_insight(r, level, date_preset) for r in rows]
    def insights_daily(self, account_id, level="adset", since=None, until=None):
        """AUTOPILOT_TRAINING AP-20: one row per object per day (time_increment=1) for an explicit range in the ad account's own time
        zone. Never a rolling date_preset: those are window totals, and diffing them is not any day's numbers."""
        idf = {"campaign": "campaign_id,campaign_name", "adset": "adset_id,adset_name,campaign_id", "ad": "ad_id,ad_name,adset_id,campaign_id"}[level]
        rows = self.paged(f"{account_id}/insights", level=level, time_increment=1, time_range=json.dumps({"since": since, "until": until}),
                          limit=500, fields=f"{idf},spend,impressions,clicks,inline_link_clicks,frequency,actions,action_values,account_currency")
        return [normalize_insight(r, level, "day") for r in rows]
    def lead(self, leadgen_id):
        return self.get(leadgen_id, fields="id,created_time,ad_id,adset_id,campaign_id,form_id,field_data,is_organic,platform")

    # ---- writes (PAUSED only; callers are operator_ai.actions after approval)
    def create_paused(self, account_id, edge, **data):
        assert edge in ("campaigns", "adsets", "ads", "adcreatives")
        if edge != "adcreatives": data["status"] = "PAUSED"
        res = self.post(f"{account_id}/{edge}", **data)
        if edge != "adcreatives" and res.get("id"):
            chk = self.get(res["id"], fields="status")
            if chk.get("status") != "PAUSED":
                self.post(res["id"], status="PAUSED")
                raise net.LiveError(f"safety: Meta created {res['id']} as {chk.get('status')}, forced back to PAUSED")
        return res

def _meta_code(msg):
    try:
        j = json.loads(msg[msg.index("{"):]); return int((j.get("error") or {}).get("code"))
    except (ValueError, TypeError, KeyError): return None

def _cents(v):
    try: return None if v in (None, "") else round(int(v) / 100, 2)
    except (TypeError, ValueError): return None
def _norm_obj(o, level):
    return {"id": o.get("id"), "name": o.get("name"), "status": o.get("status"), "effective_status": o.get("effective_status"), "level": level,
            "daily_budget": _cents(o.get("daily_budget")), "buying": "CBO" if level == "campaign" and o.get("daily_budget") else ("ABO" if level == "campaign" else None),
            "parent": o.get("campaign_id") if level == "adset" else o.get("adset_id"), "objective": o.get("objective")}

def normalize_insight(r, level, window):
    spend = float(r.get("spend") or 0); impr = int(r.get("impressions") or 0); clicks = int(r.get("clicks") or 0)
    acts = {a.get("action_type"): float(a.get("value") or 0) for a in r.get("actions") or []}
    leads = next((acts[k] for k in LEAD_ACTIONS if k in acts), 0.0)
    return {"id": r.get(f"{level}_id"), "name": r.get(f"{level}_name") or r.get(f"{level}_id"), "level": level, "spend": round(spend, 2),
            "impressions": impr, "clicks": clicks, "ctr": round(clicks / impr * 100, 2) if impr else 0.0,
            "cpm": round(spend / impr * 1000, 2) if impr else 0.0, "frequency": float(r.get("frequency") or 0),
            "leads": int(leads), "cpl": round(spend / leads, 2) if leads else None, "booked_calls": None, "cost_per_call": None,
            "currency": r.get("account_currency"), "window": window, "demo": False,
            "date": r.get("date_start") if window == "day" else None, "link_clicks": int(r.get("inline_link_clicks") or 0),
            "purchases": int(next((acts[k] for k in ("purchase", "offsite_conversion.fb_pixel_purchase") if k in acts), 0)),
            "revenue": round(sum(float(a.get("value") or 0) for a in r.get("action_values") or [] if a.get("action_type") in ("purchase", "offsite_conversion.fb_pixel_purchase")), 2)}

# ------------------------------------------------------------------ lead-ads webhook
def verify_subscription(mode, token, challenge, expected_token):
    """GET handshake. Returns the challenge to echo, or None (caller answers 403)."""
    if mode != "subscribe" or not expected_token or not token or not challenge: return None
    return challenge if hmac.compare_digest(str(token), str(expected_token)) else None

def verify_signature(raw: bytes, header: str, app_secret: str) -> bool:
    """X-Hub-Signature-256: 'sha256=' + hex HMAC-SHA256(app_secret, raw body). Constant-time compare; raw bytes, never re-serialised JSON."""
    if not app_secret or not header or not header.startswith("sha256="): return False
    want = hmac.new(app_secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:].strip().lower())

def sign(raw: bytes, app_secret: str) -> str:
    return "sha256=" + hmac.new(app_secret.encode(), raw, hashlib.sha256).hexdigest()

def parse_leadgen(payload: dict):
    """Lead-ads change notifications -> [{leadgen_id, page_id, form_id, ad_id, adgroup_id, created_time}]."""
    out = []
    if not isinstance(payload, dict) or payload.get("object") != "page": return out
    for e in payload.get("entry") or []:
        for ch in e.get("changes") or []:
            if ch.get("field") != "leadgen": continue
            v = ch.get("value") or {}
            if not v.get("leadgen_id"): continue
            out.append({"leadgen_id": str(v["leadgen_id"]), "page_id": str(v.get("page_id") or e.get("id") or ""), "form_id": str(v.get("form_id") or ""),
                        "ad_id": str(v.get("ad_id") or ""), "adgroup_id": str(v.get("adgroup_id") or ""), "created_time": v.get("created_time") or e.get("time")})
    return out

def lead_fields(field_data):
    """Meta field_data [{name, values:[...]}] -> {name: first value}."""
    return {f.get("name"): (f.get("values") or [""])[0] for f in field_data or [] if f.get("name")}
