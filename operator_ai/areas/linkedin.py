"""LinkedIn through OAuth (oauth_connect PROV["linkedin"]). One app, two areas with separate grants and vaults:
  linkedin      openid profile email w_member_social (+ w_organization_social r_organization_social when the owner has ticked
                them on the app and set OPERATOR_LINKEDIN_ORG_SCOPES=1)
    post            publish a text post as the member, or as a Page they admin (send gate)
  linkedin_ads  openid profile email r_ads r_ads_reporting rw_ads; the member pastes their ad account id
    list_campaigns  campaigns in the ad account (read)
    pause_campaign  pause a campaign (change gate)
    set_daily_budget change a campaign's daily budget (spend gate, money = the increase)
REST API with a LinkedIn-Version header (OPERATOR_LINKEDIN_VERSION, NEEDS-VERIFY). Ads and org posting need LinkedIn Marketing
Developer Platform approval before arbitrary members can use them. Most LinkedIn apps get no refresh token: when the access token
expires the card says so and the member reconnects (no invented refresh). Practice never calls out."""
import re, time
from .. import connections, exec_hub as hub, oauth_connect

F = connections.F
REST = "https://api.linkedin.com/rest"
VERSION_DEFAULT = "202611"   # latest on learn.microsoft.com/en-us/linkedin/marketing/versioning (16 Nov 2026); a version is kept about a year, so 202510 has lapsed
ORG_SCOPE = "w_organization_social"


def version(): return oauth_connect.env("OPERATOR_LINKEDIN_VERSION") or VERSION_DEFAULT


def _H(ctx, conn):
    if ctx["mode"] != "live": return {}
    m = oauth_connect.oauth_meta(conn) or {}
    if m.get("expires_at") and m["expires_at"] < time.time() and not m.get("refresh_token"):
        raise hub.ExError("The LinkedIn connection has expired.", "LinkedIn tokens last about 60 days; press Connect again.", "auth")
    return {"Authorization": f"Bearer {ctx['conn'].get('token')}", "LinkedIn-Version": version(), "X-Restli-Protocol-Version": "2.0.0"}


def _t(c):
    j = hub.Http("linkedin", "live").req("GET", "https://api.linkedin.com/v2/userinfo", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"LinkedIn account {j.get('name') or j.get('email')} connected") if j.get("sub") else (False, "LinkedIn didn't confirm the account")


def _t_ads(c):
    a = str(c.get("ad_account_id") or "")
    if not a.isdigit(): return (False, "Add your LinkedIn ad account id")
    j = hub.Http("linkedin_ads", "live").req("GET", f"{REST}/adAccounts/{a}", headers={"Authorization": f"Bearer {c['token']}", "LinkedIn-Version": version(),
                                                                                         "X-Restli-Protocol-Version": "2.0.0"}) or {}
    return (True, f"LinkedIn ad account {j.get('name') or a} connected") if str(j.get("id") or "") == a else (False, "LinkedIn didn't return that ad account (MDP approval needed?)")


connections.CONN.setdefault("linkedin", dict(label="LinkedIn", rows=[], login="Your LinkedIn account",
    how="Press Connect and approve posting on your behalf.",
    fields=[F("token", "Access token (filled in by Connect)"), F("person_urn", "Member id (filled in by Connect)", secret=False)], test=_t))
connections.CONN.setdefault("linkedin_ads", dict(label="LinkedIn Ads", rows=[], login="Your LinkedIn account with Campaign Manager access",
    how="Press Connect, then paste your ad account id.",
    fields=[F("token", "Access token (filled in by Connect)"), F("ad_account_id", "Ad account id (a number)", secret=False)], test=_t_ads))


def run_post(h, p, ctx):
    text = str(p.get("text") or "").strip()
    if not text: raise hub.ExError("Write the post.", "", "invalid")
    if len(text) > 3000: raise hub.ExError("The post is over 3,000 characters.", "Shorten it.", "invalid")
    org = str(p.get("organization_id") or "").strip()
    if org:
        if not org.isdigit(): raise hub.ExError("Give the LinkedIn Page (organization) id as a number.", "", "invalid")
        if ctx["mode"] == "live" and ORG_SCOPE not in ((connections.identity("linkedin") or {}).get("scopes_granted") or []):
            raise hub.ExError("Posting as a Page isn't allowed for this connection yet.",
                              "The Page permission (w_organization_social) must be ticked on the LinkedIn app, you must be a Page admin, then reconnect.", "scope")
        author = f"urn:li:organization:{org}"
    else:
        author = str(ctx["conn"].get("person_urn") or "") if ctx["mode"] == "live" else "urn:li:person:practice"
        if not author.startswith("urn:li:person:"): raise hub.ExError("LinkedIn didn't tell us who you are.", "Press Connect again.", "setup")
    body = {"author": author, "commentary": text, "visibility": "PUBLIC", "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []}}
    h.req("POST", f"{REST}/posts", headers=_H(ctx, "linkedin"), json_body=body)
    return {"post_id": h.header("x-restli-id") or None, "author": author}   # Phase H: header names are matched case-insensitively


def _acct(ctx):
    a = str(ctx["conn"].get("ad_account_id") or "").strip() if ctx["mode"] == "live" else "500000001"
    if not a.isdigit(): raise hub.ExError("The LinkedIn ad account id isn't set.", "Paste it on the LinkedIn Ads card.", "setup")
    return a


def _cid(p):
    c = str(p.get("campaign_id") or "").strip()
    if not c.isdigit(): raise hub.ExError("Give the LinkedIn campaign id.", "It's the number in Campaign Manager.", "invalid")
    return c


def run_campaigns(h, p, ctx):
    j = h.req("GET", f"{REST}/adAccounts/{_acct(ctx)}/adCampaigns", headers=_H(ctx, "linkedin_ads"), params={"q": "search"}) or {}
    return {"campaigns": [{"id": c.get("id"), "name": c.get("name"), "status": c.get("status"), "daily_budget": (c.get("dailyBudget") or {}).get("amount")}
                          for c in (j.get("elements") or [])][:50]}


def _patch(h, ctx, cid, sets):
    hd = {**_H(ctx, "linkedin_ads"), "X-RestLi-Method": "PARTIAL_UPDATE"} if ctx["mode"] == "live" else {}
    h.req("POST", f"{REST}/adAccounts/{_acct(ctx)}/adCampaigns/{cid}", headers=hd, json_body={"patch": {"$set": sets}})


def run_pause(h, p, ctx):
    cid = _cid(p); _patch(h, ctx, cid, {"status": "PAUSED"}); return {"campaign_id": cid, "status": "PAUSED"}


def run_budget(h, p, ctx):
    cid = _cid(p)
    try: amt = round(float(p.get("daily_budget")), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the new daily budget as a number.", "", "invalid")
    cur = str(p.get("currency") or "USD").upper()
    if not 10 <= amt <= 100000 or not re.fullmatch(r"[A-Z]{3}", cur): raise hub.ExError("The daily budget must be 10 to 100,000 in a 3-letter currency.", "LinkedIn's minimum is about 10/day.", "invalid")
    _patch(h, ctx, cid, {"dailyBudget": {"amount": f"{amt:.2f}", "currencyCode": cur}})
    return {"campaign_id": cid, "daily_budget": amt, "currency": cur}


def _campaign(h, res, ctx):
    """Phase H read-back: the campaign as LinkedIn shows it now (one GET on the path the change was sent to)."""
    cid = str(res.get("campaign_id") or "")
    j = h.req("GET", f"{REST}/adAccounts/{_acct(ctx)}/adCampaigns/{cid}", headers=_H(ctx, "linkedin_ads")) or {}
    if not cid or str(j.get("id") or "") != cid: raise hub.ExError("LinkedIn doesn't show that campaign.", "Check it in Campaign Manager.", "not_found")
    return j


def verify_pause(h, p, res, ctx):
    """Phase H: read the campaign back from LinkedIn before chat says it was paused."""
    if _campaign(h, res, ctx).get("status") not in (None, "PAUSED"): raise hub.ExError("LinkedIn doesn't show that campaign as paused.", "Check it in Campaign Manager.", "not_found")
    return {}


def verify_budget(h, p, res, ctx):
    """Phase H: read the campaign back from LinkedIn and compare its daily budget with the one just set."""
    amt = (_campaign(h, res, ctx).get("dailyBudget") or {}).get("amount")
    try: same = amt is None or abs(float(amt) - float(res.get("daily_budget"))) < 0.005
    except (TypeError, ValueError): same = True
    if not same: raise hub.ExError("LinkedIn doesn't show the new daily budget on that campaign.", "Check it in Campaign Manager.", "not_found")
    return {}


def practice(method, url, body):
    if url.endswith("/adCampaigns"): return {"elements": [{"id": 1001, "name": "Practice campaign", "status": "ACTIVE", "dailyBudget": {"amount": "20.00"}}]}
    return {}


hub.area("linkedin", "LinkedIn", "linkedin", {
    "post": {"gate": "send", "run": run_post, "no_verify": "Reading a post back needs LinkedIn's r_member_social permission, which this connection does not ask for.", "describe": lambda p: f"Post on LinkedIn{' as Page ' + str(p.get('organization_id')) if p.get('organization_id') else ''}: {str(p.get('text') or '')[:80]}"},
}, practice, live_note="Every post waits for your approval. Posting as a Page needs LinkedIn's Page permission and admin rights.", test=_t)


def _more(p):
    try: return max(0.0, float(p.get("daily_budget") or 0) - float(p.get("was") or 0))
    except (TypeError, ValueError): return float(p.get("daily_budget") or 0)


hub.area("linkedin_ads", "LinkedIn Ads", "linkedin_ads", {
    "list_campaigns": {"gate": None, "run": run_campaigns,"describe": lambda p: "Read your LinkedIn campaigns (read only)"},
    "pause_campaign": {"gate": "change", "run": run_pause, "verify": verify_pause, "describe": lambda p: f"Pause LinkedIn campaign {p.get('campaign_id')}"},
    "set_daily_budget": {"gate": "spend", "run": run_budget, "verify": verify_budget, "money": _more,
                         "describe": lambda p: f"Set LinkedIn campaign {p.get('campaign_id')} daily budget {hub.fmt_money(p.get('was'))} -> {hub.fmt_money(p.get('daily_budget'))}"},
}, practice, spend=True, live_note="LinkedIn ads need Marketing Developer Platform approval. Budget changes wait for your approval.", test=_t_ads)
