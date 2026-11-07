"""methodgap-v1 HTTP surface for the method lab: deterministic, in-house, nothing sent or changed anywhere."""
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, ad_compliance as AC, hook_lab as H, market_psych as M, convo_audit as CA, sop_builder as S, prompt_library as P, skill_export as K

router = APIRouter()
auth.ACCESS.update({"methodlab": set(auth.ROLES), "methodlab_owner": {"owner", "coach"}})
R = auth.require
B = "/api/methodlab"

def _v(fn, *a, **k):
    try: return fn(*a, **k)
    except ValueError as e: raise HTTPException(400, str(e))
    except KeyError as e: raise HTTPException(404, f"Not found: {e}")

def _text(p, key="text", n=20000):
    t = str(p.get(key) or "")[:n]
    if not t.strip(): raise HTTPException(400, f"'{key}' is required")
    return t

@router.post(B + "/ad-check")
def ad_check(p: dict = Body(default={}), u=Depends(R("methodlab"))): return AC.check(_text(p), p.get("kind") or "ad")

@router.post(B + "/hooks")
def hooks(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(H.hooks, p)

@router.post(B + "/headlines")
def headlines(p: dict = Body(default={}), u=Depends(R("methodlab"))):
    if p.get("headline"):
        b = _v(H.brief_from, dict(p, topic=p.get("topic") or p["headline"]))
        return H.score_headline(str(p["headline"])[:300], b, p.get("ad_promise") or "")
    return _v(H.headlines, p, int(p.get("n") or 10), p.get("ad_promise") or "")

@router.post(B + "/market-stage")
def market_stage(p: dict = Body(default={}), u=Depends(R("methodlab"))):
    r = M.stages(p); r["desire"] = M.desire(" ".join(str(v) for v in p.values())); r["markdown"] = M.markdown_stages(r); return r

@router.post(B + "/majority-hook")
def majority(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(M.majority_hook, p.get("pains") or [])

@router.get(B + "/biases")
def biases(u=Depends(R("methodlab"))): return {"biases": M.biases()}

@router.post(B + "/persona")
def persona(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(M.persona, p)

def _member(u):
    """The caller's OWN onboarding profile (offer, price, business name): used only to word the 'why I ask' budget line. Never another member's."""
    try:
        from . import workers
        return dict(workers.get_profile(u["username"])["data"] or {})
    except Exception: return {}

@router.post(B + "/convo-audit")
def convo(p: dict = Body(default={}), u=Depends(R("methodlab"))):
    rep = p.get("rep"); rep = str(rep)[:60] if isinstance(rep, (str, int)) and str(rep).strip() else None
    a = _v(CA.audit, _text(p, n=60000), rep, _member(u)); a["markdown"] = CA.markdown(a); return a

@router.post(B + "/sop")
def sop(p: dict = Body(default={}), u=Depends(R("methodlab"))):
    s = _v(S.update, p["existing"], _text(p, n=60000), p.get("title")) if p.get("existing") else _v(S.build, p.get("title") or "Procedure", _text(p, n=60000), p.get("owner") or "", p.get("trigger") or "")
    s["markdown"] = S.markdown(s); return s

@router.get(B + "/prompts")
def prompts(u=Depends(R("methodlab"))):
    ps = P.all_prompts()   # library fingerprint: hash of every prompt's own sha (P.sha takes one prompt; calling it bare was a 500)
    lib = __import__("hashlib").sha256("".join(sorted(f"{x['ref']}:{P.sha({k: v for k, v in x.items() if k != 'ref'})}" for x in ps)).encode()).hexdigest()
    return {"sha": lib, "prompts":[{k: x[k] for k in ("ref", "id", "version", "title", "area", "purpose")} for x in P.all_prompts()], "guide_90": P.guide_90()}

@router.get(B + "/prompts/{ref}")
def prompt(ref: str, u=Depends(R("methodlab"))): return _v(P.get, ref)

@router.get(B + "/skill/prompt/{ref}")
def skill_prompt(ref: str, u=Depends(R("methodlab"))): return _v(K.prompt_skill, ref)

@router.get(B + "/skill/playbook/{pid}")
def skill_playbook(pid: str, u=Depends(R("methodlab"))):
    return _v(K.playbook_skill, pid, owner=u.get("role") in ("owner", "coach"))

@router.get(B + "/insights")
def insights(days: int = 30, u=Depends(R("methodlab_owner"))):
    from . import assistant_insights as AI
    r = AI.report(max(1, min(days, 365))); r["markdown"] = AI.markdown(r); return r

# ---- ad playbook (deterministic; media-check is read-only and recommends only)
from . import ad_playbook as AP

@router.post(B + "/copy-check")
def copy_check(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(AP.copy_check, _text(p), p.get("kind") or "ad", p.get("temperature") or "cold")

@router.post(B + "/ad-script")
def ad_script(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(AP.script, p, p.get("kind") or "cold_60")

@router.post(B + "/angles")
def angles(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(AP.angles, p)

@router.post(B + "/creative-plan")
def creative_plan(p: dict = Body(default={}), u=Depends(R("methodlab"))):
    pl = p.get("platforms")
    try: n = max(1, min(6, int(p.get("concepts") or 3)))
    except (TypeError, ValueError): n = 3
    return _v(AP.creative_plan, p, pl if isinstance(pl, list) else None, n)

@router.post(B + "/media-check")
def media_check(p: dict = Body(default={}), u=Depends(R("methodlab"))): return _v(AP.media_check, p.get("plan") if isinstance(p.get("plan"), dict) else p)
