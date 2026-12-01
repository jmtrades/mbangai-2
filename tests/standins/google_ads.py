"""S15: a recorded stand-in for googleads.googleapis.com (REST v26) and Google's OAuth token endpoint.

It mirrors Google's rules the sandbox run hit: the manager account (MANAGER) reports customer.manager = true and refuses every
mutate (campaigns cannot be created in a manager account); the test client under it (CLIENT) is a test account and accepts them.
Every request is recorded; a request that names a customer outside `allow` is answered 403 and recorded in `violations`.
All ids are fake."""
import itertools, re

MANAGER = "4445556667"      # the test manager (login-customer-id): digits only, as Google wants it
CLIENT = "1112223334"       # a test client account under the manager
PROD = "9998887776"         # stands for a customer this workspace must never touch


class GoogleAdsStandin:
    def __init__(self):
        self.allow = {MANAGER, CLIENT}
        self.accessible = [MANAGER, CLIENT]
        self.requests, self.violations, self.mutates = [], [], []
        self._n = itertools.count(1)
        self.customers = {MANAGER: {"id": MANAGER, "manager": True, "testAccount": True, "descriptiveName": "TEST Manager", "currencyCode": "GBP"},
                          CLIENT: {"id": CLIENT, "manager": False, "testAccount": True, "descriptiveName": "MBANG-TEST client", "currencyCode": "GBP"}}
        self.campaign_status = {}   # resource name -> status
        self.perf = [{"campaign": {"resourceName": f"customers/{CLIENT}/campaigns/701", "name": "MBANG-TEST search", "status": "PAUSED"},
                      "campaignBudget": {"amountMicros": "5000000"},
                      "metrics": {"impressions": "1200", "clicks": "48", "ctr": 0.04, "costMicros": "31500000", "conversions": 3.0}}]

    def sent(self, contains=""): return [r for r in self.requests if contains in r["path"]]
    def statuses(self):
        """Every status value sent in any mutate (create or update), in order."""
        out = []
        for m in self.mutates:
            for op in m["operations"]:
                for k in ("create", "update"):
                    if isinstance(op.get(k), dict) and "status" in op[k]: out.append((m["service"], k, op[k]["status"]))
        return out

    def handle(self, method, host, path, q, body, data, headers):
        self.requests.append({"method": method, "host": host, "path": path, "params": dict(q or {}), "json": body, "data": data,
                              "login_customer_id": headers.get("login-customer-id")})
        if host == "oauth2.googleapis.com":
            return 200, {"access_token": "ya29.TEST-NOT-REAL", "expires_in": 3599, "token_type": "Bearer", "scope": "https://www.googleapis.com/auth/adwords"}
        if not str(headers.get("Authorization") or headers.get("authorization") or "").endswith("ya29.TEST-NOT-REAL"):
            return 401, {"error": {"code": 401, "message": "Request had invalid authentication credentials.", "status": "UNAUTHENTICATED"}}
        if path.endswith("/customers:listAccessibleCustomers"):
            return 200, {"resourceNames": [f"customers/{c}" for c in self.accessible]}
        m = re.search(r"/customers/(\d+)/(.+)$", path)
        if not m: return 404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}}
        cust, rest = m.group(1), m.group(2)
        lc = str(headers.get("login-customer-id") or "")
        for x in (cust, lc):
            if x and x not in self.allow:
                self.violations.append(f"Google Ads {method} {path} named non-allowlisted customer {x}")
                return 403, {"error": {"code": 403, "message": "The caller does not have permission", "status": "PERMISSION_DENIED"}}
        if rest in ("googleAds:search", "googleAds:searchStream"):
            rows = self._gaql(cust, str((body or {}).get("query") or ""))
            return 200, ([{"results": rows}] if rest.endswith("Stream") else {"results": rows})
        if rest.endswith(":mutate"):
            svc = rest.split(":")[0]; ops = (body or {}).get("operations") or []
            if self.customers[cust]["manager"]:
                return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "Request contains an invalid argument.",
                                       "details": [{"errors": [{"errorCode": {"managerLinkError": "ACCOUNTS_NOT_COMPATIBLE_FOR_LINKING"},
                                                                "message": "Metrics and mutates cannot be requested for a manager account. To use this, issue the request against a client account under it."}]}]}}
            self.mutates.append({"customer": cust, "service": svc, "operations": ops})
            out = []
            for op in ops:
                if "create" in op:
                    rn = f"customers/{cust}/{svc}/{700 + next(self._n)}"
                    if svc == "campaigns": self.campaign_status[rn] = op["create"].get("status")
                    out.append({"resourceName": rn})
                else:
                    rn = (op.get("update") or {}).get("resourceName") or op.get("remove")
                    if svc == "campaigns" and "status" in (op.get("update") or {}): self.campaign_status[rn] = op["update"]["status"]
                    out.append({"resourceName": rn})
            return 200, {"results": out}
        return 404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}}

    def _gaql(self, cust, query):
        ql = " ".join(query.lower().split())
        if " from customer_client" in ql:
            if not self.customers[cust]["manager"]: return []
            return [{"customerClient": {"id": c["id"], "descriptiveName": c["descriptiveName"], "manager": c["manager"], "testAccount": c["testAccount"],
                                        "clientCustomer": f"customers/{c['id']}", "level": "1"}} for c in self.customers.values() if not c["manager"]]
        if " from customer" in ql:
            return [{"customer": dict(self.customers[cust], resourceName=f"customers/{cust}")}]
        if self.customers[cust]["manager"]: return []
        return self.perf
