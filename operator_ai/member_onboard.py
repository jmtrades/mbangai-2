"""ux1: one short guided onboarding for every member (offer, audience, price, results, voice samples, brand, goals, assets, links).
Answers are written ONCE into the member's own profile (workers.profiles, keyed by username inside their own workspace database), mirrored
into the workspace business settings and the member's long-term memory, so every builder, coach answer and worker reads the same facts.
It never re-asks: answers already given anywhere (Get started, Profile, earlier steps) are prefilled, a finished or skipped flow is never
shown again, and everything stays editable on the Profile page. Zero AI, nothing sent anywhere."""
import time
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, db, settings, tenancy, workers

router = APIRouter()
R = auth.require
# (field, label, kind, required, hint)
STEPS = [
    {"id": "business", "title": "Your business", "why": "So everything is written for your business, not a template.", "fields": [
        ("business_name", "Business name", "text", True, "e.g. Northside Physio"),
        ("offer", "What you sell", "area", True, "One or two lines: the programme, service or product and how it's delivered"),
        ("price", "Price", "number", False, "Numbers only, e.g. 1500")]},
    {"id": "audience", "title": "Who it's for", "why": "Ads, pages and follow-ups speak to this person.", "fields": [
        ("avatar", "Who you help", "area", True, "e.g. desk workers in Leeds with back pain who've tried rest and pills"),
        ("result", "The result they get", "text", False, "e.g. pain-free walking in 6 weeks"),
        ("timeframe_days", "How long it takes (days)", "number", False, ""),
        ("proof", "Real client results", "area", False, "Only real results you have permission to share. Leave blank if none yet; we'll never invent any.")]},
    {"id": "voice", "title": "How you sound", "why": "Copy is written in your words, not generic marketing speak.", "fields": [
        ("tone", "Your tone", "text", False, "e.g. direct and warm, no hype"),
        ("voice_samples", "Paste something you wrote", "long", False, "A post, email or caption. 2-3 short pieces is plenty.")]},
    {"id": "brand", "title": "Brand and links", "why": "Pages and designs match your look and point to your real links.", "fields": [
        ("brand_style", "Brand look", "text", False, "Colours, fonts, words you never use"),
        ("website", "Website", "text", False, "https://"),
        ("links", "Other links", "area", False, "Socials, booking page, lead magnet. One per line."),
        ("assets", "What you already have", "area", False, "Videos, case studies, a lead magnet, an email list")]},
    {"id": "goals", "title": "Goals", "why": "Plans and workers focus on what matters to you this quarter.", "fields": [
        ("goal_90d", "90-day goal", "text", True, "e.g. 10 new clients a month"),
        ("bottleneck", "What feels stuck", "text", False, "e.g. people book calls but don't show"),
        ("channels", "Where your clients come from", "text", False, "e.g. Instagram, referrals, Facebook ads")]},
]
IDS = [s["id"] for s in STEPS]
FIELDS = {f[0]: f for s in STEPS for f in s["fields"]}
CAP = {"text": 300, "number": 30, "area": 800, "long": 3000}
MEM_SKIP = {"voice_samples", "links", "website"}

def _sample():
    t = tenancy.current() or {}
    try:
        from .buyer import SAMPLE_TID
        return t.get("id") == SAMPLE_TID
    except Exception: return False

def _state_all(): return dict(settings.get("onboarding", {}) or {})
def _mine(user): return dict(_state_all().get(user) or {})
def _put_mine(user, st, by):
    allst = _state_all(); allst[user] = st; settings.put("onboarding", allst, by=by)

def answers(user):
    """What we already know about this member, from every place it might have been given (never ask twice)."""
    d = dict(workers.get_profile(user)["data"])
    biz = settings.get("business", {}) or {}
    for src, dst in (("name", "business_name"), ("offer", "offer"), ("icp", "avatar"), ("price", "price"), ("goal", "goal_90d"), ("audience", "channels")):
        if d.get(dst) in (None, "") and str(biz.get(src) or "").strip():
            v = str(biz[src]).strip()
            if dst == "price":
                v2 = v.replace(",", "").replace("£", "").replace("$", "").replace("€", "").strip()
                try: v = int(float(v2)) if float(v2) == int(float(v2)) else float(v2)
                except ValueError: continue
            d[dst] = v
    if d.get("tone") in (None, ""):
        try:
            from . import console
            st = str((settings.get("personality", {}) or {}).get("speaking_style") or "").strip()
            if st: d["tone"] = st[:300]
        except Exception: pass
    return {k: ("" if d.get(k) is None else d.get(k)) for k in FIELDS}

def state(u):
    user = u["username"]; mine = _mine(user); a = answers(user)
    steps = []
    for s in STEPS:
        req = [f[0] for f in s["fields"] if f[3]]
        done = bool((mine.get("steps") or {}).get(s["id"])) or (bool(req) and all(str(a.get(k, "")).strip() for k in req))
        steps.append({"id": s["id"], "title": s["title"], "why": s["why"], "done": done,
                      "fields": [{"id": f[0], "label": f[1], "kind": f[2], "required": f[3], "hint": f[4], "max": CAP[f[2]]} for f in s["fields"]]})
    finished = bool(mine.get("done"))
    in_tenant = bool((tenancy.current() or {}).get("kind") == "client")
    return {"steps": steps, "answers": a, "done": finished, "skipped": bool(mine.get("skipped")),
            "needed": in_tenant and not finished and not _sample(),
            "next": next((s["id"] for s in steps if not s["done"]), None),
            "filled": sum(1 for k in FIELDS if str(a.get(k, "")).strip()), "total": len(FIELDS),
            "note": "Saved to your own workspace only. Edit any of it later on the Profile page."}

def _clean(step, data):
    out, errs = {}, []
    for f in step["fields"]:
        k, label, kind, req = f[0], f[1], f[2], f[3]
        if k not in data: continue
        v = data.get(k)
        v = "" if v is None else str(v).strip()
        if len(v) > CAP[kind]: errs.append(f"{label}: keep it under {CAP[kind]} characters"); continue
        if kind == "number" and v:
            v2 = v.replace(",", "").replace("£", "").replace("$", "").replace("€", "").replace("%", "").strip()
            try: float(v2)
            except ValueError: errs.append(f"{label}: numbers only, like 1500"); continue
            v = v2
        out[k] = v
    return out, errs

def _sync(u, data):
    """Mirror into the workspace business settings (what older screens read) and the member's long-term memory."""
    user = u["username"]
    try:
        if u.get("role") == "owner" and (tenancy.current() or {}).get("kind") == "client":
            biz = dict(settings.get("business", {}) or {})
            for src, dst in (("business_name", "name"), ("offer", "offer"), ("avatar", "icp"), ("price", "price"), ("goal_90d", "goal"), ("channels", "audience")):
                if data.get(src): biz[dst] = str(data[src])[:600]
            settings.put("business", biz, by=user)
            if data.get("business_name"):
                settings.put("brand", str(data["business_name"])[:120], by=user)
                tenancy.reg_exec("UPDATE tenants SET name=? WHERE id=?", (str(data["business_name"])[:120], tenancy.current()["id"]), write=True)
            if data.get("tone"):
                from . import console
                try: console.set_personality({"speaking_style": str(data["tone"])[:300]}, user)
                except Exception: pass
    except Exception: pass
    try:
        from . import member_memory as mm
        for k, v in data.items():
            if k in MEM_SKIP or not str(v).strip(): continue
            try: mm.save(user, "goal" if k == "goal_90d" else "fact", f"{FIELDS[k][1]}: {v}", source="onboarding", key=f"onboard:{k}")
            except ValueError: pass
    except Exception: pass

@router.get("/api/tenant/onboard")
def get_onboard(u=Depends(R("profile"))): return state(u)

@router.post("/api/tenant/onboard")
def post_onboard(p: dict = Body(...), u=Depends(R("profile"))):
    if _sample(): raise HTTPException(403, "This is the shared sample workspace, so nothing here can be changed. Create your own workspace to save your answers.")
    step = str(p.get("step") or ""); user = u["username"]; mine = _mine(user)
    if step in ("done", "skip"):
        a = answers(user)
        if step == "done" and not (str(a.get("business_name", "")).strip() and str(a.get("offer", "")).strip()):
            raise HTTPException(400, "Add your business name and what you sell first. That's the one thing every feature needs.")
        mine["done"] = time.time(); mine["skipped"] = step == "skip"
        _put_mine(user, mine, user); db.audit(user, "onboard_" + step, f"onboard:{user}", "")
        return state(u)
    if step == "reopen":
        mine.pop("done", None); mine.pop("skipped", None); _put_mine(user, mine, user); return state(u)
    s = next((x for x in STEPS if x["id"] == step), None)
    if not s: raise HTTPException(400, "Unknown step")
    data = p.get("data") or {}
    if not isinstance(data, dict): raise HTTPException(400, "Send the answers as fields")
    clean, errs = _clean(s, data)
    have = answers(user)
    for f in s["fields"]:
        if f[3] and not str(clean.get(f[0], have.get(f[0], ""))).strip(): errs.append(f"{f[1]} is needed")
    if errs: raise HTTPException(400, "; ".join(errs))
    try: workers.put_profile(user, clean, user)
    except ValueError as e: raise HTTPException(400, str(e))
    _sync(u, clean)
    mine.setdefault("steps", {})[step] = time.time(); _put_mine(user, mine, user)
    return state(u)
