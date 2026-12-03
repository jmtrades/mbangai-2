"""Web app builder: publishing a generated app to real hosting, behind the 'needs hosting approval' gate.

Nothing in this module spends money, creates accounts or calls a provider until BOTH are true:
  1. the platform owner has approved hosting (OPERATOR_WEBAPP_HOSTING names an adapter, e.g. "cloudflare"), and
  2. that adapter's credentials are present (adapter.configured()).
Until then publish() returns status "needs_hosting_approval" with a plain-language Beta label and does no network I/O.
The env var is only READ here; switching it on is Junior's decision (see docs/hosting/WEBAPPS_AND_DOMAINS.md).

Adapters
- CloudflareAdapter (recommended): one Workers for Platforms user Worker per app in a dispatch namespace, one D1 database per app,
  Cloudflare for SaaS custom hostnames for members' own domains. API shapes (Cloudflare API v4, Dec 2026 docs):
    POST /accounts/{acct}/d1/database {"name"}                                       -> result.uuid
    POST /accounts/{acct}/d1/database/{db}/query {"sql"}                              (applies schema.sql)
    PUT  /accounts/{acct}/workers/dispatch/namespaces/{ns}/scripts/{name}             multipart: metadata + worker.js module
    POST /zones/{zone}/custom_hostnames {"hostname", "ssl": {"method": "txt", "type": "dv"}}
    GET  /zones/{zone}/custom_hostnames/{id}                                          -> ownership_verification, ssl.validation_records, ssl.status
- RenderAdapter: a Render web service + Render Postgres per app via the Render API. Priced but not recommended (see the cost table);
  kept as an interface so the choice can change without touching callers.
The HTTP client is injectable so tests exercise request shapes with a fake; the real client is httpx with a 20s timeout."""
import json
import os

from . import webapp_codegen as G, webapp_spec as S

BETA_LABEL = "Publishing is in Beta and switches on once hosting is approved. Your preview and download work now."
CF_API = "https://api.cloudflare.com/client/v4"


class NeedsHostingApproval(Exception):
    status = "needs_hosting_approval"


class PublishError(Exception):
    pass


def chosen():
    return (os.environ.get("OPERATOR_WEBAPP_HOSTING") or "").strip().lower()


class PublishAdapter:
    """Interface every hosting adapter implements. All methods may assume gate() passed."""
    name = "base"
    def configured(self): return False
    def monthly_cost_note(self): return ""
    def _unsupported(self, what): raise PublishError(f"The {self.name} hosting adapter doesn't support {what}.")
    def publish(self, tenant, spec, files): self._unsupported("publishing")
    def unpublish(self, tenant, app_ref): self._unsupported("unpublishing")
    def add_hostname(self, hostname): self._unsupported("custom domains")
    def hostname_status(self, ref): self._unsupported("custom domains")


class _Http:
    def __init__(self, token): self.token = token
    def request(self, method, url, **kw):
        import httpx
        h = {"authorization": f"Bearer {self.token}", **kw.pop("headers", {})}
        r = httpx.request(method, url, headers=h, timeout=20, **kw)
        try: j = r.json()
        except Exception: j = {}
        if r.status_code >= 400 or not j.get("success", True):
            raise PublishError(f"Hosting provider said no (HTTP {r.status_code}).")
        return j


DISPATCH_WORKER_JS = r"""// MBang AI dispatch Worker: the one Worker on the SaaS zone's fallback origin. Routes each hostname to that member's app.
// Bindings: DISPATCHER (dispatch namespace), ROUTES (KV: hostname -> user Worker script name).
export default {
  async fetch(req, env) {
    const host = new URL(req.url).hostname.toLowerCase();
    const name = await env.ROUTES.get("host:" + host);
    if (!name) return new Response("Not found", { status: 404 });
    try {
      return await env.DISPATCHER.get(name, {}, { limits: { cpuMs: 50, subRequests: 10 } }).fetch(req);
    } catch (e) {
      if (String(e && e.message).startsWith("Worker not found")) return new Response("Not found", { status: 404 });
      return new Response("This app is having trouble. Try again shortly.", { status: 502 });
    }
  },
};
"""


class CloudflareAdapter(PublishAdapter):
    name = "cloudflare"
    ENV = ("CF_ACCOUNT_ID", "CF_API_TOKEN", "CF_DISPATCH_NAMESPACE", "CF_SAAS_ZONE_ID", "CF_ROUTES_KV_ID")

    def __init__(self, http=None): self._http = http

    def configured(self): return all((os.environ.get(k) or "").strip() for k in self.ENV)
    def monthly_cost_note(self):
        return "Workers Paid $5 + Workers for Platforms $25 a month; D1 and the first 100 custom hostnames included, then $0.10 per hostname."
    def _h(self): return self._http or _Http(os.environ["CF_API_TOKEN"])
    def _acct(self): return os.environ["CF_ACCOUNT_ID"]

    def script_name(self, tenant, spec):
        import hashlib
        return ("m-" + hashlib.sha256(f"{tenant}:{G.slug(spec)}".encode()).hexdigest()[:20])

    def publish(self, tenant, spec, files):
        h, acct, ns = self._h(), self._acct(), os.environ["CF_DISPATCH_NAMESPACE"]
        name = self.script_name(tenant, spec)
        db = h.request("POST", f"{CF_API}/accounts/{acct}/d1/database", json={"name": name + "-db"})["result"]["uuid"]
        h.request("POST", f"{CF_API}/accounts/{acct}/d1/database/{db}/query", json={"sql": files["schema.sql"]})
        meta = {"main_module": "worker.js", "compatibility_date": "2026-11-01", "bindings": [{"type": "d1", "name": "DB", "database_id": db}],
                "tags": [f"tenant:{tenant}"[:64]]}
        h.request("PUT", f"{CF_API}/accounts/{acct}/workers/dispatch/namespaces/{ns}/scripts/{name}",
                  files={"metadata": (None, json.dumps(meta), "application/json"),
                         "worker.js": ("worker.js", files["src/worker.js"], "application/javascript+module")})
        return {"app_ref": name, "database": db, "adapter": self.name}

    def unpublish(self, tenant, app_ref):
        h, acct, ns = self._h(), self._acct(), os.environ["CF_DISPATCH_NAMESPACE"]
        h.request("DELETE", f"{CF_API}/accounts/{acct}/workers/dispatch/namespaces/{ns}/scripts/{app_ref}")
        return True

    def route(self, hostname, app_ref):
        """Point a verified hostname at a published app (the dispatch Worker reads this KV key)."""
        self._h().request("PUT", f"{CF_API}/accounts/{self._acct()}/storage/kv/namespaces/{os.environ['CF_ROUTES_KV_ID']}/values/host:{hostname}",
                          content=app_ref.encode(), headers={"content-type": "text/plain"})
        return True

    def add_hostname(self, hostname):
        j = self._h().request("POST", f"{CF_API}/zones/{os.environ['CF_SAAS_ZONE_ID']}/custom_hostnames",
                              json={"hostname": hostname, "ssl": {"method": "txt", "type": "dv", "settings": {"min_tls_version": "1.2"}}})
        return self._shape(j["result"])

    def hostname_status(self, ref):
        return self._shape(self._h().request("GET", f"{CF_API}/zones/{os.environ['CF_SAAS_ZONE_ID']}/custom_hostnames/{ref}")["result"])

    @staticmethod
    def _shape(r):
        ssl = r.get("ssl") or {}
        recs = []
        ov = r.get("ownership_verification") or {}
        if ov.get("name"): recs.append({"type": "TXT", "host": ov["name"], "value": ov.get("value", ""), "why": "proves you own the domain"})
        for v in ssl.get("validation_records") or []:
            if v.get("txt_name"): recs.append({"type": "TXT", "host": v["txt_name"], "value": v.get("txt_value", ""), "why": "lets us issue the HTTPS certificate"})
        return {"ref": r.get("id"), "status": r.get("status"), "ssl_status": ssl.get("status"), "records": recs}


class RenderAdapter(PublishAdapter):
    name = "render"
    ENV = ("RENDER_API_KEY", "RENDER_OWNER_ID")
    def configured(self): return all((os.environ.get(k) or "").strip() for k in self.ENV)
    def monthly_cost_note(self): return "Per app: web service $7 + Postgres $6 a month (+$0.30/GB storage)."
    def publish(self, tenant, spec, files):
        raise PublishError("Render publishing is priced but not built; the recommended adapter is Cloudflare.")


ADAPTERS = {"cloudflare": CloudflareAdapter, "render": RenderAdapter}


def adapter(http=None):
    cls = ADAPTERS.get(chosen())
    return cls(http) if cls is CloudflareAdapter else (cls() if cls else None)


def gate(http=None):
    """The one check before any hosting call. Returns the adapter, or raises NeedsHostingApproval."""
    a = adapter(http)
    if not a: raise NeedsHostingApproval("Hosting for member apps hasn't been approved yet.")
    if not a.configured(): raise NeedsHostingApproval("Hosting is approved but its account isn't connected yet.")
    return a


def status():
    try: a = gate(); return {"publish": "available", "label": "Beta", "adapter": a.name}
    except NeedsHostingApproval as e:
        return {"publish": "needs_hosting_approval", "label": "Beta", "message": BETA_LABEL, "why": str(e)}


def _db():
    import sqlite3
    from .config import DATA_DIR
    from pathlib import Path
    d = Path(DATA_DIR) / "webapps"; d.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(d / "published.db"), timeout=15, isolation_level=None)
    c.execute("CREATE TABLE IF NOT EXISTS published(tenant TEXT, slug TEXT, adapter TEXT, app_ref TEXT, db TEXT, updated REAL, PRIMARY KEY(tenant, slug))")
    return c


def ref_for(tenant, slug):
    c = _db()
    try:
        r = c.execute("SELECT app_ref FROM published WHERE tenant=? AND slug=?", (tenant, slug)).fetchone()
        return r[0] if r else None
    finally: c.close()


def publish(tenant, spec, http=None):
    spec = S.validate(spec)
    try: a = gate(http)
    except NeedsHostingApproval as e:
        return {"status": NeedsHostingApproval.status, "label": "Beta", "message": BETA_LABEL, "why": str(e), "published": False}
    files = G.generate(spec)
    out = a.publish(tenant, spec, files)
    import time
    c = _db()
    try: c.execute("INSERT OR REPLACE INTO published VALUES (?,?,?,?,?,?)", (tenant, G.slug(spec), a.name, out.get("app_ref"), out.get("database"), time.time()))
    finally: c.close()
    return {"status": "published", "label": "Beta", "published": True, **out}
