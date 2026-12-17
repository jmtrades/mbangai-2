"""Read-only Meta Ads + GoHighLevel connectors (SPEC_MBANG_v2.md §12 rows 20-21).
Pitch demo database: fixture mode (fictional accounts). Real owner (split mode): LIVE readers when the key is in the connection vault
(operator_ai/connections.py), otherwise every read answers "needs <exact login>" and the skills fall back to Live files, never fixtures.
Fixture mode reads the DEMO fixtures in operator_ai/fixtures/ (fictional accounts). There is no live mode in this build: going live
needs credentials + approval (a Meta system-user token with ads_read, a GHL private-integration token, and Junior's sign-off).
The methods return the same shapes a live read would, and the skills consume them (ad_creative_diagnosis, lead_rescue,
setter_audit). Nothing here can write: writes to Meta stay on the existing action gate (mock adapter, approval queue, rollback)."""
import json, os
from pathlib import Path
from . import db

GRAPH_VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")   # v19.0 was retired by Meta; keep in step with meta_graph.VERSION
FIX = Path(__file__).parent / "fixtures"
GO_LIVE = "needs credentials + approval"

def _load(name): return json.loads((FIX / name).read_text())

class MetaAdsRead:
    name, label = "meta_ads", "Meta Ads (read-only)"
    def __init__(self): self.d = _load("meta_ads_demo.json")
    def verify(self): return {"ok": True, "mode": "fixture", "account": self.d["account"], "scopes": ["ads_read (simulated)"], "go_live": GO_LIVE, "label": self.d["label"]}
    def campaigns(self): return [{k: c[k] for k in ("id", "name", "status", "objective")} | {"ads": len(c["ads"])} for c in self.d["campaigns"]]
    def insights(self, campaign_id=None):
        out = []
        for c in self.d["campaigns"]:
            if campaign_id and c["id"] != campaign_id: continue
            for a in c["ads"]:
                m = dict(a); m["campaign"] = c["name"]
                m["ctr_pct"] = round(100 * a["clicks"] / a["impressions"], 2) if a["impressions"] else None
                m["cpl"] = round(a["spend"] / a["leads"], 2) if a["leads"] else None
                m["cost_per_call"] = round(a["spend"] / a["booked"], 2) if a["booked"] else None
                m["roas"] = round(a["cash"] / a["spend"], 2) if a["spend"] else None
                out.append(m)
        return out

class GHLRead:
    name, label = "ghl", "GoHighLevel (read-only)"
    def __init__(self): self.d = _load("ghl_demo.json")
    def verify(self): return {"ok": True, "mode": "fixture", "location": self.d["location"], "scopes": ["contacts.readonly, opportunities.readonly (simulated)"], "go_live": GO_LIVE, "label": self.d["label"]}
    def pipeline(self):
        st = {s: 0 for s in self.d["pipeline"]["stages"]}
        for c in self.d["contacts"]: st[c["stage"]] = st.get(c["stage"], 0) + 1
        return {"name": self.d["pipeline"]["name"], "stages": [{"stage": k, "count": v} for k, v in st.items()]}
    def contacts(self, quiet_days=0): return [c for c in self.d["contacts"] if c["days_quiet"] >= quiet_days]
    def setters(self): return self.d["setters"]
    def calendar(self): return self.d["calendar"]

class NeedsLogin(Exception):
    pass

def _real():
    from . import live_ops
    return live_ops.real()

class MetaLive:
    """Insights-only Graph API reads with the vault token. Never writes."""
    name, label = "meta_ads", "Meta Ads (read-only)"
    def __init__(self):
        from . import connections
        self.c = connections.get("meta_ads")
    def _get(self, path, **params):
        import requests
        r = requests.get(f"https://graph.facebook.com/{GRAPH_VERSION}/{path}", params=params, headers={"Authorization": f"Bearer {self.c['access_token']}"}, timeout=20)
        if r.status_code != 200: raise ValueError(f"Meta read failed: HTTP {r.status_code}")
        return r.json()
    def verify(self):
        j = self._get(self.c["ad_account_id"], fields="name,currency,account_status")
        return {"ok": True, "mode": "live", "account": {"id": self.c["ad_account_id"], "name": j.get("name"), "currency": j.get("currency")}, "scopes": ["ads_read"]}
    def campaigns(self):
        return [{k: c.get(k) for k in ("id", "name", "status", "objective")} for c in self._get(f"{self.c['ad_account_id']}/campaigns", fields="id,name,status,objective", limit=100).get("data", [])]
    def insights(self, campaign_id=None):
        rows = self._get(f"{campaign_id or self.c['ad_account_id']}/insights", level="ad", date_preset="last_30d", limit=200,
                         fields="ad_id,ad_name,campaign_name,impressions,clicks,spend,actions").get("data", [])
        out = []
        for a in rows:
            acts = {x.get("action_type"): float(x.get("value") or 0) for x in a.get("actions") or []}
            imp, clk, sp = int(a.get("impressions") or 0), int(a.get("clicks") or 0), float(a.get("spend") or 0)
            leads = int(acts.get("lead", 0) or acts.get("onsite_conversion.lead_grouped", 0))
            out.append({"id": a.get("ad_id"), "name": a.get("ad_name"), "campaign": a.get("campaign_name"), "impressions": imp, "clicks": clk, "spend": sp,
                        "leads": leads, "ctr_pct": round(100 * clk / imp, 2) if imp else None, "cpl": round(sp / leads, 2) if leads else None})
        return out

class GHLLive:
    """Read-only LeadConnector v2 reads with the vault Private Integration token."""
    name, label = "ghl", "GoHighLevel (read-only)"
    def __init__(self):
        from . import connections
        self.c = connections.get("ghl")
    def _get(self, path, **params):
        from .live import ghl_http, net   # S1: the one guarded GHL chokepoint
        try: r = ghl_http.request("GET", "/" + path, token=self.c["private_token"], location_id=self.c.get("location_id"), params=params, where="connectors")
        except ghl_http.Refused as e: raise ValueError(f"GHL read refused: {e}") from None
        except net.LiveError as e: raise ValueError(f"GHL read failed: HTTP {getattr(e, 'status', '?')}") from None
        return r.json()
    def verify(self):
        from .live import ghl_http
        expected = self.c["location_id"]
        data = self._get(f"locations/{expected}")
        if not ghl_http.matches_location(data, expected):
            raise ValueError("GoHighLevel did not confirm this location.")
        return {"ok": True, "mode": "live", "location": {"id": expected, "name": data["location"].get("name")}}
    def pipeline(self):
        ps = self._get("opportunities/pipelines", locationId=self.c["location_id"]).get("pipelines", [])
        ops = self._get("opportunities/search", location_id=self.c["location_id"], limit=100).get("opportunities", [])
        if not ps: return {"name": None, "stages": []}
        p = ps[0]; names = {s["id"]: s["name"] for s in p.get("stages", [])}; n = {v: 0 for v in names.values()}
        for o in ops:
            if o.get("pipelineId") == p["id"]: n[names.get(o.get("pipelineStageId"), "other")] = n.get(names.get(o.get("pipelineStageId"), "other"), 0) + 1
        return {"name": p.get("name"), "stages": [{"stage": k, "count": v} for k, v in n.items()]}
    def contacts(self, quiet_days=0):
        from . import live_data as L
        import datetime as dt
        out = []
        for c in self._get("contacts/", locationId=self.c["location_id"], limit=100).get("contacts", []):
            last = c.get("dateUpdated") or c.get("dateAdded"); d = None
            try: d = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(str(last).replace("Z", "+00:00"))).days
            except ValueError: pass
            if d is None or d >= quiet_days: out.append({"id": L.pid(c.get("id", "")), "name": L.pid(c.get("id", "")), "days_quiet": d, "status": (c.get("tags") or ["contact"])[0], "notes": ""})
        return out
    def setters(self): return []
    def calendar(self): return self._get("calendars/", locationId=self.c["location_id"]).get("calendars", [])

CONNECTORS = {"meta_ads": MetaAdsRead, "ghl": GHLRead}
LIVE = {"meta_ads": MetaLive, "ghl": GHLLive}

def status():
    if not _real():
        return [{"id": k, "label": v.label, "mode": "fixture", "connected": False, "read_only": True, "go_live": GO_LIVE,
                 "note": "Pitch demo: fixture data (fictional). No credentials stored."} for k, v in CONNECTORS.items()]
    from . import connections
    out = []
    for k, v in CONNECTORS.items():
        st = connections.status(k)[0]
        out.append({"id": k, "label": v.label, "mode": "live" if st["ready"] else "needs_login", "connected": st["ready"], "read_only": True,
                    "needs": None if st["ready"] else st["needs"], "last_test": st["last_test"],
                    "note": "Live, read-only." if st["ready"] else f"{st['needs']}. Add the key in Connections; nothing is read until then."})
    return out

def read(cid, what, **kw):
    if _real():
        from . import connections
        if cid not in CONNECTORS: raise ValueError(f"unknown connector {cid}")
        if not connections.has(cid): raise NeedsLogin(connections.needs(cid))
        c = LIVE[cid]()
        fn = {"verify": c.verify, **({"campaigns": c.campaigns, "insights": c.insights} if cid == "meta_ads" else
                                      {"pipeline": c.pipeline, "contacts": c.contacts, "setters": c.setters, "calendar": c.calendar})}.get(what)
        if not fn: raise ValueError(f"{cid} has no read '{what}'")
        out = fn(**kw); db.audit("connector", f"{cid}_read", what, "live (counts only)"); return out
    c = CONNECTORS[cid]()
    fn = {"verify": c.verify, **({"campaigns": c.campaigns, "insights": c.insights} if cid == "meta_ads" else
                                  {"pipeline": c.pipeline, "contacts": c.contacts, "setters": c.setters, "calendar": c.calendar})}.get(what)
    if not fn: raise ValueError(f"{cid} has no read '{what}'")
    out = fn(**kw); db.audit("connector", f"{cid}_read", what, "fixture"); return out

def skill_input(skill):
    """Pre-fill a skill's input. Pitch demo: fixtures. Real owner: the live connector when its key is set, else Junior's own files
    (tracker/send log, anonymous ids), else "needs <login>". Never fixtures on the real owner's path."""
    if _real():
        from . import connections, live_data as L
        if skill == "ad_creative_diagnosis":
            if not connections.has("meta_ads"): raise NeedsLogin(connections.needs("meta_ads"))
            ins = sorted(read("meta_ads", "insights"), key=lambda a: -(a["impressions"]))
            if not ins: return {"ad": {}, "ad_text": "", "_source": "Meta Ads (live): no ads in the last 30 days"}
            b = ins[0]; return {"ad": {k: b.get(k) for k in ("impressions", "clicks", "leads", "spend")}, "ad_text": "", "_source": f"Meta Ads (live): {b.get('name')}"}
        if skill == "lead_rescue":
            if connections.has("ghl"): return {"leads": read("ghl", "contacts", quiet_days=1), "_source": "GHL (live), anonymous ids"}
            ps = L.prospects(); leads = []
            for p in ps:
                s = p["stages"]
                if not s["sent"] or s["closed"] or p["outcome"] == "negative": continue
                st = "no-show" if s["booked"] and not s["showed"] else "thinking" if s["replied"] and not s["link_sent"] else "went quiet" if not s["replied"] and p["touches"] < 3 and (p["days_quiet"] or 0) >= 3 else None
                if st: leads.append({"name": p["id"], "notes": "", "days_quiet": p["days_quiet"] or 0, "status": st})
            return {"leads": leads, "_source": "Live lead tracker + send log (anonymous ids; GHL not connected)"}
        if skill == "setter_audit":
            return {"setters": L.setter_audit().get("counts", []), "_source": "Live lead tracker (counts per sender)"}
        raise ValueError("no connector feeds this skill")
    if skill == "ad_creative_diagnosis":
        best = sorted(read("meta_ads", "insights"), key=lambda a: -(a["impressions"]))[0]
        return {"ad": {k: best[k] for k in ("impressions", "clicks", "leads", "booked", "spend")}, "ad_text": best["text"], "demo": True, "_source": f"Meta Ads fixture: {best['name']}"}
    if skill == "lead_rescue":
        return {"leads": [{"name": c["name"], "notes": c["notes"], "days_quiet": c["days_quiet"], "status": c["status"]} for c in read("ghl", "contacts", quiet_days=1)], "demo": True, "_source": "GHL fixture contacts"}
    if skill == "setter_audit": return {"setters": read("ghl", "setters"), "demo": True, "_source": "GHL fixture setters"}
    raise ValueError("no connector feeds this skill")
