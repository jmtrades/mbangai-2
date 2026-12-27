"""Google Ads (API v26, REST): launch a Search campaign (budget, campaign, ad group, keywords and responsive search ad, every one
created PAUSED: nothing spends until the owner approves the separate "switch on" card), read performance with GAQL, pause (approval: it changes the ad account), and change a budget (at most +20% a day).
Needs: an OAuth client + refresh token with the adwords scope for a Google login that can manage the account, the 10-digit customer
id, and the manager (MCC) id only if access goes through one. Google retired developer tokens on 9 Sep 2026: API access now belongs to
the Google Cloud project that owns the OAuth client (Test -> Explorer, 2,880 production ops/day -> Basic after brand verification), so
the token is optional and only sent if one is saved. There is no Google sandbox for real serving: test accounts never serve ads, so practice mode is the simulator."""
from .. import plurals as _pl
import datetime as dt, random
from .. import connections, exec_hub as hub
from ..cta_dest import page_ok

V = "v26"
BASE = f"https://googleads.googleapis.com/{V}"
TOKEN_URL = "https://oauth2.googleapis.com/token"
GEO = {"GB": 2826, "UK": 2826, "US": 2840, "CA": 2124, "AU": 2036, "IE": 2372, "NZ": 2554, "DE": 2276, "FR": 2250}
F = connections.F

def _t_gads(c):
    h = hub.Http("google_ads", "live"); hd = headers(h, c)
    j = h.req("GET", f"{BASE}/customers:listAccessibleCustomers", headers=hd)
    ok = f"customers/{_cid(c['customer_id'])}" in (j.get("resourceNames") or [])
    if not ok: return False, "login works, but that customer id isn't in its accessible list"
    why = account_problem(h, hd, _cid(c["customer_id"]))   # S10: a manager account can't hold campaigns; the sandbox scope needs a TEST account
    if why: return False, why
    return True, "client account is reachable with this login"

ACCOUNT_GAQL = "SELECT customer.id, customer.manager, customer.test_account, customer.descriptive_name FROM customer"
CLIENTS_GAQL = ("SELECT customer_client.id, customer_client.descriptive_name, customer_client.manager, customer_client.test_account, customer_client.level "
                "FROM customer_client WHERE customer_client.manager = false")
MANAGER_MSG = "That's a manager account. Pick or create a client account under it."

def _gaql(h, hd, cust, query):
    j = h.req("POST", f"{BASE}/customers/{cust}/googleAds:searchStream", headers=hd, json_body={"query": query})
    return [r for chunk in (j if isinstance(j, list) else [j]) for r in (chunk or {}).get("results", [])]

def account_info(h, hd, cust):
    """{id, manager, test_account, name} for the customer id on the card, read with GAQL (a read: no spend ticket needed)."""
    rows = _gaql(h, hd, cust, ACCOUNT_GAQL); c = (rows[0].get("customer") if rows else None) or {}
    return {"id": str(c.get("id") or cust), "manager": bool(c.get("manager")), "test_account": bool(c.get("testAccount")), "name": c.get("descriptiveName") or ""}

def client_accounts(h, hd, manager):
    out = []
    for r in _gaql(h, hd, manager, CLIENTS_GAQL):
        cc = r.get("customerClient") or {}
        if not cc.get("manager"): out.append({"id": str(cc.get("id") or ""), "name": cc.get("descriptiveName") or "", "test_account": bool(cc.get("testAccount"))})
    return out

def account_problem(h, hd, cust):
    """None when campaigns can be created in this customer from this workspace; else the plain reason (S10).
    * a manager (MCC) account holds no campaigns: say so and list the client accounts under it;
    * the owner / test workspace may only use a Google Ads TEST account (test accounts never serve ads or spend)."""
    info = account_info(h, hd, cust)
    if info["manager"]:
        try: cl = client_accounts(h, hd, cust)
        except hub.ExError: cl = []
        names = ", ".join(f"{c['name'] or 'unnamed'} ({c['id'][:3]}-{c['id'][3:6]}-{c['id'][6:]})" for c in cl[:8])
        return MANAGER_MSG + (f" Client accounts under it: {names}." if names else " It has no client account yet: create one in Google Ads first.")
    from .. import test_accounts as TA
    if TA.in_scope() and not info["test_account"]:
        return "This workspace may only use a Google Ads TEST client account (one created under the test manager). That customer id is not a test account."
    return None

connections.CONN.setdefault("google_ads", dict(
    label="Google Ads (launch, monitor, pause, budgets)", rows=[], login="Google Ads admin login + Google Cloud project owner",
    how="Google Cloud: enable the Google Ads API, apply for Explorer (then Basic) access on its Overview page, create an OAuth client (Web) with the adwords scope; consent once "
        "with the Google login that manages the account to get a refresh token. Customer id = the 10 digits at the top of Google Ads. "
        "Every launch and budget raise still waits for your approval tap.",
    fields=[F("developer_token", "Developer token (optional: retired by Google on 9 Sep 2026)", True, False), F("client_id", "OAuth client id", False), F("client_secret", "OAuth client secret"),
            F("refresh_token", "OAuth refresh token (adwords scope)"), F("customer_id", "Customer id (123-456-7890)", False),
            F("login_customer_id", "Manager (MCC) id, if access is through a manager", False, False)],
    test=_t_gads))

def _cid(x): return "".join(ch for ch in str(x or "") if ch.isdigit())
def micros(amount): return int(round(float(amount) * 1_000_000))

def headers(h, c):
    tok = h.req("POST", TOKEN_URL, data={"grant_type": "refresh_token", "client_id": c.get("client_id"), "client_secret": c.get("client_secret"),
                                         "refresh_token": c.get("refresh_token")})
    hd = {"Authorization": f"Bearer {tok.get('access_token')}", "Content-Type": "application/json"}
    if c.get("developer_token"): hd["developer-token"] = c["developer_token"]   # optional and ignored by Google since 9 Sep 2026
    from .. import test_accounts as TA   # WIRING 2026-11-23: OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID when the card has none
    lc = TA.google_ads_login(c.get("login_customer_id"))
    if lc: hd["login-customer-id"] = lc
    return hd

def _cust(ctx): return _cid(ctx["conn"].get("customer_id")) if ctx["mode"] == "live" else "1234567890"

def _mutate(h, hd, cust, svc, ops):
    j = h.req("POST", f"{BASE}/customers/{cust}/{svc}:mutate", headers=hd, json_body={"operations": ops})
    return [r["resourceName"] for r in j.get("results", [])]

def validate(p):
    errs = []
    if not page_ok(p.get("final_url"), p.get("practice"), p.get("approved")): errs.append("The landing page must be an https:// link.")
    hl = [x for x in p.get("headlines", []) if x]; ds = [x for x in p.get("descriptions", []) if x]
    if len(hl) < 3: errs.append("A responsive search ad needs at least 3 headlines.")
    if len(ds) < 2: errs.append("It needs at least 2 descriptions.")
    if any(len(x) > 30 for x in hl): errs.append("Headlines must be 30 characters or fewer.")
    if any(len(x) > 90 for x in ds): errs.append("Descriptions must be 90 characters or fewer.")
    if not p.get("keywords"): errs.append("Add at least one keyword.")
    if not (float(p.get("daily_budget") or 0) > 0): errs.append("Set a daily budget.")
    return errs

def run_launch(h, p, ctx):
    errs = validate({**p, "practice": ctx["mode"] != "live", "approved": True})
    if errs: raise hub.ExError(" ".join(errs), "Fix the ad copy and ask again.", "invalid")
    c = ctx["conn"]; hd = headers(h, c) if ctx["mode"] == "live" else {}; cust = _cust(ctx)
    if ctx["mode"] == "live":   # S10: checked before the first mutate, so an approved launch never dies half-built in a manager account
        why = account_problem(h, hd, cust)
        if why: raise hub.ExError(why, "Change the customer id on the Google Ads card, then ask again.", "invalid")
    days = int(p.get("days") or 7); start = dt.date.today() + dt.timedelta(days=1)
    budget = _mutate(h, hd, cust, "campaignBudgets", [{"create": {"name": f"{p['name']} budget", "amountMicros": str(micros(p["daily_budget"])),
                                                                   "deliveryMethod": "STANDARD", "explicitlyShared": False}}])[0]
    camp = _mutate(h, hd, cust, "campaigns", [{"create": {
        "name": p["name"], "status": "PAUSED", "advertisingChannelType": "SEARCH", "campaignBudget": budget, "targetSpend": {},
        "networkSettings": {"targetGoogleSearch": True, "targetSearchNetwork": False, "targetContentNetwork": False},
        "containsEuPoliticalAdvertising": "DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING",
        "startDateTime": f"{start} 00:00:00", "endDateTime": f"{start + dt.timedelta(days=days - 1)} 23:59:59"}}])[0]
    geos = [GEO[g.upper()] for g in p.get("countries", ["GB"]) if g.upper() in GEO]
    if geos: _mutate(h, hd, cust, "campaignCriteria", [{"create": {"campaign": camp, "location": {"geoTargetConstant": f"geoTargetConstants/{g}"}}} for g in geos])
    # S10: every object is created PAUSED (campaign above, ad group and ad here). Nothing is switched on here, ever: that is the
    # separate `switch_on` op with its own spend card.
    ag = _mutate(h, hd, cust, "adGroups", [{"create": {"name": f"{p['name']} · ad group", "campaign": camp, "status": "PAUSED", "type": "SEARCH_STANDARD"}}])[0]
    _mutate(h, hd, cust, "adGroupCriteria", [{"create": {"adGroup": ag, "keyword": {"text": k[:80], "matchType": p.get("match_type", "PHRASE")}}}
                                             for k in p["keywords"][:20]])
    ad = _mutate(h, hd, cust, "adGroupAds", [{"create": {"adGroup": ag, "status": "PAUSED", "ad": {"finalUrls": [p["final_url"]], "responsiveSearchAd": {
        "headlines": [{"text": x} for x in p["headlines"][:15]], "descriptions": [{"text": x} for x in p["descriptions"][:4]]}}}}])[0]
    return {"campaign": camp, "budget": budget, "ad_group": ag, "ad": ad, "status": "PAUSED", "start": str(start), "days": days,
            "wording": PAUSED_NOTE, "switch_on": {"campaign": camp, "ad_group": ag, "ad": ad, "name": p["name"], "daily_budget": p["daily_budget"], "days": days}}

PAUSED_NOTE = "Created PAUSED. Nothing spends until you switch it on."

def run_switch_on(h, p, ctx):
    """S10: the only thing that makes a Google campaign spend. Its own spend card, always the owner's tap."""
    for k in ("campaign", "ad_group", "ad"):
        if not str(p.get(k) or "").startswith("customers/"): raise hub.ExError("Switching on needs the campaign, ad group and ad from the launch.", "Ask me to switch on a campaign I created.", "invalid")
    hd = headers(h, ctx["conn"]) if ctx["mode"] == "live" else {}; cust = _cust(ctx)
    if ctx["mode"] == "live":
        why = account_problem(h, hd, cust)
        if why: raise hub.ExError(why, "Change the customer id on the Google Ads card, then ask again.", "invalid")
    _mutate(h, hd, cust, "adGroupAds", [{"update": {"resourceName": p["ad"], "status": "ENABLED"}, "updateMask": "status"}])
    _mutate(h, hd, cust, "adGroups", [{"update": {"resourceName": p["ad_group"], "status": "ENABLED"}, "updateMask": "status"}])
    _mutate(h, hd, cust, "campaigns", [{"update": {"resourceName": p["campaign"], "status": "ENABLED"}, "updateMask": "status"}])
    return {"campaign": p["campaign"], "status": "ENABLED"}

GAQL = ("SELECT campaign.id, campaign.name, campaign.status, campaign_budget.amount_micros, metrics.impressions, metrics.clicks, metrics.ctr, "
        "metrics.cost_micros, metrics.conversions FROM campaign WHERE segments.date DURING LAST_7_DAYS AND campaign.status != 'REMOVED'")

def run_perf(h, p, ctx):
    hd = headers(h, ctx["conn"]) if ctx["mode"] == "live" else {}
    j = h.req("POST", f"{BASE}/customers/{_cust(ctx)}/googleAds:searchStream", headers=hd, json_body={"query": GAQL})
    rows = []
    for chunk in (j if isinstance(j, list) else [j]):
        for r in chunk.get("results", []):
            m = r.get("metrics", {}); cost = int(m.get("costMicros", 0)) / 1e6; conv = float(m.get("conversions", 0) or 0)
            ctr = float(m.get("ctr", 0) or 0) * 100
            verdict = "learning" if int(m.get("clicks", 0)) < 30 else ("winner" if conv and cost / conv <= float(p.get("target_cpa") or 40) else ("loser" if not conv and cost > 2 * float(p.get("target_cpa") or 40) else "keep"))
            rows.append({"campaign": r["campaign"]["resourceName"], "name": r["campaign"]["name"], "status": r["campaign"]["status"],
                         "daily": int(r.get("campaignBudget", {}).get("amountMicros", 0)) / 1e6, "impressions": int(m.get("impressions", 0)),
                         "clicks": int(m.get("clicks", 0)), "ctr": round(ctr, 2), "spend": round(cost, 2), "conversions": round(conv, 1),
                         "cpa": round(cost / conv, 2) if conv else None, "verdict": verdict})
    return {"rows": rows, "window": "last 7 days"}

def run_pause(h, p, ctx):
    hd = headers(h, ctx["conn"]) if ctx["mode"] == "live" else {}
    names = _mutate(h, hd, _cust(ctx), "campaigns", [{"update": {"resourceName": rn, "status": "PAUSED"}, "updateMask": "status"} for rn in p["campaigns"]])
    return {"paused": names}

def run_budget(h, p, ctx):
    was, new = float(p["was"]), float(p["daily_budget"])
    if new > was * 1.2 + 1e-9: raise hub.ExError(f"That's more than +20% in a day ({was:g} → {new:g}).", "Raise it by 20% or less; do the rest tomorrow.", "invalid")
    hd = headers(h, ctx["conn"]) if ctx["mode"] == "live" else {}
    _mutate(h, hd, _cust(ctx), "campaignBudgets", [{"update": {"resourceName": p["budget"], "amountMicros": str(micros(new))}, "updateMask": "amount_micros"}])
    return {"budget": p["budget"], "was": was, "now": new}

# ------------------------------------------------------------------ simulator
_SEQ = {"n": 0}
def practice(method, url, body):
    if url == TOKEN_URL: return {"access_token": "practice", "expires_in": 3599}
    if url.endswith(":listAccessibleCustomers"): return {"resourceNames": ["customers/1234567890"]}
    if url.endswith("googleAds:searchStream") and "FROM customer" in str((body or {}).get("query") or ""):
        return [{"results": [{"customer": {"id": "1234567890", "manager": False, "testAccount": True, "descriptiveName": "Practice account"}}]}]
    if url.endswith("googleAds:searchStream"):
        rnd = random.Random(7); out = []
        for k, (nm, q) in enumerate([("AI Launch · Search · core terms", 0.9), ("AI Launch · Search · broad terms", 0.0)]):
            clicks = 40 + 25 * k; cost = clicks * (1.1 + rnd.random()); conv = round(clicks * 0.12 * q, 1)
            out.append({"campaign": {"resourceName": f"customers/1234567890/campaigns/9{k}0", "name": nm, "status": "ENABLED"},
                        "campaignBudget": {"amountMicros": str(micros(25))},
                        "metrics": {"impressions": str(clicks * 18), "clicks": str(clicks), "ctr": clicks / (clicks * 18), "costMicros": str(micros(cost)), "conversions": conv}})
        return [{"results": out}]
    if url.endswith(":mutate"):
        svc = url.rsplit("/", 1)[1].split(":")[0]; res = []
        for o in body.get("operations", []):
            if "update" in o: res.append({"resourceName": o["update"]["resourceName"]})
            else: _SEQ["n"] += 1; res.append({"resourceName": f"customers/1234567890/{svc}/{_SEQ['n']}"})
        return {"results": res}
    return {}

def _money(p): return float(p.get("daily_budget") or 0)
def _cur(v):
    """S10d / audit 18: amounts on the card carry the currency symbol (two decimals, always)."""
    try: return f"£{float(v):,.2f}"
    except (TypeError, ValueError): return str(v)
# Phase H: Google Ads has no GET for a campaign, budget or ad (reads are a googleAds:searchStream POST) and every call first POSTs for a
# fresh login, so a read-back, which may only send GETs, cannot be made.
NO_VERIFY = "Google Ads only reads through a search request and a fresh login, which are both POSTs, and a read-back may only send GETs."
hub.area("google_ads", "Google Ads", "google_ads", {
    "launch": {"gate": "spend", "run": run_launch, "no_verify": NO_VERIFY, "money": _money, "card_note": lambda p: PAUSED_NOTE,
               "describe": lambda p: f"Create Search campaign '{p.get('name')}' PAUSED, budgeted at {_cur(p.get('daily_budget'))}/day for {p.get('days', 7)} days "
                                     f"(most it could spend once switched on: {_cur(float(p.get('daily_budget') or 0) * int(p.get('days') or 7))}), {len(p.get('keywords', []))} keywords, to {p.get('final_url') or 'no page yet'}"},
    "switch_on": {"gate": "spend", "run": run_switch_on, "no_verify": NO_VERIFY, "money": _money, "always_ask": True,
                  "card_note": lambda p: "This is the step that starts spending. It never runs without your tap on this card.",
                  "describe": lambda p: f"Switch ON Search campaign '{p.get('name') or p.get('campaign')}': it starts spending up to {_cur(p.get('daily_budget'))}/day"
                                        + (f" for {p.get('days')} days (most it can spend: {_cur(float(p.get('daily_budget') or 0) * int(p.get('days') or 7))})" if p.get("days") else "")},
    "budget": {"gate": "spend", "run": run_budget, "no_verify": NO_VERIFY, "money": lambda p: float(p["daily_budget"]) - float(p["was"]),
               "describe": lambda p: f"Change daily budget {_cur(p.get('was'))} → {_cur(p.get('daily_budget'))} (max +20%/day)"},
    "perf": {"gate": None, "run": run_perf,"describe": lambda p: "Read last-7-day campaign results"},
    "pause": {"gate": "change", "run": run_pause, "no_verify": NO_VERIFY, "describe": lambda p: f"Pause {_pl.n(len(p.get('campaigns', [])), 'campaign')}"},
}, practice, live_note="Google test accounts never serve ads, so there is no true sandbox: practice mode is the simulator.", spend=True, test=_t_gads)
