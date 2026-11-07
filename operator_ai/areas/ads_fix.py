"""One-tap fixes from an ads analysis (W2): pause, scale +20%, duplicate (Meta ad sets, created PAUSED).
Three hidden exec_hub areas, one per platform. Their mode follows the analysis source (ads_analysis.source_mode), so a fix proposed from
a DEMO analysis can only ever touch the practice simulator, and a live one re-checks the switches when the owner taps Approve.
Every op is gated (pause = "change", scale = "spend", duplicate = "change": the copy is created paused, so it can't spend)."""
from __future__ import annotations
import json, re, secrets
from .. import exec_hub as hub, ads_analysis as AA

def _target_account(p, ctx):
    """The account this write would actually go to: the connected one when live, the practice account otherwise."""
    pl = p["platform"]
    if ctx["mode"] != "live": return AA.PRACTICE_ACCT[pl]
    return AA.account_id(pl, AA.Live(pl))

def _check_account(p, ctx):
    """Binding: a fix runs only against the exact account id and object id the analysis recorded, in every mode.
    No account on the payload, a different account, or a missing object id: refused before any call is made."""
    if p.get("platform") not in AA.PLATFORMS: raise hub.ExError("This fix names no supported ad platform.", "Run the analysis again.", "invalid")
    if not p.get("id"): raise hub.ExError("This fix names no campaign, ad set or ad id, so nothing was changed.", "Run the analysis again and tap the fix from it.", "invalid")
    want, now = str(p.get("account") or ""), str(_target_account(p, ctx) or "")
    if not want: raise hub.ExError("This fix isn't bound to an ad account, so nothing was changed.", "Run the analysis again and tap the fix from the new one.", "invalid")
    if want != now:
        raise hub.ExError(f"This fix is bound to ad account {want}, not the one this workspace would write to ({now or 'none'}). Nothing was changed.",
                          "Run the analysis again and tap the fix from the new one.", "stale")

def _check_campaign(p, actual):
    """Second binding: the object the provider hands back must sit in the campaign the analysis saw it in."""
    want, have = str(p.get("campaign_id") or ""), str(actual or "")
    if want and have and want != have:
        raise hub.ExError(f"{p.get('name') or p['id']} now sits in campaign {have}, not {want} as analysed. Nothing was changed.", "Run the analysis again.", "stale")

def _cap(p):
    was, new = float(p["was"]), float(p["daily_budget"])
    if new > was * 1.2 + 1e-6: raise hub.ExError(f"That's more than +20% in a day ({was:g} → {new:g}).", "Raise it by 20% or less; do the rest in a few days.", "invalid")
    if new <= 0: raise hub.ExError("A budget has to be above zero.", "", "invalid")
    return was, new

# ---------------------------------------------------------------- Meta
def _meta_live():
    from ..live import meta as LM, net
    try: return LM.client_for_tenant(AA._meta_acct()), net
    except LM.MetaDisabled as e: raise hub.ExError("Meta live writes are switched off: " + "; ".join(e.reasons), "Switch Meta live on in Connections.", "gate")

def _meta(h, ctx, method, path, **data):
    """Practice: the simulator answers via Http. Live: the signed Graph client (appsecret_proof), errors mapped."""
    if ctx["mode"] != "live": return h.req(method, f"https://graph.facebook.com/{AA.META_V}/{path}", json_body=data)
    cl, net = _meta_live()
    h.calls.append({"method": method, "url": f"https://graph.facebook.com/{cl.version}/{path}"})
    try: return cl.get(path, **data) if method == "GET" else cl.post(path, **data)
    except net.LiveError as e:
        code = getattr(e, "code", None)
        if code == 190: raise hub.ExError("Meta rejected the login (expired or revoked).", "Reconnect Meta in Connections.", "auth", 190)
        if code == 10 or (isinstance(code, int) and 200 <= code <= 299): raise hub.ExError("Meta says this login can't change that ad account.", "Grant ads_management, then reconnect.", "permission", code)
        raise hub.ExError(f"Meta refused: {net.redact(str(e))[:160]}", "Nothing else was changed.", "provider", code)

def _meta_readback(h, p, ctx, fields="campaign_id,account_id"):
    """Read the object back before writing and refuse if it isn't the account/campaign the analysis bound the fix to."""
    cur = _meta(h, ctx, "GET", p["id"], fields=fields) or {}
    acct = str(cur.get("account_id") or "")
    if acct and ("act_" + acct.removeprefix("act_")) != ("act_" + str(p.get("account") or "").removeprefix("act_")):
        raise hub.ExError(f"{p.get('name') or p['id']} belongs to ad account act_{acct}, not the one analysed. Nothing was changed.", "Run the analysis again.", "stale")
    _check_campaign(p, cur.get("campaign_id")); return cur

def meta_pause(h, p, ctx):
    _check_account(p, ctx); _meta_readback(h, p, ctx)
    _meta(h, ctx, "POST", p["id"], status="PAUSED"); return {"paused": p["id"], "name": p.get("name")}

def meta_scale(h, p, ctx):
    _check_account(p, ctx); was, new = _cap(p)
    cur = _meta_readback(h, p, ctx, "daily_budget,campaign_id,account_id")
    have = float(cur.get("daily_budget") or 0) / 100
    if abs(have - was) > .011: raise hub.ExError(f"The budget changed since the analysis (now {have:,.2f}).", "Run the analysis again before scaling.", "stale")
    _meta(h, ctx, "POST", p["id"], daily_budget=str(int(round(new * 100)))); return {"adset": p["id"], "was": was, "now": new}

def meta_dup(h, p, ctx):
    _check_account(p, ctx); _meta_readback(h, p, ctx)
    r = _meta(h, ctx, "POST", f"{p['id']}/copies", deep_copy="true", status_option="PAUSED",
              rename_options={"rename_strategy": "DEEP_RENAME", "rename_suffix": " · copy"})
    return {"copy": r.get("copied_adset_id"), "status": "PAUSED"}

# ---------------------------------------------------------------- Google
def _gads(h, ctx):
    from . import google_ads as GA
    if ctx["mode"] != "live": return GA, {}, AA.PRACTICE_ACCT["google"]
    return GA, GA.headers(h, ctx["conn"]), GA._cid(ctx["conn"].get("customer_id"))

def google_pause(h, p, ctx):
    _check_account(p, ctx); GA, hd, cust = _gads(h, ctx)
    GA._mutate(h, hd, cust, "campaigns", [{"update": {"resourceName": f"customers/{cust}/campaigns/{p['id']}", "status": "PAUSED"}, "updateMask": "status"}])
    return {"paused": p["id"], "name": p.get("name")}

def google_scale(h, p, ctx):
    _check_account(p, ctx); was, new = _cap(p); GA, hd, cust = _gads(h, ctx)
    res = p.get("budget_resource") or f"customers/{cust}/campaignBudgets/{p['id']}"
    GA._mutate(h, hd, cust, "campaignBudgets", [{"update": {"resourceName": res, "amountMicros": str(GA.micros(new))}, "updateMask": "amount_micros"}])
    return {"campaign": p["id"], "was": was, "now": new}

# ---------------------------------------------------------------- TikTok
def _tt(h, ctx, path, body):
    from . import tiktok_ads as TT
    adv = str(ctx["conn"].get("advertiser_id")) if ctx["mode"] == "live" else AA.PRACTICE_ACCT["tiktok"]
    return TT.call(h, ctx["conn"], "POST", path, {"advertiser_id": adv, **body})

def tiktok_pause(h, p, ctx):
    _check_account(p, ctx)
    if p.get("level") == "ad": _tt(h, ctx, "ad/status/update/", {"ad_ids": [p["id"]], "operation_status": "DISABLE"})
    else: _tt(h, ctx, "adgroup/status/update/", {"adgroup_ids": [p["id"]], "operation_status": "DISABLE"})
    return {"paused": p["id"], "name": p.get("name")}

def tiktok_scale(h, p, ctx):
    _check_account(p, ctx); was, new = _cap(p)
    _tt(h, ctx, "adgroup/budget/update/", {"budget": [{"adgroup_id": p["id"], "budget": new}]}); return {"adgroup": p["id"], "was": was, "now": new}

def _nodup(h, p, ctx): raise hub.ExError("Duplicating is only wired for Meta ad sets.", "Duplicate it in the platform's own UI.", "unsupported")

# ---------------------------------------------------------------- practice simulators (change the DEMO account the analysis reads)
def practice_meta(method, url, body):
    path = url.split(f"/{AA.META_V}/", 1)[-1]
    if method == "GET":
        b = next((x for x in AA.META_BOOK if x["sid"] == path), None)
        ad = next(((x, y) for x in AA.META_BOOK for y in x["ads"] if y["id"] == path), None)
        st = AA.practice_state("meta").get(path, {})
        cid = (b or {}).get("cid") or (ad[0]["cid"] if ad else None) or (st.get("extra") or {}).get("campaign_id")
        return {"id": path, "daily_budget": str(int(round((st.get("budget") or (b or {}).get("budget") or 0) * 100))),
                "campaign_id": cid, "account_id": AA.PRACTICE_ACCT["meta"].removeprefix("act_")}
    if path.endswith("/copies"):
        sid = path.split("/")[0]; b = next((x for x in AA.META_BOOK if x["sid"] == sid), {}); new = "12020000000000" + str(secrets.randbelow(9000) + 1000)
        AA.set_practice("meta", new, "PAUSED", AA.practice_state("meta").get(sid, {}).get("budget") or b.get("budget"),
                        {"copy_of": sid, "name": f"{b.get('adset', sid)} · copy", "campaign_id": b.get("cid")})
        return {"copied_adset_id": new}
    if body.get("status"): AA.set_practice("meta", path, body["status"])
    if body.get("daily_budget"): AA.set_practice("meta", path, budget=int(body["daily_budget"]) / 100)
    return {"success": True}

def practice_google(method, url, body):
    for op in body.get("operations") or []:
        u = op.get("update") or {}; rid = u.get("resourceName", "")
        if rid.split("/")[-2:-1] == ["campaigns"] and u.get("status"): AA.set_practice("google", rid.split("/")[-1], "PAUSED")
        if "/campaignBudgets/" in rid and u.get("amountMicros"):
            cid = rid.split("/")[-1].lstrip("9")
            AA.set_practice("google", cid, budget=int(u["amountMicros"]) / 1e6)
    return {"results": [{"resourceName": (op.get("update") or {}).get("resourceName")} for op in body.get("operations") or []]}

def practice_tiktok(method, url, body):
    path = url.split("/v1.3/", 1)[-1]
    if path == "adgroup/status/update/":
        for g in body.get("adgroup_ids") or []: AA.set_practice("tiktok", str(g), "PAUSED")
    if path == "ad/status/update/":
        for a in body.get("ad_ids") or []:
            g = next((x["gid"] for x in AA.TIKTOK_BOOK for y in x["ads"] if y["id"] == str(a)), None)
            if g: AA.set_practice("tiktok", g, "PAUSED")      # one ad per demo ad group: pausing the ad stops the group's delivery
    if path == "adgroup/budget/update/":
        for b in body.get("budget") or []: AA.set_practice("tiktok", str(b["adgroup_id"]), budget=float(b["budget"]))
    return {"code": 0, "message": "OK", "request_id": "practice", "data": {}}

def _desc(verb):
    def d(p):
        lvl = (p.get("level") or "").replace("adgroup", "ad group").replace("adset", "ad set")
        base = f"{verb} {AA.LABEL[p['platform']]} {lvl} '{p.get('name') or p['id']}'"
        if verb == "Raise budget on": base += f" {hub.fmt_money(p.get('was'), p.get('currency'))} → {hub.fmt_money(p.get('daily_budget'), p.get('currency'))}/day (+20% max)"
        if verb == "Duplicate": base += " (the copy is created PAUSED)"
        return base + (f": {p['why']}" if p.get("why") else "")
    return d

OPS = {
    "meta": (meta_pause, meta_scale, meta_dup, practice_meta),
    "google": (google_pause, google_scale, _nodup, practice_google),
    "tiktok": (tiktok_pause, tiktok_scale, _nodup, practice_tiktok),
}
for _p, (_pause, _scale, _dup, _prac) in OPS.items():
    hub.area(AA.AREA[_p], f"{AA.LABEL[_p]} fixes", AA.CONN[_p], {
        "pause": {"gate": "change", "run": _pause, "describe": _desc("Pause")},
        "scale": {"gate": "spend", "run": _scale, "describe": _desc("Raise budget on"), "money": lambda p: round(float(p["daily_budget"]) - float(p["was"]), 2)},
        "duplicate": {"gate": "change", "run": _dup, "describe": _desc("Duplicate")},
    }, _prac, spend=True, mode_fn=(lambda p=_p: AA.source_mode(p)["mode"]), hidden=True,
       live_note="Follows the analysis: live only when the ad account is connected and switched live.")
    _ungated = [k for k, o in hub.AREAS[AA.AREA[_p]]["ops"].items() if not o.get("gate")]
    assert not _ungated, f"ads_fix {_p}: every op must wait for the owner's tap; ungated: {_ungated}"   # no fix may ever run on its own

# ---------------------------------------------------------------- chat
R_ANALYSE = re.compile(
    r"\b(?:analy[sz]e|audit|diagnose|review|break ?down|look (?:at|over)|check)\b[^.?!\n]{0,30}\b(?:my |our |the |client'?s? )?(?:\w+ )?(?:ads?|campaigns?|ad accounts?|ad spend|facebook ads|meta ads|google ads|tik ?tok ads)\b"
    r"|\b(?:bottlenecks?|what'?s (?:wrong|broken|not working) with (?:my|our|the) (?:\w+ )?(?:ads?|campaigns?)|why (?:are|aren'?t|is|isn'?t) (?:my|our|the) (?:\w+ )?(?:ads?|campaigns?) (?:not )?(?:working|converting|performing|getting))\b"
    r"|\bads? (?:analysis|audit|diagnosis|health check)\b", re.I)
R_HOWTO = re.compile(r"\b(?:how (?:do|should|can|would) (?:i|you|we|one)|how to|teach|explain|what is|what are|what does|tips? (?:on|for))\b", re.I)   # learning questions go to the coach
R_NOT = re.compile(r"\b(?:write|make|create|generate|draft|launch|run (?:an?|some|new)|script)\b", re.I)

def route(t, tid, user):
    t = (t or "").strip()
    if not t or len(t) > 400 or user.get("role") not in ("owner", "coach"): return None
    if not R_ANALYSE.search(t) or R_HOWTO.search(t) or (R_NOT.search(t) and not re.search(r"\b(?:analy[sz]e|audit|diagnose|bottleneck)", t, re.I)): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "ads_analyse"}]}, "fast"

def chat(X):
    def t_analyse(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Analysing ad accounts"): return {"tool": "ads_analyse", "final": True}
        text = turn.user_text or ""
        since, until, label = AA.parse_range(text); plats = AA.parse_platforms(text)
        client = None
        try:
            from .. import client_memory as CM
            client = CM.match_in_text(user, text)
        except Exception: client = None
        steps = {}
        def step(p, status, detail):
            k = steps.setdefault(p, f"{sid}_{p}")
            turn.step(k, label=f"{AA.LABEL[p]}: {'reading' if status == 'running' else 'read'}", status=status, detail=detail[:220])
        res = AA.analyse(plats or None, since, until, user, client=(client or {}).get("name"), range_label=label, step=step)
        if client:
            try: CM.add_history(user, client["id"], "ads_analysis", res["headline"], {"run": res["id"]})
            except Exception: pass
        turn.emit({"t": "card", "kind": "ads_analysis", "run": _card(res)})
        for r in res["platforms"]:
            if r["status"] in ("reconnect", "disconnected") or (r["mode"] == "practice" and not r["connected"]):
                aid = {"meta": None, "google": "google_ads", "tiktok": "tiktok_ads"}[r["platform"]]
                if aid and r["status"] in ("reconnect", "disconnected"): X.connect_card(turn, aid, user, r.get("message") or "")
        say = res["headline"]
        if res["demo"]:
            say = "DEMO: " + say + " These numbers come from a simulated practice account, not yours. Connect Meta, Google or TikTok and switch it live, and I'll pull your real account the same way."
        top = [a for f in res["findings"] for a in f["actions"]][:3]
        if top: say += " Each finding has its fix; tap Prepare fix on any action and it goes to you for approval. Nothing changes until you approve it."
        turn.say(say)
        turn.emit({"t": "suggest", "items": ["Analyse last 30 days", "Only Meta, last 7 days", "What should I fix first?"]})
        return {"tool": "ads_analyse", "run": res["id"], "findings": len(res["findings"]), "final": True}
    X.add_area_chat({"ads_analyse": t_analyse}, "Ads analysis", route,
                    "- ads_analyse: pull the connected ad accounts (Meta/Google/TikTok) over a date range and find bottlenecks with fixes. Never ask the user for numbers. args: none")

def _card(res):
    """The run as the chat card shows it: trimmed rows, but every finding and action."""
    out = json.loads(json.dumps(res, default=str))
    for r in out["platforms"]:
        r["ads"] = (r.get("ads") or [])[:12]
        for a in r["ads"]: a.pop("daily", None)
    return out
