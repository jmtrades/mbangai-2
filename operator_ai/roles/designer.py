"""AD DESIGNER / CREATIVE role: real image files via the in-house ad_design/inhouse_ad pipeline (1:1, 4:5, 9:16 + layout variants per
variation), a variation set built from distinct hooks, and video concepts as storyboards plus a real in-house 9:16 kinetic cut.
Higgsfield is used only through the existing owner 'creative' tool when credits exist; this role never spends or buys credits.
Uploaded footage goes through the existing video pipeline (video_ads) which cuts real hook variants."""
from __future__ import annotations
import time
from .. import creative_jobs
from . import core

def variations(user, n=2, request=""):
    f = core.facts(user["username"], request)
    hooks = [(f"Still guessing where your next client comes from?", f"{f['offer']}: a clear weekly process", "Pain"),
             (f"The one change behind {f['promise']}", f"How {f['niche']} fix it in 3 steps", "Curiosity"),
             ("More leads won't fix this.", "Follow-up will. Here's the system", "Contrarian"),
             (f"For {f['niche']} who want a plan, not hype", f"{f['offer']}, built around your week", "Identity"),
             ("Step 1 takes 10 minutes", f"Start {f['offer']} with one simple step", "Process")]
    return [{"angle": a, "copy": {"hook": h, "headline": hl, "sub": f"For {f['niche']}", "cta": "Book a call", "offer": f["offer"]}} for h, hl, a in hooks[:n]]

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

def storyboard(user, secs=12):
    f = core.facts(user["username"])
    shots = [("0-2s", "Hook text slams in over a close-up (face or phone screen)", "Still guessing where clients come from?"),
             ("2-5s", "Problem: 3 quick cuts of the daily grind", f"Most {f['niche']} work harder on the wrong thing"),
             ("5-9s", "Mechanism: 3-step graphic builds on screen", f"{f['offer']}: 3 steps, every week"),
             ("9-12s", "CTA card with brand colours", "Book a call. Link below.")]
    md = (f"# Video concept + storyboard ({secs}s, 9:16)\n\n" + core.table(shots, ["Time", "Shot", "On-screen text / VO"]) +
          "\n\n**Variants to cut:** swap the first 2 seconds for each hook in the variation set (Pain / Curiosity / Contrarian).\n"
          "**Real footage:** upload a clip in chat and say 'cut hooks from this' - the video pipeline cuts real hook variants from it.")
    copy = {"hook": shots[0][2], "headline": shots[2][2], "sub": shots[1][2], "cta": "Book a call", "offer": f["offer"], "vo": " ".join(s[2] for s in shots)}
    return md, copy
