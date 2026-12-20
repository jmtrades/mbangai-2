"""Chat + swarm wiring for the growth team. Each role is (1) a chat tool reachable from a plain request and
(2) a goal-runner tool so the swarm can use it as a team member. register() is idempotent."""
from __future__ import annotations
import re, traceback
from . import core, media_buyer as MB, copywriter as CW, designer as DS, ideation as ID, editor as ED, extras as EX

R = {
    "growth_team": re.compile(r"\b(?:run|use|start|kick off)\s+(?:my|the)\s+growth team\b", re.I),
    "growth_help": re.compile(r"^\s*(?:what can (?:the|my) growth team do|growth team\??|show (?:me )?(?:the|my) growth team)\s*\??\s*$", re.I),
    "mb_opt": re.compile(r"\bmedia buyer\b.{0,40}\boptimi[sz]e|\boptimi[sz]e (?:my|the) (?:ads|campaigns?|ad account)\b", re.I),
    "mb": re.compile(r"\bmedia buyer\b|\b(?:plan|build|set up)\s+(?:me\s+)?(?:an?\s+|my\s+)?(?:meta |facebook |google |tiktok )?(?:ads? )?campaign\b|\bcampaign plan\b|\bmedia plan\b", re.I),
    "cw": re.compile(r"^\s*copywriter\b|\bwrite (?:me )?(?:an? |my |the )?(?:\d+ )?(?:email sequence|nurture sequence|vsl script|landing page copy|sales page copy|ad copy|hook bank|hooks|webinar copy|dm scripts?|outreach dms?)\b", re.I),
    "ds": re.compile(r"\bad designer\b|\b(?:design|make|create)\s+(?:me\s+)?(?:an?\s+)?(?:ad )?(?:variation set|creative set|set of ad creatives)\b|\bstoryboard\b|\bvideo (?:ad )?concept\b", re.I),
    "id": re.compile(r"^\s*ideation\b|\b(?:campaign|offer|angle|hook|ad) ideas\b|\bbrainstorm\b|\bideas? for (?:my|a|an) (?:campaign|offer|launch|ads?)\b", re.I),
    "ed": re.compile(r"^\s*editor\b|\bscorecard\b|\b(?:edit|review) and improve\b|\bimprove (?:this|my) (?:copy|ad|email|page|funnel|script)\b", re.I),
    "gap": re.compile(r"^\s*(?:growth|gap)\b|\b(?:build|make|write|run|do|create|give)\s+(?:me\s+)?(?:an?\s+|my\s+)?", re.I),
}

RECALL_Q = re.compile(r"\b(?:remind me|recap\b|what (?:did|have) (?:we|i) (?:agree|decide|say|settle)|what (?:was|were|is|are) (?:my|our) (?:offer|price|ideal client|goal|niche|plan)|do you remember)", re.I)

def route(text, tid, user):
    t = (text or "").strip()
    if not t or len(t) > 6000 or "[Attached " in t: return None
    from .. import nav_intent
    if nav_intent.is_do_instead(t): return None
    from .. import agent as _ag   # t988u: "how do i hire my first setter" is a question for the coach, not a growth-team task ("do i" is not "do")
    _tn = _ag.route_norm(t)
    if (_ag.BIZ_HOWTO.search(_tn) or _ag.HOWTO_Q.search(_tn)) and not _ag.BUILD_IMP.search(_tn) and not _ag.ASK_DO.search(_tn): return None   # t210u: a screen that doesn't exist -> the planner builds it grounded, not a canned template
    def go(tool, **kw): return {"action": "tools", "say": "", "calls": [{"tool": tool, "request": t, **kw}]}, "fast"
    if R["growth_help"].search(t): return go("growth_team")
    if R["growth_team"].search(t) and user.get("role") in ("owner", "coach"): return {"action": "tools", "say": "", "calls": [{"tool": "goal_start"}]}, "fast"
    if R["mb_opt"].search(t): return go("media_buyer", mode="optimise")
    if R["ed"].search(t): return go("editor")
    if R["mb"].search(t) and len(t) < 600: return go("media_buyer", mode="plan")
    if R["cw"].search(t) and len(t) < 800: return go("copywriter")
    if R["ds"].search(t) and len(t) < 600: return go("ad_designer")
    if R["id"].search(t) and len(t) < 600: return go("ideation")
    if RECALL_Q.search(t) and not re.match(r"(?i)\s*(?:please\s+)?(?:build|make|write|create|give me|draft)\b", t): return None   # fix5: "remind me what my offer is ... what we agreed I'd do" is memory, not an ICP build
    k = EX.match(t)
    if k and len(t) < 600 and R["gap"].search(t): return go("growth_task", key=k)
    return None

def _label(title):
    """'Hook bank: DEMO Calm Visit: a slow...' -> 'hook bank'; keeps short titles as they are."""
    t = re.split(r"\s*[:(]\s*", str(title or "draft"))[0].strip() or "draft"
    return t[0].lower() + t[1:] if not t[:2].isupper() else t

def _ok(turn, sid, label, detail=""): turn.step(sid, label=label, status="done", detail=detail[:200])

def t_growth_team(turn, sid, c, user):
    rows = [("Media buyer", "'media buyer: plan a Meta campaign at £50/day for leads'", "Plan, paused practice campaign, launch approval card, daily optimiser"),
            ("Copywriter", "'write me an email sequence' / 'write me a VSL script'", "Ads, hooks, emails, VSL, landing, webinar, DMs"),
            ("Ad designer", "'ad designer: make a variation set' / 'storyboard'", "Real PNGs in 1:1, 4:5, 9:16 + video storyboard and cut"),
            ("Ideation", "'campaign ideas for my offer'", "Ranked ideas with reasons"), ("Editor", "'editor: <paste copy>'", "Scorecard, line edits, revised version")] + \
           [(v[0], f"'{v[0].lower()}'", "Saved artifact") for v in EX.TASKS.values()]
    turn.say("Here's your growth team. Each one does the work and saves it; anything that sends or spends waits for your approval.")
    turn.emit({"t": "card", "kind": "table", "title": "Growth team", "head": ["Role", "Ask", "Produces"], "rows": rows})
    _ok(turn, sid, "Growth team ready", f"{len(rows)} roles")
    return {"tool": "growth_team", "roles": len(rows), "final": True}

def t_media_buyer(turn, sid, c, user):
    req = c.get("request") or turn.user_text
    if c.get("mode") == "optimise":
        turn.step(sid, label="Reading results and checking the kill/scale rules", status="running")
        o = MB.optimise()
        did = core.save(user, "media_buyer", "Daily optimisation (practice account)", req, MB.optimise_md(o), meta={"optimise": o}, demo=True)
        core.emit_deliverable(turn, did, user)
        q = sum(1 for a in o["actions"] if a[4] == "awaiting_approval")
        if q: turn.emit({"t": "card", "kind": "queue", "count": q, "text": f"{q} ad change{'s' if q != 1 else ''} waiting for your approval. Nothing changed yet."})
        _ok(turn, sid, f"{len(o['actions'])} optimisation actions proposed", f"{q} waiting for approval · practice account")
        turn.say(f"Checked the practice account ({core.DEMO}). I've proposed {len(o['actions'])} change{'s' if len(o['actions']) != 1 else ''}; {q} need your approval in Approvals and nothing has changed yet. Full reasoning is in the saved report.")
        return {"tool": "media_buyer", "mode": "optimise", "proposed": len(o["actions"]), "queued": q, "final": True}
    turn.step(sid, label="Planning objective, audiences, budgets, bidding and the testing matrix", status="running")
    p = MB.plan(req, user["username"])
    turn.step(sid, label="Building the campaign on the practice ad account (paused, no spend)", status="running")
    b = MB.build(p)
    md = MB.plan_md(p) + (f"\n\n## Built ({core.DEMO}: practice ad account, no real money)\n- Campaign `{b['campaign']}` with {b['adsets']} ad sets and {b['ads']} ads, all PAUSED at 0 budget\n"
                          f"- Go-live is approval card #{b['launch_action']} ({b['launch_status']}): nothing spends until you tap approve\n"
                          "- Real Meta account: say 'launch on my Meta account' - it goes through the one-tap approval on the allowlisted account only")
    sch = None
    try:
        if turn.tid: sch = MB.daily_loop(user, turn.tid); md += "\n- Daily optimiser scheduled 08:00 UK (in-app, proposes only; pause it in Schedules)"
    except Exception: traceback.print_exc()
    did = core.save(user, "media_buyer", f"Media plan: {p.get('offer_name') or p['offer']} ({MB.PLATFORMS.get(p['platform'], p['platform'])})", req, md, meta={"plan": {k: p[k] for k in ("platform", "objective", "daily_budget")}, "build": b}, demo=True)
    core.emit_deliverable(turn, did, user)
    turn.emit({"t": "card", "kind": "queue", "count": 1, "text": f"Go-live for the practice campaign is waiting for your approval ({MB.fmt(p, p['daily_budget'])}/day practice money). Nothing launched."})
    _ok(turn, sid, "Campaign planned and built (paused)", f"{b['adsets']} ad sets · {b['ads']} ads · launch waiting for approval")
    turn.say(f"Your { {'tiktok': 'TikTok', 'youtube': 'YouTube', 'linkedin': 'LinkedIn'}.get(str(p['platform']).lower(), str(p['platform']).title())} campaign plan is saved: {p['objective'].lower()} objective, {len(p['audiences'])} audiences, {MB.fmt(p, p['daily_budget'])}/day split for testing. "
             f"It's built on the practice ad account ({core.DEMO}): {b['adsets']} ad sets and {b['ads']} ads, all paused with no spend. Go-live waits for your approval"
             + (", and a daily optimiser will propose kills and scales every morning at 08:00 UK." if sch else "."))
    return {"tool": "media_buyer", "mode": "plan", **b, "scheduled": bool(sch), "ids": [did], "final": True}

def t_copywriter(turn, sid, c, user):
    req = c.get("request") or turn.user_text
    turn.step(sid, label="Pulling the playbook sections that fit and writing", status="running")
    kind, title, md, ev, ai = CW.write(req, user)
    did = core.save(user, "copywriter", f"{title}", req, md, ev, meta={"kind": kind, "ai": ai})
    core.emit_deliverable(turn, did, user)
    _ok(turn, sid, f"{title} written", f"{len(ev)} playbook sources · {'AI' if ai else 'rules draft'}")
    lab = _label(title)
    turn.say(f"Here {'are' if lab.endswith('s') else 'is'} your {lab}:\n\n" + core.inline(core.scrub(md), did, lab) +   # fix4: shown inline, not only saved
             f"\n\nSaved and marked as AI-written{(f', grounded in {len(ev)} source section' + ('s' if len(ev) != 1 else '')) if ev else ', written from the business details you gave me'}; no invented testimonials or income claims. Say 'editor' to score and tighten it.")
    return {"tool": "copywriter", "kind": kind, "ids": [did], "sources": len(ev), "final": True}

def t_ad_designer(turn, sid, c, user):
    req = c.get("request") or turn.user_text
    if re.search(r"storyboard|video", req, re.I):
        turn.step(sid, label="Storyboarding the video concept", status="running")
        md, copy = DS.storyboard(user, request=req)
        from .. import creative_jobs, media_visibility
        # Save the work before asking for a render. Only the returned job
        # can say whether the studio actually started or requires a top-up.
        did = core.save(user, "ad_designer", "Video concept + storyboard", req, md)
        core.emit_deliverable(turn, did, user)
        route = creative_jobs.studio_video_route()
        try:
            job = creative_jobs.start(
                "video", "9:16", "storyboard cut: " + copy["hook"], user=user["username"],
                copy=copy, fallback=True, ask=req, inhouse=route is None, pro=route == "studio")
        except Exception:
            # The request may have reached the worker. Never re-submit it here.
            job = None
        j = media_visibility.member_job(job or {})
        state = j.get("status")
        if j.get("id"):
            turn.emit({"t": "card", "kind": "creative", "job": j, "headline": copy["headline"],
                       "angle": "Storyboard cut", "credits": j.get("credit_estimate", 0)})
        if state in ("needs_credits", "paused_for_credits", "needs_choice", "needs_quote"):
            detail = j.get("message") or "Review the price in Credits to continue."
        elif state == "done" and j.get("url"):
            detail = "Your video is ready to download."
        elif state in ("queued", "generating", "checking", "rendering") and j.get("id"):
            detail = "Your video is queued." if state == "queued" else "Your video is in progress."
        elif not j or state in ("unconfirmed", "done"):
            detail = "Check Your ads for the video status before starting another render."
        elif j.get("reason") == "wallet_unavailable":
            detail = j["message"]
        elif state == "busy":
            detail = "Another video is in progress. Check Your ads before trying again."
        else:
            detail = "The video couldn't be made. You can try again from the saved storyboard."
        _ok(turn, sid, "Storyboard saved", detail)
        turn.say("Storyboard saved. " + detail)
        return {"tool": "ad_designer", "mode": "video", "ids": [did], "job": j.get("id"), "final": True}
    asp = "1:1" if "1:1" in req or "square" in req.lower() else "9:16" if re.search(r"9:16|story|reel", req, re.I) else "4:5"
    turn.step(sid, label="Rendering the variation set in-house (1:1, 4:5, 9:16 + layouts)", status="running")
    nv = core.count(req, "variation", 0, hi=5) or core.count(req, "ad", 2, hi=5) or 2
    done = DS.make_images(user, asp, n=nv, wait=60 + 15 * max(0, nv - 2), request=req)
    files = 0
    for v, j in done:
        turn.emit({"t": "card", "kind": "creative", "job": j, "headline": v["copy"]["headline"], "angle": v["angle"], "spec": "Made in-house · free", "credits": 0})
        files += (1 if (j or {}).get("file") else 0) + len((j or {}).get("variants") or [])
    md = ("" if all(v.get("ai", True) for v, _ in done) else core.FALLBACK_NOTE) + "# Ad variation set\n\n" + core.table([(v["angle"], v["copy"]["hook"], v["copy"]["headline"], (j or {}).get("status"), (j or {}).get("file") or "-") for v, j in done],
                                              ["Angle", "Hook", "Headline", "Status", "File"])
    did = core.save(user, "ad_designer", "Ad variation set", req, md, meta={"jobs": [(j or {}).get("id") for _, j in done]})
    core.emit_deliverable(turn, did, user)
    _ok(turn, sid, f"{len(done)} variations rendered", f"{files} image files")
    turn.say(f"Here's your variation set: {len(done)} angles rendered in-house as {files} image files across 1:1, 4:5 and 9:16. They're free and ready to download above.")
    return {"tool": "ad_designer", "mode": "images", "files": files, "ids": [did], "final": True}

def t_ideation(turn, sid, c, user):
    req = c.get("request") or turn.user_text
    md, ev, rows = ID.ideas(req, user)
    did = core.save(user, "ideation", "Ranked campaign + offer ideas", req, md, ev)
    core.emit_deliverable(turn, did, user); _ok(turn, sid, f"{len(rows)} ideas ranked")
    turn.say(f"I've ranked {len(rows)} ideas by impact, confidence and ease. Top pick: {rows[0][2] if rows and len(rows[0]) > 2 else 'see the table'}.\n\n" + core.inline(core.scrub(md), did, "ideas table", limit=2400))
    return {"tool": "ideation", "ideas": len(rows), "ids": [did], "final": True}

def t_editor(turn, sid, c, user):
    req = c.get("request") or turn.user_text
    body = re.sub(r"^\s*editor\s*[:,-]?\s*", "", req, flags=re.I)
    if len(body.split()) < 25:
        from .. import agent
        d = agent._latest_deliverable(turn.tid) if turn.tid else None
        if d: body = (d.get("markdown") if isinstance(d, dict) else str(d)) or body
    if len(body.split()) < 10:
        turn.say("Paste the copy (or say 'editor:' followed by it) and I'll score it and give you a revised version."); _ok(turn, sid, "Waiting for the copy")
        return {"tool": "editor", "needs": "text", "final": True}
    turn.step(sid, label="Scoring against the rubric and making line edits", status="running")
    md, s = ED.review(body)
    did = core.save(user, "editor", "Editor scorecard + revision", req[:300], md, meta=s)
    core.emit_deliverable(turn, did, user); _ok(turn, sid, f"Scored {s['before']}/{s['max']} -> {s['after']}/{s['max']}", f"{s['edits']} line edits")
    turn.say(f"Scored it {s['before']}/{s['max']} and made {s['edits']} line edits. The revised version scores {s['after']}/{s['max']}. Both the scorecard and the rewrite are saved.")
    return {"tool": "editor", **s, "ids": [did], "final": True}

def _capmap():
    from .. import capmap
    return capmap

def _playbook_for(c, req):
    try:
        cm = _capmap()
        if c.get("playbook"): return cm.get(c["playbook"]), c.get("pb_score")
        m = cm.match(core.scrub(req))
        if m and m[0][1] >= cm.STRONG: return m[0][0], m[0][1]
    except Exception: traceback.print_exc()
    return None, None

def scrub_req(req): return core.scrub(str(req or "").strip())[:1900]

def t_growth_task(turn, sid, c, user):
    req = c.get("request") or turn.user_text; key = c.get("key") or EX.match(req) or "offer"
    if key not in EX.TASKS: key = EX.match(req) or "offer"   # 15 Dec: a task name the planner made up
    if key not in EX.TASKS: key = next(iter(EX.TASKS))
    from .. import agent as _ag   # t980u: a sales call script needs the offer; ask for it like a build does (never write it for "your programme")
    _sk = _ag.GATED_TASKS.get(key)
    q = _ag._needs_fact(turn, _sk, scrub_req(req), user, c) if _sk else None
    if q:
        if turn.tid: _ag._ask_set(turn.tid, {"field": q["field"], "skill": _sk, "request": scrub_req(req), "at": __import__("time").time(), "client_id": c.get("client_id")})
        turn.step(sid, label="Need one detail first", status="done")
        turn.question(f"{q['question']} {q['why']}", (q.get("suggestions") or [])[:3])
        return {"tool": "growth_task", "key": key, "question": q, "ids": [], "final": True}
    turn.step(sid, label=f"Writing your {EX.TASKS[key][0].lower()} for your business", status="running")
    pb, pbs = _playbook_for(c, req)
    title, md, ev, ai = EX.run(key, req, user, **({"guide": _capmap().guidance(pb)} if pb else {}))
    meta = {"ai": ai}
    if pb:   # capmap-v1: the ask names a course capability, so this piece follows that play (same rules as mbang.ask)
        cm = _capmap(); meta["playbook"] = cm.meta_for(pb, pbs)
        md = md.rstrip() + "\n\n" + cm.section(pb)
        try:
            from .. import tenancy, member_method
            if ai and tenancy.is_client() and member_method.copied(md, cm.notes_for(pb)): meta["playbook"]["copied"] = True
        except Exception: traceback.print_exc()
    did = core.save(user, f"growth_{key}", title, req, md, ev, meta=meta, demo=core.DEMO in md)
    core.emit_deliverable(turn, did, user); _ok(turn, sid, f"{title} ready")
    turn.say(f"Your {_label(title)} {'are' if re.search(r'(?:s|questions|scripts)$', _label(title)) and not _label(title).endswith('ss') else 'is'} ready and saved.\n\n" + core.inline(core.scrub_for(user['username'], req, md), did, _label(title)) + "\n\n" + ("" if ai else " The AI was unavailable, so this one is the template version (marked); press Customise with AI to have it written for you.")
             + (f" Numbers marked {core.DEMO} are assumptions or practice data." if core.DEMO in md else ""))
    return {"tool": "growth_task", "key": key, "ids": [did], "final": True}

TOOLS = {"growth_team": t_growth_team, "media_buyer": t_media_buyer, "copywriter": t_copywriter, "ad_designer": t_ad_designer, "ideation": t_ideation, "editor": t_editor, "growth_task": t_growth_task}
LABELS = {"growth_team": "Growth team", "media_buyer": "Media buyer", "copywriter": "Copywriter", "ad_designer": "Ad designer", "ideation": "Ideation", "editor": "Editor", "growth_task": "Growth ops"}

# ---------------- swarm members (goal runner) ----------------
def _gu(run): from .. import goals; return goals._user(run["username"])
def g_media_plan(run, step):
    from .. import goals
    p = MB.plan(run["goal"], run["username"]); b = MB.build(p, run_id=run["id"])
    did = core.save(_gu(run), "media_buyer", f"Media plan: {p.get('offer_name') or p['offer']}", run["goal"], MB.plan_md(p), meta={"build": b}, demo=True)
    goals.post(run["id"], "media_buyer", "media_plan", {"deliverable": did, **b}); return {"deliverable": did, **b}
def g_write_copy(run, step):
    from .. import goals
    kind, title, md, ev, ai = CW.write(run["goal"], _gu(run), kind="ads")
    did = core.save(_gu(run), "copywriter", title, run["goal"], md, ev); goals.post(run["id"], "copywriter", "ad_copy", did); return {"deliverable": did, "sources": len(ev)}
def g_ideas(run, step):
    from .. import goals
    md, ev, rows = ID.ideas(run["goal"], _gu(run)); did = core.save(_gu(run), "ideation", "Ranked ideas", run["goal"], md, ev)
    goals.post(run["id"], "ideator", "ideas", [r[2] for r in rows[:3]]); return {"deliverable": did, "ideas": len(rows)}
def g_design(run, step):
    from .. import goals
    done = DS.make_images(_gu(run), "4:5", n=2, wait=45); ids = [(j or {}).get("id") for _, j in done]
    goals.post(run["id"], "designer", "creatives", ids); return {"jobs": ids, "done": sum(1 for _, j in done if (j or {}).get("status") == "done")}
def g_edit(run, step):
    from .. import goals, mbang
    did = (goals.board(run["id"], "ad_copy") or {})
    did = did.get("value") if isinstance(did, dict) else did
    d = mbang.deliverable(did) if did else None
    md, s = ED.review((d or {}).get("markdown") or run["goal"])
    nid = core.save(_gu(run), "editor", "Editor scorecard + revision", run["goal"], md, meta=s); return {"deliverable": nid, **s}

def _growth_plan(goal, kind, _orig):
    if kind != "growth": return _orig(goal, kind)
    return [("strategist", "brief", "Pin down the offer, who it's for and the promise", []),
            ("ideator", "role_ideas", "Rank campaign, offer and angle ideas", [0]),
            ("copywriter", "role_copy", "Write the ad copy set from the playbook", [1]),
            ("designer", "role_design", "Render the ad variation set", [2]),
            ("editor", "role_edit", "Score the copy and produce the revised version", [2]),
            ("media_buyer", "role_media_plan", "Plan and build the paused campaign; go-live waits for approval", [3, 4]),
            ("reporter", "report", "One report: ideas, copy, creatives, edits, campaign", [5])]

R_GROWTH = re.compile(r"\bgrowth team\b|\bfull (?:ad )?campaign\b|\bend[- ]to[- ]end campaign\b", re.I)
_done = False
def register():
    global _done
    from .. import agent, goals
    agent.TOOLS.update(TOOLS); agent.LABELS.update(LABELS)
    if _done: return
    _done = True
    goals.ROLES.update({"designer": "Ad designer", "ideator": "Ideation", "editor": "Editor"})
    goals.TOOLS.update({"role_media_plan": g_media_plan, "role_copy": g_write_copy, "role_ideas": g_ideas, "role_design": g_design, "role_edit": g_edit})
    goals.TOOL_DOCS.update({"role_media_plan": "media buyer: plan + build a paused practice campaign, go-live on approval", "role_copy": "copywriter: ad copy from the playbook",
                            "role_ideas": "ideation: ranked campaign/offer ideas", "role_design": "ad designer: render ad image variations",
                            "role_edit": "editor: score + revise the ad copy (needs role_copy)"})
    goals.NEEDS.update({"role_edit": "role_copy"})
    _oc, _op = goals.classify, goals.plan
    goals.classify = lambda g: "growth" if R_GROWTH.search(g or "") else _oc(g)
    goals.plan = lambda g, k: _growth_plan(g, k, _op)
