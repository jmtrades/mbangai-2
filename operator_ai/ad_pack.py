"""P9 #16: a custom ad pack from the member's own facts (or their client's, when the chat is building "For: <client>").

pack(user, client_id=None) -> one draft pack, never launched:
  - 3 to 5 buying reasons, each backed by a profile field or a real testimonial (creative_brief.buying_reasons); unbacked reasons are listed
    as "needs evidence" and stay out of the ads;
  - hooks per angle from a hook brief built ONLY from the member's facts (hook_lab's generic fallbacks are dropped, not shown);
  - 3 whole ads per reason at stated awareness levels (problem aware / solution aware / product aware), one action each;
  - a creative brief per ad (format, the first 3 seconds, visuals, on-screen text);
  - a static ad spec (their palette and name from ad_design.kit) and a 60-second video script for the top reason;
  - a campaign plan with cut and scale rules from the method; every number is either worked from the member's own figures
    ("from your figures") or a labelled rule of thumb, never a made-up result;
  - every ad and hook is checked (ad compliance, guardrails, copy gate, no number that isn't in the evidence).
Saved as a draft deliverable for review. Nothing is sent to an ad account; launching is a separate, approval-gated step.
Offline and deterministic: no AI call, no spend."""
import re
from . import plurals as _pl
from . import member_context as MC
from . import creative_brief as CB
from . import hook_lab as HL
from . import ad_compliance as AC
from . import guardrails as G

VERSION = "ad_pack@1"
AWARE = ("problem_aware", "solution_aware", "product_aware")
MIN_REASONS, MAX_REASONS = 3, 5
# hook_lab fills a missing field with a generic phrase; a pack built from a member's facts must never show one
_GENERIC = {"audience": "business owners", "outcome": "more of the right customers", "problem": "inconsistent results",
            "mechanism": "simple system", "common_advice": "copying what everyone else does", "objection": "it takes too much time"}
FORMAT = {"problem_aware": ("Talking head, vertical 9:16, 30-45s", "Open on the person saying the problem in their customer's words, to camera."),
          "solution_aware": ("Talking head with 2-3 cutaways to the work, 9:16, 45-60s", "Open on what is different about the method, shown, not told."),
          "product_aware": ("Static or short demo, 1:1 and 4:5", "Open on the offer name and the one thing included that answers the objection.")}


def _hook_brief(p):
    # the topic is what the audience wants, as an activity ("keeping more customers past month one"), not the offer's name:
    # hook_lab shortens a topic to its last noun phrase, so an offer like "a churn audit for B2B SaaS teams" became "SaaS teams"
    res = CB._lc(p.get("result") or "")
    topic = (CB._gerund(res) if res else "") or p.get("offer") or p.get("niche") or ""
    return {"topic": topic, "audience": p.get("avatar") or "", "outcome": p.get("result") or "",
            "problem": p.get("pain") or "", "mechanism": p.get("mechanism") or "", "objection": p.get("objections") or "",
            "proof": p.get("proof") or "", "offer": p.get("offer") or "", "authority": p.get("authority") or ""}


def _hooks(p, member):
    d = _hook_brief(p)
    if not d["topic"]: return []
    try: r = HL.hooks(d, per_angle=3)
    except ValueError: return []
    missing = [v for k, v in _GENERIC.items() if not d.get(k)]
    full = [str(p.get(k) or "").strip().lower() for k in ("pain", "mechanism", "avatar") if str(p.get(k) or "").strip()]
    from . import copy_gate as CG
    out = []
    for h in r["hooks"]:
        low = h["hook"].lower()
        if any(g in low for g in missing): continue                      # a generic fallback slipped in: not this member's words
        if not any(f in low for f in full): continue                     # hook_lab shortened their words mid-phrase ("knee pain after?"): drop it
        if CG.broken_line(h["hook"]): continue                            # a dropped word or a line that ends mid-phrase
        if not CB.fabrication_scan(h["hook"], member)["ok"]: continue    # a number that isn't in their evidence
        out.append(h)
    return out


def _creative(v, kit):
    fmt, first = FORMAT[v["awareness"]]
    if v.get("shot"):
        first = v["shot"]
        fmt = {"problem_aware": "9:16 · scene", "solution_aware": "9:16 · walkthrough", "product_aware": "4:5 · detail"}[v["awareness"]]
    words = re.sub(r"[^\w' -]", "", v["hook"]).split()
    return {"format": fmt, "first_3_seconds": first if v.get("shot") else first + f' Line: "{v["hook"]}"',
            "visuals": "Real footage or photos of the work and the people it is for; no stock 'success' shots, no screenshots of income.",
            "on_screen_text": v.get("overlay") or " ".join(words[:8]), "brand": {"name": kit.get("name") or "", "accent": kit.get("accent"), "ink": kit.get("ink")}}


def _plan(ctx, user):
    """Cut/scale rules. With the member's own price (and goal), the numbers are worked from their figures; otherwise rules of thumb, labelled."""
    rules = ["Judge every ad on cost per booking, not likes or clicks.", "Cut losers fast; scale winners slowly (about 20% every 3 to 4 days).",
             "Change one thing at a time: a new reason is a new ad; a new hook on the same body is a refresh."]
    f = None
    if not ctx.get("client"):   # a client's build never uses the member's own figures
        try:
            from . import advice_math as AM
            f = AM.figures(user); p = AM.ad_budget(f) if f.get("price") else None
        except Exception: p = None
        if p and p.get("status") == "ok":
            m = lambda x: AM._gbp(x, p["currency"])
            return {"basis": "from your figures", "daily_budget": m(p["daily"]), "target_cost_per_booking": m(p["per_booking"]),
                    "cut_rule": f"Pause at {m(p['kill_after'])} with no bookings.",
                    "assumption": p["why_ceiling"].split(", so the first sale")[0],
                    "scale_rule": f"Once cost per booking stays under {m(p['per_booking'])} for a week, raise the budget about 20% every 3 to 4 days.",
                    "test_days": p["test_days"], "why": p["why_ceiling"], "rules": rules, "label": p.get("label", "")}
    return {"basis": "rule of thumb (add your price and goal to get your own numbers)", "daily_budget": None, "target_cost_per_booking": None,
            "cut_rule": "Rule of thumb: cut an ad that spends about twice your target cost per booking without a booking.",
            "scale_rule": "Rule of thumb: once an ad holds under your target for a week, raise its budget about 20% every 3 to 4 days.",
            "test_days": 14, "why": "No price on file for this build, so no budget is worked out.", "rules": rules}


def _checks(text, member):
    ac = AC.check(text); gr = G.check(text, client_asset=True); fab = CB.fabrication_scan(text, member)
    try:
        from . import copy_gate as CG; gate = CG.hard_fails(text)
    except Exception: gate = []
    return {"compliance": ac["score"], "compliance_ok": ac["score"] >= 85, "guardrails_ok": not gr.get("blocked"),
            "guardrail_flags": [x.get("rule") or x.get("kind") or str(x) for x in gr.get("flags") or []][:5],
            "gate_ok": not gate, "numbers_ok": fab["ok"], "unbacked_numbers": fab["hits"],
            "ok": ac["score"] >= 85 and not gr.get("blocked") and not gate and fab["ok"]}


def pack(user, client_id=None, action="book_call"):
    ctx = MC.get(user, "ad", client_id=client_id)
    if ctx.get("missing"):
        return {"question": ctx["question"], "missing": ctx["missing"], "built_from": ctx.get("built_from")}
    member = MC.as_member(ctx); p = member["profile"]
    br = CB.buying_reasons(member); reasons = br["reasons"][:MAX_REASONS]
    if len(reasons) < MIN_REASONS:
        need = [k for k in ("pain", "result", "mechanism", "avatar", "deliverables") if not p.get(k)]
        return {"question": "I can only back " + _pl.n(len(reasons), "reason") + " to buy from what's on file. "
                            "Tell me one of these and I'll build the pack: " + ", ".join(MC.PLAIN.get(k, k) for k in need[:3]) + ", or paste a real client quote.",
                "missing": need, "built_from": ctx.get("built_from")}
    from . import ad_design as AD
    kit = AD.kit(ctx.get("user"), profile=p, fetch=lambda u: None)
    ads = []
    for r in reasons:
        for aw in AWARE:
            v = CB.variant(member, r, awareness=aw, action=action, vid=f"{r['id']}_{aw.split('_')[0]}", others=reasons)
            v["creative"] = _creative(v, kit)
            v["pack_checks"] = _checks(" ".join((v["hook"], v["body"], v["cta"])), member)
            ads.append(v)
    if all(a.get("shot") for a in ads):
        hooks = [{"hook": a["hook"], "angle_label": a["reason_category"], "awareness": a["awareness"]}
                 for a in ads if a["pack_checks"]["ok"] and a["ok"]]
    else:
        hooks = _hooks(p, member)
    top = next((a for a in ads if a["pack_checks"]["ok"] and a["ok"]), ads[0])
    script = CB.script_for(top, seconds=60, evidence=member)
    static = {"sizes": ["1080x1080", "1080x1350", "1080x1920"], "headline": top["hook"], "sub": top["cta"],
              "palette": {k: kit.get(k) for k in ("accent", "accent2", "ink")}, "name": kit.get("name") or "",
              "images": "Use your own photos of the work (upload them in Brand kit); none are made up."}
    plan = _plan(ctx, ctx.get("user"))
    out = {"version": VERSION, "status": "draft", "launched": False, "approval_required": True,
           "reasons": [{"id": r["id"], "reason": r["reason"], "category": r["category"], "evidence": [e["source"] for e in r["evidence"]]} for r in reasons],
           "needs_evidence": br["needs_evidence"], "hooks": hooks, "ads": ads, "static": static, "video_script": script, "campaign": plan,
           "all_checks_pass": all(a["pack_checks"]["ok"] for a in ads), "client": ctx.get("client"), "built_from": ctx["built_from"],
           "approval": "Draft only. Nothing goes to an ad account; launching, budgets and pauses each come to you for approval first."}
    out["markdown"] = MC.stamp(markdown(out), ctx)
    return out


def markdown(pk):
    L = [f"## Ad pack · {len(pk['ads'])} drafts.", "", pk["approval"], ""]
    if pk["needs_evidence"]: L += ["**Left out until you add evidence:** " + "; ".join(x["reason"] for x in pk["needs_evidence"]), ""]
    for r in pk["reasons"]:
        L += [f"### {r['reason']}.", f"_Source: {', '.join(r['evidence'])}._", ""]
        for a in [x for x in pk["ads"] if x["reason_id"] == r["id"]]:
            c = a["creative"]; ok = a["pack_checks"]["ok"]
            L += [f"**{a['awareness'].replace('_', ' ').capitalize()}** ({c['format']}).", f"- Hook: {a['hook']}", f"- Body: {a['body']}", f"- CTA: {a['cta']}",
                  f"- First 3 seconds: {c['first_3_seconds']}", f"- On-screen text: {c['on_screen_text']}", f"- Checks: {'all pass' if ok else 'needs a fix before use'}", ""]
    if pk["hooks"] and any(not a.get("shot") for a in pk["ads"]):
        L += ["### More hooks to test"] + [f"- ({h['angle_label']}) {h['hook']}" for h in pk["hooks"][:12]] + [""]
    s = pk["static"]; L += ["### Static ad", f"Sizes {', '.join(s['sizes'])}. Headline: {s['headline'].rstrip('.')}. Under it: {s['sub']}", "Use original brand photos.", ""]
    L += ["### 60-second video script"] + [f"- {b['from']}-{b['to']}s **{b['beat']}:** {b['line']}" for b in pk["video_script"]["beats"]] + [""]
    c = pk["campaign"]
    L += [f"### Campaign · {c['basis']}."]
    if c.get("daily_budget"):
        L += [f"- Daily test budget {c['daily_budget']}. Booking target {c['target_cost_per_booking']}.",
              f"- Ceiling estimate — {c.get('assumption') or c['why']}. Check margins before spending.", f"- {c['cut_rule']}"]
    else:
        L += ["- Estimate only. Set a booking target first. Pause at twice that without a booking."]
    L += [f"- Review after {c['test_days']} days. Measure cost per booking.",
          "- Under target for a week? Consider +20% every 3–4 days.",
          "- Change one variable per test. Hook swaps count as refreshes."]
    return "\n".join(L) + "\n"


def save(user, client_id=None):
    """Build and save as a draft deliverable (review queue). Never launched from here."""
    pk = pack(user, client_id=client_id)
    if pk.get("question"): return pk
    from . import mbang
    u = MC._who(user)
    did = mbang.save(u, "ads", "Ad pack" + (f" for {pk['client']['name']}" if pk.get("client") else ""), "ad pack", pk["markdown"], [],
                     {"kind": "ad_pack", "status": "draft", "launched": False, "approval_required": True, **({"client_id": pk["client"]["id"]} if pk.get("client") else {})},
                     None, False)
    return {**pk, "deliverable_id": did}
