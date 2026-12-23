"""AD DESIGNER / CREATIVE role: real image files via the in-house ad_design/inhouse_ad pipeline (1:1, 4:5, 9:16 + layout variants per
variation), a variation set built from distinct hooks, and video concepts as storyboards plus a real in-house 9:16 kinetic cut.
Higgsfield is used only through the existing owner 'creative' tool when credits exist; this role never spends or buys credits.
Uploaded footage goes through the existing video pipeline (video_ads) which cuts real hook variants."""
from __future__ import annotations
import re
import time
from .. import creative_jobs
from . import core

_VSYS = ("You write paid-social ad variations for THIS business. Reply JSON {\"variations\": [{\"angle\": one of Pain|Curiosity|Contrarian|Identity|Process|Proof|Offer, "
         "\"hook\": str (<=70 chars), \"headline\": str (<=60 chars), \"sub\": str (<=60 chars), \"cta\": str (<=20 chars)}]}. Distinct angles, specific to the "
         "business, audience and offer; plain British English; no income/result promises, no invented stats or testimonials, no person or course names.")

def _ai_variations(f, n, request):
    ns, ctx = core.method_context(request + " ad hooks angles", core.ground(request, ["ad hooks angles", f.get("niche") or ""]))
    out = core.ai_json(_VSYS, f"N: {n}\nBUSINESS: {f.get('business') or '-'}; offer={f['offer']}; audience={f['niche']}; promise={f['promise']}\nREQUEST: {str(request)[:400]}\n{ctx}", max_tokens=900)
    vs = []
    for x in (out or {}).get("variations") or []:
        try:
            c = {k: core.scrub(str(x[k]))[:80] for k in ("hook", "headline", "sub", "cta")}
            if core.member() and any(core.NAMES.search(v) for v in c.values()): continue
            if any(core.tainted(x[k]) for k in c) or any("[PROOF" in v for v in c.values()): continue
            vs.append({"angle": str(x.get("angle") or "Angle")[:14], "copy": {**c, "offer": f["offer"]}, "ai": True})
        except Exception: continue
    return vs[:n] if len(vs) >= n else None

def variations(user, n=2, request=""):
    """t211: AI-written variations for this business; the rules set below is only the fallback (marked ai False)."""
    f = core.facts(user["username"], request)
    from .. import offer_scope
    product = offer_scope.CURRENT.get() or offer_scope.resolve(request)
    if product and product.get("offer"): f.update(offer=product["offer"],niche=product.get("audience") or "shoppers")
    got = _ai_variations(f, n, request)
    if got: return got
    if product and product.get("offer"):
        title = product["offer"]
        return [{"angle":a,"copy":{"hook":h,"headline":h,"sub":title,"cta":"Shop now","offer":title},"ai":False}
                for a,h in [("Detail",f"A closer look at {title}"),("Use",f"{title} in use"),("Choice",f"Why choose {title}?")][:n]]
    hooks = [(f"Still guessing where your next client comes from?", f"{f['offer']}: a clear weekly process", "Pain"),
             (f"The one change behind {f['promise']}", f"How {f['niche']} fix it in 3 steps", "Curiosity"),
             ("More leads won't fix this.", "Follow-up will. Here's the system", "Contrarian"),
             (f"For {f['niche']} who want a plan, not hype", f"{f['offer']}, built around your week", "Identity"),
             ("Step 1 takes 10 minutes", f"Start {f['offer']} with one simple step", "Process")]
    return [{"angle": a, "copy": {"hook": h, "headline": hl, "sub": f"For {f['niche']}", "cta": "Book a call", "offer": f["offer"]}, "ai": False} for h, hl, a in hooks[:n]]

def make_images(user, aspect="4:5", n=2, wait=60, request=""):
    jobs = []
    for v in variations(user, n, request):
        j = creative_jobs.start("image", aspect, f"{v['angle']} ad: {v['copy']['hook']}", user=user["username"], copy=v["copy"], fallback=True, ask=v["copy"]["hook"], inhouse=True)
        jobs.append((v, j))
    t0, done = time.time(), []
    for v, j in jobs:
        while j and j.get("status") not in ("done", "failed", "error") and time.time() - t0 < wait:
            time.sleep(2); j = creative_jobs.get(j["id"]) or j
        done.append((v, j))
    return done

_SBSYS = ("You storyboard a short 9:16 video ad for THIS business. Reply JSON {\"shots\": [{\"time\": \"0-2s\", \"shot\": str, \"text\": str (on-screen text / VO)}] x 4, "
          "\"variants\": str (one line: which hooks to swap in)}. Hook in the first 2 seconds, problem, mechanism, CTA. Specific to the business; no result promises, "
          "no invented stats, no person or course names.")

def storyboard(user, secs=12, request=""):
    """t211: AI storyboard for this business, the rules storyboard only as the labelled fallback. Returns (md, copy)."""
    f = core.facts(user["username"], request)
    from .. import offer_scope
    product = offer_scope.CURRENT.get() or offer_scope.resolve(request)
    if product and product.get("offer"):
        f.update(store=True,offer=product["offer"],niche=product.get("audience") or "shoppers",promise="")
    ns, ctx = core.method_context((request or "") + " video ad storyboard hook", [])
    out = core.ai_json(_SBSYS, f"LENGTH: {secs}s\nBUSINESS: {f.get('business') or '-'}; offer={f['offer']}; audience={f['niche']}; promise={f['promise']}\nREQUEST: {str(request)[:400]}\n{ctx}", max_tokens=800)
    try:
        sh = [(str(x["time"])[:8], core.scrub(str(x["shot"]))[:140], core.scrub(str(x["text"]))[:120]) for x in (out or {}).get("shots") or []]
        if f.get("store") and any(re.search(r"(?i)\b(?:invoices?|programme dashboard|book (?:a |your )?call|schedule a (?:quick )?demo)\b"," ".join(s)) for s in sh):
            sh = []
        if len(sh) >= 3 and not (core.member() and any(core.NAMES.search(" ".join(r)) for r in sh)):
            md = (f"# Video concept + storyboard ({secs}s, 9:16)\n\n" + core.table(sh, ["Time", "Shot", "On-screen text / VO"]) +
                  f"\n\n**Variants to cut:** {core.scrub(str((out or {}).get('variants') or 'swap the first 2 seconds for each hook in your variation set'))[:200]}\n"
                  "**Real footage:** upload a clip in chat and say 'cut hooks from this' - the video pipeline cuts real hook variants from it.")
            return md, {"hook": sh[0][2], "headline": sh[min(2, len(sh) - 1)][2], "sub": sh[1][2], "cta": sh[-1][2][:30] or ("Shop now" if f.get("store") else "Book a call"), "offer": f["offer"], "vo": " ".join(r[2] for r in sh)}
    except Exception: pass
    md, copy = _storyboard_rules(f, secs)
    return core.FALLBACK_NOTE + md, copy

def _storyboard_rules(f, secs):
    shots = [("0-2s", "Hook text slams in over a close-up (face or phone screen)", "Still guessing where clients come from?"),
             ("2-5s", "Problem: 3 quick cuts of the daily grind", f"Most {f['niche']} work harder on the wrong thing"),
             ("5-9s", "Mechanism: 3-step graphic builds on screen", f"{f['offer']}: 3 steps, every week"),
             ("9-12s", "CTA card with brand colours", "Book a call. Link below.")]
    if f.get("store"):
        name=f["offer"]
        shots = [("", "Close on the product in a real setting",name),
                 ("", "Rotate it slowly for a detail shot","Take a closer look"),
                 ("", "Show one real use from start to finish",f"{name} in use"),
                 ("", "End on an unobstructed product shot","Shop now")]
    cuts = [0, min(3,secs//4),int(secs*.4),int(secs*.8),secs]
    shots = [(f"{cuts[i]}-{cuts[i+1]}s",s,h) for i,(_,s,h) in enumerate(shots)]
    md = (f"# Video concept + storyboard ({secs}s, 9:16)\n\n" + core.table(shots, ["Time", "Shot", "On-screen text / VO"]) +
          "\n\n**Variants to cut:** swap the first 2 seconds for each hook in the variation set (Pain / Curiosity / Contrarian).\n"
          "**Real footage:** upload a clip in chat and say 'cut hooks from this' - the video pipeline cuts real hook variants from it.")
    copy = {"hook": shots[0][2], "headline": shots[2][2], "sub": shots[1][2], "cta": "Shop now" if f.get("store") else "Book a call", "offer": f["offer"], "vo": " ".join(s[2] for s in shots)}
    return md, copy
