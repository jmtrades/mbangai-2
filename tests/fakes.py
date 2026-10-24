"""Network-boundary doubles: a fake Meta Graph API and a fake Google (OAuth + Calendar), served through httpx.MockTransport.
The product code under test is the real live code (operator_ai/live/*); only the far end of the wire is fake.
Every request is recorded so tests can prove what did (and did not) leave the app."""
import json, urllib.parse, hashlib, hmac
import httpx

class FakeMeta:
    """Tokens are scoped: each token sees only its own ad accounts and leads (so a cross-tenant call fails like real Meta)."""
    def __init__(self):
        self.tokens = {}            # token -> {"secret", "accounts": set, "leads": {id: lead}}
        self.objects = {}           # id -> obj
        self.fail_next = []         # list of (status, body, headers) returned before normal handling
        self.created_status = "PAUSED"
        self.n = 0
        self.requests = []
    def add_tenant(self, token, secret, accounts=(), leads=None):
        self.tokens[token] = {"secret": secret, "accounts": set(accounts), "leads": dict(leads or {})}
    def _err(self, status, code, msg="error"):
        return httpx.Response(status, json={"error": {"message": msg, "type": "OAuthException", "code": code}})
    def handle(self, req: httpx.Request):
        q = dict(urllib.parse.parse_qsl(req.url.query.decode()))
        form = dict(urllib.parse.parse_qsl(req.content.decode())) if req.method == "POST" and req.content else {}
        args = {**q, **form}
        self.requests.append({"method": req.method, "path": req.url.path, "args": {k: v for k, v in args.items() if k not in ("access_token", "appsecret_proof")}})
        if self.fail_next:
            st, body, hdr = self.fail_next.pop(0); return httpx.Response(st, json=body, headers=hdr or {})
        tok = args.get("access_token"); t = self.tokens.get(tok)
        if not t: return self._err(400, 190, "Invalid OAuth access token")
        want = hmac.new(t["secret"].encode(), tok.encode(), hashlib.sha256).hexdigest()
        if args.get("appsecret_proof") != want: return self._err(400, 100, "Invalid appsecret_proof")
        parts = req.url.path.strip("/").split("/")[1:]          # drop version
        head = parts[0]
        if head.startswith("act_"):
            if head not in t["accounts"]: return self._err(403, 200, "no permission for ad account")
            if len(parts) == 1: return httpx.Response(200, json={"id": head, "name": "Fake Account", "currency": "GBP", "account_status": 1})
            edge = parts[1]
            if edge == "insights":
                return httpx.Response(200, json={"data": [
                    {"adset_id": "as1", "adset_name": "UK coaches", "campaign_id": "c0", "spend": "120.00", "impressions": "10000", "clicks": "250",
                     "actions": [{"action_type": "lead", "value": "8"}], "account_currency": "GBP"},
                    {"adset_id": "as2", "adset_name": "No leads", "campaign_id": "c0", "spend": "30", "impressions": "0", "clicks": "0"}],
                    "paging": {"cursors": {"after": "x"}}}, headers={"x-business-use-case-usage": json.dumps({"1": [{"call_count": 12, "total_time": 3}]})})
            if edge in ("campaigns", "adsets", "ads"):
                if req.method == "GET":
                    return httpx.Response(200, json={"data": [o for o in self.objects.values() if o["account"] == head and o["edge"] == edge]})
                self.n += 1; oid = f"{edge[:-1]}_{self.n}"
                self.objects[oid] = {"id": oid, "account": head, "edge": edge, "name": args.get("name"),
                                     "status": self.created_status if args.get("status") == "PAUSED" else args.get("status", "ACTIVE")}
                return httpx.Response(200, json={"id": oid})
            if edge == "adcreatives":
                self.n += 1; return httpx.Response(200, json={"id": f"cr_{self.n}"})
        if head in t["leads"]:
            return httpx.Response(200, json=t["leads"][head])
        if head in self.objects:
            o = self.objects[head]
            if o["account"] not in t["accounts"]: return self._err(403, 200)
            if req.method == "POST":
                if "status" in args: o["status"] = args["status"]
                return httpx.Response(200, json={"success": True})
            return httpx.Response(200, json={k: o[k] for k in ("id", "name", "status")})
        return self._err(400, 100, "Unsupported get request")      # e.g. another tenant's lead id

class FakeGoogle:
    def __init__(self):
        self.accounts = {}          # refresh_token -> {"client_secret", "calendar": "primary", "busy": [], "events": {}}
        self.access = {}            # access token -> refresh token
        self.requests = []
        self.fail_next = []
    def add_account(self, refresh_token, client_secret, busy=()):
        self.accounts[refresh_token] = {"client_secret": client_secret, "busy": list(busy), "events": {}}
    def handle(self, req: httpx.Request):
        body = req.content.decode() if req.content else ""
        self.requests.append({"method": req.method, "host": req.url.host, "path": req.url.path, "query": dict(urllib.parse.parse_qsl(req.url.query.decode())),
                              "json": json.loads(body) if body.startswith("{") else None})
        if self.fail_next:
            st, b, hdr = self.fail_next.pop(0); return httpx.Response(st, json=b, headers=hdr or {})
        if req.url.host == "oauth2.googleapis.com":
            f = dict(urllib.parse.parse_qsl(body)); a = self.accounts.get(f.get("refresh_token"))
            if not a or a["client_secret"] != f.get("client_secret"): return httpx.Response(400, json={"error": "invalid_grant"})
            tok = f"ya29.fake-{len(self.access)}"; self.access[tok] = f["refresh_token"]
            return httpx.Response(200, json={"access_token": tok, "expires_in": 3599, "token_type": "Bearer"})
        auth = req.headers.get("authorization", "")[7:]; rt = self.access.get(auth)
        if not rt: return httpx.Response(401, json={"error": {"code": 401}})
        acct = self.accounts[rt]
        if req.url.path.endswith("/freeBusy"):
            j = json.loads(body); cid = j["items"][0]["id"]
            busy = acct["busy"] + [{"start": e["start"]["dateTime"], "end": e["end"]["dateTime"]} for e in acct["events"].values()]
            return httpx.Response(200, json={"calendars": {cid: {"busy": busy}}})
        if "/events" in req.url.path:
            if req.method == "POST":
                ev = json.loads(body)
                if ev["id"] in acct["events"]: return httpx.Response(409, json={"error": {"code": 409, "message": "The requested identifier already exists."}})
                ev = {**ev, "status": "confirmed", "htmlLink": f"https://calendar.example/{ev['id']}"}; acct["events"][ev["id"]] = ev
                return httpx.Response(200, json=ev)
            eid = req.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=acct["events"][eid]) if eid in acct["events"] else httpx.Response(404, json={"error": {"code": 404}})
        return httpx.Response(200, json={"id": "primary", "timeZone": "Europe/London"})
    def inserts(self): return [r for r in self.requests if r["method"] == "POST" and r["path"].endswith("/events")]

class Wire:
    """Routes by host. Anything else is a hard failure (the test would be leaking to the real internet)."""
    def __init__(self, meta=None, google=None):
        self.meta, self.google, self.stray = meta or FakeMeta(), google or FakeGoogle(), []
    def __call__(self, req):
        h = req.url.host
        if h == "graph.facebook.com": return self.meta.handle(req)
        if h in ("oauth2.googleapis.com", "www.googleapis.com"): return self.google.handle(req)
        self.stray.append(str(req.url)); return httpx.Response(599, json={"error": "stray host blocked by test wire"})
    def install(self):
        from operator_ai.live import net
        net.set_transport(httpx.MockTransport(self)); net.set_sleep(lambda s: None); net._BUCKETS.clear()
        return self
    @staticmethod
    def uninstall():
        from operator_ai.live import net
        net.set_transport(None); net.set_sleep(None)
