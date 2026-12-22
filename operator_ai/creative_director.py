"""Plan before rendering. Retrieval votes on craft decisions and cannot supply sales claims."""
from __future__ import annotations

import re

from . import ad_direction, ad_playbook, brand_kit, creative_brief, market_patterns


def _principles(query):
    try:
        from . import retrieval
        hits, _ = retrieval.retrieve(query,k=4,use_llm=False,dense=False)
        text=" ".join(str(getattr(h["chunk"],"text","")) for h in hits).lower()
    except Exception:
        return []
    rules={"pain":r"\b(pain|problem aware|frustration)\b",
           "mechanism":r"\b(demonstrat\w*|mechanism|walkthrough)\b",
           "objections":r"\b(objection|hesitation|risk reversal)\b",
           "deliverables":r"\b(what.s included|offer stack|deliverables)\b"}
    return [k for k,pattern in rules.items() if re.search(pattern,text)]


def direct(job):
    user=job.get("user") or "-"
    cp=job.get("copy") or {}
    request=job.get("brief","")
    d=job.get("direction") or {}
    try:
        profile=ad_direction.facts({"username":user})
    except Exception:
        profile={}
    try:
        kit=brand_kit.get(user,brand_kit.subject_key(job.get("for_client"))) or {}
    except Exception:
        kit={}
    if job.get("product_brief"):
        profile = job["product_brief"]
        kit = {}  # don't import a different business's audience or visual directions
    medium=job["kind"]
    aspect=job.get("want_aspect") or job["aspect"]
    audience=profile.get("avatar") or profile.get("niche") or kit.get("audience") or cp.get("audience")
    member={"profile":profile}
    why=creative_brief.buying_reasons(member)["reasons"]
    principles=_principles(f"{medium} ad, {str(audience or '')[:100]}, {request[:180]}, buyer awareness, creative angles and CTA")
    angle=d.get("angle")
    if angle not in ad_direction.ANGLES:
        order=principles+["mechanism","pain","objections","deliverables"]
        angle=next((k for k in order if profile.get(k)), "mechanism")
    reason=d.get("reason") or profile.get(angle) or (why[0]["reason"] if why else request[:150])
    hero=d.get("hook") or job.get("hook") or cp.get("headline") or cp.get("hook") or ""
    action=d.get("cta") or job.get("cta") or cp.get("cta") or ""
    asset=job.get("static_plan") or {}
    if asset:
        hero,action=asset["headline"],asset["cta"]
    mechanism=profile.get("mechanism") or cp.get("mechanism") or d.get("scene")
    awareness="product aware" if re.search(r"\b(retarget|warm|returning)\b",request,re.I) else "problem aware"
    stages=["hook","problem","demonstration","offer","action"]
    if awareness=="product aware":
        stages=["hook","demonstration","objection","offer","action"]
    script=[]
    if why and job.get("storyboard"):
        selected=next((v for v in why if any(e.get("source")=="profile:"+angle for e in v["evidence"])),why[0])
        try:
            action_type="book_call" if "book" in str(action).lower() else "learn_more"
            ad=creative_brief.variant(member,selected,awareness=awareness.replace(" ","_"),action=action_type)
            if ad["checks"]["fabrication"]["ok"] and ad["checks"]["compliance"]["ok"]:
                script=re.split(r"(?<=[.!?])\s+",ad["body"].strip())
                if not job.get("requested_copy",{}).get("hook"):
                    hero=ad_direction.copy_line(ad["hook"],48,exact=True) or hero
        except (KeyError,ValueError,TypeError):
            pass
    from .provider_scrub import creative_text
    hero,action=creative_text(hero),creative_text(action)
    check=ad_playbook.copy_check(" ".join(filter(None,[hero,action,str(reason)]))[:2000] or "Scene")
    placement="story" if aspect=="9:16" else "wide" if aspect=="16:9" else "feed"
    shots=job.get("shots") or []
    beats=[{"start":s["start"],"duration":s["planned"],"shot":s["shot"],
            "beat":stages[round(n*(len(stages)-1)/max(1,len(shots)-1))]} for n,s in enumerate(shots)]
    visual=ad_direction.ANGLES[angle][1]
    if mechanism:
        visual += " Demonstrate this step: " + str(mechanism)[:120]
    if audience:
        visual += " Use tools appropriate to " + str(audience)[:110] + "."
    if kit.get("vibe"):
        visual += " Visual direction: "+str(kit["vibe"])[:85]
    if job.get("market_patterns"):
        visual += " " + market_patterns.direction(job["market_patterns"])
    return dict(awareness=awareness,reason=str(reason)[:180],angle=angle,hook=hero,cta=action,mechanism=mechanism,
                offer=profile.get("offer") or cp.get("offer"),demonstration=visual,proof=[],
                script=script,beats=beats,pacing=stages,placement=placement,aspect=aspect,principles=principles,
                type_order=["headline","sub","cta"] if asset else [],copy_score=check["score"])


def stage(job):
    plan=job.get("director") or {}
    index=job.get("segment")
    if not plan:
        return ""
    parts=[plan["demonstration"]]
    if isinstance(index,int) and index<len(plan["beats"]):
        parts.append("Scene emphasis: "+plan["beats"][index]["beat"]+".")
    if job["kind"]=="video":
        parts.append("Open on the action. Keep one voice and finish sentences before the cut.")
    return " ".join(parts)


def prepare(job):
    """Apply the selected strategy to the actual generation order without changing the quote."""
    from . import creative_gate, provider_scrub

    plan=direct(job)
    result={"director":plan}
    shots=job.get("shots") or []
    if not shots or not job.get("storyboard"):
        return result
    board=job["storyboard"]
    profile=plan.get("offer") or ""
    explicit=job.get("requested_copy",{})
    lines=(job.get("copy") or {}).get("vo") or ""
    if lines:
        # Use the same sentence boundaries as plain films, including overlength detection.
        from . import video_long
        reading=video_long.shots({**job,"storyboard":None,"long_form":[x["planned"] for x in shots]})
    else:
        reading=[]
    first=explicit.get("hook") or plan.get("hook")
    last=explicit.get("cta") or plan.get("cta")
    sequence=[]
    for i,raw in enumerate(shots):
        shot=dict(raw)
        line=shot["dialogue"]
        if reading:
            line=reading[i]["dialogue"]
        elif i==0 and first:
            line=first
        elif i==len(shots)-1 and last:
            line=last
        elif profile and plan.get("script"):
            choices=plan["script"]
            line=choices[i-1] if i-1<len(choices) else ""
        elif i and shots[i-1].get("scene")==shot.get("scene"):
            line=""
        if not isinstance(line,str) or len(line.split()) > max(3,int(shot["planned"]*2.6)):
            line=""
        line=provider_scrub.creative_text(line)
        if not creative_gate.safe_ad_lines({"headline":line}):
            line=""
        shot["dialogue"]=line
        if line and board.get("dialogue"):
            shot["prompt"] += " Speak only this line in the same voice, ending before the cut: "+line
        sequence.append(shot)
    result.update(shots=sequence,hook=first,cta=last)
    return result
