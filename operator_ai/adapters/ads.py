"""Ads adapters behind ONE interface.
  MockAdsAdapter  - DEMO ad account in SQLite (default; the only adapter used in this build).
  MetaGraphAdapter - Meta Marketing API (Graph) implementation. HARD GATES (enforced in code):
     * refuses to construct unless OPERATOR_ADS_MODE=real AND the account id is in OPERATOR_META_ALLOWLIST (EMPTY by default)
     * reads its token only from env OPERATOR_META_TOKEN at construction (no token files are read)
     * every create_* forces status=PAUSED
     * all writes go through operator_ai.actions (owner approval + prior-state snapshot + rollback); nothing here is called directly by agents
  NOTE: never exercised against a real account in this build. Graph version is configurable (default v26.0, reported current Oct 2026)."""
import json, os, random, time, uuid
from .. import db

GRAPH_VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")
MODE = os.environ.get("OPERATOR_ADS_MODE", "mock")
ALLOWLIST = {a.strip() for a in os.environ.get("OPERATOR_META_ALLOWLIST", "").split(",") if a.strip()}   # EMPTY by default
WRITE_OPS = {"create_campaign", "create_adset", "create_ad", "upload_creative", "set_targeting", "set_status", "set_budget"}

class AdsAdapter:
    name = "base"; account_id = ""
    def account(self): raise NotImplementedError
    def list_objects(self, level=None): raise NotImplementedError
    def get(self, obj_id): raise NotImplementedError
    def insights(self, level="ad"): raise NotImplementedError
    def create_campaign(self, name, objective, buying="ABO", daily_budget=None): raise NotImplementedError
    def create_adset(self, campaign_id, name, daily_budget, targeting, exclusions=None): raise NotImplementedError
    def upload_creative(self, name, primary_text, headline, media_ref): raise NotImplementedError
    def create_ad(self, adset_id, name, creative_id): raise NotImplementedError
    def set_targeting(self, adset_id, targeting): raise NotImplementedError
    def set_status(self, obj_id, status): raise NotImplementedError
    def set_budget(self, obj_id, daily_budget): raise NotImplementedError
    def delete(self, obj_id): raise NotImplementedError   # used by rollback of creates

SCHEMA = """CREATE TABLE IF NOT EXISTS mock_ads(id TEXT PRIMARY KEY, account TEXT, level TEXT, parent TEXT, name TEXT, status TEXT,
  daily_budget REAL, buying TEXT, objective TEXT, targeting TEXT, creative TEXT, insights TEXT, created REAL, demo INTEGER DEFAULT 1)"""

class MockAdsAdapter(AdsAdapter):
    """DEMO ad account. Insights are synthetic and labelled DEMO."""
    name = "mock"
    def __init__(self, account_id="act_DEMO_0001"):
        self.account_id = account_id; db.x(SCHEMA)
        if not db.q("SELECT 1 FROM mock_ads WHERE account=? LIMIT 1", (account_id,)): self._seed()
    def _id(self, p): return f"{p}_DEMO_{uuid.uuid4().hex[:8]}"
    def _ins(self, spend, impr, clicks, leads, calls, freq=1.8):
        return {"spend": spend, "impressions": impr, "clicks": clicks, "ctr": round(clicks / impr * 100, 2) if impr else 0, "cpm": round(spend / impr * 1000, 2) if impr else 0,
                "leads": leads, "cpl": round(spend / leads, 2) if leads else None, "booked_calls": calls, "cost_per_call": round(spend / calls, 2) if calls else None, "frequency": freq, "window": "last_7d", "demo": True}
    def _put(self, i, level, parent, name, status, budget=None, buying=None, objective=None, targeting=None, creative=None, insights=None):
        db.x("INSERT INTO mock_ads VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,1)", (i, self.account_id, level, parent, name, status, budget, buying, objective,
             json.dumps(targeting or {}), json.dumps(creative or {}), json.dumps(insights or {}), time.time()))
    def _seed(self):
        rnd = random.Random(7)
        c1 = "cmp_DEMO_td01"; self._put(c1, "campaign", None, "DEMO | Thunder Dome | cold broad", "ACTIVE", None, "ABO", "LEADS")
        c2 = "cmp_DEMO_hm01"; self._put(c2, "campaign", None, "DEMO | Hammer Them | warm retarget", "ACTIVE", 120, "CBO", "ENGAGEMENT")
        specs = [("Hook: stuck at 20 clients", 50, 0.9), ("Hook: booked but no-show", 50, 2.8), ("Hook: 5-minute callback", 50, 3.4), ("Hook: generic guru", 50, 0.5), ("Hook: case question", 50, 1.6)]
        for n, (nm, b, ctr) in enumerate(specs):
            a = f"as_DEMO_td0{n}"; impr = rnd.randint(9000, 16000); clicks = int(impr * ctr / 100); leads = max(0, int(clicks * rnd.uniform(.05, .2))); calls = int(leads * rnd.uniform(.1, .4))
            spend = b * 7
            self._put(a, "adset", c1, f"DEMO | {nm}", "ACTIVE", b, None, None, {"geo": ["GB"], "age": [25, 60], "audience": "broad"}, None, self._ins(spend, impr, clicks, leads, calls))
            self._put(f"ad_DEMO_td0{n}", "ad", a, f"DEMO ad | {nm}", "ACTIVE", None, None, None, None, {"headline": nm, "primary_text": f"DEMO creative: {nm}"}, self._ins(spend, impr, clicks, leads, calls))
        self._put("as_DEMO_hm00", "adset", c2, "DEMO | warm leads 30d", "ACTIVE", None, None, None, {"audience": "opt-ins 30d"}, None, self._ins(840, 21000, 300, 0, 0, freq=6.2))
    def _row(self, r):
        r = dict(r); [r.__setitem__(k, json.loads(r[k] or "{}")) for k in ("targeting", "creative", "insights")]; return r
    def account(self): return {"id": self.account_id, "name": "PRACTICE ad account (mock, fictional: no real money, no real Meta account connected)", "currency": "USD", "adapter": "mock", "demo": True}
    def list_objects(self, level=None):
        rows = db.q("SELECT * FROM mock_ads WHERE account=?" + (" AND level=?" if level else "") + " ORDER BY id", (self.account_id, level) if level else (self.account_id,))
        return [self._row(r) for r in rows]
    def get(self, obj_id):
        r = db.q("SELECT * FROM mock_ads WHERE id=? AND account=?", (obj_id, self.account_id), one=True); return self._row(r) if r else None
    def insights(self, level="adset"): return [{"id": o["id"], "name": o["name"], "status": o["status"], "daily_budget": o["daily_budget"], **o["insights"]} for o in self.list_objects(level)]
    def create_campaign(self, name, objective, buying="ABO", daily_budget=None):
        i = self._id("cmp"); self._put(i, "campaign", None, name, "PAUSED", daily_budget, buying, objective); return self.get(i)
    def create_adset(self, campaign_id, name, daily_budget, targeting, exclusions=None):
        i = self._id("as"); self._put(i, "adset", campaign_id, name, "PAUSED", daily_budget, None, None, {**(targeting or {}), "exclusions": exclusions or []}); return self.get(i)
    def upload_creative(self, name, primary_text, headline, media_ref):
        return {"id": self._id("cr"), "name": name, "primary_text": primary_text, "headline": headline, "media_ref": media_ref, "demo": True}
    def create_ad(self, adset_id, name, creative_id, creative=None):
        i = self._id("ad"); self._put(i, "ad", adset_id, name, "PAUSED", creative=creative or {"creative_id": creative_id}); return self.get(i)
    def set_targeting(self, adset_id, targeting): db.x("UPDATE mock_ads SET targeting=? WHERE id=?", (json.dumps(targeting), adset_id)); return self.get(adset_id)
    def set_status(self, obj_id, status):
        assert status in ("ACTIVE", "PAUSED", "ARCHIVED"); db.x("UPDATE mock_ads SET status=? WHERE id=?", (status, obj_id)); return self.get(obj_id)
    def set_budget(self, obj_id, daily_budget): db.x("UPDATE mock_ads SET daily_budget=? WHERE id=?", (None if daily_budget is None else float(daily_budget), obj_id)); return self.get(obj_id)
    def delete(self, obj_id): db.x("DELETE FROM mock_ads WHERE id=? OR parent=?", (obj_id, obj_id)); return {"id": obj_id, "deleted": True}
    def reset_practice(self):
        """Practice account only: wipe agent-built objects and restore the seeded DEMO campaigns (for a clean demo/Loom take)."""
        db.x("DELETE FROM mock_ads WHERE account=?", (self.account_id,)); self._seed(); return {"account": self.account_id, "objects": len(self.list_objects())}

class RealAdsDisabled(Exception): pass

class MetaGraphAdapter(AdsAdapter):
    """Meta Marketing API adapter. Constructing it is gated; in this build it is never constructed outside the refusal tests."""
    name = "meta"
    def __init__(self, account_id):
        if MODE != "real": raise RealAdsDisabled("Real ads mode is off (OPERATOR_ADS_MODE != 'real'). Using the mock adapter.")
        if account_id not in ALLOWLIST: raise RealAdsDisabled(f"Account {account_id} is not in OPERATOR_META_ALLOWLIST (empty by default). Refusing.")
        self.account_id = account_id; self.token = os.environ.get("OPERATOR_META_TOKEN", "")
        if not self.token: raise RealAdsDisabled("No OPERATOR_META_TOKEN in env.")
        import httpx; self.http = httpx.Client(base_url=f"https://graph.facebook.com/{GRAPH_VERSION}", timeout=30)
    def _get(self, path, **params): r = self.http.get(path, params={**params, "access_token": self.token}); r.raise_for_status(); return r.json()
    def _post(self, path, **data): r = self.http.post(path, data={**data, "access_token": self.token}); r.raise_for_status(); return r.json()
    def account(self): return self._get(f"/{self.account_id}", fields="id,name,currency,account_status")
    def list_objects(self, level="campaign"):
        edge = {"campaign": "campaigns", "adset": "adsets", "ad": "ads"}[level or "campaign"]
        return self._get(f"/{self.account_id}/{edge}", fields="id,name,status,daily_budget", limit=200).get("data", [])
    def get(self, obj_id): return self._get(f"/{obj_id}", fields="id,name,status,daily_budget,targeting")
    def insights(self, level="adset"):
        return self._get(f"/{self.account_id}/insights", level=level, date_preset="last_7d", fields="adset_id,adset_name,spend,impressions,clicks,ctr,cpm,frequency,actions").get("data", [])
    def create_campaign(self, name, objective, buying="ABO", daily_budget=None):
        d = {"name": name, "objective": objective, "status": "PAUSED", "special_ad_categories": "[]"}
        if buying == "CBO" and daily_budget: d["daily_budget"] = int(daily_budget * 100)
        return self._post(f"/{self.account_id}/campaigns", **d)
    def create_adset(self, campaign_id, name, daily_budget, targeting, exclusions=None):
        t = dict(targeting or {});  t["excluded_custom_audiences"] = [{"id": e} for e in (exclusions or [])]
        return self._post(f"/{self.account_id}/adsets", name=name, campaign_id=campaign_id, daily_budget=int(daily_budget * 100), billing_event="IMPRESSIONS",
                          optimization_goal="LEAD_GENERATION", targeting=json.dumps(t), status="PAUSED")
    def upload_creative(self, name, primary_text, headline, media_ref):
        return self._post(f"/{self.account_id}/adcreatives", name=name, object_story_spec=json.dumps(media_ref | {"message": primary_text, "name": headline}) if isinstance(media_ref, dict) else "{}")
    def create_ad(self, adset_id, name, creative_id, creative=None):
        return self._post(f"/{self.account_id}/ads", name=name, adset_id=adset_id, creative=json.dumps({"creative_id": creative_id}), status="PAUSED")
    def set_targeting(self, adset_id, targeting): return self._post(f"/{adset_id}", targeting=json.dumps(targeting))
    def set_status(self, obj_id, status): return self._post(f"/{obj_id}", status=status)
    def set_budget(self, obj_id, daily_budget): return self._post(f"/{obj_id}", daily_budget=int(daily_budget * 100))
    def delete(self, obj_id): return self._post(f"/{obj_id}", status="DELETED")

def get_adapter(account_id=None):
    """Default = mock. Real only if explicitly enabled AND allowlisted (both off by default).
    The practice (mock) account exists only in the pitch demo database: on the real owner's database it is never seeded."""
    from .. import live_ops, connectors, connections
    if live_ops.real() and not (MODE == "real" and account_id and account_id in ALLOWLIST):
        raise connectors.NeedsLogin(connections.needs("meta_ads") + " (ad writes also need Junior's approval and an allowlisted account)")
    if MODE == "real" and account_id and account_id in ALLOWLIST:
        return MetaGraphAdapter(account_id)
    return MockAdsAdapter(account_id if account_id and account_id.startswith("act_DEMO") else "act_DEMO_0001")
