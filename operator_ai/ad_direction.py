"""Course-based ad direction shared by Ads and the agent. No model calls or purchases here."""
import hashlib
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
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= n or text[n].isspace():
        return text[:n].rstrip()
    for i in range(n - 1, -1, -1):
        if text[i].isspace() or text[i] in "。？！、，":
            return text[:i + 1].rstrip(" ,:–-")
    return text[:n] if re.search(r"[ぁ-ヿ㐀-鿿]", text[:n]) else ""


def copy_line(value, limit, *, exact=False):
    """Keep member copy legible when a draft still has formatting or proof notes."""
    if not isinstance(value, str):
        return ""
    value = re.sub(r"\[(?:proof\b|testimonial\b|your name\b|insert\b)[^\]]*\]", "", value, flags=re.I)
    value = re.sub(r"(\*\*|__)(.+?)\1", r"\2", value)
    value = re.sub(r"(?<!\w)([_*])([^*_]+)\1(?!\w)", r"\2", value)
    value = re.sub(r"^\s*(?:headline|hook|cta|primary text)\s*:\s*", "", value, flags=re.I)
    if exact and len(re.sub(r"\s+", " ", value).strip()) > limit:
        return ""  # A clipped offer or action can change its meaning.
    return _short(value, limit)


_NO_TYPE = re.compile(
    r"\b(?:(?:no|without|avoid|omit) (?:any |visible |on[- ]?screen |overlaid )?(?:text|words|typography|lettering|copy|headlines?)"
    r"|text[- ]free|clean plate|sin texto|sans texte|ohne text|sem texto|senza testo)\b", re.I
)


def quoted_copy(request):
    """Only quoted, explicitly labelled copy overrides the proposed creative."""
    result = {}
    for key, label in (("headline", "headline|title"), ("sub", "subline|subheading|supporting line"),
                       ("cta", "cta|call to action|button")):
        match = re.search(
            rf"""\b(?:{label})\b\s*(?:(?:is|says?|reads?|of)\s*|[:=]\s*)?(?:"([^"\n]+)"|“([^”\n]+)”|'([^'\n]+)'|‘([^’\n]+)’)""",
            str(request or ""), re.I)
        if match:
            result[key] = next(v.strip() for v in match.groups() if v)
    return result


def text_free(text):
    return bool(_NO_TYPE.search(str(text or "")))


def _image_direction(brief):
    # Explicit art direction takes precedence over the default photographic brief.
    if re.search(r"\b(?:illustrat\w*|vector|watercolou?r|sketch|line art|drawing|painted|ink wash|woodcut)\b", brief, re.I):
        return "illustration", "Use the requested medium. Establish one silhouette, distinct material textures and a clear focal point."
    if re.search(r"\b(?:3d|isometric|claymation|cutaway|exploded view)\b", brief, re.I):
        return "render", "Preserve the requested perspective. Show the parts in spatial order with coherent scale, contact shadows and occlusion."
    if re.search(r"\b(?:collage|diptych|contact sheet|split[- ]screen|side[- ]by[- ]side)\b", brief, re.I):
        return "composition", "Use the requested panel structure. Give each panel a distinct role and consistent visual scale."
    return "photograph", "One full-bleed editorial photograph. Make the evidence legible on a phone. Use real surface texture, intentional negative space and strong directional light."


def facts(user):
    cid = member_context.FOR_CLIENT.get()
    if cid and not member_context.offer_scope.CURRENT.get():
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


def _frame(text, seed, angle):
    """One consistent camera position per job. Respect explicit camera direction."""
    if re.search(r"\b(?:pov|macro|wide shot|overhead|top.down|close.up|handheld|camera|tracking shot|selfie|aerial|drone|flat lay)\b", text, re.I):
        return ""
    if re.search(r"\b(?:app|dashboard|software|screen|crm|interface|saas)\b", text, re.I):
        options = ("Look over the user's shoulder at one state change on their device.",
                   "Frame the interaction straight on. Show the cursor and the immediate response.",
                   "Look across the work surface from device height. Isolate one useful interaction.")
    elif re.search(r"\b(?:dance|boxing|training|exercise|tango|run|yoga|fitness|sport)\b", text, re.I):
        options = ("Use a fixed wide frame with room for the entire movement.",
                   "Work side-on at waist height so the viewer can follow the change in posture.",
                   "Shoot diagonally across the space, showing the starting position and the path of motion.")
    else:
        options = ("Stay at the buyer's eye level. Let the foreground establish scale.",
                   "Frame the decisive detail from just above the work surface, with the surrounding activity falling out of focus.",
                   "Use a three-quarter view and side light to reveal the difference the buyer is looking for.")
    h = hashlib.sha256((text + angle + str(seed)).encode()).digest()
    return options[int.from_bytes(h[:4], "big") % len(options)]


def direct(kind, aspect, brief, direction=None, copy=None, *, seed="", silent=False):
    """The rendering prompt uses selected evidence and original words. It never includes a competitor's copy."""
    d = direction if isinstance(direction, dict) else {}
    cp = copy if isinstance(copy, dict) else {}
    angle = d.get("angle") if isinstance(d.get("angle"), str) else ""
    shot = ANGLES.get(angle, ANGLES["mechanism"])[1]
    hook = copy_line(d.get("hook") or cp.get("headline"), 90, exact=True)
    cta = copy_line(d.get("cta") or cp.get("cta"), 48, exact=True)
    visual = _short(brief, 900)
    medium, staging = ("video", "") if kind == "video" else _image_direction(visual)
    parts = [f"{aspect} direct response {medium} for an in-market buyer.",
             "Brief: " + visual, shot]
    for label, key in (("Single reason", "reason"), ("Opening scene", "scene"), ("Reference structure only", "pattern")):
        if d.get(key): parts.append(f"{label}: {_short(d[key], 165)}.")
    frame = _frame(visual + " " + _short(d.get("scene"),165), seed, angle)
    if frame and medium in ("video", "photograph"):
        parts.append(frame)
    if aspect == "9:16":
        parts.append("Keep essential detail clear of the right edge and lower fifth where feed controls appear.")
    parts.append("Use the environment, materials and light of this particular trade. No generic office, stock imagery, text cards, logos or invented proof.")
    if kind == "video":
        parts.append("Begin mid-action in frame one. Follow one continuous physical demonstration with motivated camera movement, coherent scale and natural motion. Prioritize any explicit shot direction in the brief.")
        if silent:
            parts.append("Silent playback. Make the action understandable without dialogue or text.")
        if hook: parts.append("Visual hook: " + hook)
        if cta:
            parts.append(("End on a visible cue for this next step without on-screen type: " if silent
                          else "Finish on a clean hold with this one short spoken action: ") + cta)
    else:
        parts.append(staging)
        if _NO_TYPE.search(visual) or _NO_TYPE.search(str(d.get("scene") or "")) or d.get("text") is False:
            parts.append("Keep the artwork free of lettering, captions, invented labels and watermarks. Leave quiet space for later editing.")
        elif not (hook or cta):
            parts.append("Use lettering only if the brief supplies exact wording for it. Otherwise keep the artwork free of type.")
        else:
            parts.append("Set only the following exact copy with deliberate hierarchy, high contrast and ample edge margins.")
            if hook: parts.append(f'Headline: "{hook}".')
            if cta: parts.append(f'Small final action: "{cta}".')
    return " ".join(parts)
