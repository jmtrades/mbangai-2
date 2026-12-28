"""TikTok Ads (Marketing API v1.3): launch a website-traffic campaign (campaign + ad group created DISABLED, video + cover uploaded by URL,
ad created, then both switched on), read results (report/integrated/get), pause (approval: it changes the ad account) and change an ad group budget (max +20%/day).
TikTok answers HTTP 200 with a non-zero "code" on errors, so every call is checked. Needs a long-lived advertiser access token
(TikTok for Business developer app, advertiser authorised it) and the advertiser id. TikTok offers a sandbox advertiser: set
"Sandbox" to yes to point at sandbox-ads.tiktok.com (real API, no delivery, no spend)."""
from .. import plurals as _pl
import datetime as dt, json, random, re
from .. import connections, exec_hub as hub
from ..cta_dest import page_ok

PROD = "https://business-api.tiktok.com/open_api/v1.3"
SANDBOX = "https://sandbox-ads.tiktok.com/open_api/v1.3"
LOC = {"GB": "2635167", "UK": "2635167", "US": "6252001", "CA": "6251999", "AU": "2077456", "IE": "2963597", "NZ": "2186224"}
F = connections.F
AUTH_CODES = {40001, 40002, 40104, 40105}
RATE_CODES = {40100, 40016, 51021}

def _base(c): return SANDBOX if str(c.get("sandbox", "")).strip().lower() in ("1", "yes", "true", "y") else PROD

def _t_tt(c):
    h = hub.Http("tiktok_ads", "live")
    j = call(h, c, "GET", "advertiser/info/", params={"advertiser_ids": json.dumps([str(c["advertiser_id"])])})
    ok = any(str(x.get("advertiser_id")) == str(c["advertiser_id"]) for x in j.get("list") or [])
    return ok, "advertiser is reachable with this token" if ok else "token works, but that advertiser id isn't authorised for it"

connections.CONN.setdefault("tiktok_ads", dict(
    label="TikTok Ads (launch, monitor, pause, budgets)", rows=[], login="TikTok Ads Manager admin + TikTok for Business developer app",
    how="TikTok for Business developers: create an app with Ads Management + Reporting scopes, have the advertiser authorise it, "
        "and exchange the auth code for a long-lived access token. Advertiser id is in Ads Manager (top right). "
        "Set Sandbox to yes to use TikTok's sandbox advertiser first. Every launch and budget raise still waits for your tap.",
    fields=[F("access_token", "Access token"), F("advertiser_id", "Advertiser id", False), F("identity_name", "Display name on ads", False, False),
            F("sandbox", "Sandbox (yes/no)", False, False)],
    test=_t_tt))

def call(h, c, method, path, body=None, params=None):
    hd = {"Access-Token": c.get("access_token") or "", "Content-Type": "application/json"} if h.mode == "live" else {}
    url = f"{_base(c) if h.mode == 'live' else PROD}/{path}"
    for i in range(4):
        j = h.req(method, url, headers=hd, json_body=body, params=params) or {}
        code = int(j.get("code", 0) or 0)
        if code == 0: return j.get("data") or {}
        msg = str(j.get("message") or "error")[:160]
        if code in RATE_CODES and i < 3: hub.SLEEP(2 ** i); continue
        if code in AUTH_CODES or "token" in msg.lower(): raise hub.ExError(f"TikTok rejected the access token ({msg}).", "Re-authorise the app and paste a fresh token on the TikTok card.", "auth", code)
        raise hub.ExError(f"TikTok said: {msg} (code {code}).", "Check the ad details or the advertiser's status in Ads Manager.", "provider", code)
    raise hub.ExError("TikTok kept rate-limiting.", "Try again in a few minutes.", "rate", retry=True)

def validate(p):
    errs = []
    if not page_ok(p.get("landing_url"), p.get("practice"), p.get("approved")): errs.append("The landing page must be an https:// link.")
    if not str(p.get("video_url", "")).startswith("https://"): errs.append("TikTok needs a video (an https link to an MP4, 9:16, 5-60s).")
    if not str(p.get("cover_url", "")).startswith("https://"): errs.append("Add a cover image link for the video.")
    t = str(p.get("ad_text", "")).strip()
    if not (1 <= len(t) <= 100): errs.append("Ad text must be 1-100 characters.")
    if re.search(r"[{}#]", t): errs.append("Ad text can't contain # or braces.")
    if not (float(p.get("daily_budget") or 0) >= 20): errs.append("TikTok's minimum ad group daily budget is 20 (account currency).")
    return errs

def _adv(ctx): return str(ctx["conn"].get("advertiser_id")) if ctx["mode"] == "live" else "7000000000000000000"

def run_launch(h, p, ctx):
    errs = validate({**p, "practice": ctx["mode"] != "live", "approved": True})
    if errs: raise hub.ExError(" ".join(errs), "Fix it and ask again.", "invalid")
    c, adv = ctx["conn"], _adv(ctx); days = int(p.get("days") or 7); start = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time())
    camp = call(h, c, "POST", "campaign/create/", {"advertiser_id": adv, "campaign_name": p["name"][:512], "objective_type": "TRAFFIC",
                                                  "budget_mode": "BUDGET_MODE_INFINITE", "operation_status": "DISABLE"})["campaign_id"]
    ag = call(h, c, "POST", "adgroup/create/", {"advertiser_id": adv, "campaign_id": camp, "adgroup_name": f"{p['name']} · ad group"[:512],
        "promotion_type": "WEBSITE", "placement_type": "PLACEMENT_TYPE_NORMAL", "placements": ["PLACEMENT_TIKTOK"],
        "location_ids": [LOC[x.upper()] for x in p.get("countries", ["GB"]) if x.upper() in LOC] or [LOC["GB"]],
        "budget_mode": "BUDGET_MODE_DAY", "budget": float(p["daily_budget"]), "schedule_type": "SCHEDULE_START_END",
        "schedule_start_time": start.strftime("%Y-%m-%d %H:%M:%S"), "schedule_end_time": (start + dt.timedelta(days=days) - dt.timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"),
        "optimization_goal": "CLICK", "billing_event": "CPC", "bid_type": "BID_TYPE_NO_BID", "pacing": "PACING_MODE_SMOOTH", "operation_status": "DISABLE"})["adgroup_id"]
    vd = call(h, c, "POST", "file/video/ad/upload/", {"advertiser_id": adv, "upload_type": "UPLOAD_BY_URL", "video_url": p["video_url"]})
    vid = (vd[0] if isinstance(vd, list) else vd)["video_id"]
    img = call(h, c, "POST", "file/image/ad/upload/", {"advertiser_id": adv, "upload_type": "UPLOAD_BY_URL", "image_url": p["cover_url"]})["image_id"]
    ads = call(h, c, "POST", "ad/create/", {"advertiser_id": adv, "adgroup_id": ag, "creatives": [{"ad_name": f"{p['name']} · ad"[:512], "ad_format": "SINGLE_VIDEO",
        "video_id": vid, "image_ids": [img], "ad_text": p["ad_text"], "call_to_action": p.get("cta", "LEARN_MORE"), "landing_page_url": p["landing_url"],
        "identity_type": "CUSTOMIZED_USER", "display_name": (c.get("identity_name") or p.get("display_name") or "Our team")[:40]}]})["ad_ids"]
    call(h, c, "POST", "adgroup/status/update/", {"advertiser_id": adv, "adgroup_ids": [ag], "operation_status": "ENABLE"})
    call(h, c, "POST", "campaign/status/update/", {"advertiser_id": adv, "campaign_ids": [camp], "operation_status": "ENABLE"})
    return {"campaign_id": camp, "adgroup_id": ag, "ad_ids": ads, "video_id": vid, "status": "ENABLE", "start": str(start.date()), "days": days}

METRICS = ["campaign_name", "spend", "impressions", "clicks", "ctr", "conversion", "cost_per_conversion"]
def run_perf(h, p, ctx):
    end = dt.date.today(); start = end - dt.timedelta(days=6)
    d = call(h, ctx["conn"], "GET", "report/integrated/get/", params={"advertiser_id": _adv(ctx), "report_type": "BASIC", "data_level": "AUCTION_CAMPAIGN",
        "dimensions": json.dumps(["campaign_id"]), "metrics": json.dumps(METRICS), "start_date": str(start), "end_date": str(end), "page_size": 100})
    rows, tgt = [], float(p.get("target_cpa") or 40)
    for r in d.get("list", []):
        m = r.get("metrics", {}); spend = float(m.get("spend") or 0); conv = float(m.get("conversion") or 0); clicks = int(float(m.get("clicks") or 0))
        verdict = "learning" if clicks < 30 else ("winner" if conv and spend / conv <= tgt else ("loser" if not conv and spend > 2 * tgt else "keep"))
        rows.append({"campaign_id": r["dimensions"]["campaign_id"], "name": m.get("campaign_name") or r["dimensions"]["campaign_id"], "status": "ENABLE",
                     "spend": round(spend, 2), "impressions": int(float(m.get("impressions") or 0)), "clicks": clicks, "ctr": round(float(m.get("ctr") or 0), 2),
                     "conversions": round(conv, 1), "cpa": round(spend / conv, 2) if conv else None, "verdict": verdict})
    return {"rows": rows, "window": f"{start} to {end}"}

def run_pause(h, p, ctx):
    call(h, ctx["conn"], "POST", "campaign/status/update/", {"advertiser_id": _adv(ctx), "campaign_ids": p["campaigns"], "operation_status": "DISABLE"})
    return {"paused": p["campaigns"]}

def run_budget(h, p, ctx):
    was, new = float(p["was"]), float(p["daily_budget"])
    if new > was * 1.2 + 1e-9: raise hub.ExError(f"That's more than +20% in a day ({was:g} → {new:g}).", "Raise it by 20% or less; do the rest tomorrow.", "invalid")
    call(h, ctx["conn"], "POST", "adgroup/budget/update/", {"advertiser_id": _adv(ctx), "budget": [{"adgroup_id": p["adgroup_id"], "budget": new}]})
    return {"adgroup_id": p["adgroup_id"], "was": was, "now": new}

# ---- Phase H read-backs: campaign/get/, adgroup/get/ and ad/get/ are GETs filtered to the ids just written
def rows(h, c, adv, path, key, ids):
    """One GET of `path` filtered to `ids` (key = campaign_ids | adgroup_ids | ad_ids): {id: row} for what TikTok shows."""
    d = call(h, c, "GET", path, params={"advertiser_id": adv, "filtering": json.dumps({key: [str(x) for x in ids]}), "page_size": 100})
    return {str(r.get(key[:-1])): r for r in d.get("list") or []}

def _shown(h, ctx, ids, want=None):
    ids = [str(x) for x in ids or [] if x]; got = rows(h, ctx["conn"], _adv(ctx), "campaign/get/", "campaign_ids", ids) if ids else {}
    if not ids or any(i not in got for i in ids): raise hub.ExError("TikTok doesn't show that campaign.", "Check it in TikTok Ads Manager.", "not_found")
    if want and any(got[i].get("operation_status") not in (None, want) for i in ids):
        raise hub.ExError("TikTok still shows that campaign as switched on.", "Check it in TikTok Ads Manager.", "not_found")
    return {}

def verify_campaign(h, p, res, ctx):
    """Phase H: read the new campaign back from TikTok before chat says it was launched."""
    return _shown(h, ctx, [res.get("campaign_id")])

def verify_pause(h, p, res, ctx):
    """Phase H: read the paused campaigns back from TikTok; every one must be there and switched off."""
    return _shown(h, ctx, res.get("paused"), "DISABLE")

def verify_budget(h, p, res, ctx):
    """Phase H: read the ad group back from TikTok and compare its budget with the one just set."""
    gid = str(res.get("adgroup_id") or ""); r = rows(h, ctx["conn"], _adv(ctx), "adgroup/get/", "adgroup_ids", [gid]).get(gid) if gid else None
    if not r: raise hub.ExError("TikTok doesn't show that ad group.", "Check it in TikTok Ads Manager.", "not_found")
    try: same = r.get("budget") is None or abs(float(r["budget"]) - float(res.get("now"))) < 0.005
    except (TypeError, ValueError): same = True
    if not same: raise hub.ExError("TikTok doesn't show the new budget on that ad group.", "Check it in TikTok Ads Manager.", "not_found")
    return {}

# ---- A/B hook test from the video pipeline: one ad group per hook (same audience + budget), all DISABLED until everything exists
def validate_hook_test(p):
    errs = []
    if not page_ok(p.get("landing_url"), p.get("practice"), p.get("approved")): errs.append("The landing page must be an https:// link.")
    ads = p.get("ads") or []
    if not 2 <= len(ads) <= 5: errs.append("A hook test needs 2 to 5 finished 9:16 cuts.")
    for a in ads:
        t = str(a.get("ad_text", "")).strip()
        if not (1 <= len(t) <= 100) or re.search(r"[{}#]", t): errs.append(f"Ad text for hook {a.get('hook')} must be 1-100 characters with no # or braces."); break
        if not 5 <= float(a.get("duration") or 0) <= 60.5: errs.append(f"Hook {a.get('hook')}'s cut is {a.get('duration')}s; TikTok takes 5-60s."); break
    if not (float(p.get("per_adgroup") or 0) >= 20): errs.append("TikTok's minimum ad group daily budget is 20 (account currency), per hook.")
    return errs

def _media_urls(h, p, a):
    if h.mode != "live":   # practice: labelled placeholders, never fetched by anyone
        return f"https://practice.invalid/{p['pkg']}/{a['file']}", f"https://practice.invalid/{p['pkg']}/{a['thumb']}"
    from .. import video_ads as VA
    v, c = VA.sign_link(p["user"], p["pkg"], a["file"]), VA.sign_link(p["user"], p["pkg"], a["thumb"])
    if not (v and c): raise hub.ExError("TikTok downloads each video from a public https link, and this workspace has no public address yet, so nothing was created.",
                                        "Publish the workspace on its https address (or upload the MP4s in TikTok Ads Manager yourself), then approve again.", "setup")
    return v, c

def run_hook_test(h, p, ctx):
    errs = validate_hook_test({**p, "practice": ctx["mode"] != "live", "approved": True})
    if errs: raise hub.ExError(" ".join(errs), "Fix it and ask again.", "invalid")
    c, adv = ctx["conn"], _adv(ctx); days = int(p.get("days") or 7); start = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time())
    media = [_media_urls(h, p, a) for a in p["ads"]]          # resolve every link first: no half-built campaign if one is missing
    camp = call(h, c, "POST", "campaign/create/", {"advertiser_id": adv, "campaign_name": p["name"][:512], "objective_type": "TRAFFIC",
                                                  "budget_mode": "BUDGET_MODE_INFINITE", "operation_status": "DISABLE"})["campaign_id"]
    groups = []
    for a, (vurl, curl) in zip(p["ads"], media):
        ag = call(h, c, "POST", "adgroup/create/", {"advertiser_id": adv, "campaign_id": camp, "adgroup_name": f"{p['name']} · hook {a['hook']}"[:512],
            "promotion_type": "WEBSITE", "placement_type": "PLACEMENT_TYPE_NORMAL", "placements": ["PLACEMENT_TIKTOK"],
            "location_ids": [LOC[x.upper()] for x in p.get("countries", ["GB"]) if x.upper() in LOC] or [LOC["GB"]],
            "budget_mode": "BUDGET_MODE_DAY", "budget": float(p["per_adgroup"]), "schedule_type": "SCHEDULE_START_END",
            "schedule_start_time": start.strftime("%Y-%m-%d %H:%M:%S"), "schedule_end_time": (start + dt.timedelta(days=days) - dt.timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S"),
            "optimization_goal": "CLICK", "billing_event": "CPC", "bid_type": "BID_TYPE_NO_BID", "pacing": "PACING_MODE_SMOOTH", "operation_status": "DISABLE"})["adgroup_id"]
        vd = call(h, c, "POST", "file/video/ad/upload/", {"advertiser_id": adv, "upload_type": "UPLOAD_BY_URL", "video_url": vurl, "file_name": a["file"]})
        vid = (vd[0] if isinstance(vd, list) else vd)["video_id"]
        img = call(h, c, "POST", "file/image/ad/upload/", {"advertiser_id": adv, "upload_type": "UPLOAD_BY_URL", "image_url": curl})["image_id"]
        ad = call(h, c, "POST", "ad/create/", {"advertiser_id": adv, "adgroup_id": ag, "creatives": [{"ad_name": f"{p['name']} · hook {a['hook']}"[:512], "ad_format": "SINGLE_VIDEO",
            "video_id": vid, "image_ids": [img], "ad_text": a["ad_text"], "call_to_action": "LEARN_MORE", "landing_page_url": p["landing_url"],
            "identity_type": "CUSTOMIZED_USER", "display_name": (c.get("identity_name") or p.get("display_name") or "Our team")[:40]}]})["ad_ids"]
        groups.append({"hook": a["hook"], "adgroup_id": ag, "video_id": vid, "ad_ids": ad})
    call(h, c, "POST", "adgroup/status/update/", {"advertiser_id": adv, "adgroup_ids": [g["adgroup_id"] for g in groups], "operation_status": "ENABLE"})
    call(h, c, "POST", "campaign/status/update/", {"advertiser_id": adv, "campaign_ids": [camp], "operation_status": "ENABLE"})
    return {"campaign_id": camp, "adgroups": groups, "status": "ENABLE", "start": str(start.date()), "days": days}

_SEQ = {"n": 0}
def _id(): _SEQ["n"] += 1; return f"17{_SEQ['n']:017d}"
def practice(method, url, body):
    path = url.split("/v1.3/", 1)[-1]; ok = lambda d: {"code": 0, "message": "OK", "request_id": "practice", "data": d}
    if path.startswith("advertiser/info"): return ok({"list": [{"advertiser_id": "7000000000000000000", "name": "Practice advertiser"}]})
    if path == "campaign/create/": return ok({"campaign_id": _id()})
    if path == "adgroup/create/": return ok({"adgroup_id": _id()})
    if path == "file/video/ad/upload/": return ok([{"video_id": "v10033g50000practice"}])
    if path == "file/image/ad/upload/": return ok({"image_id": "ad-site-i18n-sg/practice"})
    if path == "ad/create/": return ok({"ad_ids": [_id()]})
    if path.endswith("status/update/") or path == "adgroup/budget/update/": return ok({})
    if path == "report/integrated/get/":
        rnd = random.Random(11); out = []
        for k, (nm, q) in enumerate([("AI Launch · TikTok · hook A", 1.0), ("AI Launch · TikTok · hook B", 0.0)]):
            clicks = 60 + 30 * k; spend = clicks * (1.0 + rnd.random() * 0.4); conv = round(clicks * 0.06 * q, 1)
            out.append({"dimensions": {"campaign_id": f"18{k}0000000000000000"}, "metrics": {"campaign_name": nm, "spend": f"{spend:.2f}", "impressions": str(clicks * 90),
                        "clicks": str(clicks), "ctr": f"{100 / 90:.2f}", "conversion": str(conv), "cost_per_conversion": f"{spend / conv:.2f}" if conv else "0"}})
        return ok({"list": out, "page_info": {"page": 1, "total_number": len(out)}})
    return ok({})

def _money(p): return float(p.get("daily_budget") or 0)
hub.area("tiktok_ads", "TikTok Ads", "tiktok_ads", {
    "launch": {"gate": "spend", "run": run_launch, "verify": verify_campaign, "money": _money,
               "describe": lambda p: f"Launch TikTok traffic campaign '{p.get('name')}' at {hub.fmt_money(p.get('daily_budget'))}/day for {p.get('days', 7)} days "
                                     f"(most it can spend: {hub.fmt_money(float(p.get('daily_budget') or 0) * int(p.get('days') or 7))}), 1 video ad, to {p.get('landing_url') or 'no page yet'}"},
    "hook_test": {"gate": "spend", "always_ask": True, "run": run_hook_test, "verify": verify_campaign, "money": lambda p: float(p.get("per_adgroup") or 0) * len(p.get("ads") or []),
                  "describe": lambda p: f"A/B hook test on TikTok: {len(p.get('ads') or [])} ad groups (one per hook) at {hub.fmt_money(p.get('per_adgroup'))}/day each for "
                                        f"{p.get('days', 7)} days (most it can spend: {hub.fmt_money(float(p.get('per_adgroup') or 0) * len(p.get('ads') or []) * int(p.get('days') or 7))}), to {p.get('landing_url') or 'no page yet'}"},
    "budget": {"gate": "spend", "run": run_budget, "verify": verify_budget, "money": lambda p: float(p["daily_budget"]) - float(p["was"]),
               "describe": lambda p: f"Change ad group budget {hub.fmt_money(p.get('was'))} → {hub.fmt_money(p.get('daily_budget'))} (max +20%/day)"},
    "perf": {"gate": None, "run": run_perf,"describe": lambda p: "Read last-7-day TikTok results"},
    "pause": {"gate": "change", "run": run_pause, "verify": verify_pause, "describe": lambda p: f"Pause {_pl.n(len(p.get('campaigns', [])), 'TikTok campaign')}"},
}, practice, live_note="TikTok has a sandbox advertiser (real API, no delivery): set Sandbox to yes to test there before going live.", spend=True, test=_t_tt)

# ------------------------------------------------------------------ chat
TT = r"(?:tik ?tok(?: ads?| campaigns?)?)"
def chat(X):
    cols = [["name", "Campaign"], ["spend", "Spend"], ["clicks", "Clicks"], ["ctr", "CTR %"], ["conversions", "Conv."], ["cpa", "CPA"], ["verdict", "Verdict"]]
    R_RUN = re.compile(r"\b(?:make|create|build|launch|run|start|put live)\b[^.?!\n]{0,40}\b" + TT + r"\b", re.I)
    R_PERF = re.compile(r"\bhow (?:are|is)\b[^.?!\n]{0,15}\b" + TT + r"|\b" + TT + r"\b[^.?!\n]{0,15}\b(?:results|performance|stats|doing|report)\b", re.I)
    R_PAUSE = re.compile(r"\b(?:pause|stop|turn off|kill)\b[^.?!\n]{0,30}\btik ?tok\b", re.I)

    def spec(user, text):
        from .. import meta_ads
        r = meta_ads.parse_request(text); p = X._profile(user); biz = (p.get("business_name") or "Your business")[:40]
        urls = re.findall(r"https://\S+", text or ""); vid = next((u for u in urls if re.search(r"\.(?:mp4|mov)(?:\?|$)", u, re.I)), "")
        cover = next((u for u in urls if re.search(r"\.(?:jpe?g|png)(?:\?|$)", u, re.I)), ""); link = next((u for u in urls if u not in (vid, cover)), "") or p.get("website") or __import__("operator_ai.sites", fromlist=["x"]).landing_url(user) or ""
        if hub.mode("tiktok_ads") == "practice":
            vid = vid or "https://practice.invalid/video.mp4"; cover = cover or "https://practice.invalid/cover.jpg"   # practice files are never fetched. B3: the landing page is never made up
        offer = (p.get("offer") or p.get("niche") or "what we do")[:60]
        text_ = re.sub(r"[#{}]", "", f"{biz}: {offer}. See how it works.")[:100]
        return {"name": f"AI Launch · {biz} · {dt.date.today():%d %b %Y} · TikTok", "daily_budget": max(20, r.get("daily") or 20), "days": r.get("days") or 7,
                "countries": r.get("countries") or ["GB"], "landing_url": link, "video_url": vid, "cover_url": cover, "ad_text": text_, "display_name": biz, "practice": hub.mode("tiktok_ads") == "practice"}

    def t_run(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Running TikTok ads"): return {"tool": "tt_run", "final": True}
        s = spec(user, turn.user_text); errs = validate(s)
        if errs:
            turn.step(sid, label="TikTok plan needs a fix first", status="blocked", detail=errs[0]); X.connect_card(turn, "tiktok_ads", user)
            turn.say("Nothing was launched or charged yet. Before I can set up the TikTok launch: " + " ".join(errs) + " Paste those links here and I'll put the launch in your approval queue for your OK."); return {"tool": "tt_run", "status": "needs_fix", "final": True}
        a = X.propose_and_report(turn, sid, user, "tiktok_ads", "launch", s, "TikTok launch",
                                 lambda a: f"Launched under your standing permission: {a['summary']['text']}. {X.mode_line('tiktok_ads')}")
        return {"tool": "tt_run", "status": a["status"], "action": a["id"], "final": True}

    def _perf(turn, sid, user):
        a = hub.propose("tiktok_ads", "perf", {"target_cpa": 40}, user, turn.tid)
        if a["status"] != "done":
            e = a.get("error") or {}; turn.step(sid, label="TikTok results", status="failed", detail=e.get("message", "")); turn.say(f"{e.get('message')} {'' if e.get('kind') == 'setup' else e.get('fix', '')}".strip()); return None
        return a["result"]["rows"]

    def t_perf(turn, sid, c, user):
        rows = _perf(turn, sid, user)
        if rows is None: return {"tool": "tt_perf", "final": True}
        turn.step(sid, label=f"TikTok results: {len(rows)} campaigns", status="done", detail="last 7 days")
        X.table_card(turn, "tiktok_ads", "TikTok Ads · last 7 days", cols, rows, X.mode_line("tiktok_ads"))
        w = [r["name"] for r in rows if r["verdict"] == "winner"]; l = [r["name"] for r in rows if r["verdict"] == "loser"]
        turn.say(f"{len(rows)} TikTok campaigns in the last 7 days. " + (f"Winner: {', '.join(w)}. " if w else "") + (f"Losing: {', '.join(l)}; say 'pause the TikTok losers' and I'll line up the pause for your approval. " if l else "") + X.mode_line("tiktok_ads"))
        return {"tool": "tt_perf", "rows": len(rows), "final": True}

    def t_pause(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Pausing TikTok ads"): return {"tool": "tt_pause", "final": True}
        rows = _perf(turn, sid, user) or []; every = re.search(r"\b(?:all|everything)\b", turn.user_text or "", re.I)
        pick = [r for r in rows if every or r["verdict"] == "loser"]
        if not pick: turn.step(sid, label="Nothing to pause", status="done"); turn.say("No losing TikTok campaign to pause right now."); return {"tool": "tt_pause", "final": True}
        X.propose_and_report(turn, sid, user, "tiktok_ads", "pause", {"campaigns": [r["campaign_id"] for r in pick]}, "Pausing TikTok campaigns",
                             lambda a: f"Paused {', '.join(r['name'] for r in pick)}. {X.mode_line('tiktok_ads')}")
        return {"tool": "tt_pause", "final": True}

    def fast(t, tid, user):
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if R_PAUSE.search(t): return go("tt_pause")
        from ..turn_evidence import advice
        if advice(t): return None
        if R_PERF.search(t): return go("tt_perf")
        if R_RUN.search(t): return go("tt_run")
    X.add_area_chat({"tt_run": t_run, "tt_perf": t_perf, "tt_pause": t_pause}, "TikTok Ads", fast,
                    "- tt_run: make a TikTok video ad and launch it (one-tap spend approval; needs a video link, practice uses a sample). tt_perf: TikTok results. tt_pause: pause losing TikTok campaigns. args: none")
