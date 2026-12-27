"""Brand kit HTTP surface (brand_kit.py). Every call works on the signed-in member's own kit inside their own workspace; an asset id
that belongs to anyone else is "not found". All routes answer 404 while the brand.kit flag is off."""
import asyncio
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from . import auth, brand_kit as BK

router = APIRouter()
R = auth.require
P = "/api/mbang/brand"
MIME = {"png": "image/png", "jpg": "image/jpeg", "pdf": "application/pdf"}


def _on():
    if not BK.enabled(): raise HTTPException(404, "not found")


def _subject(u, client):
    """'me', or the kit of one of this member's own saved clients (an unknown client is 404, never a new empty kit)."""
    if not client: return "me"
    from . import client_memory as CM
    c = CM.get(u, client)
    if not c: raise HTTPException(404, "No such client")
    return BK.subject_key(c["name"])


@router.get(P)
def kit(client: str = "", u=Depends(R("mbang"))):
    _on(); return BK.public_view(u["username"], _subject(u, client))


@router.patch(P)
def save(p: dict = Body(...), client: str = "", u=Depends(R("mbang"))):
    _on(); s = _subject(u, client)
    colours = p.get("colours", {})
    if not isinstance(colours, dict) or any(
        k not in BK.COLOUR_KEYS or (v is not None and (not isinstance(v, str) or (v.strip() and not BK.norm_hex(v))))
        for k,v in colours.items()
    ):
        raise HTTPException(400, "Enter a valid colour, such as #1D385A.")
    BK.set_fields(u["username"], p, s)
    return BK.public_view(u["username"], s)


@router.post(P + "/research")
async def research(p: dict = Body(...), client: str = "", u=Depends(R("mbang"))):
    """Fill the kit from the public pages of a handle or website. Public pages only; nothing is logged into or posted."""
    _on(); s = _subject(u, client)
    target = str(p.get("target") or "").strip()[:300]
    from . import deep_research as DR
    if target and not DR.has_target(target) and __import__("re").fullmatch(r"[A-Za-z0-9_.]{2,30}", target): target = "@" + target
    if not target or not DR.has_target(target): raise HTTPException(400, "Enter an Instagram handle (like @yourbrand) or a website address.")
    from . import browser_service as bs
    try: r = await asyncio.to_thread(bs.run_in_thread, BK.from_public, u["username"], target, s)
    except bs.BrowseError as e: raise HTTPException(400, str(e))
    return {**BK.public_view(u["username"], s), "found": r["found"], "missing": r["missing"], "nothing": r["nothing"], "limits": r["limits"][:2],
            "ask": BK.ASK if r["nothing"] else ""}


async def _body(request, cap):
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > cap: raise HTTPException(413, "That file is too big. Images can be up to 15 MB and a PDF brand guide up to 20 MB.")
    return bytes(data)


@router.post(P + "/assets")
async def upload(request: Request, name: str = "image", role: str = "photo", client: str = "", u=Depends(R("mbang"))):
    _on(); s = _subject(u, client)
    data = await _body(request, BK.MAX_FILE + 1)
    try: a = await asyncio.to_thread(BK.add_asset, u["username"], name[:200], data, role, s)
    except BK.BrandError as e: raise HTTPException(400, str(e))
    return {"asset": {**a, "url": f"{BK.ASSET_URL}/{a['id']}", "role_name": BK.ROLE_NAMES.get(a["role"], a["role"])}}


@router.get(P + "/assets/{aid}")
def asset(aid: str, u=Depends(R("mbang"))):
    _on(); p = BK.asset_path(u["username"], aid)
    if not p: raise HTTPException(404, "not found")
    return FileResponse(p, media_type=MIME.get(p.suffix.lstrip("."), "application/octet-stream"),
                        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@router.patch(P + "/assets/{aid}")
def asset_role(aid: str, p: dict = Body(...), u=Depends(R("mbang"))):
    _on(); m = BK.set_role(u["username"], aid, str(p.get("role") or ""))
    if not m: raise HTTPException(404, "not found")
    return {"asset": m}


# ---- the home panel (member_momentum.py): next steps, pick-up, progress, momentum, milestones, weekly check-in. In the app only.
HP = "/api/mbang/home"

def _mm():
    from . import member_momentum as MM
    if not MM.enabled(): raise HTTPException(404, "not found")
    return MM


@router.get(HP)
def home_panel(u=Depends(R("mbang"))):
    return _mm().home(u["username"])


@router.post(HP + "/seen")
def home_seen(p: dict = Body(...), u=Depends(R("mbang"))):
    ids = (p or {}).get("ids")
    if not isinstance(ids, list): raise HTTPException(422, "ids must be a list")
    return {"seen": _mm().mark_seen(u["username"], ids[:20])}


@router.post(HP + "/dismiss")
def home_dismiss(p: dict = Body(...), u=Depends(R("mbang"))):
    MM = _mm()
    try: return {"dismissed": MM.dismiss(u["username"], (p or {}).get("id"))}
    except MM.RetentionError as e: raise HTTPException(400, str(e))


@router.post(HP + "/checkin")
def home_checkin(p: dict = Body(...), u=Depends(R("mbang"))):
    MM = _mm()
    try: return MM.answer_checkin(u["username"], str((p or {}).get("answer") or ""))
    except MM.RetentionError as e: raise HTTPException(400, str(e))


# ---- research runs (research_agent.py): the member's own runs. Reading one that was interrupted picks it up again.
RRP = "/api/mbang/research-runs"

def _rr():
    from . import research_agent as RA
    if not RA.enabled(): raise HTTPException(404, "not found")
    return RA


@router.get(RRP)
def research_runs(u=Depends(R("mbang"))):
    return {"runs": _rr().recent(u["username"])}


@router.get(RRP + "/{rid}")
def research_run(rid: str, u=Depends(R("mbang"))):
    RA = _rr(); run = RA.get(u["username"], rid)
    if not run: raise HTTPException(404, "not found")
    return RA.view(run)


@router.delete(RRP + "/{rid}")
def research_run_delete(rid: str, u=Depends(R("mbang"))):
    if not _rr().delete(u["username"], rid): raise HTTPException(404, "not found")
    return {"deleted": rid}


# ---- creative sets (creative_sets.py): the member's own ad designs and mockups. Another member's set id is "not found".
CSP = "/api/mbang/creative-sets"

def _cs():
    from . import creative_sets as CS
    if not CS.enabled(): raise HTTPException(404, "not found")
    return CS


@router.get(CSP)
def creative_sets(u=Depends(R("mbang")), client: str = ""):
    _subject(u, client)
    return {"sets": [{k: v for k, v in s.items() if k != "sig"} for s in _cs().recent(u["username"], for_client=client)]}


@router.get(CSP + "/{sid}")
def creative_set(sid: str, u=Depends(R("mbang"))):
    rec = _cs().get(u["username"], sid)
    if not rec: raise HTTPException(404, "not found")
    from . import cta_dest
    dest = cta_dest.describe(u)
    out = {k: rec[k] for k in ("id", "title", "created", "items", "docs", "zip", "counts", "review") if k in rec}
    out["cta_url"] = dest.get("url") or ""
    out["cta_label"] = "Open destination"
    out["cta"] = dest
    return out


@router.get(CSP + "/{sid}/file/{name}")
def creative_file(sid: str, name: str, u=Depends(R("mbang"))):
    CS = _cs(); p = CS.file_path(u["username"], sid, name)
    if not p: raise HTTPException(404, "not found")
    ext = p.suffix.lstrip(".")
    return FileResponse(p, media_type=CS.MIME[ext], filename=None if ext == "png" else p.name,
                        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})


@router.delete(CSP + "/{sid}")
def creative_delete(sid: str, u=Depends(R("mbang"))):
    if not _cs().delete(u["username"], sid): raise HTTPException(404, "not found")
    return {"deleted": sid}


@router.delete(P + "/assets/{aid}")
def asset_delete(aid: str, u=Depends(R("mbang"))):
    _on()
    if not BK.delete_asset(u["username"], aid): raise HTTPException(404, "not found")
    return {"deleted": aid}
