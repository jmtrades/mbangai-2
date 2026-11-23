"""Ads adapters behind ONE interface.
  MockAdsAdapter  - DEMO ad account in SQLite (default; the only adapter used in this build).
  MetaGraphAdapter - Meta Marketing API (Graph) implementation, built on operator_ai.live.meta. HARD GATES (enforced in code, per tenant):
     * owner setting live_meta_enabled must be True (default False)
     * the account id must be on the allowlist (setting meta_allowlist + env OPERATOR_META_ALLOWLIST; both EMPTY by default)
     * token + app secret come only from the tenant's encrypted vault slot meta_ads (no env tokens, no token files)
     * every create_* forces status=PAUSED and re-reads it; spend/activation always needs the owner's tap
     * all writes go through operator_ai.actions (owner approval + prior-state snapshot + rollback); nothing here is called directly by agents
  Contract-tested against a fake Graph server (tests/fakes.py); never exercised against a real account in this build."""
import json, os, random, time, uuid
from .. import db

GRAPH_VERSION = os.environ.get("OPERATOR_META_GRAPH_VERSION", "v26.0")
MODE = os.environ.get("OPERATOR_ADS_MODE", "mock")
ALLOWLIST = {a.strip() for a in os.environ.get("OPERATOR_META_ALLOWLIST", "").split(",") if a.strip()}   # EMPTY by default
PRACTICE_LABEL = "Practice account (no real spend, sample numbers)"   # G26: one label on every practice ads payload and screen
def practice_payload(d, practice=True):
    """G26: stamp a member-facing ads payload: practice=True + the label until a real account is connected."""
    d = dict(d or {}); d["practice"] = bool(practice)
    if practice: d["practice_label"] = PRACTICE_LABEL
    return d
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
    def __init__(self, account_id="act_DEMO_0001", seed=True):
        self.account_id = account_id; db.x(SCHEMA)   # seed=False: an empty practice account (seed ids are fixed, so only the demo account seeds)
        if seed and not db.q("SELECT 1 FROM mock_ads WHERE account=? LIMIT 1", (account_id,)): self._seed()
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
    """Meta Marketing API adapter: the code that runs live. Construction re-checks the tenant gates in operator_ai.live.meta
    (owner switch live_meta_enabled, non-empty allowlist containing this account, token + app secret in the tenant vault).
    Every create is PAUSED and verified PAUSED. Writes are reached only through operator_ai.actions after an approval."""
    name = "meta"
    def __init__(self, account_id):
        from ..live import meta
        g = meta.gates(account_id)
        if not g["ok"]: raise RealAdsDisabled("Real Meta ads are off: " + "; ".join(g["reasons"]) + ". Using the mock adapter.")
        self.account_id = account_id; self.c = meta.client_for_tenant(account_id)
    def account(self):
        a = self.c.ad_account(self.account_id); return {**a, "adapter": "meta", "demo": False}
    def list_objects(self, level="campaign"): return self.c.objects(self.account_id, level or "campaign")
    def get(self, obj_id):
        from ..live.meta import _norm_obj
        o = self.c.get(obj_id, fields="id,name,status,effective_status,daily_budget,campaign_id,adset_id,targeting")
        lvl = "adset" if "campaign_id" in o and "adset_id" not in o else ("ad" if "adset_id" in o else "campaign")
        r = _norm_obj(o, lvl); r["targeting"] = o.get("targeting") or {}; return r
    def insights(self, level="adset"): return self.c.insights(self.account_id, level)
    def daily(self, level, since, until): return self.c.insights_daily(self.account_id, level, since, until)   # AP-20: per-day rows
    def create_campaign(self, name, objective, buying="ABO", daily_budget=None):
        d = {"name": name, "objective": objective, "special_ad_categories": [], "buying_type": "AUCTION"}
        if buying == "CBO" and daily_budget: d["daily_budget"] = int(round(daily_budget * 100))
        else: d["is_adset_budget_sharing_enabled"] = "false"
        return {**self.c.create_paused(self.account_id, "campaigns", **d), "status": "PAUSED"}
    def create_adset(self, campaign_id, name, daily_budget, targeting, exclusions=None):
        t = dict(targeting or {})
        if exclusions: t["excluded_custom_audiences"] = [{"id": e} for e in exclusions]
        d = dict(name=name, campaign_id=campaign_id, billing_event="IMPRESSIONS", optimization_goal="LEAD_GENERATION",
                 bid_strategy="LOWEST_COST_WITHOUT_CAP", targeting=t)
        if daily_budget: d["daily_budget"] = int(round(daily_budget * 100))
        return {**self.c.create_paused(self.account_id, "adsets", **d), "status": "PAUSED"}
    def upload_creative(self, name, primary_text, headline, media_ref):
        if not isinstance(media_ref, dict) or not media_ref.get("page_id"):
            raise ValueError("a live creative needs media_ref={'page_id':..., 'link':..., 'image_hash':...}")
        spec = {"page_id": media_ref["page_id"], "link_data": {k: v for k, v in {"message": primary_text, "name": headline, "link": media_ref.get("link"),
                "image_hash": media_ref.get("image_hash")}.items() if v}}
        return self.c.create_paused(self.account_id, "adcreatives", name=name, object_story_spec=spec)
    def create_ad(self, adset_id, name, creative_id, creative=None):
        return {**self.c.create_paused(self.account_id, "ads", name=name, adset_id=adset_id, creative={"creative_id": creative_id}), "status": "PAUSED"}
    def set_targeting(self, adset_id, targeting): self.c.post(adset_id, targeting=targeting); return self.get(adset_id)
    def set_status(self, obj_id, status):
        assert status in ("ACTIVE", "PAUSED", "ARCHIVED"); self.c.post(obj_id, status=status); return self.get(obj_id)
    def set_budget(self, obj_id, daily_budget): self.c.post(obj_id, daily_budget=int(round(float(daily_budget) * 100))); return self.get(obj_id)
    def delete(self, obj_id): self.c.post(obj_id, status="DELETED"); return {"id": obj_id, "deleted": True}

def live_ready(account_id=None):
    from ..live import meta
    return meta.gates(account_id)

def get_adapter(account_id=None):
    """Default = mock. Meta only when the bound tenant's gates are all open (owner switch ON, allowlisted account, token +
    app secret in the vault). The practice (mock) account exists only in the pitch demo database; on a real database with
    the gates closed, ad tools explain what is missing instead of pretending."""
    from .. import live_ops, connectors, connections, tenancy
    from ..live import meta
    g = meta.gates(account_id) if account_id else {"ok": False, "reasons": ["no ad account chosen"]}
    if g["ok"]: return MetaGraphAdapter(account_id)
    if live_ops.real() or (tenancy.current() and not tenancy.current().get("legacy")):
        raise connectors.NeedsLogin(connections.needs("meta_ads") + " (Meta is off: " + "; ".join(g["reasons"]) + "; ad writes also need Junior's approval)")
    return MockAdsAdapter(account_id if account_id and account_id.startswith("act_DEMO") else "act_DEMO_0001")

# ---------------------------------------------------------------- hardening2: every adapter write needs a spend_guard ticket
def _spends(self, name, args, kw):
    if name in ("delete", "upload_creative"): return False
    if name == "set_status": return str((args[1] if len(args) > 1 else kw.get("status")) or "").upper() not in ("PAUSED", "ARCHIVED")
    if name in ("create_campaign", "create_adset"): return False   # forced PAUSED and re-read PAUSED; spend needs an approved activation
    if name == "create_ad": return False   # created PAUSED, no budget of its own
    if name == "set_budget":
        new = args[1] if len(args) > 1 else kw.get("daily_budget")
        try:
            cur = (self.get(args[0] if args else kw.get("obj_id")) or {}).get("daily_budget")
            return float(new or 0) > float(cur or 0) + 1e-9
        except Exception: return True   # can't read the current budget: treat it as a raise (fail closed)
    if name == "set_targeting":
        try: return str((self.get(args[0] if args else kw.get("adset_id")) or {}).get("status") or "ACTIVE").upper() == "ACTIVE"
        except Exception: return True
    return True                         # anything new

def _wrap(cls):
    from .. import spend_guard
    for name in ("create_campaign", "create_adset", "upload_creative", "create_ad", "set_targeting", "set_status", "set_budget", "delete"):
        orig = cls.__dict__.get(name)
        if orig is None or getattr(orig, "_sg", False): continue
        def w(self, *args, _o=orig, _n=name, **kw):
            spend_guard.require(f"ads_adapter:{self.name}.{_n}", spends=_spends(self, _n, args, kw))
            return _o(self, *args, **kw)
        w._sg = True; w.__name__ = name; w.__doc__ = orig.__doc__; setattr(cls, name, w)
for _c in (MockAdsAdapter, MetaGraphAdapter): _wrap(_c)
