"""Meta Marketing API (Graph v26.0) tool layer for running ads: one client used for both the real account and the
in-app PRACTICE account, so the chat exercises exactly the request code that runs live.

Every call:  rate-limit bucket per tenant+account  ->  request  ->  Meta error mapped to a plain message + fix
             ->  backoff on throttling codes / 429 / transient 5xx (writes: only when Meta says it did not run them)
             ->  one row in meta_calls (op, path, status, Meta code, fbtrace id, ms; never a token or a body value).
Creates are idempotent: a stored key returns the earlier result without a second POST, and a create whose outcome is
unknown (timeout / 5xx) is looked up by its tagged name before anything is retried.
The PRACTICE account is a simulated Graph API (PracticeGraph) behind httpx.MockTransport: no network, no real Meta account,
no money. Delivery is simulated at 1 real minute = 1 day so a launch shows results in minutes."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, re, threading, time, urllib.parse, uuid
import httpx
from . import db
from .live import net

VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")
BASE = "https://graph.facebook.com"
THROTTLE = {4, 17, 32, 613, 80000, 80001, 80002, 80003, 80004, 80005, 80006, 80008, 80009, 80014}
TRANSIENT = {1, 2}
ZERO_DECIMAL = {"JPY", "KRW", "CLP", "COP", "CRC", "HUF", "ISK", "IDR", "PYG", "TWD", "VND"}
SYMBOL = {"GBP": "£", "USD": "$", "EUR": "€", "AUD": "A$", "CAD": "C$", "NZD": "NZ$"}

SCHEMA = ["""CREATE TABLE IF NOT EXISTS meta_calls(id INTEGER PRIMARY KEY, ts REAL, mode TEXT, account TEXT, op TEXT, method TEXT, path TEXT,
             fields TEXT, status INTEGER, code INTEGER, subcode INTEGER, fbtrace TEXT, ms INTEGER, attempt INTEGER, idem TEXT, result_id TEXT, error TEXT)""",
          "CREATE TABLE IF NOT EXISTS meta_idem(k TEXT PRIMARY KEY, op TEXT, result TEXT, created REAL)",
          "CREATE TABLE IF NOT EXISTS meta_practice(id TEXT PRIMARY KEY, account TEXT, kind TEXT, parent TEXT, data TEXT, created REAL)"]
def init():
    for s in SCHEMA: db.x(s)

def minor(amount, currency):  return int(round(float(amount) * (1 if (currency or "").upper() in ZERO_DECIMAL else 100)))
def major(v, currency):
    try: return None if v in (None, "") else round(int(v) / (1 if (currency or "").upper() in ZERO_DECIMAL else 100), 2)
    except (TypeError, ValueError): return None
def money(v, currency="GBP"):
    s = SYMBOL.get((currency or "").upper(), (currency or "") + " ")
    return f"{s}{v:,.0f}" if float(v) == int(float(v)) else f"{s}{v:,.2f}"

# ------------------------------------------------------------------ errors
class MetaError(Exception):
    def __init__(self, message, code=None, subcode=None, status=None, fix="", retryable=False, fbtrace=None, title="", kind="error"):
        super().__init__(message)
        self.code, self.subcode, self.status, self.fix, self.retryable, self.fbtrace, self.title, self.kind = code, subcode, status, fix, retryable, fbtrace, title, kind
    def public(self):
        return {"message": str(self), "fix": self.fix, "code": self.code, "subcode": self.subcode, "kind": self.kind, "fbtrace": self.fbtrace}

def map_error(status, body):
    e = (body or {}).get("error") or {}
    code, sub = e.get("code"), e.get("error_subcode")
    try: code = int(code) if code is not None else None
    except (TypeError, ValueError): code = None
    umsg = e.get("error_user_msg") or ""; utitle = e.get("error_user_title") or ""
    raw = net.redact(str(e.get("message") or f"HTTP {status}"))[:240]
    tr = e.get("fbtrace_id")
    def E(msg, fix, kind, retry=False): return MetaError(msg, code, sub, status, fix, retry, tr, utitle, kind)
    if code in (190, 102) or sub in (463, 467, 460):
        return E("Meta says the login token has expired or was revoked.", "Reconnect Meta (Connect Meta card) and choose the ad account again.", "auth")
    if code in THROTTLE or status == 429:
        return E("Meta is rate-limiting this ad account right now.", "Nothing to do: I back off and retry automatically.", "throttle", True)
    if code in TRANSIENT or (status and status >= 500 and code is None):
        return E("Meta had a temporary problem.", "I retry reads automatically; try the step again in a minute.", "transient", True)
    if code == 294 or (code and 200 <= code <= 299) or code == 10:
        return E("The Meta connection is missing a permission for this.", "The token needs ads_management and ads_read (and pages_manage_ads / pages_read_engagement for the Page), "
                 "and the system user must be assigned to this ad account and Page in Business Settings.", "permission")
    if code == 368:
        return E("Meta has temporarily blocked this action for policy reasons.", "Check Account Quality in Business Settings, fix any flagged ad, then try again.", "policy")
    if code == 2635:
        return E("This Graph API version is no longer accepted.", "Update OPERATOR_META_GRAPH_VERSION to the current version.", "version")
    if sub in (1359188,) or re.search(r"payment method|funding source", umsg + raw, re.I):
        return E("The ad account has no valid payment method.", "Add a payment method in Meta Billing, then approve the launch again.", "billing")
    if sub in (1885272, 1885650) or re.search(r"budget.{0,30}(too low|minimum)", umsg + raw, re.I):
        return E("The daily budget is below Meta's minimum for this ad account.", "Raise the daily budget per ad set (or use fewer ad sets) and try again.", "budget")
    if re.search(r"disabled|account.{0,20}(closed|restricted)", umsg + raw, re.I) and code in (100, 1487, 2500, None):
        return E("Meta says this ad account is disabled or restricted.", "Open Account Quality in Business Settings to see why; nothing can run until Meta re-enables it.", "account")
    if code == 100:
        return E(f"Meta rejected a setting: {umsg or raw}", "I'll show which field; change it in the request (e.g. budget, dates, audience) and try again.", "invalid")
    return E(f"Meta returned an error: {umsg or raw}", "Try again; if it repeats, the trace id below lets Meta support find it.", "error")

# ------------------------------------------------------------------ client
_LOGL = threading.Lock()
class Graph:
    def __init__(self, token, app_secret=None, *, account=None, mode="live", transport=None, tenant="-", currency="GBP", attempts=5):
        if not token: raise MetaError("No Meta token.", fix="Connect Meta first.", kind="auth")
        self._t, self._s = token, app_secret
        self.account, self.mode, self.transport, self.tenant, self.currency, self.attempts = account, mode, transport, tenant, currency, attempts
        self.version = VERSION
    def _auth(self):
        a = {"access_token": self._t}
        if self._s: a["appsecret_proof"] = hmac.new(self._s.encode(), self._t.encode(), hashlib.sha256).hexdigest()
        return a
    def _log(self, **kw):
        try:
            db.x("INSERT INTO meta_calls(ts,mode,account,op,method,path,fields,status,code,subcode,fbtrace,ms,attempt,idem,result_id,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                 (time.time(), self.mode, self.account or "", kw.get("op", ""), kw.get("method", ""), kw.get("path", ""), kw.get("fields", ""), kw.get("status"), kw.get("code"),
                  kw.get("subcode"), kw.get("fbtrace"), kw.get("ms"), kw.get("attempt"), kw.get("idem"), kw.get("result_id"), (kw.get("error") or "")[:300]))
        except Exception: pass
    def _sleep_for(self, r, i):
        try:
            h = json.loads((r.headers.get("x-business-use-case-usage") if r is not None else None) or "{}")
            t = max([int(x.get("estimated_time_to_regain_access") or 0) for v in h.values() for x in (v if isinstance(v, list) else [v])] or [0])
            if t: return min(300, t * 60)
        except (ValueError, AttributeError, TypeError): pass
        return min(60, 2 ** i)
    def request(self, method, path, *, op="", params=None, data=None, files=None, write=None, idem=None, lookup=None):
        """One Graph call with backoff and audit. lookup(): for creates whose outcome is unknown, returns the object if it exists."""
        write = (method != "GET") if write is None else write
        if write and op != "revoke_permissions":   # WIRING 2026-11-23: Ramsey Ads is never written, in any mode
            from . import test_accounts as _TA
            _why = _TA.meta_write_ok(self.account, f"{path} {json.dumps(data or params or {}, default=str)[:2000]}")
            if _why:
                self._log(op=op, method=method, path=re.sub(r"^https?://[^/]+", "", path), status=0, error="blocked: protected account")
                raise MetaError(_why, status=None, fix="Pick the sandbox or another ad account.", kind="protected")
        if write and op != "revoke_permissions":   # hardening2: no approved spend_guard ticket -> no ad write, practice or live
            from . import spend_guard as _SG
            _SG.require(f"meta_graph:{op}", spends=_SG.write_spends(data) if not files and "adimages" not in path else False)
        if write and self.mode == "live" and op != "revoke_permissions":   # revoking our own grant only ever reduces access
            from .live import meta as _LM
            if _LM.read_only():
                self._log(op=op, method=method, path=re.sub(r"^https?://[^/]+", "", path), status=0, error="blocked: Meta read-only")
                raise MetaError(str(_LM.MetaReadOnly()), status=None, fix="Turn on Meta changes in Settings; each change still waits for your approval.", kind="read_only")
            _m = re.match(r"^(?:https?://[^/]+/v[\d.]+/)?/?(act_\d+)", path)
            if not self.account or self.account not in _LM.allowlist() or (_m and _m.group(1) != self.account):
                self._log(op=op, method=method, path=re.sub(r"^https?://[^/]+", "", path), status=0, error="blocked: account not on allowlist")
                raise MetaError("That ad account isn't on this workspace's allowlist, so I won't change anything there.", status=None,
                                fix="Only the ad account you selected in Settings can be changed.", kind="allowlist")
        url = path if path.startswith("http") else f"{BASE}/{self.version}/{path.lstrip('/')}"
        lpath = re.sub(r"^https?://[^/]+", "", url)
        keys = ",".join(sorted((params or data or {}).keys()))[:300]
        net.bucket(f"{self.tenant}|meta|{self.account}", rate=8.0, cap=16).take()
        last = None
        for i in range(self.attempts):
            t0 = time.time(); r = None
            q = {**(params or {}), **self._auth()} if method == "GET" or files else dict(params or {})
            body = None if method == "GET" else {**{k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in (data or {}).items()}, **({} if files else self._auth())}
            try:
                with httpx.Client(transport=self.transport or net._TRANSPORT, timeout=60.0 if files else 25.0) as c:
                    r = c.request(method, url, params=q or None, data=body, files=files)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as e:
                last = MetaError("Couldn't reach Meta.", fix="Check the connection and try again.", retryable=True, kind="network")
                self._log(op=op, method=method, path=lpath, fields=keys, status=0, ms=int((time.time() - t0) * 1000), attempt=i + 1, idem=idem, error=type(e).__name__)
            except httpx.TimeoutException as e:
                last = MetaError("Meta didn't answer in time.", fix="Try again in a minute.", retryable=True, kind="network")
                self._log(op=op, method=method, path=lpath, fields=keys, status=0, ms=int((time.time() - t0) * 1000), attempt=i + 1, idem=idem, error=type(e).__name__)
                if write:
                    found = lookup() if lookup else None
                    if found: return found
                    if not lookup: raise last
            else:
                try: j = r.json()
                except ValueError: j = {}
                ms = int((time.time() - t0) * 1000)
                if r.status_code < 400 and not (isinstance(j, dict) and j.get("error")):
                    self._log(op=op, method=method, path=lpath, fields=keys, status=r.status_code, ms=ms, attempt=i + 1, idem=idem, result_id=str((j or {}).get("id") or "")[:60])
                    self._usage(r); return j
                err = map_error(r.status_code, j if isinstance(j, dict) else {}); last = err
                self._log(op=op, method=method, path=lpath, fields=keys, status=r.status_code, code=err.code, subcode=err.subcode, fbtrace=err.fbtrace, ms=ms, attempt=i + 1, idem=idem, error=str(err))
                if not err.retryable: raise err
                if write and err.kind == "transient":       # a 5xx on a write: Meta may have run it. Look before retrying.
                    found = lookup() if lookup else None
                    if found: return found
                    if not lookup: raise err
            if i < self.attempts - 1: net._SLEEP(self._sleep_for(r, i))
        raise last
    def _usage(self, r):
        h = r.headers.get("x-business-use-case-usage") or r.headers.get("x-ad-account-usage") or r.headers.get("x-app-usage")
        if not h: return
        try: v = json.loads(h)
        except ValueError: return
        nums = []
        def walk(o):
            if isinstance(o, dict):
                for k, x in o.items():
                    if k in ("call_count", "total_time", "total_cputime", "acc_id_util_pct") and isinstance(x, (int, float)): nums.append(x)
                    else: walk(x)
            elif isinstance(o, list): [walk(x) for x in o]
        walk(v)
        if nums and max(nums) >= 90: net._SLEEP(5)

    # ---- reads
    def get(self, path, op="read", **params): return self.request("GET", path, op=op, params=params)
    def paged(self, path, op="read", max_pages=20, **params):
        out, j = [], self.get(path, op=op, **params)
        for _ in range(max_pages):
            out += j.get("data", [])
            nxt = (j.get("paging") or {}).get("cursors", {}).get("after") if (j.get("paging") or {}).get("next") else None
            if not nxt: break
            j = self.get(path, op=op, **{**params, "after": nxt})
        return out
    def me(self): return self.get("me", op="me", fields="id,name")
    def ad_accounts(self): return self.paged("me/adaccounts", op="list_ad_accounts", fields="id,name,currency,account_status,timezone_name", limit=100)
    def pages(self): return self.paged("me/accounts", op="list_pages", fields="id,name", limit=100)
    def pixels(self, account): return self.paged(f"{account}/adspixels", op="list_pixels", fields="id,name", limit=100)
    def account_info(self, account=None):
        return self.get(account or self.account, op="ad_account", fields="id,name,currency,account_status,timezone_name,amount_spent,spend_cap")

    # ---- idempotent creates
    def _idem_get(self, k):
        r = db.q("SELECT result FROM meta_idem WHERE k=?", (k,), one=True); return json.loads(r["result"]) if r else None
    def _idem_put(self, k, op, res): db.x("INSERT OR REPLACE INTO meta_idem(k,op,result,created) VALUES(?,?,?,?)", (k, op, json.dumps(res), time.time()))
    def create(self, edge, data, idem, op=None):
        """POST {account}/{edge}. Same idem key -> same object, never a duplicate."""
        k = f"{self.mode}|{self.account}|{edge}|{idem}"
        hit = self._idem_get(k)
        if hit: self._log(op=op or f"create_{edge}", method="POST", path=f"/{self.account}/{edge}", status=200, idem=idem, result_id=str(hit.get("id") or ""), error="idempotent replay"); return hit
        name = data.get("name")
        def lookup():
            if not name or edge not in ("campaigns", "adsets", "ads", "adcreatives"): return None
            try:
                for o in self.paged(f"{self.account}/{edge}", op=f"lookup_{edge}", fields="id,name", limit=100, max_pages=3):
                    if o.get("name") == name: return {"id": o["id"], "recovered": True}
            except MetaError: return None
            return None
        res = self.request("POST", f"{self.account}/{edge}", op=op or f"create_{edge}", data=data, idem=idem, lookup=lookup)
        self._idem_put(k, op or edge, res); return res
    def update(self, obj_id, op, **data): return self.request("POST", obj_id, op=op, data=data)

    # ---- assets
    def upload_image(self, path, idem):
        raw = open(path, "rb").read()
        k = f"{self.mode}|{self.account}|adimages|{hashlib.sha256(raw).hexdigest()[:24]}"
        hit = self._idem_get(k)
        if hit: return hit
        j = self.request("POST", f"{self.account}/adimages", op="upload_image", data={"bytes": base64.b64encode(raw).decode(), "name": os.path.basename(path)[:60]}, write=True, idem=idem,
                         lookup=lambda: None)
        img = next(iter((j.get("images") or {}).values()), {})
        if not img.get("hash"): raise MetaError("Meta didn't return an image hash.", fix="Try the upload again.", kind="upload")
        res = {"hash": img["hash"], "url": img.get("url")}; self._idem_put(k, "upload_image", res); return res
    def upload_video(self, path, idem, wait=180):
        raw_hash = hashlib.sha256(open(path, "rb").read()).hexdigest()[:24]
        k = f"{self.mode}|{self.account}|advideos|{raw_hash}"
        hit = self._idem_get(k)
        if not hit:
            with open(path, "rb") as f:
                j = self.request("POST", f"{self.account}/advideos", op="upload_video", data={"name": os.path.basename(path)[:60]},
                                 files={"source": (os.path.basename(path), f, "video/mp4")}, write=True, idem=idem, lookup=lambda: None)
            if not j.get("id"): raise MetaError("Meta didn't return a video id.", fix="Try the upload again.", kind="upload")
            hit = {"id": j["id"]}; self._idem_put(k, "upload_video", hit)
        t0 = time.time()
        while time.time() - t0 < wait:
            st = (self.get(hit["id"], op="video_status", fields="status").get("status") or {})
            vs = st.get("video_status")
            if vs == "ready": return {**hit, "ready": True}
            if vs == "error": raise MetaError("Meta couldn't process the video.", fix="Re-export it as an H.264 MP4 and try again.", kind="upload")
            net._SLEEP(5)
        return {**hit, "ready": False}

# ------------------------------------------------------------------ PRACTICE Graph (simulated, in-app, labelled)
PRACTICE_TOKEN = "practice-token-not-a-secret"
PRACTICE_PAGE = {"id": "pg_PRACTICE", "name": "PRACTICE Page (simulated)"}
PRACTICE_PIXEL = {"id": "px_PRACTICE", "name": "PRACTICE Pixel (simulated)"}
CLOCK = time.time
SIM_SECS_PER_DAY = float(os.environ.get("OPERATOR_META_PRACTICE_SECS_PER_DAY", "60"))

def practice_account_id():
    from . import tenancy
    t = tenancy.current() or {}
    return f"act_PRACTICE_{re.sub(r'[^A-Za-z0-9]', '', str(t.get('id') or 'owner'))[:12]}"

class PracticeGraph:
    """Enough of the Marketing API to run a campaign end to end: validates required fields like Meta does, keeps objects in
    meta_practice, and simulates delivery for ACTIVE ad sets. fail_next lets tests inject any Meta error on any path."""
    def __init__(self, now=None, token=PRACTICE_TOKEN, account=None, secret=None, currency="GBP"):
        self.now = now or (lambda: CLOCK()); self.requests = []; self.fail_next = []   # (path_regex, status, body, headers)
        self.token, self.account, self.secret, self.currency = token, account, secret, currency
    def _err(self, status, code, msg, sub=None, user_msg=None):
        e = {"message": msg, "type": "OAuthException", "code": code, "fbtrace_id": "PRACTICE" + uuid.uuid4().hex[:8]}
        if sub: e["error_subcode"] = sub
        if user_msg: e["error_user_msg"] = user_msg
        return httpx.Response(status, json={"error": e})
    def _put(self, i, account, kind, parent, data):
        db.x("INSERT OR REPLACE INTO meta_practice(id,account,kind,parent,data,created) VALUES(?,?,?,?,?,?)", (i, account, kind, parent, json.dumps(data), self.now()))
    def _get(self, i):
        r = db.q("SELECT * FROM meta_practice WHERE id=?", (i,), one=True)
        if not r: return None
        d = json.loads(r["data"]); d.update(id=r["id"], _kind=r["kind"], _parent=r["parent"], _account=r["account"]); return d
    def _list(self, account, kind):
        return [self._get(r["id"]) for r in db.q("SELECT id FROM meta_practice WHERE account=? AND kind=? ORDER BY created, id", (account, kind))]
    def handle(self, req: httpx.Request):
        init()
        q = dict(urllib.parse.parse_qsl(req.url.query.decode()))
        ctype = req.headers.get("content-type", "")
        form = {}
        if req.method in ("POST", "DELETE"):
            if "multipart" in ctype:
                body = req.read(); form = {m.group(1): m.group(2).decode(errors="ignore") for m in re.finditer(rb'name="([^"]+)"\r\n\r\n(.*?)\r\n--', body, re.S)
                                           if m.group(1).decode() != "source"}
                form = {k.decode() if isinstance(k, bytes) else k: v for k, v in form.items()}; form["_file"] = b'name="source"' in body
            elif req.content: form = dict(urllib.parse.parse_qsl(req.content.decode()))
        a = {**q, **form}
        path = re.sub(r"^/v\d+\.\d+/", "", req.url.path)
        self.requests.append({"method": req.method, "path": path, "args": {k: v for k, v in a.items() if k not in ("access_token", "appsecret_proof", "bytes")}})
        for n, (rx, st, body, hdr) in enumerate(self.fail_next):
            if re.search(rx, f"{req.method} {path}"):
                self.fail_next.pop(n); return httpx.Response(st, json=body, headers=hdr or {})
        if a.get("access_token") != self.token: return self._err(400, 190, "Invalid OAuth access token")
        if self.secret and a.get("appsecret_proof") != hmac.new(self.secret.encode(), self.token.encode(), hashlib.sha256).hexdigest():
            return self._err(400, 100, "Invalid appsecret_proof provided in the API argument")
        J = lambda k: json.loads(a[k]) if isinstance(a.get(k), str) and a[k][:1] in "[{" else a.get(k)
        acct = self.account or practice_account_id()
        parts = path.strip("/").split("/")
        if req.method == "DELETE" and parts == ["me", "permissions"]:
            self.revoked = True; return httpx.Response(200, json={"success": True})
        if req.method == "GET":
            if parts == ["me"]: return httpx.Response(200, json={"id": "u_PRACTICE", "name": "PRACTICE user"})
            if parts == ["me", "adaccounts"]: return httpx.Response(200, json={"data": [self._acct(acct)]})
            if parts == ["me", "accounts"]: return httpx.Response(200, json={"data": [PRACTICE_PAGE]})
            if len(parts) == 2 and parts[1] == "adspixels": return httpx.Response(200, json={"data": [PRACTICE_PIXEL]})
            if len(parts) == 1 and parts[0] == acct: return httpx.Response(200, json=self._acct(acct))
            if len(parts) == 2 and parts[1] in ("campaigns", "adsets", "ads", "adcreatives"):
                kind = parts[1][:-1]
                return httpx.Response(200, json={"data": [self._pub(o) for o in self._list(parts[0], kind)]})
            if len(parts) == 2 and parts[1] == "stats": return httpx.Response(200, json={"data": []})
            if len(parts) == 2 and parts[1] == "insights":
                own = self._get(parts[0])
                if parts[0] != acct and not own: return self._err(400, 100, f"Object with ID '{parts[0]}' does not exist")
                rows = self._insights(acct, a.get("level", "adset"))
                return httpx.Response(200, json={"data": [r for r in rows if parts[0] == acct or r["campaign_id"] == parts[0] or r["adset_id"] == parts[0]]})
            if len(parts) == 1:
                o = self._get(parts[0])
                if not o: return self._err(400, 100, f"Unsupported get request. Object with ID '{parts[0]}' does not exist")
                if o["_kind"] == "video": return httpx.Response(200, json={"id": o["id"], "status": {"video_status": "ready"}})
                return httpx.Response(200, json=self._pub(o))
            return self._err(400, 100, "Unknown path")
        # POST
        if len(parts) == 2 and parts[0] == acct:
            edge = parts[1]
            if edge == "adimages":
                if not a.get("bytes"): return self._err(400, 100, "Invalid parameter", user_msg="No image bytes")
                h = hashlib.md5(a["bytes"].encode()).hexdigest(); return httpx.Response(200, json={"images": {a.get("name", "img"): {"hash": h, "url": f"practice://{h}"}}})
            if edge == "advideos":
                if not form.get("_file") and not a.get("file_url"): return self._err(400, 100, "Invalid parameter", user_msg="No video file")
                i = "vid_" + uuid.uuid4().hex[:10]; self._put(i, acct, "video", None, {"name": a.get("name")}); return httpx.Response(200, json={"id": i})
            if edge == "campaigns":
                miss = [k for k in ("name", "objective", "special_ad_categories", "status") if k not in a]
                if miss: return self._err(400, 100, "Invalid parameter", user_msg=f"Missing {', '.join(miss)}")
                if a["objective"] not in ("OUTCOME_LEADS", "OUTCOME_TRAFFIC", "OUTCOME_SALES", "OUTCOME_AWARENESS", "OUTCOME_ENGAGEMENT"):
                    return self._err(400, 100, "Invalid parameter", user_msg="Objective is invalid")
                if "daily_budget" not in a and "is_adset_budget_sharing_enabled" not in a:
                    return self._err(400, 100, "Invalid parameter", 4834011, "Set is_adset_budget_sharing_enabled when the budget is on the ad sets")
                i = "cmp_" + uuid.uuid4().hex[:10]
                self._put(i, acct, "campaign", None, {"name": a["name"], "objective": a["objective"], "status": a["status"], "buying_type": a.get("buying_type", "AUCTION")})
                return httpx.Response(200, json={"id": i})
            if edge == "adsets":
                miss = [k for k in ("name", "campaign_id", "billing_event", "optimization_goal", "targeting", "status") if k not in a]
                if "daily_budget" not in a and "lifetime_budget" not in a: miss.append("daily_budget")
                if miss: return self._err(400, 100, "Invalid parameter", user_msg=f"Missing {', '.join(miss)}")
                if not self._get(a["campaign_id"]): return self._err(400, 100, "Invalid parameter", user_msg="Campaign does not exist")
                if int(a.get("daily_budget") or 10 ** 9) < 100: return self._err(400, 100, "Invalid parameter", 1885272, "Your budget is too low. The minimum budget for this ad set is £1.00.")
                t = J("targeting") or {}
                if not (t.get("geo_locations") or {}).get("countries"): return self._err(400, 100, "Invalid parameter", user_msg="Targeting needs a location")
                if "targeting_automation" not in t: return self._err(400, 100, "Invalid parameter", 1870227, "Set advantage_audience to 1 or 0")
                if a["optimization_goal"] == "OFFSITE_CONVERSIONS" and not (J("promoted_object") or {}).get("pixel_id"):
                    return self._err(400, 100, "Invalid parameter", user_msg="A conversion ad set needs a pixel and event")
                i = "as_" + uuid.uuid4().hex[:10]
                self._put(i, acct, "adset", a["campaign_id"], {"name": a["name"], "campaign_id": a["campaign_id"], "status": a["status"], "daily_budget": a.get("daily_budget"),
                          "optimization_goal": a["optimization_goal"], "targeting": t, "start_time": a.get("start_time"), "end_time": a.get("end_time"), "acc": {}, "since": None})
                return httpx.Response(200, json={"id": i})
            if edge == "adcreatives":
                spec = J("object_story_spec") or {}
                if not spec.get("page_id"): return self._err(400, 100, "Invalid parameter", user_msg="Creative needs a Page")
                if not (spec.get("link_data") or spec.get("video_data")): return self._err(400, 100, "Invalid parameter", user_msg="Creative needs link_data or video_data")
                i = "cr_" + uuid.uuid4().hex[:10]; self._put(i, acct, "adcreative", None, {"name": a.get("name"), "spec": spec}); return httpx.Response(200, json={"id": i})
            if edge == "ads":
                miss = [k for k in ("name", "adset_id", "creative", "status") if k not in a]
                if miss: return self._err(400, 100, "Invalid parameter", user_msg=f"Missing {', '.join(miss)}")
                ad_set = self._get(a["adset_id"])
                if not ad_set: return self._err(400, 100, "Invalid parameter", user_msg="Ad set does not exist")
                i = "ad_" + uuid.uuid4().hex[:10]
                self._put(i, acct, "ad", a["adset_id"], {"name": a["name"], "adset_id": a["adset_id"], "campaign_id": ad_set["campaign_id"], "status": a["status"], "creative": J("creative")})
                return httpx.Response(200, json={"id": i})
        if len(parts) == 1:
            o = self._get(parts[0])
            if not o: return self._err(400, 100, f"Object with ID '{parts[0]}' does not exist")
            d = {k: v for k, v in o.items() if not k.startswith("_") and k != "id"}
            if "status" in a:
                if a["status"] not in ("ACTIVE", "PAUSED", "ARCHIVED", "DELETED"): return self._err(400, 100, "Invalid parameter", user_msg="Bad status")
                if o["_kind"] == "adset": self._accrue(o, d)
                d["status"] = a["status"]
                if o["_kind"] == "adset" and a["status"] == "ACTIVE": d["since"] = self.now()
            if "daily_budget" in a:
                if int(a["daily_budget"]) < 100: return self._err(400, 100, "Invalid parameter", 1885272, "Your budget is too low.")
                if o["_kind"] == "adset": self._accrue(o, d); d["since"] = self.now() if d.get("status") == "ACTIVE" else d.get("since")
                d["daily_budget"] = a["daily_budget"]
            self._put(o["id"], o["_account"], o["_kind"], o["_parent"], d)
            return httpx.Response(200, json={"success": True})
        return self._err(400, 100, "Unknown path")
    def _acct(self, acct):
        return {"id": acct, "name": "PRACTICE ad account (simulated: no real Meta account, no money)" if not self.account else "Test account", "currency": self.currency, "account_status": 1, "timezone_name": "Europe/London", "amount_spent": "0"}
    def _pub(self, o):
        d = {k: v for k, v in o.items() if not k.startswith("_") and k not in ("acc", "since")}; d["effective_status"] = self._eff(o); return d
    def _eff(self, o):
        if o.get("status") != "ACTIVE": return o.get("status")
        par = self._get(o.get("campaign_id")) if o["_kind"] in ("adset", "ad") else None
        if par and par.get("status") != "ACTIVE": return "CAMPAIGN_PAUSED"
        return "ACTIVE"
    def _live_days(self, o):
        if self._eff(o) != "ACTIVE" or not o.get("since"): return 0.0
        return max(0.0, (self.now() - float(o["since"])) / SIM_SECS_PER_DAY)
    def _accrue(self, o, d):
        days = self._live_days(o)
        if days <= 0: return
        acc = dict(d.get("acc") or {}); acc["spend"] = acc.get("spend", 0) + days * int(o.get("daily_budget") or 0) / 100
        acc["days"] = acc.get("days", 0) + days; d["acc"] = acc
    def _insights(self, acct, level):
        rows = []
        for o in self._list(acct, "adset"):
            acc = o.get("acc") or {}; days = min(14.0, acc.get("days", 0) + self._live_days(o))
            spend = round(min(acc.get("spend", 0) + self._live_days(o) * int(o.get("daily_budget") or 0) / 100, 14 * int(o.get("daily_budget") or 0) / 100), 2)
            if spend <= 0: continue
            h = int(hashlib.md5(o["id"].encode()).hexdigest(), 16)
            sibs = sorted(x["id"] for x in self._list(acct, "adset") if x.get("campaign_id") == o.get("campaign_id"))
            k = sibs.index(o["id"]) if o["id"] in sibs else 0
            # practice spread so every rule can be seen: first ad set wins, second loses, the rest land in between (+ small jitter)
            base = [0.96, 0.08, 0.6, 0.75, 0.3][k % 5] + ((h % 7) - 3) / 100
            q = (o.get("targeting") or {}).get("_practice_q", max(0.0, min(1.0, base)))    # 0 = worst, 1 = best (tests can pin it)
            ctr = 0.6 + 3.0 * q; cpm = 14 - 6 * q; cpl = None if q < 0.2 else 120 - 100 * q
            impr = int(spend / cpm * 1000); clicks = int(impr * ctr / 100); leads = int(round(spend / cpl)) if cpl else 0
            rows.append({"adset_id": o["id"], "adset_name": o["name"], "campaign_id": o["campaign_id"], "spend": f"{spend:.2f}", "impressions": str(impr),
                         "clicks": str(clicks), "inline_link_clicks": str(int(clicks * .8)), "frequency": f"{1 + days / 6:.2f}", "account_currency": "GBP",
                         "actions": [{"action_type": "lead", "value": str(leads)}] if leads else [], "date_start": "", "date_stop": ""})
        return rows

_PRACTICE = None      # tests may pin one PracticeGraph to inspect requests / inject errors
def practice_graph():
    return Graph(PRACTICE_TOKEN, None, account=practice_account_id(), mode="practice", transport=httpx.MockTransport((_PRACTICE or PracticeGraph()).handle), currency="GBP")
