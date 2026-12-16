"""Course-based ad direction shared by Ads and the agent. No model calls or purchases here."""
import re

from . import ad_research, member_context

# Each route has a different reason to act and a different way of demonstrating it.
ANGLES = {
    "pain": ("Recognise the problem", "Open on the exact obstacle visible in the buyer's setup. Isolate its cause in close detail."),
    "mechanism": ("Show the method", "Show the distinguishing step mid-action. Frame the tool and material close enough to understand how it works."),
    "objections": ("Answer a hesitation", "Stage a practical test of the objection in the buyer's real environment. Show the deciding detail."),
    "deliverables": ("Show what’s included", "Lay out the actual contents in order of use. Give the most useful item visual priority."),
    "result": ("Show the goal", "Open on the task the buyer wants to perform. Make the technique visible in context without claiming a result."),
}


def _short(value, n):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:n]


def facts(user):
    cid = member_context.FOR_CLIENT.get()
    if cid:
        client = member_context._client(user, cid)
        profile = {k: v for k, v in client["facts"].items() if k not in client["unverified"]}
    else:
        profile = member_context.profile(user)
    return {k: _short(profile.get(k), 160) for k in (
        "offer", "avatar", "niche", "messaging", "brand_style", "tone", "funnel", *ANGLES)}


def plan(user, market="", country="GB"):
    p = facts(user)
    angles = [{"id": key, "label": label, "reason": p[key], "shot": shot}
              for key, (label, shot) in ANGLES.items() if p[key]]
    result = {"angles": angles, "market": p["niche"] or p["avatar"], "references": [], "sources": []}
    if market:
        # Send only the requested market category out for research. Client names and notes stay local.
        data = ad_research.research(_short(market, 80), country=country, budget_s=65, buyer=True)
    else:
        data = ad_research.latest() or {}
        if not result["market"] or data.get("niche", "").casefold() != result["market"].casefold():
            return result
    result["sources"] = [{"source": x["source"], "status": x["status"]} for x in data.get("sources", [])]
    for ad in data.get("winners", [])[:3]:
        st = ad.get("structure") or {}
        result["references"].append({"title": ad.get("advertiser") or "Ad Library", "url": ad.get("url"),
                                     "pattern": _short(" · ".join(str(st.get(k) or "") for k in ("hook_type", "angle", "format")), 130)})
    for page in data.get("pages", [])[:2]:
        if page.get("title") and (page.get("cta") or page.get("headline")):
            result["references"].append({"title": _short(page["title"], 90), "url": page.get("url"),
                                         "pattern": "Landing page · " + ("direct action" if page.get("cta") else "headline first")})
    for ad in data.get("tiktok", [])[:2]:
        result["references"].append({"title": "TikTok Creative Center", "url": ad_research.TIKTOK_URL.format(country=data.get("country", country)),
                                     "pattern": _short(ad.get("industry") or ad.get("objective") or "Top ad", 90)})
    return result


def direct(kind, aspect, brief, direction=None, copy=None):
    """The rendering prompt uses selected evidence and original words. It never includes a competitor's copy."""
    d, cp = direction or {}, copy or {}
    angle = d.get("angle") if isinstance(d.get("angle"), str) else ""
    shot = ANGLES.get(angle, ANGLES["mechanism"])[1]
    hook = _short(d.get("hook") or cp.get("headline"), 90)
    cta = _short(d.get("cta") or cp.get("cta"), 48)
    parts = [f"{aspect} direct response {'video' if kind == 'video' else 'photograph'} for an in-market buyer.",
             "Brief: " + _short(brief, 900), shot]
    for label, key in (("Single reason", "reason"), ("Opening scene", "scene"), ("Reference structure only", "pattern")):
        if d.get(key): parts.append(f"{label}: {_short(d[key], 165)}.")
    parts.append("Use the environment, materials and light of this particular trade. No generic office, stock imagery, text cards, logos or invented proof.")
    if kind == "video":
        parts.append("Begin mid-action in frame one. Follow one continuous physical demonstration with motivated camera movement, coherent scale and natural location sound. Keep the lower fifth clear for captions.")
        if hook: parts.append("Visual hook: " + hook)
        if cta: parts.append("Finish on a clean hold with this one short spoken action: " + cta)
    else:
        parts.append("One full-bleed editorial photograph. Make the evidence legible on a phone. Use real surface texture, intentional negative space and strong directional light.")
        if hook or cta:
            parts.append("Set only the following exact copy with deliberate hierarchy, high contrast and ample edge margins.")
            if hook: parts.append(f'Headline: "{hook}".')
            if cta: parts.append(f'Small final action: "{cta}".')
        else:
            parts.append("Use the brief's one strongest concrete detail for a short headline and one true next step.")
    return " ".join(parts)
