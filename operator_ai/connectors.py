"""Read-only Meta Ads + GoHighLevel connectors (SPEC_MBANG_v2.md §12 rows 20-21). FIXTURE MODE ONLY.
They read the DEMO fixtures in operator_ai/fixtures/ (fictional accounts). There is no live mode in this build: going live
needs credentials + approval (a Meta system-user token with ads_read, a GHL private-integration token, and Junior's sign-off).
The methods return the same shapes a live read would, and the skills consume them (ad_creative_diagnosis, lead_rescue,
setter_audit). Nothing here can write: writes to Meta stay on the existing action gate (mock adapter, approval queue, rollback)."""
import json, time
from pathlib import Path
from . import db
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

CONNECTORS = {"meta_ads": MetaAdsRead, "ghl": GHLRead}

def status():
    return [{"id": k, "label": v.label, "mode": "fixture", "connected": False, "read_only": True, "go_live": GO_LIVE,
             "note": "Demo fixture data (fictional). No credentials stored; no live calls possible in this build."} for k, v in CONNECTORS.items()]

def read(cid, what, **kw):
    c = CONNECTORS[cid]()
    fn = {"verify": c.verify, **({"campaigns": c.campaigns, "insights": c.insights} if cid == "meta_ads" else
                                  {"pipeline": c.pipeline, "contacts": c.contacts, "setters": c.setters, "calendar": c.calendar})}.get(what)
    if not fn: raise ValueError(f"{cid} has no read '{what}'")
    out = fn(**kw); db.audit("connector", f"{cid}_read", what, "fixture"); return out

def skill_input(skill):
    """Pre-fill a skill's input from the connectors (fixture data)."""
    if skill == "ad_creative_diagnosis":
        best = sorted(read("meta_ads", "insights"), key=lambda a: -(a["impressions"]))[0]
        return {"ad": {k: best[k] for k in ("impressions", "clicks", "leads", "booked", "spend")}, "ad_text": best["text"], "demo": True, "_source": f"Meta Ads fixture: {best['name']}"}
    if skill == "lead_rescue":
        return {"leads": [{"name": c["name"], "notes": c["notes"], "days_quiet": c["days_quiet"], "status": c["status"]} for c in read("ghl", "contacts", quiet_days=1)], "demo": True, "_source": "GHL fixture contacts"}
    if skill == "setter_audit": return {"setters": read("ghl", "setters"), "demo": True, "_source": "GHL fixture setters"}
    raise ValueError("no connector feeds this skill")
