"""Replicate a competitor ad for the member's own offer.

Accepts a Meta Ad Library link (facebook.com, m.facebook.com, fb.com, meta.com), a TikTok Creative Center link,
another public ad or landing-page URL, pasted ad copy, or a screenshot the member already attached.
The official Ad Library API is used when its token is set. When it isn't, or when the read is blocked, the tool
returns the parsed id and one next step. It never crashes and never copies a competitor's name, testimonial, or income claim.
Member-facing text never names a model or renderer.
"""
from __future__ import annotations
import re
from urllib.parse import parse_qs, urlparse

from .funnel_engine.providers import member_links

_ASK = re.compile(
    r"\breplicat\w*"
    r"|\b(?:clone|swipe)\b.{0,40}\b(?:ad|ads|creative|creatives)\b"
    r"|\b(?:copy|adapt|recreate|rebuild)\b.{0,40}\b(?:this|that|their|the|a)\s+(?:winning\s+)?(?:ad|ads|creative|creatives)\b"
    r"|\bpaste a (?:meta )?ad library\b",
    re.I)
_GENERATE = re.compile(r"\b(?:generate|render|make)\s+(?:(?:me|a|an|the|this|these|those|both|my|replicated|studio|short|vertical|\d{1,2}:\d{1,2}|\d+\s*[-–]?\s*(?:s|secs?|seconds?))\s+){0,6}(?:it|them|these|ads?|creatives?|images?|videos?|static|reels?|ugc)\b", re.I)
_HOLD = re.compile(r"\b(?:don['’]t|do not|never|not yet|hold|wait|draft only|script only|copy only|just the (?:script|copy)"
                   r"|(?:no|without|before|avoid|not)\s+(?:a\s+)?(?:generat\w*|render\w*|spend\w*|video|image|order|charge\w*)"
                   r"|how (?:to|do|can|would)|can I|what (?:would|does)|how much|for approval)\b", re.I)


def _request(text):
    # Earlier turns, URLs and pasted ad copy supply context, never permission
    # to generate another paid order or change its length.
    first = (text or "").strip().partition("\n")[0]
    cleaned = re.sub(r"https?://\S+|[\"“][^\"”]*[\"”]", "", first, flags=re.I)
    return re.split(r":(?!\d)", cleaned, maxsplit=1)[0]


def _wants_render(text):
    request = _request(text)
    return bool(_GENERATE.search(request) and not _HOLD.search(request))
_VIDEO = re.compile(r"\b(?:video|reel|story|tiktok|ugc|15s|30s)\b", re.I)
_CTA = re.compile(r"\b(?:book|start|get|join|watch|learn|see|try|comment|dm|message|click|apply|claim|download|sign up|register)\b", re.I)
_CLAIM = re.compile(
    r"\$\s?\d|\b\d+\s?%\b|\b\d+\s?k\b|\bguaranteed\b|\btestimonial\b|\bi (?:made|earned|cleared)\b|"
    r"\bper month\b|\bpassive income\b|\bfinancial freedom\b|\bget rich\b",
    re.I)
_QUOTE = re.compile(r"[\"“][^\"”\n]{8,180}[\"”]")
_URL = member_links._URL
NEED = ("Drop a screenshot of the ad, or paste its headline, hook and call to action, "
        "and I'll replicate it for your offer.")
_BANNED = re.compile(
    r"higgsfield|kling|\bsora\b|\bveo\b|seedance|nano\s*banana|\bflux\b|runway|gpt-image|"
    r"openai|anthropic|\bclaude\b|\bxai\b|\bgrok\b|\bhaynes\b",
    re.I)


def _clean_text(text):
    if not isinstance(text, str): return ""
    return text.replace("\x00", "")[:20000]


def _host_path(url):
    try:
        p = urlparse(url)
    except Exception:
        return "", "", {}
    return (p.hostname or "").lower().rstrip("."), p.path or "", parse_qs(p.query or "")


def _library_host(host):
    return host.endswith("facebook.com") or host in ("fb.com", "www.fb.com", "meta.com", "www.meta.com", "m.facebook.com")


def classify_url(url):
    """One link -> {kind, id?, url} or None. Never raises."""
    u = (url or "").strip().rstrip(".,;)")
    if not u or any(ch in u for ch in "\r\n\x00"): return None
    host, path, q = _host_path(u)
    if not host: return None
    if _library_host(host) and path.startswith("/ads/library"):
        ad = (q.get("id") or [""])[0]
        page = (q.get("view_all_page_id") or [""])[0]
        if ad.isdigit() and len(ad) <= 32: return {"kind": "ad", "id": ad, "url": u}
        if page.isdigit() and len(page) <= 32: return {"kind": "page", "id": page, "url": u}
        return {"kind": "library_bare", "url": u}
    if "tiktok.com" in host and re.search(r"creative|topads|/ads", path, re.I):
        return {"kind": "tiktok", "url": u}
    if host.endswith("instagram.com") or host in ("instagr.am", "www.instagr.am"):
        return {"kind": "instagram", "url": u}
    if host.endswith("youtube.com") or host in ("youtu.be", "www.youtu.be", "youtube-nocookie.com", "www.youtube-nocookie.com"):
        return {"kind": "youtube", "url": u}
    if urlparse(u).scheme in ("http", "https"):
        return {"kind": "landing", "url": u}
    return None


def parse(text):
    """Pull every ad input out of a message. Safe on junk, huge strings, and broken URLs."""
    raw = _clean_text(text)
    out = {"ad_ids": [], "page_ids": [], "tiktok": [], "instagram": [], "youtube": [], "landings": [], "ignored": []}
    try:
        found = _URL.findall(raw)
    except Exception:
        found = []
    for raw_u in found[:40]:
        hit = classify_url(raw_u)
        if not hit:
            out["ignored"].append(raw_u[:300]); continue
        k = hit["kind"]
        if k == "ad": out["ad_ids"].append(hit["id"])
        elif k == "page": out["page_ids"].append(hit["id"])
        elif k == "tiktok": out["tiktok"].append(hit["url"])
        elif k == "instagram": out["instagram"].append(hit["url"])
        elif k == "youtube": out["youtube"].append(hit["url"])
        elif k == "landing": out["landings"].append(hit["url"])
        else: out["ignored"].append(hit["url"][:300])
    for key in ("ad_ids", "page_ids", "tiktok", "instagram", "youtube", "landings"):
        out[key] = list(dict.fromkeys(out[key]))
    pasted = _URL.sub(" ", raw)
    pasted = re.sub(r"\[Attached [^\]]+\]", " ", pasted)
    pasted = re.sub(r"\s+", " ", pasted).strip()
    out["pasted"] = pasted if len(pasted.split()) >= 8 else ""
    out["has_image"] = bool(re.search(r"\[Attached image:", raw, re.I))
    return out


def wants(text):
    t = _clean_text(text)
    if not t: return False
    if re.search(r"\b(?:don'?t|do not|never)\s+replicat", t, re.I): return False
    p = parse(t)
    if p["ad_ids"] or p["page_ids"] or p["tiktok"]: return True
    return bool(_ASK.search(t))


def route(text):
    """Chat plan for a replicate ask, or None so a call recording keeps its own tool."""
    if not wants(text): return None
    p = parse(text)
    if not (p["ad_ids"] or p["page_ids"] or p["tiktok"]):
        try:
            from . import link_reader as LR
            url = LR.first_url(text or "")
            if url and LR.is_recording_link(url): return None
        except Exception:
            pass
    return {"action": "tools", "say": "", "calls": [{"tool": "replicate_ad"}]}, "replicate"


def _profile(user):
    prof = {}
    try:
        from . import member_context
        prof = member_context.profile((user or {}).get("username") or "") or {}
    except Exception:
        prof = {}
    def g(*keys, fallback):
        for k in keys:
            v = str(prof.get(k) or "").strip()
            if v: return v[:160]
        return fallback
    return {
        "business": g("business_name", "business", fallback="your business"),
        "offer": g("offer", "offer_name", fallback="your offer"),
        "audience": g("avatar", "niche", "audience", fallback="the people you already help"),
        "result": g("result", "goal_90d", fallback="the result you actually deliver"),
        "tone": g("tone", fallback="direct and plain"),
    }


def _safe(text, spans=()):
    t = str(text or "")
    try:
        from . import provider_scrub, voice_net
        t = provider_scrub.scrub(t, spans)
        t = voice_net.clean(t)
    except Exception:
        pass
    t = _BANNED.sub("the AI", t)
    t = re.sub(r"\bthe AI(?:\s+the AI)+\b", "the AI", t)
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def _no_claim(text):
    t = _CLAIM.sub("", text or "")
    t = _QUOTE.sub("", t)
    return re.sub(r"\s{2,}", " ", t).strip(" -–—,;:")


_BRAND_STOP = {"the", "and", "for", "with", "your", "page", "official", "shop", "store", "from", "this", "that"}


def _brand_tokens(names, keep=()):
    keep_l = " ".join(str(x or "") for x in keep).lower()
    out = []
    for n in names or []:
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9&]{3,}", str(n or "")):
            if tok.lower() in _BRAND_STOP or tok.lower() in keep_l: continue
            out.append(tok)
    return list(dict.fromkeys(out))


def _strip_brand(text, names, keep=()):
    t = text or ""
    for tok in _brand_tokens(names, keep):
        t = re.sub(r"\b" + re.escape(tok) + r"\b", "", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t).strip()


def _signals(blob):
    b = blob or ""
    hook = "direct address"
    if "?" in b[:180]: hook = "a question that names the stuck feeling"
    elif re.search(r"\b(?:stop|don't|dont|quit|enough)\b", b, re.I): hook = "a pattern interrupt"
    elif _CLAIM.search(b): hook = "a concrete number (we will not copy the number)"
    elif _QUOTE.search(b): hook = "a short proof line under the hook"
    elif re.search(r"\byou\b", b, re.I): hook = "a direct 'you' address"
    angle = "the offer, stated plainly"
    if re.search(r"\b(?:stuck|tired|frustrated|sick of|struggling)\b", b, re.I): angle = "the pain of staying where they are"
    elif re.search(r"\b(?:finally|imagine|without|freedom|easier)\b", b, re.I): angle = "the relief on the other side"
    elif re.search(r"\b(?:how|method|system|framework|steps?)\b", b, re.I): angle = "a named way of doing it"
    emotion = "clarity"
    if re.search(r"\b(?:afraid|worry|risk|lose|behind)\b", b, re.I): emotion = "fear of staying stuck"
    elif re.search(r"\b(?:tired|frustrated|annoyed|sick of)\b", b, re.I): emotion = "frustration"
    elif re.search(r"\b(?:finally|imagine|want)\b", b, re.I): emotion = "aspiration"
    visual = "text-led still: hook in the top third, offer in the middle, one line at the bottom"
    if re.search(r"\b(?:video|reel|watch)\b", b, re.I): visual = "vertical video: hook on screen in the first second, then the offer, then one action"
    cta = "a single next step, with no countdown and no fake scarcity"
    m = _CTA.search(b[-400:] or b)
    if m: cta = f"one clear action ('{m.group(0).lower()}'), rewritten for your offer"
    return {"hook": hook, "angle": angle, "emotion": emotion, "visual": visual, "cta": cta,
            "video": bool(_VIDEO.search(b)) or "vertical video" in visual}


def _official(ad_ids, page_ids, lookup=None):
    """Ad records from the official API, or [] when there is no token or the read fails. Never raises."""
    if lookup is not None:
        try: return list(lookup(ad_ids, page_ids) or [])
        except Exception: return []
    try:
        from .funnel_engine.providers import meta_api
        if not meta_api.available()[0]: return []
        recs = []
        for pid in page_ids[:2]:
            try: recs.extend(meta_api.ads_for_page(pid) or [])
            except Exception: continue
        if ad_ids and not recs:
            try:
                from .funnel_engine.providers.meta_api import FIELDS, VERSION, _get, token
                import json
                j = _get(f"https://graph.facebook.com/{VERSION}/ads_archive", {
                    "access_token": token(), "search_terms": "", "ad_archive_id": ad_ids[0],
                    "ad_reached_countries": json.dumps(["GB"]), "ad_type": "ALL", "fields": FIELDS, "limit": 5,
                })
                for a in (j or {}).get("data") or []:
                    recs.append(meta_api._record(a, ["GB"]))
            except Exception:
                return recs
        return recs
    except Exception:
        return []


def _read_page(url, fetch):
    from . import browser_service as B
    try:
        B.guard_url(url)
    except B.BrowseError as e:
        return {"ok": False, "blocked": True, "detail": str(e)}
    if fetch is None:
        return {"ok": False, "blocked": False, "detail": "Paste the headline and the call to action and I'll replicate it from that."}
    try:
        page = fetch(url)
    except B.BrowseError as e:
        return {"ok": False, "blocked": True, "detail": str(e)}
    except Exception:
        return {"ok": False, "blocked": False, "detail": "That page didn't answer. Paste the headline and the call to action and I'll replicate it."}
    if not isinstance(page, dict):
        return {"ok": False, "blocked": False, "detail": "That page didn't answer. Paste the headline and the call to action and I'll replicate it."}
    return {"ok": True, "blocked": False, "page": page}


def _from_record(rec):
    body = getattr(rec, "body", "") or (rec.get("body") if isinstance(rec, dict) else "")
    headline = getattr(rec, "headline", "") or (rec.get("headline") if isinstance(rec, dict) else "")
    advertiser = getattr(rec, "advertiser", "") or (rec.get("advertiser") if isinstance(rec, dict) else "")
    return {"text": f"{headline}\n{body}".strip(), "advertiser": str(advertiser or ""), "video": False, "source": "ad library"}


def _from_page(page):
    meta = page.get("meta") or {}
    title = str(page.get("title") or meta.get("og:title") or "")[:200]
    text = str(page.get("text") or "")[:4000]
    return {"text": f"{title}\n{text}".strip(), "advertiser": str(meta.get("og:site_name") or "")[:80],
            "video": bool(page.get("has_video")) or bool(re.search(r"\bvideo\b", text[:500], re.I)), "source": "landing page"}


def _package(sig, prof, video, seconds=5):
    biz, offer, who, result, tone = prof["business"], prof["offer"], prof["audience"], prof["result"], prof["tone"]
    hooks = [
        _no_claim(f"Still handling this the hard way, {who}?"),
        _no_claim(f"Stop adding another tool. {offer} is built for {who}."),
        _no_claim(f"{biz}: {offer}. For {who} who want {result}."),
    ]
    hooks = [h for h in hooks if h][:3]
    while len(hooks) < 3:
        hooks.append(f"{offer}, for {who}.")
    primary = _no_claim(
        f"{hooks[0]} {biz} built {offer} for {who} who want {result}. See how it works.")
    headline = _no_claim(f"{offer} for {who}")[:80] or offer[:80]
    cta = "See if this fits"
    frames = [
        f"Frame 1. {sig['visual'].capitalize()}. Your words only, in a {tone} tone.",
        "Frame 2. One line naming who it is for. No competitor logo, no stock face presented as a client.",
        f"Frame 3. The offer in one sentence: {offer}.",
        "Frame 4. One action and nothing else. No countdown, no 'only 3 spots'.",
    ]
    script = None
    if video or sig.get("video"):
        opening = max(1, round(seconds * 0.2))
        closing = min(seconds - 1, round(seconds * 0.75))
        script = {
            "length": f"{seconds} seconds",
            "lines": [
                f"0–{opening}s. {hooks[0]}",
                f"{opening}–{closing}s. Show how {offer} works for {who}.",
                f"{closing}–{seconds}s. {cta}. End card with {biz} only.",
            ],
        }
    return {"hooks": hooks, "primary": primary, "headline": headline, "cta": cta, "frames": frames, "script": script}


def _need(parsed, why):
    ids = parsed["ad_ids"][:3] + parsed["page_ids"][:3]
    lead = f"I have the Ad Library id {ids[0]}. " if ids else ""
    if why: lead = why.rstrip() + " "
    return {"status": "need_input", "ad_ids": parsed["ad_ids"], "page_ids": parsed["page_ids"],
            "prompt": (lead + NEED).strip()}


def replicate(text, user=None, *, lookup=None, fetch=None, generate=None, image_start=None, video_start=None, current_request=None):
    """Full replication, or a one-step prompt when the creative itself isn't here yet."""
    parsed = parse(text)
    prof = _profile(user or {})
    spans = [prof["business"], prof["offer"], prof["audience"]]
    bits, names, video = [], [], False
    blocked = None
    if parsed["ad_ids"] or parsed["page_ids"]:
        recs = _official(parsed["ad_ids"], parsed["page_ids"], lookup)
        if recs:
            for rec in recs[:3]:
                item = _from_record(rec)
                if item["text"]:
                    bits.append(item["text"]); names.append(item["advertiser"])
        elif not (parsed["pasted"] or parsed["has_image"] or parsed["landings"] or parsed["tiktok"] or parsed["instagram"] or parsed["youtube"]):
            return _need(parsed, "")
    for url in (parsed["landings"] + parsed["tiktok"] + parsed["instagram"] + parsed["youtube"])[:3]:
        got = _read_page(url, fetch)
        if got.get("blocked"):
            blocked = got["detail"]; continue
        if not got.get("ok"):
            if not bits and not parsed["pasted"] and not parsed["has_image"]:
                return _need(parsed, got.get("detail") or "")
            continue
        item = _from_page(got["page"])
        if item["text"]:
            bits.append(item["text"]); names.append(item["advertiser"]); video = video or item["video"]
    if parsed["pasted"]:
        bits.append(parsed["pasted"])
    if parsed["has_image"] and not bits:
        bits.append("Screenshot of a text-led ad. Hook across the top, offer in the middle, one action at the bottom.")
    if parsed["tiktok"]:
        video = True
    if not bits:
        if blocked and not (parsed["ad_ids"] or parsed["page_ids"]):
            return {"status": "blocked", "prompt": "That link isn't a public page I can open. " + NEED, "ad_ids": [], "page_ids": []}
        return _need(parsed, "")
    blob = "\n".join(bits)[:6000]
    blob = _strip_brand(blob, names, spans)
    sig = _signals(blob)
    if _VIDEO.search(text or ""): video = True
    from . import video_long
    request = text if current_request is None else current_request
    duration = video_long.parse_seconds(_request(request), default=5)
    pack = _package(sig, prof, video, duration)
    for k in ("hooks",):
        pack[k] = [_safe(_strip_brand(_no_claim(h), names, spans), spans) for h in pack[k]]
    pack["primary"] = _safe(_strip_brand(_no_claim(pack["primary"]), names, spans), spans)
    pack["headline"] = _safe(_strip_brand(_no_claim(pack["headline"]), names, spans), spans)
    pack["cta"] = _safe(pack["cta"], spans)
    pack["frames"] = [_safe(f, spans) for f in pack["frames"]]
    if pack["script"]:
        pack["script"]["lines"] = [_safe(_no_claim(x), spans) for x in pack["script"]["lines"]]
    breakdown = {k: _safe(v, spans) if isinstance(v, str) else v for k, v in sig.items()}
    out = {"status": "ok", "breakdown": breakdown, "package": pack, "business": _safe(prof["business"], spans),
           "ad_ids": parsed["ad_ids"], "page_ids": parsed["page_ids"], "video": bool(pack["script"])}
    if generate is None:
        generate = _wants_render(request)
    if generate:
        out["generation"] = queue(pack, user, _request(request), video=bool(pack["script"]), image_start=image_start, video_start=video_start)
    return out


def _default_image(**kw):
    from . import creative_jobs
    return creative_jobs.start(inhouse=True, fallback=True, sync=False, **kw)


def _default_video(**kw):
    from . import creative_jobs, media_providers as M, studio_video as SV
    kw.pop("kind", None)
    tid = creative_jobs._tenant_id()
    from . import media_credits as MC, video_long
    if not tid or not SV.is_paid(tid):
        return {"status": "membership", "message": "Video Ads are included with membership. Your script is ready."}
    blocked = MC.gate(MC.video_credits(video_long.parse_seconds(kw.get("ask"), default=5)))
    if blocked:
        return blocked
    if not M.configured():
        return {"status": "needs_key", "message": "Video Ads aren't switched on for this workspace yet. Your script is saved."}
    return creative_jobs.start(kind="video", pro=True, inhouse=False, fallback=False, sync=False, **kw)


def queue(pack, user, text, *, video=False, image_start=None, video_start=None):
    """Queue a static ad, and a Studio Video Ad only when the member asked and still has quota."""
    image_start = image_start or _default_image
    video_start = video_start or _default_video
    user_name = (user or {}).get("username") or "-"
    copy = {"headline": pack.get("headline") or "", "primary_text": pack.get("primary") or "", "cta": pack.get("cta") or ""}
    brief = (f"Premium ad still for {copy['headline']}. Clean layout, empty space for a headline, no logos, "
             f"no real person's face, no brand marks other than the member's own.")[:800]
    jobs = []
    try:
        job = image_start(kind="image", aspect="1:1", prompt=brief, user=user_name, copy=copy, ask=(text or "")[:240])
        if isinstance(job, dict): jobs.append({"kind": "image", "id": job.get("id"), "status": job.get("status"), "message": job.get("message")})
    except Exception:
        jobs.append({"kind": "image", "status": "error", "message": "The static ad didn't start. Your copy is saved. Try again in a moment."})
    want_video = video and bool(_VIDEO.search(text or "") or re.search(r"\bstudio video\b", text or "", re.I))
    if want_video:
        try:
            script = pack.get("script") or {}
            beats = " ".join(script.get("lines") or [])
            motion = (f"Original vertical film for {copy['headline']}. Start mid-action, show the offer in use, "
                      "and end on a steady shot with room for the call to action. Keep the subject, setting and "
                      "light consistent across cuts. No baked-in type, logos or real people's likenesses. "
                      f"Use these beats as visual direction only. {beats}")[:900]
            job = video_start(kind="video", aspect="9:16", prompt=motion, user=user_name, copy=copy, ask=(text or "")[:240])
            if isinstance(job, dict):
                jobs.append({"kind": "video", "id": job.get("id"), "status": job.get("status"),
                             "message": job.get("message"), "choice": (job.get("choice") if isinstance(job.get("choice"), dict) else None)})
        except Exception:
            jobs.append({"kind": "video", "status": "error", "message": "The Video Ad didn't start. Your script is saved."})
    return {"jobs": jobs}


def say(result):
    """Member-facing markdown. No competitor name, no invented result, no renderer name."""
    if result.get("status") != "ok":
        return _safe(result.get("prompt") or NEED)
    b, p = result["breakdown"], result["package"]
    lines = [
        "**Why this ad works**",
        f"- Hook: {b.get('hook')}",
        f"- Angle: {b.get('angle')}",
        f"- Emotion: {b.get('emotion')}",
        f"- Visual: {b.get('visual')}",
        f"- Call to action: {b.get('cta')}",
        "",
        f"**Your version, for {result.get('business') or 'your business'}**",
        "Same structure. Your offer, your words. None of their name, their quotes, or a result you haven't earned.",
    ]
    for i, h in enumerate(p.get("hooks") or [], 1):
        lines.append(f"{i}. {h}")
    lines += ["", f"Primary text: {p.get('primary')}", f"Headline: {p.get('headline')}", f"Call to action: {p.get('cta')}", "", "**Storyboard**"]
    lines += [f"- {f}" for f in p.get("frames") or []]
    if p.get("script"):
        lines += ["", "**Video script**"]
        lines += [f"- {x}" for x in p["script"].get("lines") or []]
    gen = result.get("generation") or {}
    if gen.get("jobs"):
        lines += ["", "**Creatives**"]
        for j in gen["jobs"]:
            lines.append(f"- {j.get('kind')}: {j.get('message') or j.get('status')}")
    else:
        lines += ["", "Say “generate these” to make the static ad, or request a video with your preferred length."]
    return _safe("\n".join(lines))


def t_replicate_ad(turn, sid, c, user):
    from . import agent
    text = getattr(turn, "user_text", "") or ""
    try:
        if getattr(turn, "tid", None):
            from . import threads
            prev = [m.get("text") or "" for m in (threads.messages(turn.tid) or []) if m.get("role") == "user"]
            earlier = "\n".join(prev[-3:])
            if earlier and text not in earlier: text = earlier + "\n" + text
            elif earlier: text = earlier
    except Exception:
        pass
    turn.step(sid, label="Reading the ad and rewriting it for your offer", status="running", tool="replicate_ad")
    try:
        from . import browser_service as B
        result = replicate(text, user, fetch=B.fetch, current_request=turn.user_text)
    except Exception:
        turn.step(sid, label="Couldn't read that ad", status="blocked", tool="replicate_ad")
        turn.say(NEED)
        return {"tool": "replicate_ad", "status": "error", "final": True}
    turn.step(sid, label="Ad replicated for your offer" if result.get("status") == "ok" else "Need the ad itself",
              status="done" if result.get("status") == "ok" else "blocked", tool="replicate_ad")
    spoken = say(result)
    turn.say(spoken)
    card = {"t": "card", "kind": "ad_replicate", "status": result.get("status"),
            "hooks": (result.get("package") or {}).get("hooks") or [],
            "headline": (result.get("package") or {}).get("headline") or "",
            "cta": (result.get("package") or {}).get("cta") or ""}
    if result.get("generation"): card["jobs"] = result["generation"].get("jobs") or []
    turn.emit(agent.safe_obj(card))
    if result.get("status") == "ok" and not result.get("generation"):
        turn.emit({"t": "suggest", "items": ["Generate these replicated static ads", "Generate a replicated Video Ad"]})
    return {"tool": "replicate_ad", "status": result.get("status"), "final": True}


def register():
    from . import agent
    agent.TOOLS["replicate_ad"] = t_replicate_ad
    agent.LABELS["replicate_ad"] = "Replicate a winning ad"


TOOL_DOC = ("- replicate_ad: replicate one competitor ad for the member's own offer. Use when they paste a Meta Ad Library link, "
            "a TikTok Creative Center link, an ad or landing-page URL, a screenshot, or the ad's text, or when they say "
            "'replicate a winning ad'. Adapts the structure only. Never copies their brand, testimonials, or income claims. args: none")
