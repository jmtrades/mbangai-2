"""MEDIA BUYER role: plan -> build paused campaign objects -> one-tap launch card -> read results -> optimisation actions queued for approval.

Builds on the PRACTICE (mock) ad account through actions.propose: creates are PAUSED at no spend (auto), go-live and every
budget/status change is an approval card. Real Meta/Google/TikTok launches stay on the existing approval-gated adapters."""
from __future__ import annotations
import re
from .. import actions, db
from . import core

PRACTICE = "act_PRACTICE_ROLES"   # role-built objects only: a separate, EMPTY labelled practice (mock) account - no real money, no real Meta
SEEDED_DEMO = "act_DEMO_0001"      # the seeded DEMO campaigns (Thunder Dome / Hammer Them); role builds never land here
PRACTICE_NAME = "PRACTICE (role-built) ad account - mock, no real money, kept separate from the seeded DEMO campaigns"

def _role_adapter():
    from ..adapters.ads import MockAdsAdapter
    class RolePractice(MockAdsAdapter):
        def account(self): return {**super().account(), "name": PRACTICE_NAME, "group": "role-practice"}
    return RolePractice(PRACTICE, seed=False)

def _practice_aware(orig):
    """Workspaces without a connected Meta account still get the labelled practice account for role work. Only the explicit
    practice account id maps to the mock; anything else goes to the original gated adapter selection (real Meta stays gated)."""
    if getattr(orig, "_roles_practice", False): return orig
    def f(system, account):
        if system == "ads" and account == PRACTICE: return _role_adapter()
        if system == "ads" and account == SEEDED_DEMO:
            from ..adapters.ads import MockAdsAdapter
            return MockAdsAdapter(SEEDED_DEMO)
        return orig(system, account)
    f._roles_practice = True
    return f
actions._adapter = _practice_aware(actions._adapter)

def _p(op, params, reason, target=None, run_id=None, account=PRACTICE):
    return actions.propose("ads", op, params, reason, account=account, target=target, run_id=run_id, demo=True)

PLATFORMS = {"meta": "Meta (Facebook/Instagram)", "google": "Google Search", "tiktok": "TikTok"}

def _platform(t):
    t = (t or "").lower()
    return "google" if "google" in t else "tiktok" if "tiktok" in t else "meta"

def _objective(t):
    t = (t or "").lower()
    if re.search(r"\bleads?\b|\bopt-?ins?\b|\bsign-?ups?\b", t): return "LEADS"
    return "SALES" if re.search(r"\b(?:sales|purchases?|checkout|ecom(?:merce)?|buy now)\b", t) else "CALLS" if re.search(r"\b(?:calls?|book(?:ed|ings?)?)\b", t) else "LEADS"

def plan(request, username):
    f = core.facts(username, request); daily = core.money(request, 50.0); plat = _platform(request); obj = _objective(request)
    target_cpl = round(max(5.0, daily / 5), 2) if obj == "LEADS" else round(max(20.0, daily / 2), 2)
    audiences = [
        {"name": "Broad (algorithm-led)", "targeting": {"geo": "your market", "age": "25-60", "interests": []}, "share": 0.4},
        {"name": f"Interest stack: {f['niche']}", "targeting": {"geo": "your market", "age": "25-60", "interests": [f["niche"], "small business", "entrepreneurship"]}, "share": 0.3},
        {"name": "Warm retargeting (site + video viewers 30d)", "targeting": {"custom": ["site_visitors_30d", "video_50pct_30d"], "exclude": ["leads_180d"]}, "share": 0.3}]
    hooks = [f"Pain: the {f['niche']} problem nobody fixes", f"Curiosity: the 1 change behind {f['promise']}", f"Proof-of-process: how {f['offer']} works in 3 steps"]
    ai = core.ai_json("You are a senior Meta media buyer. Reply JSON {\"interests\": [3 real Meta interest targeting options for this audience], \"hooks\": [3 short ad hooks, one pain, one curiosity, one proof-of-process]}. "
                      "No income/weight/result claims, no invented numbers, no names of course authors.", f"OFFER: {f['offer']}\nAUDIENCE: {f['niche']}\nOBJECTIVE: {obj}\nREQUEST: {request[:400]}", max_tokens=400)
    if ai:
        ints = [core.scrub(x)[:40] for x in (ai.get("interests") or []) if isinstance(x, str)][:3]
        hs = [core.scrub(x)[:110] for x in (ai.get("hooks") or []) if isinstance(x, str) and "[claim removed" not in core.scrub(x)][:3]
        if len(ints) >= 2: audiences[1]["targeting"]["interests"] = ints
        if len(hs) == 3: hooks = hs
    budgets = {a["name"]: round(daily * a["share"], 2) for a in audiences}
    return {"platform": plat, "objective": obj, "daily_budget": daily, "buying": "ABO (testing) then CBO on winners", "bidding": "Lowest cost, no cap while testing; cost cap at 1.2x target CPA once 50 conversions",
            "target_cpa": target_cpl, "audiences": audiences, "budgets": budgets, "hooks": hooks, "creatives_per_hook": 2,
            "matrix": [(a["name"], h, f"C{j + 1}") for a in audiences for h in hooks[:2] for j in range(1)],
            "rules": {"kill": f"spend > 2x target CPA ({_cur(request, f)}{2 * target_cpl:g}) with 0 results, or CPA > 1.5x target after 3 days",
                      "scale": "CPA < 0.7x target for 3 days: +20% budget/day (approval)", "duplicate": "winner ad into a fresh ad set at the same budget (paused, approval to launch)",
                      "refresh": "frequency > 3 or CTR down 30% week on week: new hook variant from the copywriter"}, "offer": f["offer"], "niche": f["niche"],
            "cur": _cur(request, f), "offer_name": offer_name(f["offer"])}

def _cur(request, f=None):
    """fix6: the member's own currency on every budget ('£20/day', never a bare '20/day')."""
    m = re.search(r"[£$€]", request or "") or re.search(r"[£$€]", " ".join(str(v) for v in (f or {}).values() if isinstance(v, str)))
    return m.group(0) if m else "£"
def offer_name(offer):
    """fix6: a short name for titles: 'DEMO Fluent Abroad: a 10-week ... so they can ...' -> 'DEMO Fluent Abroad'."""
    o = re.sub(r"\s+", " ", str(offer or "")).strip()
    if ":" in o[:60]: return o.split(":", 1)[0].strip()
    o = re.split(r",?\s+(?:so (?:that )?(?:they|you)|that helps|which helps|to help)\b", o)[0].strip()
    return o if len(o) <= 60 else o[:60].rsplit(" ", 1)[0] + "…"
def fmt(p, v): return f"{p.get('cur') or '£'}{v:,.2f}".replace(".00", "")

def plan_md(p):
    rows = [(a["name"], ", ".join(a["targeting"].get("interests") or a["targeting"].get("custom") or ["broad"]), f"{fmt(p, p['budgets'][a['name']])}/day") for a in p["audiences"]]
    return (f"# Media plan: {p.get('offer_name') or p['offer']} ({PLATFORMS[p['platform']]})\n\n**Offer:** {p['offer']}  \n**Objective:** {p['objective']}  \n**Daily budget:** {fmt(p, p['daily_budget'])}/day  \n**Structure:** {p['buying']}  \n"
            f"**Bidding:** {p['bidding']}  \n**Target cost per result:** {fmt(p, p['target_cpa'])}\n\n## Audiences and budgets\n" + core.table(rows, ["Ad set", "Targeting", "Budget"]) +
            "\n\n## Testing matrix\n" + core.table(p["matrix"], ["Ad set", "Hook", "Creative"]) +
            "\n\n## Hooks to test\n" + "\n".join(f"- {h}" for h in p["hooks"]) +
            "\n\n## Optimisation rules (the daily loop proposes these; you approve)\n" + "\n".join(f"- **{k.title()}:** {v}" for k, v in p["rules"].items()))

def build(p, run_id=None):
    """Create the campaign -> ad sets -> ads on the PRACTICE account (PAUSED, zero spend, auto), then queue the go-live as ONE approval card."""
    camp = _p("create_campaign", {"name": f"[PRACTICE] {p['offer'][:40]} - {p['objective']}", "objective": p["objective"], "buying": "ABO"},
                           "Media buyer: campaign shell (paused, no spend)", run_id=run_id)
    cid = ((camp or {}).get("result") or {}).get("id")
    adsets, ads = [], []
    for a in p["audiences"]:
        s = _p("create_adset", {"campaign_id": cid, "name": f"[PRACTICE] {a['name']}"[:80], "daily_budget": 0, "targeting": a["targeting"]},
                            "Media buyer: ad set (paused, budget 0 until launch)", run_id=run_id)
        sid = ((s or {}).get("result") or {}).get("id")
        if not sid: continue
        adsets.append((sid, a["name"]))
        for h in p["hooks"][:2]:
            ad = _p("create_ad", {"adset_id": sid, "name": f"[PRACTICE] {h[:50]}", "creative": {"headline": h, "primary_text": f"{h}. {p['offer']} for {p['niche']}."}},
                                 "Media buyer: ad (paused)", run_id=run_id)
            if ((ad or {}).get("result") or {}).get("id"): ads.append(ad["result"]["id"])
    launch = _p("launch_test", {"budgets": {sid: p["budgets"][n] for sid, n in adsets}, "activate": [cid] + [s for s, _ in adsets] + ads, "cur": p.get("cur") or "£"},
                             f"Media buyer: go live with the {p['objective'].lower()} test at {fmt(p, p['daily_budget'])}/day (practice money)", target=cid, run_id=run_id)
    return {"campaign": cid, "adsets": len(adsets), "ads": len(ads), "launch_action": (launch or {}).get("id"), "launch_status": (launch or {}).get("status")}

def optimise(target_cpa=None, run_id=None):
    """Read the practice account's ad-set results and PROPOSE kill / scale / duplicate / budget shifts. Every change is an approval card."""
    acct = PRACTICE; rows = actions._adapter("ads", PRACTICE).insights("adset") or []
    if not any(float(r.get("spend") or 0) > 0 for r in rows):
        # role-built ad sets are PAUSED at zero spend, so there is nothing to optimise yet: run the drill on the seeded DEMO account
        acct = SEEDED_DEMO; rows = actions._adapter("ads", SEEDED_DEMO).insights("adset") or []
    _q = lambda *a, **k: _p(*a, account=acct, **k)
    def cpa(r):
        res = (r.get("leads") or 0) + (r.get("calls") or 0)
        return (r.get("spend") or 0) / res if res else None
    vals = [cpa(r) for r in rows if cpa(r)]
    tgt = float(target_cpa or (sorted(vals)[len(vals) // 2] if vals else 20.0))
    out = []
    for r in rows:
        c = cpa(r); sp = float(r.get("spend") or 0); bud = float(r.get("daily_budget") or 0)
        if (c is None and sp > 2 * tgt) or (c and c > 1.5 * tgt):
            if r.get("status") == "ACTIVE":
                x = _q("set_status", {"status": "PAUSED"}, f"Kill: CPA {c and round(c, 2)} vs target {tgt:.2f} (spend {sp:g})", target=r["id"], run_id=run_id)
                out.append(("kill", r["name"], f"CPA {c and round(c, 2)} > 1.5x target", x.get("id"), x.get("status")))
        elif c and c < 0.7 * tgt:
            nb = round(max(bud, 10) * 1.2, 2)
            x = _q("set_budget", {"daily_budget": nb}, f"Scale: CPA {c:.2f} < 0.7x target {tgt:.2f}; +20%", target=r["id"], run_id=run_id)
            out.append(("scale", r["name"], f"{bud:g} -> {nb:g}/day", x.get("id"), x.get("status")))
            d = _q("create_adset", {"campaign_id": r.get("parent") or "", "name": f"[PRACTICE] DUP {r['name']}"[:80], "daily_budget": 0, "targeting": {}},
                                "Duplicate winner into a fresh ad set (paused; launching it is a separate approval)", run_id=run_id)
            out.append(("duplicate", r["name"], "paused copy created", d.get("id"), d.get("status")))
        elif (r.get("frequency") or r.get("freq") or 0) > 3:
            out.append(("refresh", r["name"], f"frequency {r.get("frequency") or r.get("freq")}: ask the copywriter for a new hook", None, "suggestion"))
    return {"target_cpa": round(tgt, 2), "rows": len(rows), "actions": out, "account": acct}

def optimise_md(o):
    rows = [(k, n, why, f"#{aid}" if aid else "-", st) for k, n, why, aid, st in o["actions"]]
    src = ("your role-built PRACTICE account" if o.get("account", PRACTICE) == PRACTICE else
           "the seeded DEMO account (drill: your role-built PRACTICE campaigns are paused with no results yet)")
    return (f"# Daily optimisation ({core.DEMO})\n\nSource: {src}. Read {o['rows']} ad sets. Target CPA {o['target_cpa']:g}.\n\n" +
            (core.table(rows, ["Action", "Ad set", "Why", "Action id", "Status"]) if rows else "No changes needed today: everything is inside the rules.") +
            "\n\nEvery spend or status change above is waiting in your approval queue. Nothing changed on its own.")

def daily_loop(user, thread_id):
    """A scheduled internal task (agent_schedules, in-app only) that runs the optimiser every day at 08:00 UK. It only proposes."""
    from .. import agent_schedules as AS
    for s in AS.items(user["username"]):
        if s.get("title", "").startswith("Media buyer: daily optimisation") and s.get("active"): return s
    return AS.create(user, {"freq": "daily", "dow": 0, "dom": 1, "hour": 8, "minute": 0, "kind": "prompt",
                            "title": "Media buyer: daily optimisation (proposes only)", "prompt": "media buyer: optimise my ads"}, thread_id)
