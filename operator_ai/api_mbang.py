"""Routes for Ask MBang AI (operator_ai/mbang.py): capabilities, ask (background run, poll /api/runs/{id}), the Deliverables library and
its exports (markdown download, print-ready HTML for Save-as-PDF). Nothing here sends: outward items land in the approval queue."""
import re
from .config import brand as _brand
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from . import auth, db, mbang, runtime, tenancy
from . import validate as V

router = APIRouter()
R = auth.require
auth.ACCESS.update({"mbang": {"owner", "coach", "setter", "closer", "student"}})

def init():
    for p in db.each():
        with db.use(p): mbang.init()

def _owner(u): return None if u["role"] in ("owner", "coach") else u["username"]
def _get(did, u, *, request=None):
    try: d = mbang.deliverable(did, _owner(u))
    except KeyError: raise HTTPException(404, "not found")
    from . import brand_copy as _bcv   # audit 596 item 12: the .md / print / export downloads are not JSON, so the member name net never saw them
    from . import member_face
    view = dict(_bcv.deliverable_view(d, u))
    # Keep the existing internal owner practice and positioning audits (including source
    # evidence). Downloads, shared links and /api/assistant never use this.
    if (request is not None and not request.scope.get("workspace_ui")
            and u.get("role")=="owner" and not member_face.for_member(u)
            and any((view.get("meta") or {}).get(k) for k in ("practice_build","positioning"))):
        request.scope["practice_audit"] = True
        # Legacy staff audit annotations belong only to this private inspection response.
        flags = ((view.get("meta") or {}).get("positioning") or {}).get("price_status")
        if isinstance(flags, dict):
            for label, key in (("Approved terms", "approved"), ("Proposal", "proposed")):
                if flags.get(key):
                    view["markdown"] = view["markdown"].replace(f"- {label}:", f"- {label} (price_status: {key}):")
        return view
    view["markdown"] = member_face.presentation(mbang.member_plain(view.get("markdown")))
    view["title"] = member_face.presentation(view.get("title"))
    view["sources"] = []
    view["meta"] = {k:v for k,v in (view.get("meta") or {}).items() if k not in ("sources_note","citations","method_cites")}
    return view
def _fname(t): return (re.sub(r"[^a-z0-9]+", "-", (t or "deliverable").lower()).strip("-") or "deliverable")[:60]

@router.get("/api/mbang/capabilities")
def caps(u=Depends(R("mbang"))):
    return {"brand": _brand(), "capabilities": mbang.capabilities()}

@router.post("/api/mbang/route")
def route(p: dict = Body(...), u=Depends(R("mbang"))):
    ks, how = mbang.route_rules(V.s(p, "text", maxlen=2000))
    return {"skills": [{"key": k, "title": mbang.BY[k]["title"], "stage": mbang.BY[k]["stage"]} for k in ks], "how": how}

def _launch_for_client(u, cid, fn, *args):
    # runtime.launch copies the request context into the background worker.
    from . import member_context
    try:
        with member_context.for_saved_client(u, cid or None):
            return runtime.launch(fn, *args)
    except LookupError as e:
        raise HTTPException(400, str(e))


@router.post("/api/mbang/ask")
def ask(p: dict = Body(...), u=Depends(R("mbang"))):
    text = V.s(p, "text", maxlen=2000).strip()
    if not text: raise HTTPException(400, f"Type what you want {_brand()} to do")
    from . import control_intent as _ci
    if _ci.parse(text):   # L-01: controls are free at any balance
        return {"run_id": runtime.launch(_ci.run_as_answer, text, u["username"], "mbang")}
    from . import identity_q as _iq
    extra, rest = _iq.rest_of(text)
    whole = _iq.free_answer(extra, u)
    if whole: return {"run_id": runtime.launch(_iq.run_as_answer, text, u["username"], "mbang", full=whole)}
    if extra: text = rest
    elif _iq.is_identity(text):   # C-10 / N-1: "which AI model are you?" -> the fixed answer, free, no model call
        return {"run_id": runtime.launch(_iq.run_as_answer, text, u["username"], "mbang")}
    from . import credits as _crq; _crq.require("chat_quick")   # F-002: 0 credits -> 402 before anything runs, never template output
    skills = p.get("skills") if isinstance(p.get("skills"), list) else None
    if skills and not all(isinstance(k, str) and k in mbang.BY for k in skills): raise HTTPException(400, "unknown skill")
    mode = p.get("mode") if p.get("mode") in ("scratch", "method") else ""
    if mode and not skills:   # fix3: route on what the member typed, not on the mode suffix added below
        rk, _how = mbang.route_rules(text)
        if rk: skills = rk
    if mode == "scratch": text = (text + ". Write a fully custom version from scratch for my business, shaped by my instructions above; the sources are background only.")[:2000]
    if mode == "method": text = (text + ". Use the proven approach.")[:2000]
    return {"run_id": _launch_for_client(u, p.get("for_client"), *((_iq.run_rest, mbang.run) if extra else (mbang.run,)), text, {"username": u["username"], "role": u["role"]}, skills)}

@router.post("/api/mbang/deliverables/{did}/revise")
def revise(did: int, p: dict = Body(...), u=Depends(R("mbang"))):
    """Customise with AI: a new version from a free-text instruction (edit), a fresh full rewrite, or a rebuild on the method. The original stays."""
    original = _get(did, u)
    from . import credits as _crq; _crq.require("chat_quick")   # F-002: 0 credits -> 402 before anything runs, never template output
    instr = V.s(p, "instruction", maxlen=800).strip()
    mode = p.get("mode") if p.get("mode") in mbang.MODES else "edit"
    if not instr and mode == "edit": raise HTTPException(400, "Tell me what to change, e.g. 'make the offer section more direct'.")
    from . import member_prefs   # P9 #20: offered as "Remember this for next time?"; saved only when they tap it
    return {"run_id": _launch_for_client(u, (original.get("meta") or {}).get("built_for_client"), mbang.run_revise, did, instr, {"username": u["username"], "role": u["role"]}, mode),
            "preference_candidate": member_prefs.candidate(instr) if mode == "edit" else None}

@router.post("/api/mbang/preferences")
def remember_pref(p: dict = Body(...), u=Depends(R("mbang"))):
    """The member's one-tap consent: save an edit-derived preference (they can delete it in Memory)."""
    from . import member_prefs
    try: return member_prefs.accept(u, V.s(p, "text", maxlen=200))
    except ValueError as e: raise HTTPException(400, str(e)) from None

@router.get("/api/mbang/deliverables/{did}/versions")
def versions(did: int, u=Depends(R("mbang"))):
    _get(did, u); return {"items": mbang.versions(did, _owner(u)), "modes": mbang.MODES}

@router.get("/api/mbang/deliverables")
def lib(skill: str = "", show_test: int = 0, u=Depends(R("mbang")), for_client: str | None = None, collapse: int = 0, q: str = ""):
    from . import workers as _wk   # G34: QA/seed/test-marked deliverables are hidden from the list on read (still openable by id)
    client_name = ""
    if for_client:
        from . import client_memory
        client = client_memory.get(u, for_client)
        if not client or client["id"] != for_client:
            raise HTTPException(404, "Client not found.")
        client_name = client.get("name") or for_client
    scope = {} if for_client is None and not collapse else {"for_client": for_client or ""}
    items = [d for d in mbang.deliverables(_owner(u), skill or None, **scope, **({"limit": 400} if collapse or q else {})) if show_test or not _wk.is_test_row(d.get("title"), d.get("request"))]
    if collapse or q:   # v5 P2-1: the Deliverables page: no unfilled rows, versions and repeats under one row, text search over the lot
        from . import deliverable_list
        items = deliverable_list.view(items, q=q, show_all=bool(show_test))
    return {"items": items, **({"client_name":client_name} if client_name else {}), "stages": [{"key": s["key"], "stage": s["stage"], "title": s["title"]} for s in mbang.capabilities()]}

@router.get("/api/mbang/deliverables/{did}")
def one(did: int, u=Depends(R("mbang")), request: Request = None):
    d = _get(did, u, request=request)
    if request is not None and request.scope.get("workspace_ui") and not request.scope.get("practice_audit"):   # v6 P0-4: on screen too, owner included
        from . import export_clean
        d["markdown"], d["title"] = export_clean.clean(d.get("markdown") or "", u, d.get("request") or ""), export_clean.title(d.get("title"), u, d.get("request") or "")
    try:   # build1: the real pages + download pack built from this piece (chat or Start/Watch path)
        from . import sites
        slug = ((d.get("meta") or {}).get("site") or {}).get("slug") or sites.for_deliverable(did)
        if slug: d["site"] = sites.public(sites._meta(slug))
    except Exception: pass
    return d

@router.delete("/api/mbang/deliverables/{did}")
def rm(did: int, u=Depends(R("mbang"))):
    _get(did, u); return mbang.delete(did)

@router.get("/api/mbang/deliverables/{did}/md")
def md(did: int, u=Depends(R("mbang"))):
    from . import export_clean
    d = _get(did, u); d["markdown"], d["title"] = export_clean.clean(d.get("markdown") or "", u, d.get("request") or ""), export_clean.title(d.get("title"), u, d.get("request") or "")
    return PlainTextResponse(export_clean.versioned(d,d["markdown"]), media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{_fname(d["title"])}.md"'})

@router.get("/api/mbang/deliverables/{did}/docx")
def docx(did: int, u=Depends(R("mbang"))):
    """t980u: the saved piece as a Word file (the same export the chat 'download as Word' uses), nothing rewritten or charged."""
    from fastapi.responses import Response
    from . import build_kit, export_clean, deliverable_export as dx
    d = _get(did, u); title = export_clean.title(d.get("title"), u, d.get("request") or "")[:120]
    body = build_kit.docx_bytes(dx.md_blocks(export_clean.versioned(d,export_clean.clean(d.get("markdown") or "", u, d.get("request") or "")), title), title)
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{_fname(title)}.docx"'})

@router.get("/api/mbang/deliverables/{did}/print")
def pr(did: int, u=Depends(R("mbang"))):
    from . import export_clean
    d = _get(did, u)
    meta = d.get("meta") or {}
    title = export_clean.title(d.get("title"), u, d.get("request") or "")
    md = export_clean.clean(d.get("markdown") or "", u, d.get("request") or "")
    if meta.get("ai") is False:
        md = mbang.template_footer(md)
    heading = re.match(r"^#{1,6}\s+([^\n]+)", md.lstrip())
    def plain(s): return re.sub(r"[\W_]+", "", s.casefold())
    if not heading or plain(heading[1]) != plain(title):
        md = f"**{title}**\n\n{md}"
    return HTMLResponse(mbang.to_html(export_clean.versioned(d, md), title))


@router.get("/api/mbang/prospects")
def prospects(q: str = "", u=Depends(R("mbang"))):
    """Verified public prospects (DEMO DATA, public sources, not contacted). Owner tenant only."""
    if tenancy.is_client(): raise HTTPException(404, "not found")
    from . import prospect_scan
    rows, gen = prospect_scan.match(q, 50)
    from . import member_face
    rows = member_face.clean_draft(rows)
    return {"label": prospect_scan.LABEL, "generated": gen, "prospects": rows}

def _cta_pack(user):
    from . import cta_dest
    return cta_dest.describe(user)


def _jobs_with_cta(jobs, user):
    dest = _cta_pack(user)
    out = []
    for j in jobs or []:
        if not isinstance(j, dict):
            out.append(j); continue
        copy = j.get("copy") if isinstance(j.get("copy"), dict) else {}
        out.append({**j, "cta_url": j.get("cta_url") or dest.get("url") or "",
                    "cta_label": j.get("cta_label") or copy.get("cta") or "Open destination"})
    return out


@router.get("/api/mbang/cta-destination")
def cta_destination(u=Depends(R("mbang"))):
    """Workspace booking / funnel / checkout URL used by generated CTAs. Empty url means the page uses its own lead form."""
    return _cta_pack(u)


@router.get("/api/mbang/creatives")
def creatives_list(u=Depends(R("mbang")), for_client: str | None = None):
    """Fix 13 Nov v2 (I-2): the ads this workspace made (finished creative jobs with a file) come first, newest first, each with a
    preview URL and its job id for "make another cut". Never another workspace's jobs."""
    from . import creatives, creative_jobs
    if for_client:
        from . import member_context
        try:
            with member_context.for_saved_client(u, for_client):
                mine = creative_jobs.mine(limit=60, for_client=for_client)
        except LookupError as e:
            raise HTTPException(400, str(e))
    else:
        mine = creative_jobs.mine(limit=60, for_client="") if for_client == "" else creative_jobs.mine(limit=60)
    try:
        from . import credits as _cr
        rc = _cr.cost("media_render", 1) if _cr._charged() else 0
    except Exception: rc = None
    from . import workers as _wk; mine = _wk.hide_seed(mine)   # B6: old ad image prompts with QA seed text are hidden
    done = [j for j in mine if j.get("status") == "done" and j.get("url")]
    if for_client is not None and u.get("role") in ("owner", "coach"):
        done = [{**j, "reusable": creative_jobs.can_reference(j.get("id"), u["username"], for_client)} for j in done]
    queued = [j for j in mine if j.get("status") in ("queued", "generating", "checking")]
    if for_client or tenancy.is_client() or u.get("role") not in ("owner", "coach"):
        done, queued = _jobs_with_cta(done, u), _jobs_with_cta(queued, u)
        return {"label": "Your ad creatives", "done": done, "queued": queued, "jobs": done, "render_credits": rc, "limits": _member_limits(), "cta": _cta_pack(u)}
    demo = u.get("role") == "owner"
    more_done, more_queued = creatives.done(demo=demo), []
    if not demo:   # v5 G1.12: a non-owner's JSON never carries the render provider's name, not even as a key (the app doesn't read it)
        _strip = lambda js: [{("render" if k == "higgsfield" else k): v for k, v in j.items()} if isinstance(j, dict) else j for j in js]
        more_done, more_queued = _strip(more_done), _strip(more_queued)
    done, queued = _jobs_with_cta(done, u), _jobs_with_cta(queued, u)
    more_done, more_queued = _jobs_with_cta(more_done, u), _jobs_with_cta(more_queued, u)
    return {"label": "Your ad creatives", "done": done + more_done, "queued": queued + more_queued, "jobs": done, "render_credits": rc, "cta": _cta_pack(u)}

def _staff(u): return u.get("role") in ("owner", "coach")
def _other_workspace(name_or_jid, u):
    """A render made in a workspace this user may not look into: a member sees their own workspace's; on the owner workspace only
    the owner and coaches see the ones members made."""
    from . import creative_jobs
    if tenancy.is_client(): return not creative_jobs.owned_by_current(name_or_jid)
    return not _staff(u) and creative_jobs.made_in_a_member_workspace(name_or_jid)

@router.get("/api/mbang/creatives/live")
def creatives_live(u=Depends(R("mbang"))):
    """Recent in-app Higgsfield jobs + whether the key is set (never the key itself)."""
    from . import creative_jobs, media_providers
    if tenancy.is_client():   # owner jobs never leak; no env names or vendor names (I-4)
        lim = _member_limits()
        return {"configured": bool(lim.get("on")), "jobs": [], "locked": {}, "limits": lim,
                "message": "Professional renders are on: up to {limit} a day for this workspace, {credits} credits each, resetting at 00:00 UTC.".format(
                    limit=lim.get("limit"), credits=lim.get("credits_per_render")) if lim.get("on") else "Professional renders aren't switched on; ads are made in-house."}
    # perf1216 s6: the job store is one file for the whole box. Only the owner and coaches see member workspaces' renders in it;
    # every other role on this workspace sees this workspace's own.
    return {"configured": media_providers.configured(), "key_name": "HIGGSFIELD_API_KEY", "jobs": creative_jobs.recent(8, own_workspace_only=not _staff(u)),
            "locked": {k: creative_jobs.C.HIGGSFIELD_QUALITY[k]["model"] for k in ("image", "video")}}

@router.post("/api/mbang/creatives/direction")
def creative_direction(body: dict, u=Depends(R("mbang"))):
    """Opening the brief uses saved facts. Only an explicit market search reads external sources."""
    if u.get("role") not in ("owner", "coach"): raise HTTPException(403, "Only owners and coaches can prepare ads.")
    from . import ad_direction, member_context as mc
    market = str(body.get("market") or "").strip()[:80]
    country = str(body.get("country") or "GB").upper()
    if not re.fullmatch("[A-Z]{2}", country): raise HTTPException(400, "Choose a market country.")
    try:
        with mc.for_saved_client(u, body.get("for_client") or None):
            sample = str(body.get("sample") or "").strip()[:4000]
            if sample:
                from . import ad_research
                if len(sample.split()) < 5: raise HTTPException(400, "Paste at least one full line of ad copy.")
                # Only return categories from the classifier. Never echo the source hook, names or CTA wording.
                structure = ad_research.structure({"body": sample})
                return {"pattern": " · ".join((structure["hook_type"] + " hook", structure["angle"], structure["length"].split(" (")[0] + " copy"))}
            return ad_direction.plan(u, market, country)
    except LookupError as e: raise HTTPException(400, str(e))


@router.get("/creative-frame/{name}")
def creative_frame(name: str):
    from . import creative_jobs
    path = creative_jobs.continuation(name)
    if not path or not path.is_file():
        raise HTTPException(404, "Frame not found")
    return FileResponse(path, headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})


@router.post("/api/mbang/creatives/estimate")
def creative_estimate(body: dict, u=Depends(R("mbang"))):
    """Local calculation only. Never dispatch a job or reserve credits to show a price."""
    from . import ad_styles, media_credits, media_approval
    if u.get("role") not in ("owner", "coach") or (tenancy.is_client() and u.get("role") != "owner"):
        raise HTTPException(403, "Only the workspace owner can make ads here.")
    if body.get("kind") == "presenter":
        params = media_approval.params("ugc") or {}
        seconds = int(params.get("duration") or 5)
        return media_credits.estimate("video", seconds)
    seconds = body.get("seconds")
    if body.get("kind") != "video" or not isinstance(seconds, int) or not ad_styles.MIN_SECONDS <= seconds <= ad_styles.MAX_SECONDS:
        raise HTTPException(400, "Choose a video length within the range shown.")
    style = str(body.get("style") or "")
    if style not in ad_styles.STYLES:
        raise HTTPException(400, "Choose a video style.")
    # Same scene lengths, five-second minima and character asset as creative_jobs.start.
    board = ad_styles.storyboard(style, "", seconds, body.get("aspect"), str(body.get("custom_style") or "")[:240])
    return media_credits.estimate("video", board["seconds"], scenes=board["clips"], character=bool(board["character"]))


@router.post("/api/mbang/creatives/generate")
def creatives_generate(body: dict, u=Depends(R("mbang"))):
    """Every press starts a NEW generation in the background. Returns the job; poll /creatives/jobs/{id}.
    Fix 13 Nov: a member workspace's owner can call it too (it was a 404). A member's ad is made in-house from their own copy, the same
    path the chat and the Ads ops "Make ads" button use: credits are held and given back if no file is delivered, and a failure says why."""
    from . import credits as _crq; _crq.require("image")   # F-002: 0 credits -> 402 before anything runs, never template output
    from . import creative_jobs
    member = tenancy.is_client()
    if member and u.get("role") != "owner": raise HTTPException(403, "Only the workspace owner can make ads here (each render uses credits).")
    if not member and u["role"] not in ("owner", "coach"): raise HTTPException(403, "Only the owner or a coach can generate ad creatives (it uses workspace credits).")
    kind = str(body.get("kind", "image")).lower().strip()
    if kind in ("static", "still"): kind = "image"
    if kind in ("presenter", "ai_presenter", "ugc_ai"):   # 26 Nov: AI UGC presenter ad (AI-generated person only, consent step, script rules)
        if not member: raise HTTPException(404, "AI presenter ads are made in member workspaces.")
        from . import member_context as mc
        try:
            with mc.for_saved_client(u, body.get("for_client") or None):
                return creative_jobs.start_presenter(str(body.get("script") or body.get("prompt") or "")[:400], str(body.get("look") or "friendly"), user=u["username"], studio_card=True, confirmed_credits=body.get("confirmed_credits"))
        except LookupError as e: raise HTTPException(400, str(e))
    if kind not in ("image", "video", "carousel"): return creative_jobs.not_offered(kind)   # fix 13 Nov v2: a plain answer, no render, no charge
    cp = body.get("copy") if isinstance(body.get("copy"), dict) else None
    pro = bool(member) and kind != "carousel" and _pro_on()   # 26 Nov: Junior's member media approval (operator_ai/media_approval.json)
    from . import member_context as mc
    preview = kind == "video" and body.get("preview") is True
    ai_video = kind == "video" and not preview
    graphic = kind == "image" and body.get("graphic") is True
    if graphic: pro = False
    directed = not graphic and isinstance(body.get("direction"), dict) and kind in ("image", "video") and not preview
    options = {}
    if directed:
        from . import ad_research, creative_brief
        for key, limit in (("hook", 90), ("cta", 48)):
            if len(str(body["direction"].get(key) or "").strip()) > limit:
                name = "opening line" if key == "hook" else "next step"
                raise HTTPException(400, f"Shorten the {name} to {limit} characters so it fits in full.")
        d = {k: str(body["direction"].get(k) or "").strip()[:limit] for k, limit in
             (("angle", 30), ("reason", 160), ("scene", 165), ("pattern", 130), ("hook", 90), ("cta", 48))}
        if kind == "image" and body["direction"].get("text") is False:
            d["text"] = False
            d["hook"] = d["cta"] = ""
        if not str(body.get("prompt") or "").strip(): raise HTTPException(400, creative_jobs.NEED_BRIEF)
        if not ad_research.preflight({"headline": d["hook"], "cta": d["cta"], "sub": d["scene"] + " " + d["reason"]})[0]:
            raise HTTPException(400, "Review your hook, scene and next step for unsupported claims.")
        if len(creative_brief.one_action_check(d["cta"])["actions"]) > 1:
            raise HTTPException(400, "Choose one next step for this ad.")
        if kind == "image" and not (pro or (not member and creative_jobs.M.configured()) or creative_jobs.M.xai_image_on()):
            return {"kind": kind, "status": "not_available", "charged": 0, "message": "AI photography is unavailable. No render started."}
        options["direction"] = d
    if body.get("cinema_4k") is True:
        if not ai_video:
            raise HTTPException(400, "Choose a 15-second video for this format.")
        options["quality"] = "cinema_4k"
    if body.get("reference_jobs"):
        if body.get("reference_permission") is not True:
            raise HTTPException(400, "Confirm that you have permission to reuse these files.")
        options["reference_jobs"]=body["reference_jobs"]
    if ai_video and member and not pro and not creative_jobs._video_on():
        return {"kind": kind, "status": "not_available", "charged": 0,
                "message": "AI video is unavailable right now. Choose a motion preview to animate your copy."}
    try:
        with mc.for_saved_client(u, body.get("for_client") or None):
            seconds = body.get("seconds", body.get("duration"))
            try:
                seconds = int(seconds) if seconds not in (None, "") else None
            except (TypeError, ValueError):
                seconds = None
            return creative_jobs.start(kind, body.get("aspect"), str(body.get("prompt") or "")[:900], user=u["username"], copy=cp,
                                       fallback=not directed and not ai_video and body.get("fallback", True) is not False, inhouse=graphic or (member and not pro),
                                       ask=str(body.get("prompt") or "")[:600] if member else None, ai=ai_video or directed, **options,
                                       pro=pro, preview=preview, studio=body.get("studio"), studio_card=True,
                                       style=body.get("style"), custom_style=str(body.get("custom_style") or "")[:240] or None,
                                       seconds=seconds, confirmed_credits=body.get("confirmed_credits"), captions=body.get("captions") if "captions" in body else None,
                                       hook=str(body.get("hook") or "")[:80] or None, cta=str(body.get("cta") or "")[:60] or None,
                                       music=body.get("music") if "music" in body else None)
    except LookupError as e: raise HTTPException(400, str(e))
    except creative_jobs.NeedBrief as e: raise HTTPException(400, str(e))

def _pro_on():
    try:
        from . import media_approval, media_providers
        return media_approval.active() and media_providers.configured()
    except Exception: return False

def _member_limits():
    """A member's professional-render allowance today (no vendor or env names). Owner workspace: not covered by the member approval."""
    from . import media_approval
    if not tenancy.is_client(): return {"on": False}
    from . import creative_jobs
    u = media_approval.usage(creative_jobs._tenant_id()) if _pro_on() else {"on": False}
    return {k: u.get(k) for k in ("on", "used", "limit", "left", "global_left", "credits_per_render", "resets") if k in u}

@router.get("/api/mbang/creatives/limits")
def creatives_limits(u=Depends(R("mbang"))):
    """26 Nov: today's professional renders used / left for this workspace, the price per render and when it resets."""
    from . import creative_jobs
    lim = _member_limits()
    lim["image_available"] = bool(lim.get("on") or creative_jobs.M.xai_image_on() or (not tenancy.is_client() and creative_jobs.M.configured()))
    lim["video_available"] = bool(lim.get("on") or creative_jobs._video_on() or (not tenancy.is_client() and creative_jobs.M.configured()))
    from . import ad_styles
    lim["ad_styles"] = ad_styles.catalog()
    lim["ad_aspects"] = list(ad_styles.ASPECTS)
    lim["ad_seconds"] = {"min": ad_styles.MIN_SECONDS, "max": ad_styles.MAX_SECONDS, "default": 15}
    from . import media_credits
    lim["image_credits"] = media_credits.image_credits()
    lim["video_credits_per_second"] = media_credits.video_credits(1)
    lim["rerender_credits"] = 0
    from . import cinema_offer
    lim["cinema_4k"] = bool((lim.get("on") if tenancy.is_client() else creative_jobs.M.configured())
                            and cinema_offer.available())
    if tenancy.is_client():
        lim["presenter"] = {"consented": bool(creative_jobs.presenter_consent()), "consent_text": creative_jobs.PRESENTER_CONSENT,
                            "looks": list(creative_jobs.PRESENTER_LOOKS), "max_words": creative_jobs.PRESENTER_MAX_WORDS, "label": creative_jobs.PRESENTER_LABEL}
    return lim

@router.post("/api/mbang/creatives/presenter-consent")
def presenter_consent(body: dict, u=Depends(R("mbang"))):
    """26 Nov: the workspace owner records the AI-presenter terms once (exact text) before the first AI presenter ad."""
    from . import creative_jobs
    if not tenancy.is_client(): raise HTTPException(404, "not found")
    if u.get("role") != "owner": raise HTTPException(403, "Only the workspace owner can confirm the presenter terms.")
    try: rec = creative_jobs.record_presenter_consent(str(body.get("text") or ""), user=u["username"])
    except ValueError as e: raise HTTPException(400, str(e))
    return {"ok": True, "at": rec["at"]}

@router.get("/api/mbang/render/panel")
@router.get("/api/mbang/higgsfield/panel")
def higgsfield_panel(u=Depends(R("mbang"))):
    """P7 owner System panel: key presence (names only), balance state, month spend, recent failures."""
    from . import higgsfield
    if u["role"] != "owner": raise HTTPException(403, "Only the workspace owner can see the render panel.")
    if tenancy.is_client():   # master prompt I-4: platform-owner only; a member workspace gets a plain 403 sentence, no vendor or env names
        raise HTTPException(403, "Professional renders aren't switched on; ads are made in-house.")
    pn = higgsfield.owner_panel()
    return {"configured": bool(pn.get("keys_present")), **pn}

@router.post("/api/mbang/render/check")
def check_render_account(u=Depends(R("mbang"))):
    from . import higgsfield
    if u["role"] != "owner" or tenancy.is_client():
        raise HTTPException(403, "Only the platform owner can test render availability.")
    return higgsfield.usage_check()


@router.post("/api/higgsfield/webhook", include_in_schema=False)
async def higgsfield_webhook(request: __import__("fastapi").Request):
    """Standard Webhooks delivery from Higgsfield: verified, deduplicated, answered fast. Polling stays the recovery path."""
    from . import higgsfield
    raw = await request.body()
    if len(raw) > 200_000: raise HTTPException(413, "too large")
    code, note = higgsfield.webhook(dict(request.headers), raw)
    if code != 200: raise HTTPException(code, note)
    return {"ok": True, "note": note}

def _project_or_404(pid):
    from . import video_projects
    row = video_projects.get(pid)
    if not row:
        raise HTTPException(404, "not found")
    return row


@router.get("/api/mbang/video-projects/{pid}")
def video_project(pid: str, u=Depends(R("mbang"))):
    return _project_or_404(pid)


@router.get("/api/mbang/video-projects/by-job/{jid}")
def video_project_for_job(jid: str, u=Depends(R("mbang"))):
    from . import video_projects
    row = video_projects.by_job(jid)
    if not row:
        raise HTTPException(404, "not found")
    return row


@router.post("/api/mbang/video-projects/{pid}/scenes/{index}")
def video_project_scene(pid: str, index: int, body: dict = Body(default={}), u=Depends(R("mbang"))):
    from . import video_projects
    try:
        return video_projects.update_scene(pid, index, body or {})
    except KeyError:
        raise HTTPException(404, "not found")
    except (IndexError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/mbang/video-projects/{pid}/scenes")
def video_project_insert(pid: str, body: dict = Body(default={}), u=Depends(R("mbang"))):
    from . import video_projects
    try:
        if body.get("append"):
            return video_projects.append_scene(pid, body.get("scene") or body)
        return video_projects.insert_scene(pid, int(body.get("index") or 0), body.get("scene") or body)
    except KeyError:
        raise HTTPException(404, "not found")
    except (IndexError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/mbang/video-projects/{pid}/edit")
def video_project_edit(pid: str, body: dict = Body(default={}), u=Depends(R("mbang"))):
    from . import video_projects
    action = str((body or {}).get("action") or "")
    index = int((body or {}).get("index") or 0)
    try:
        if action == "delete":
            return video_projects.delete_scene(pid, index)
        if action == "duplicate":
            return video_projects.duplicate_scene(pid, index)
        if action == "reorder":
            return video_projects.reorder(pid, body.get("order") or [])
        if action == "trim":
            return video_projects.trim_scene(pid, index, body.get("seconds") or body.get("duration_s"))
        if action == "post":
            return video_projects.update_post(pid, body)
        if action == "rerender":
            return video_projects.rerender(pid)
        if action == "regenerate":
            return video_projects.regenerate_scene(pid, index)
        if action == "estimate":
            return video_projects.estimate_edit(pid, body.get("index"))
        raise HTTPException(400, "Unknown edit.")
    except KeyError:
        raise HTTPException(404, "not found")
    except (IndexError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/mbang/video-projects/{pid}/scenes/{index}/attach")
async def video_project_attach(pid: str, index: int, request: __import__("fastapi").Request, name: str = "clip.mp4",
                               source_type: str = "uploaded_clip", u=Depends(R("mbang"))):
    from . import uploads, video_projects, api_agent
    row = video_projects.get_raw(pid)
    if not row or (row.get("username") and row["username"] != u["username"]):
        raise HTTPException(404, "not found")
    if not 0 <= index < len(row["scenes"]):
        raise HTTPException(400, "Choose an existing scene.")
    try:
        saved = await api_agent.upload(request, name=name, u=u, original=True)
        if saved.get("kind") == "image":
            source_type = "member_real_face" if source_type == "member_real_face" else "uploaded_image"
        elif saved.get("video"):
            source_type = "uploaded_clip"
        else:
            raise HTTPException(400, "Attach a photo or a video with a picture.")
        path = uploads.file_path(u["username"], saved.get("id") or saved.get("fid"))
        if not path:
            raise HTTPException(400, "The upload didn't save.")
        return video_projects.attach_upload(pid, index, path, source_type=source_type)
    except KeyError:
        raise HTTPException(404, "not found")
    except uploads.UploadError as e:
        raise HTTPException(400, str(e))
    except (IndexError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/mbang/video-projects/plan")
def video_project_plan(body: dict = Body(default={}), u=Depends(R("mbang"))):
    from . import ad_trends
    board = ad_trends.plan(str(body.get("brief") or ""), seconds=body.get("seconds") or 15,
                           aspect=body.get("aspect") or "9:16", research_live=body.get("research", True) is not False)
    from . import ad_styles
    return ad_styles.public_board(board) | {"trend": board.get("trend")}


@router.get("/api/mbang/creatives/jobs/{jid}")
def creatives_job(jid: str, u=Depends(R("mbang"))):
    from . import creative_jobs
    if jid.startswith("cr") and _staff(u) and not tenancy.is_client() and not _other_workspace(jid, u):
        from . import creatives
        if any(row.get("id") == jid for row in creatives.pending()):
            return {"id":jid, "status":"expired", "pollable":False, "message":"This older render is no longer available here."}
    j = None if _other_workspace(jid, u) else creative_jobs.get(jid)
    if not j: raise HTTPException(404, "not found")
    return _jobs_with_cta([j], u)[0]

@router.get("/api/mbang/creatives/{name}")
def creative_file(name: str, u=Depends(R("mbang"))):
    from . import creatives
    # Generated creatives live in one shared store; a member reads only the renders made in their own workspace (isolation, W6).
    p = None if _other_workspace(name, u) else creatives.path(name)
    if not p: raise HTTPException(404, "not found")
    return FileResponse(p)

# Full builds (operator_ai/full_build.py): the webinar slide deck (.pptx / .html) and the structured ad package behind each deliverable.
from . import full_build

def _fkey(d, part):
    m = d.get("meta") or {}
    k = m.get("key") or ((m.get(part) or {}).get("dir") if isinstance(m.get(part), dict) else None)
    if not k: raise HTTPException(404, "no file for this deliverable")
    return k

@router.get("/api/mbang/deliverables/{did}/deck.pptx")
def deck_pptx(did: int, u=Depends(R("mbang"))):
    d = _get(did, u)
    try: p = full_build.file_path(_fkey(d, "deck"), "deck.pptx")
    except KeyError: raise HTTPException(404, "deck not built")
    return FileResponse(p, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation", filename=f"{_fname(d['title'])}-slides.pptx")

@router.get("/api/mbang/deliverables/{did}/deck.pdf")
def deck_pdf(did: int, u=Depends(R("mbang"))):
    d = _get(did, u)
    try: p = full_build.file_path(_fkey(d, "deck"), "deck.pdf")
    except KeyError: raise HTTPException(404, "deck not built")
    return FileResponse(p, media_type="application/pdf", filename=f"{_fname(d['title'])}-slides.pdf")

@router.get("/api/mbang/deliverables/{did}/deck.html")
def deck_html(did: int, u=Depends(R("mbang"))):
    d = _get(did, u)
    try: p = full_build.file_path(_fkey(d, "deck"), "deck.html")
    except KeyError: raise HTTPException(404, "deck not built")
    from . import member_face
    return HTMLResponse(member_face.public_html(p.read_text()))

# Upgrade round B: "Customise design" for a deck (operator_ai/deck_design.py). The words stay; the look changes; every version is kept.
def _deck_dir(did, u):
    from . import deck_design
    if not deck_design.enabled(): raise HTTPException(404, "not found")
    d = _get(did, u)
    try: p = full_build.file_path(_fkey(d, "deck"), "design.json")
    except KeyError: raise HTTPException(404, "This deck was made before designs could be changed. Build it again to pick a design.")
    return deck_design, p.parent

@router.get("/api/mbang/deliverables/{did}/deck/design")
def deck_design_options(did: int, u=Depends(R("mbang"))):
    dd, folder = _deck_dir(did, u)
    out = dd.options(folder)
    if not out: raise HTTPException(404, "This deck was made before designs could be changed. Build it again to pick a design.")
    return out

@router.post("/api/mbang/deliverables/{did}/deck/design")
def deck_design_pick(did: int, p: dict = Body(default={}), u=Depends(R("mbang"))):
    dd, folder = _deck_dir(did, u)
    style = p.get("style") if isinstance(p, dict) else None
    if style is not None and style not in dd.STYLES: raise HTTPException(400, "Pick one of the designs shown.")
    try: got = dd.restyle(folder, style)
    except KeyError: raise HTTPException(404, "not found")
    except ValueError: raise HTTPException(409, "That design doesn't fit this deck's longest slides. Pick another one.")
    return {**got, **(dd.options(folder) or {})}

@router.post("/api/mbang/deliverables/{did}/deck/design/restore")
def deck_design_restore(did: int, p: dict = Body(...), u=Depends(R("mbang"))):
    dd, folder = _deck_dir(did, u)
    try: n = int(p.get("version"))
    except Exception: raise HTTPException(400, "Which version?")
    try: got = dd.restore(folder, n)
    except KeyError: raise HTTPException(404, "That version isn't saved any more.")
    return {**got, **(dd.options(folder) or {})}

@router.get("/api/mbang/deliverables/{did}/ads")
def ad_pkg(did: int, u=Depends(R("mbang"))):
    d = _get(did, u)
    m = d.get("meta") or {}
    items = full_build.ad_package(m["key"]) if m.get("key") else []
    from . import creative_requests as _crq   # v5 P0-9: a still-image request shows no video cards, also for pieces saved before the flag
    if m.get("static_only") or (d.get("skill") == "ads" and _crq.static_spec(d.get("request") or "")): items = _crq.stills_only(items, m.get("static_only") or None)
    return {"items": items}
