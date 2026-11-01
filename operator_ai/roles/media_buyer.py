"""MEDIA BUYER role: plan -> build paused campaign objects -> one-tap launch card -> read results -> optimisation actions queued for approval.

Builds on the PRACTICE (mock) ad account through actions.propose: creates are PAUSED at no spend (auto), go-live and every
budget/status change is an approval card. Real Meta/Google/TikTok launches stay on the existing approval-gated adapters."""
from __future__ import annotations
import re
from .. import actions, db
from . import core

PRACTICE = "act_DEMO_0001"   # the labelled PRACTICE (mock) ad account: no real money, no real Meta account

def _practice_aware(orig):
    """Workspaces without a connected Meta account still get the labelled practice account for role work. Only the explicit
    practice account id maps to the mock; anything else goes to the original gated adapter selection (real Meta stays gated)."""
    if getattr(orig, "_roles_practice", False): return orig
    def f(system, account):
        if system == "ads" and account == PRACTICE:
            from ..adapters.ads import MockAdsAdapter
            return MockAdsAdapter(PRACTICE)
        return orig(system, account)
    f._roles_practice = True
    return f
actions._adapter = _practice_aware(actions._adapter)

def _p(op, params, reason, target=None, run_id=None):
    return actions.propose("ads", op, params, reason, account=PRACTICE, target=target, run_id=run_id, demo=True)

PLATFORMS = {"meta": "Meta (Facebook/Instagram)", "google": "Google Search", "tiktok": "TikTok"}

def _platform(t):
    t = (t or "").lower()
    return "google" if "google" in t else "tiktok" if "tiktok" in t else "meta"

def _objective(t):
    t = (t or "").lower()
    if re.search(r"\bleads?\b|\bopt-?ins?\b|\bsign-?ups?\b", t): return "LEADS"
    return "SALES" if re.search(r"\b(?:sales|purchases?|checkout|ecom(?:merce)?|buy now)\b", t) else "CALLS" if re.search(r"\b(?:calls?|book(?:ed|ings?)?)\b", t) else "LEADS"

def plan(request, username):
    f = core.facts(username); daily = core.money(request, 50.0); plat = _platform(request); obj = _objective(request)
    target_cpl = round(max(5.0, daily / 5), 2) if obj == "LEADS" else round(max(20.0, daily / 2), 2)
    audiences = [
        {"name": "Broad (algorithm-led)", "targeting": {"geo": "your market", "age": "25-60", "interests": []}, "share": 0.4},
        {"name": f"Interest stack: {f['niche']}", "targeting": {"geo": "your market", "age": "25-60", "interests": [f["niche"], "small business", "entrepreneurship"]}, "share": 0.3},
        {"name": "Warm retargeting (site + video viewers 30d)", "targeting": {"custom": ["site_visitors_30d", "video_50pct_30d"], "exclude": ["leads_180d"]}, "share": 0.3}]
    hooks = [f"Pain: the {f['niche']} problem nobody fixes", f"Curiosity: the 1 change behind {f['promise']}", f"Proof-of-process: how {f['offer']} works in 3 steps"]
    budgets = {a["name"]: round(daily * a["share"], 2) for a in audiences}
    return {"platform": plat, "objective": obj, "daily_budget": daily, "buying": "ABO (testing) then CBO on winners", "bidding": "Lowest cost, no cap while testing; cost cap at 1.2x target CPA once 50 conversions",
            "target_cpa": target_cpl, "audiences": audiences, "budgets": budgets, "hooks": hooks, "creatives_per_hook": 2,
            "matrix": [(a["name"], h, f"C{j + 1}") for a in audiences for h in hooks[:2] for j in range(1)],
            "rules": {"kill": f"spend > 2x target CPA ({2 * target_cpl:g}) with 0 results, or CPA > 1.5x target after 3 days",
                      "scale": "CPA < 0.7x target for 3 days: +20% budget/day (approval)", "duplicate": "winner ad into a fresh ad set at the same budget (paused, approval to launch)",
                      "refresh": "frequency > 3 or CTR down 30% week on week: new hook variant from the copywriter"}, "offer": f["offer"], "niche": f["niche"]}

def plan_md(p):
    rows = [(a["name"], ", ".join(a["targeting"].get("interests") or a["targeting"].get("custom") or ["broad"]), f"{p['budgets'][a['name']]:g}/day") for a in p["audiences"]]
    return (f"# Media plan: {p['offer']} ({PLATFORMS[p['platform']]})\n\n**Objective:** {p['objective']}  \n**Daily budget:** {p['daily_budget']:g}  \n**Structure:** {p['buying']}  \n"
            f"**Bidding:** {p['bidding']}  \n**Target CPA:** {p['target_cpa']:g}\n\n## Audiences and budgets\n" + core.table(rows, ["Ad set", "Targeting", "Budget"]) +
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
    launch = _p("launch_test", {"budgets": {sid: p["budgets"][n] for sid, n in adsets}, "activate": [cid] + [s for s, _ in adsets] + ads},
                             f"Media buyer: go live with the {p['objective'].lower()} test at {p['daily_budget']:g}/day (practice money)", target=cid, run_id=run_id)
    return {"campaign": cid, "adsets": len(adsets), "ads": len(ads), "launch_action": (launch or {}).get("id"), "launch_status": (launch or {}).get("status")}

def optimise(target_cpa=None, run_id=None):
    """Read the practice account's ad-set results and PROPOSE kill / scale / duplicate / budget shifts. Every change is an approval card."""
    a = actions._adapter("ads", PRACTICE); rows = a.insights("adset") or []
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
                x = _p("set_status", {"status": "PAUSED"}, f"Kill: CPA {c and round(c, 2)} vs target {tgt:.2f} (spend {sp:g})", target=r["id"], run_id=run_id)
                out.append(("kill", r["name"], f"CPA {c and round(c, 2)} > 1.5x target", x.get("id"), x.get("status")))
        elif c and c < 0.7 * tgt:
            nb = round(max(bud, 10) * 1.2, 2)
            x = _p("set_budget", {"daily_budget": nb}, f"Scale: CPA {c:.2f} < 0.7x target {tgt:.2f}; +20%", target=r["id"], run_id=run_id)
            out.append(("scale", r["name"], f"{bud:g} -> {nb:g}/day", x.get("id"), x.get("status")))
            d = _p("create_adset", {"campaign_id": r.get("parent") or "", "name": f"[PRACTICE] DUP {r['name']}"[:80], "daily_budget": 0, "targeting": {}},
                                "Duplicate winner into a fresh ad set (paused; launching it is a separate approval)", run_id=run_id)
            out.append(("duplicate", r["name"], "paused copy created", d.get("id"), d.get("status")))
        elif (r.get("frequency") or r.get("freq") or 0) > 3:
            out.append(("refresh", r["name"], f"frequency {r.get("frequency") or r.get("freq")}: ask the copywriter for a new hook", None, "suggestion"))
    return {"target_cpa": round(tgt, 2), "rows": len(rows), "actions": out}

def optimise_md(o):
    rows = [(k, n, why, f"#{aid}" if aid else "-", st) for k, n, why, aid, st in o["actions"]]
    return (f"# Daily optimisation ({core.DEMO}: practice ad account)\n\nRead {o['rows']} ad sets. Target CPA {o['target_cpa']:g}.\n\n" +
            (core.table(rows, ["Action", "Ad set", "Why", "Action id", "Status"]) if rows else "No changes needed today: everything is inside the rules.") +
            "\n\nEvery spend or status change above is waiting in your approval queue. Nothing changed on its own.")

def daily_loop(user, thread_id):
    """A scheduled internal task (agent_schedules, in-app only) that runs the optimiser every day at 08:00 UK. It only proposes."""
    from .. import agent_schedules as AS
    for s in AS.items(user["username"]):
        if s.get("title", "").startswith("Media buyer: daily optimisation") and s.get("active"): return s
    return AS.create(user, {"freq": "daily", "dow": 0, "dom": 1, "hour": 8, "minute": 0, "kind": "prompt",
                            "title": "Media buyer: daily optimisation (proposes only)", "prompt": "media buyer: optimise my ads"}, thread_id)
