"""Ads analysis HTTP surface (W2): run an analysis, read a run, turn one finding's action into a gated exec_hub proposal, demo thumbnails."""
import html, re
from fastapi import APIRouter, Body, Depends, HTTPException, Response
from . import auth, ads_analysis as AA, exec_hub as hub

router = APIRouter()
R = auth.require
P = "/api/mbang/ads-analysis"

def _oc(u):
    if u.get("role") not in ("owner", "coach"): raise HTTPException(403, "Ads analysis is for the workspace owner or coach.")

@router.post(P + "/run")
def run(p: dict = Body(default={}), u=Depends(R("coach"))):
    _oc(u)
    since, until, label = AA.parse_range(p.get("range") or "")
    plats = [x for x in (p.get("platforms") or []) if x in AA.PLATFORMS] or None
    scen = p.get("scenario") if p.get("scenario") in ("full", "empty", "partial", "rate_limited", "auth", "disabled") else "full"
    return AA.analyse(plats, since, until, u, scenario=scen, client=p.get("client"), range_label=label)

@router.get(P + "/runs")
def runs(u=Depends(R("coach"))): _oc(u); return {"runs": AA.recent_runs(20)}

@router.get(P + "/demo-thumb/{ad_id}.svg")
def thumb(ad_id: str):
    """Placeholder creative for the DEMO practice account (clearly labelled; no real creative exists)."""
    ad = next((a for b in AA.META_BOOK for a in b["ads"] if a["id"] == ad_id), None)
    if not ad or not re.fullmatch(r"\d{6,20}", ad_id): raise HTTPException(404, "Not a demo creative")
    hue = int(ad_id[-3:]) * 47 % 360; t = html.escape(ad["title"][:34])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="320" viewBox="0 0 320 320">'
           f'<rect width="320" height="320" fill="hsl({hue},45%,22%)"/><rect x="12" y="12" width="74" height="24" rx="5" fill="#f5b400"/>'
           f'<text x="49" y="29" font-family="sans-serif" font-size="13" font-weight="700" text-anchor="middle" fill="#111">DEMO</text>'
           f'<text x="160" y="160" font-family="sans-serif" font-size="17" font-weight="600" text-anchor="middle" fill="#fff">{t}</text>'
           f'<text x="160" y="190" font-family="sans-serif" font-size="12" text-anchor="middle" fill="#ccc">{"video" if ad["video"] else "image"} · simulated creative</text></svg>')
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

@router.get(P + "/{rid}")
def get(rid: str, u=Depends(R("coach"))):
    _oc(u); r = AA.get_run(rid)
    if not r: raise HTTPException(404, "No such analysis")
    return r

@router.post(P + "/{rid}/fix")
def fix(rid: str, p: dict = Body(...), u=Depends(R("coach"))):
    """One tap on 'Prepare fix': a gated proposal (pause/scale/duplicate). It waits for the owner's Approve like every other outside change."""
    _oc(u); r = AA.get_run(rid)
    if not r: raise HTTPException(404, "No such analysis")
    try: a = AA.propose_fix(r, str(p.get("key") or ""), u, p.get("thread_id"))
    except KeyError: raise HTTPException(404, "That action isn't in this analysis")
    except hub.ExError as e: raise HTTPException(409, e.public())
    return {"action": a, "can_approve": hub.can_approve(u), "area": hub.area_status(a["area"])}
