"""Routes for the 22 Oct overnight build: Studio (7 end-to-end lines of work, draft > review > approval queue), the go-live
scorecard (38 rows + beyond), Drive source sync (row 25, mock in the pitch demo, read-only real adapter behind the vault key).
Included by app.py. Nothing here sends, posts or touches an ad or client account."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, db, studio, readiness, drive_sync, brief, outreach_loop, departments
from .runtime import launch
from . import validate as V
from .connectors import NeedsLogin

router = APIRouter()
R = auth.require
auth.ACCESS.update({"home": {"student"}, "studio": {"owner", "coach"}, "scorecard": {"owner"}, "drive": {"owner"}, "brief": {"owner"}, "outreach": {"owner", "coach", "closer", "setter"}, "builder": {"owner", "coach"}})

def init():
    for p in db.each():
        with db.use(p): studio.init(); drive_sync.init(); outreach_loop.init(); departments.init()

# ---- Department builder (25 Oct pitch build): pick a business > generate its AI departments > run one agent on DEMO data ----
@router.get("/api/builder")
def builder_home(u=Depends(R("builder"))):
    departments.init(); return departments.catalogue()
@router.post("/api/builder/build")
def builder_build(p: dict = Body(default={}), u=Depends(R("builder"))):
    from . import credits as _crq; _crq.require("funnel_build")   # F-002: 0 credits -> 402 before anything runs, never template output
    departments.init()
    try: return departments.build(V.s(p, "preset", "", maxlen=20) or None, p.get("business") if isinstance(p.get("business"), dict) else None, u["username"])
    except ValueError as e: raise HTTPException(400, str(e))
@router.get("/api/builder/build/{bid}")
def builder_get(bid: int, u=Depends(R("builder"))):
    departments.init()
    try: return departments.get(bid)
    except KeyError: raise HTTPException(404, "build not found")
@router.post("/api/builder/build/{bid}/agents/{agent}/run")
def builder_run(bid: int, agent: str, u=Depends(R("builder"))):
    departments.init()
    try: departments._find(departments.get(bid), agent)
    except KeyError: raise HTTPException(404, "agent not found")
    return {"run_id": launch(departments.run_agent, bid, agent, u["username"])}
@router.post("/api/builder/reset")
def builder_reset(u=Depends(R("builder"))):
    departments.init()
    try: return departments.reset(u["username"])
    except PermissionError as e: raise HTTPException(403, str(e))

from contextlib import contextmanager


@contextmanager
def _studio_scope(u, cid):
    from . import member_context
    try:
        data = member_context._client(u, cid) if cid else None
    except LookupError:
        raise HTTPException(404, "Client not found")
    token = member_context.FOR_CLIENT.set(cid or None)
    try:
        yield {"business": data["name"], "audience": data["facts"].get("avatar", ""),
               "outcome": data["facts"].get("result", ""), **data["facts"]} if data else {}
    finally:
        member_context.FOR_CLIENT.reset(token)


@router.get("/api/studio")
def studio_list(u=Depends(R("studio")), client: str = ""):
    with _studio_scope(u, client) as facts:
        out = studio.catalogue_for(u["username"])
        if client:
            out["defaults"] = facts
            out["recent"] = []
        return out   # P9 #13: member facts prefilled in a member workspace
@router.get("/api/studio/next")
def studio_next(u=Depends(R("studio"))): return studio.next_action(u)   # P9 #7: a member gets THEIR next action (member_journey)
@router.post("/api/studio/kit")
def studio_kit(p: dict = Body(default={}), u=Depends(R("studio"))):
    with _studio_scope(u, p.get("client")) as facts:
        return studio.launch_kit({**facts, **V.d(p, "brief")}, u["username"])
def _studio_brief(p):
    """Fix 13 Nov: a brief sent as a sentence ({"brief": "ads for my 12-week programme"}) 500'd (AttributeError on str.items). A text
    brief becomes the instruction; anything that isn't an object of strings is dropped instead of crashing."""
    p = p if isinstance(p, dict) else {}
    b, ins = p.get("brief"), p.get("instruction") or p.get("freeform") or p.get("prompt") or ""
    if isinstance(b, str): ins, b = (ins or b), {}
    b = {k: v for k, v in (b or {}).items() if isinstance(k, str) and isinstance(v, str)} if isinstance(b, dict) else {}
    return b, str(ins or "")[:2000]

_COPY_ONLY = {"ads": "Copy only: this drafts ad angles and a paused test plan for your approval queue. It doesn't render an image or video and "
                     "uses no render credits. To make the ad itself, use Make ads in Ads ops, or ask the chat for an ad image."}

# L-05 (NEW-23): each Studio line is gated and labelled by what it makes. Outreach writes two short messages (a follow-up message
# each in the price book), never an image render.
STUDIO_KIND = {"outreach": "followup_message"}
def studio_kind(domain): return STUDIO_KIND.get(domain, "image")

@router.post("/api/studio/{domain}")
def studio_run(domain: str, p: dict = Body(default={}), u=Depends(R("studio"))):
    if domain not in studio.DOMAINS: raise HTTPException(404, "unknown line of work")
    from . import credits as _crq; _crq.require(studio_kind(domain))   # F-002: 0 credits -> 402; L-05: priced as what it makes
    with _studio_scope(u, p.get("client")) as facts:
        brief, ins = _studio_brief(p)
        brief = {**facts, **brief}
        b0 = _bal()
        out = studio.freeform(domain, brief, ins, u["username"]) if ins else studio.run(domain, brief, u["username"])
        if domain in _COPY_ONLY: out = {**out, "copy_only": True, "renders": 0, "copy_note": _COPY_ONLY[domain]}
        return _honest_steps(_studio_pages(domain, brief, out, u), b0)

def _bal():
    try:
        from . import credits as _cr
        return float(_cr.balance().get("balance") or 0) if _cr._charged() else None
    except Exception: return None

def _honest_steps(out, b0):
    """Fix prompt v2 (ledger wording): the 'Drafted' step says what really happened. 'Rules only (no AI call)' only when no credits
    left the balance; otherwise it names the credits used (they are in Credits history)."""
    b1 = _bal(); spent = round(max(0.0, b0 - b1), 2) if b0 is not None and b1 is not None else 0
    out["credits_used"] = spent
    for st in out.get("steps") or []:
        if st.get("key") == "draft":
            n = len(out.get("assets") or [])
            st["detail"] = (f"{n} assets from your brief, written with AI: {spent:g} credits used" if spent > 0 else
                            f"{n} assets from your brief, rules only (no AI call, no credits used)" if b0 is not None else f"{n} assets from your brief")
    return out

def _studio_pages(domain, brief, out, u):
    """fix3 #3: the Studio's Funnels/Webinars lines queued text drafts only, so 'build my funnel' on the Funnel screen never made a page.
    Now they also build the real hosted pages (registration, thank-you, replay, application) with AI copy, customisable afterwards."""
    if domain not in ("funnels", "webinars"): return out
    from . import sites
    b = {k: v.strip() for k, v in (brief or {}).items() if isinstance(v, str) and v.strip()}
    md = "\n\n".join(f"## {a['title']}\n{a['body']}" for a in out.get("assets") or [])
    title = b.get("event") or (f"{b['business']} webinar" if b.get("business") else "Webinar funnel")
    ask = " ".join(x for x in [f"webinar funnel for {b['business']}" if b.get("business") else "", f"for {b['audience']}" if b.get("audience") else "",
                                b.get("outcome", ""), b.get("when", "")] if x)
    try:
        site = sites.build("webinar", u, md, title, ask=ask or title)
        out["site"] = site
        out["note"] = (out.get("note") or "") + " The pages are built as a preview: open them below, then customise any page with AI."
    except Exception:
        import traceback; traceback.print_exc(); out["site_error"] = "The pages didn't build this time; the drafts are in the queue."
    return out
@router.post("/api/studio/{domain}/freeform")
def studio_freeform(domain: str, p: dict = Body(default={}), u=Depends(R("studio"))):
    if domain not in studio.DOMAINS: raise HTTPException(404, "unknown line of work")
    from . import credits as _crq; _crq.require(studio_kind(domain))   # F-002: 0 credits -> 402; L-05: priced as what it makes
    with _studio_scope(u, p.get("client")) as facts:
        brief, ins = _studio_brief(p)
        brief = {**facts, **brief}; b0 = _bal()
        return _honest_steps(_studio_pages(domain, brief, studio.freeform(domain, brief, ins, u["username"]), u), b0)

@router.get("/api/studio/runs/{rid}")
def studio_get(rid: int, u=Depends(R("studio"))):
    try: return studio.get(rid)
    except KeyError: raise HTTPException(404, "run not found")

@router.get("/api/owner/scorecard")
def scorecard(u=Depends(R("scorecard"))): return readiness.scorecard()

@router.get("/api/owner/drive")
def drive_status(u=Depends(R("drive"))):
    from . import connections, config
    from pathlib import Path
    has = connections.has("drive")
    from . import server_paths
    inbox = server_paths.show(Path(config.DATA_DIR) / "drive_inbox")   # item 13: "<data>/drive_inbox" (the server's data folder), never the host's absolute path
    return {"staged": drive_sync.staged(), "connected": has,
            "adapter": "google-drive" if has else "local_folder",
            "local_inbox": inbox,
            "needs": None if has else None,  # local folder is the working path; Google key optional
            "note": ("Google Drive connected." if has else
                     f"Practice/local path: drop .txt/.md/.csv into {inbox} (the drive_inbox folder in the server's data directory) and Sync. Live Google Drive still needs the vault key later.")}
@router.post("/api/owner/drive/sync")
def drive_run(u=Depends(R("drive"))):
    try: return drive_sync.sync(u["username"])
    except NeedsLogin as e: raise HTTPException(409, str(e))
    except RuntimeError as e: raise HTTPException(502, str(e))

@router.get("/api/owner/brief")
def owner_brief(u=Depends(R("brief"))): return brief.build()

# ---------- Outreach loop (Junior voice stack item 3, 23 Oct 2026) ----------
# Approval-gated DMs → follow-ups → call booking → show-up ladder on the PRACTICE / MOCK path.
# Instagram MOCK transport only; email never used; live Meta key optional later. No UI chrome.
@router.get("/api/outreach")
def outreach_status(u=Depends(R("outreach"))): return outreach_loop.status()
@router.get("/api/outreach/prospects")
def outreach_prospects(u=Depends(R("outreach"))): return outreach_loop.practice_prospects()
@router.get("/api/outreach/loops")
def outreach_list(u=Depends(R("outreach"))): return outreach_loop.list_loops()
@router.get("/api/outreach/loops/{lid}")
def outreach_get(lid: int, u=Depends(R("outreach"))):
    row = outreach_loop.get(lid)
    if not row: raise HTTPException(404, "loop not found")
    return row
@router.post("/api/outreach/start")
def outreach_start(p: dict = Body(default={}), u=Depends(R("outreach"))):
    brief = V.d(p, "brief") or p; V.scalars(brief, ("prospect_id", "prospect", "brand", "name", "observation", "channel", "lever", "niche", "offer"), maxlen=4000)
    try: return outreach_loop.start(brief, by=u["username"], queue_followups=bool(p.get("queue_followups", True)))
    except ValueError as e: raise HTTPException(400, str(e))
@router.post("/api/outreach/loops/{lid}/booking")
def outreach_booking(lid: int, p: dict = Body(default={}), u=Depends(R("outreach"))):
    try: return outreach_loop.queue_booking(lid, by=u["username"], slots=p.get("slots"))
    except KeyError: raise HTTPException(404, "loop not found")
    except ValueError as e: raise HTTPException(400, str(e))
@router.post("/api/outreach/loops/{lid}/ladder")
def outreach_ladder(lid: int, u=Depends(R("outreach"))):
    try: return outreach_loop.queue_ladder(lid, by=u["username"])
    except KeyError: raise HTTPException(404, "loop not found")
@router.post("/api/outreach/loops/{lid}/practice")
def outreach_practice(lid: int, p: dict = Body(...), u=Depends(R("outreach"))):
    try: return outreach_loop.practice_advance(lid, p.get("event"), by=u["username"])
    except KeyError: raise HTTPException(404, "loop not found")
    except (ValueError, PermissionError) as e: raise HTTPException(400, str(e))
@router.post("/api/outreach/practice/run")
def outreach_practice_run(p: dict = Body(default={}), u=Depends(R("outreach"))):
    """One-shot practice path. approve=true auto-approves the opener via the queue (still MOCK delivery only)."""
    try: return outreach_loop.run_practice_end_to_end(by=u["username"], approve=bool(p.get("approve")), prospect_id=V.s(p, "prospect_id", maxlen=120) or None)
    except (ValueError, PermissionError) as e: raise HTTPException(400, str(e))   # launch48: "name the real brand" is guidance, not a 500
@router.post("/api/outreach/draft/opener")
def outreach_draft_opener(p: dict = Body(...), u=Depends(R("outreach"))):
    return outreach_loop.draft_opener(V.s(p, "brand", maxlen=200), V.s(p, "observation", maxlen=2000), channel=V.s(p, "channel", maxlen=60) or "webinars", lever=V.s(p, "lever", maxlen=60) or None, qualified=bool(p.get("qualified", True)),
                                      profile=outreach_loop.member_profile(u.get("username")))
@router.post("/api/outreach/draft/followup")
def outreach_draft_followup(p: dict = Body(...), u=Depends(R("outreach"))):
    return outreach_loop.draft_followup(V.s(p, "brand", maxlen=200), day=V.i(p, "day", 3, lo=0, hi=365) or 3, channel=V.s(p, "channel", maxlen=60) or "webinars", lever=V.s(p, "lever", maxlen=60) or None,
                                        profile=outreach_loop.member_profile(u.get("username")), observation=V.s(p, "observation", maxlen=2000))
@router.post("/api/outreach/rescue")
def outreach_rescue(p: dict = Body(default={}), u=Depends(R("outreach"))):
    """Queue DM-only lead-rescue drafts (never email)."""
    leads = V.l(p, "leads")
    for l in leads:
        if not isinstance(l, dict): raise HTTPException(422, "each lead must be an object")
        V.scalars(l, ("id", "_id", "brand", "name", "status", "notes"), maxlen=4000)
    return outreach_loop.queue_rescue_dms(leads, by=u["username"])
