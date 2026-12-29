"""Chat tools for research-first ads (w3). ad_research: show what's winning (evidence cards) + adapted concepts.
research_ads: research -> fresh copy in the winners' structure -> claims guard -> render (in-house / Higgsfield) -> launch on one-tap approval."""
from . import plurals as _pl
import re, time, traceback
from . import member_context   # P9 #13: the one member-context contract
from . import agent, ad_research as AR

RESEARCH = re.compile(r"\b(?:research|find|show|look(?:ing)? at|spy on|study|analy[sz]e|check|pull)\b.{0,40}\b(?:winning|top|best|competitors?(?:'|’)?s?|successful|proven|working|long[- ]running)\b.{0,25}\bads?\b"
                      r"|\bwhat\s+(?:ads?|creatives?|hooks?)\s+(?:are|is)\s+(?:working|winning)\b|\bwhat(?:'s|’s| is| are)?\s+(?:ads\s+)?(?:working|winning)\b.{0,30}\b(?:ads?|niche|market|industry|space)\b"
                      r"|\b(?:meta|facebook) ad library\b|\bad library\b|\btiktok (?:creative center|top ads)\b|\bresearch[- ]first ads?\b"
                      r"|\bads?\b.{0,40}\b(?:based on|modell?ed on|like|from|copying the structure of)\b.{0,30}\b(?:what(?:'s|’s| is) (?:working|winning)|winners|winning ads|competitors?|top ads|my (?:market|niche))\b", re.I)
MAKE = re.compile(r"\b(?:make|create|build|generate|write|produce|design|run|launch)\b", re.I)
NOT_ASK = re.compile(r"\b(?:don'?t|do not|never|without)\s+(?:research|make|run|launch)\b", re.I)

def fast(text, tid, user):
    from . import question_gate as advice_gate
    # Requests to identify actual ads running in a market name the asset
    # itself. Questions about using the library or writing hooks are advice.
    lookup = re.match(r"(?i)^\s*(?:what|which) ads are (?:running|working|performing) (?:for|in)\s+\S+", text or "")
    if not lookup and advice_gate.conceptual(text): return None
    try:
        from . import ad_replicate as _rp
        hit = _rp.route(text)
        if hit: return hit
    except Exception:
        pass
    t = (text or "").strip()
    if not t or "[Attached " in t or len(t) > 600 or NOT_ASK.search(t): return None
    if not RESEARCH.search(t): return None
    mk = re.sub(r"\b(?:before|until|then)\s+(?:we|you|i|they|anyone)\b.*$", "", t, flags=re.I)   # "research ... before we write anything" is research only
    tool = "research_ads" if MAKE.search(mk) and re.search(r"\b(?:ads?|creatives?)\b", t, re.I) and user.get("role") in ("owner", "coach") else "ad_research"
    return {"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast"

def _niche_offer(user, text):
    try: prof = member_context.profile(user["username"]) or {}
    except Exception: prof = {}
    niche = str(prof.get("niche") or prof.get("avatar") or prof.get("audience") or "").strip()
    m = re.search(r"\b(?:for|in|among)\s+(?:the\s+|my\s+)?([a-z][\w '&-]{2,40}?)(?:\s+(?:niche|market|space|industry))?(?:[?.!,;:]|\s+(?:and|then|on|in the|uk|us|before|after|so|that|to|with|who|which|because|first|please|right now|now)\b|$)", text or "", re.I)
    if m and not re.search(r"^(?:my|me|this|it|ads?|meta|facebook|tiktok|what)\b", m.group(1), re.I): niche = m.group(1).strip()
    offer = str(prof.get("offer") or prof.get("offer_name") or "").strip()
    country = "US" if re.search(r"\b(?:us|usa|united states|america)\b", text or "", re.I) else "GB"
    return niche or "business coach", offer or "your offer", country, prof

def _pub(w):
    st = w.get("structure") or {}
    return {"source": "Meta Ad Library", "url": w.get("url"), "library_id": w.get("library_id"), "advertiser": w.get("advertiser"),
            "started": w.get("started"), "days": w.get("days"), "multi_versions": w.get("multi_versions"), "domain": w.get("domain"),
            "hook": st.get("hook", "")[:170], "hook_type": st.get("hook_type"), "angle": st.get("angle"), "format": st.get("format"),
            "length": st.get("length"), "offer": st.get("offer"), "cta": st.get("cta"), "visual_style": st.get("visual_style"),
            "longevity": st.get("longevity"), "why": w.get("why") or [], "score": w.get("score"),
            "borrow": f"The {st.get('hook_type')} hook, the {st.get('angle')} angle, a {str(st.get('length', '')).split(' (')[0]} body and a '{st.get('cta') or 'soft'}' CTA. Not their words, brand, people or visuals."}

def _card(res, concepts=None, principles=None):
    return agent.safe_obj({"t": "card", "kind": "ad_research", "niche": res.get("niche"), "keyword": res.get("keyword"), "country": res.get("country"),
            "when": res.get("when"), "cached": bool(res.get("cached")), "label": res.get("label"), "sources": res.get("sources") or [],
            "winners": [_pub(w) for w in res.get("winners") or []], "tiktok": res.get("tiktok") or [], "pages": [{k: p.get(k) for k in ("url", "title", "headline", "offer", "cta", "shot", "has_video", "has_form")} for p in res.get("pages") or []],
            "patterns": res.get("patterns") or {}, "shot": res.get("shot"), "principles": principles or [],
            "concepts": [c for c in (concepts or []) if not c.get("blocked")], "blocked": [c for c in (concepts or []) if c.get("blocked")]})

def _run_research(turn, sid, user):
    niche, offer, country, prof = _niche_offer(user, turn.user_text)
    def step(label, status="running", detail=""): turn.step(sid, label=label, status=status, detail=str(detail)[:200])
    import os as _os   # launch II AD-02: name the sources that will really be read; Ad Library auto-read is off unless switched on
    _adlib = _os.environ.get("OPERATOR_ADLIB_WEB_SCRAPE", "0").strip() == "1"
    step(f"Researching winning ads for '{niche}' before writing anything", "running",
         "Meta Ad Library, TikTok Creative Center, competitor landing pages (public, read-only)" if _adlib else
         "TikTok Creative Center and competitor landing pages (public, read-only). Meta Ad Library auto-read is off (Meta's terms): paste Ad Library links to use them")
    fresh = bool(re.search(r"\b(?:fresh|again|re-?run|latest|new research)\b", turn.user_text or "", re.I))
    res = AR.research(niche, offer, country, step=step, use_cache=not fresh, buyer=agent.client())
    pr = AR.principles(user)
    ctx = ""
    try:
        from . import mbang; ctx = mbang._context(user["username"])
    except Exception: pass
    concepts = AR.adapt(res, offer, niche, ctx, n=3, principles_=pr)
    ok = [s for s in res["sources"] if s["status"] == "ok"]
    step(f"Found {len(res['winners'])} long-running ads" + (f" and {len(res['tiktok'])} TikTok top ads" if res.get("tiktok") else "") + f" ({len(ok)}/{len(res['sources'])} sources answered)",
         "done" if res["winners"] or res.get("tiktok") else "blocked", "; ".join(f"{s['source']}: {s['status']}" for s in res["sources"]))
    return res, concepts, pr, niche, offer

def _summary(res, concepts):
    p = res.get("patterns") or {}
    if not res.get("winners"):
        why = "; ".join(f"{s['source']} {s['status']}" for s in res["sources"]) or "no sources answered"
        return (f"I couldn't find long-running public ads for '{res['niche']}' ({why}), so these concepts are built from the ad principles instead of market evidence. "
                "Try a broader market word (e.g. 'business coach'), or say 'research winning ads again' later.")
    ht = ", ".join(f"{k} ({n})" for k, n in p.get("hook_types", [])); fm = ", ".join(f"{k} ({n})" for k, n in p.get("formats", []))
    md = p.get("median_days")
    return (f"Public ads for '{res['keyword']}' mainly use {ht} hooks and {fm} formats" + (f". The typical example has been running {md} days" if md else "") +
            f". Ad age alone cannot establish sales performance. I wrote {_pl.n(len([c for c in concepts if not c.get('blocked')]), 'fresh concept')} in those structures for your offer: same shape, none of their words, brand or claims. Each card links the ad it learned from.")

def t_ad_research(turn, sid, c, user):
    try: res, concepts, pr, niche, offer = _run_research(turn, sid, user)
    except Exception as e:
        traceback.print_exc(); turn.step(sid, label="Ad research failed", status="blocked", detail=str(e)[:160])
        turn.say("The ad research didn't finish this time (a source failed). Nothing was sent or launched; try again in a minute."); return {"tool": "ad_research", "status": "error", "final": True}
    turn.emit(_card(res, concepts, pr))
    turn.say(_summary(res, concepts))
    turn.emit({"t": "suggest", "items": ["Make these ads and queue the launch", "Research winning ads again (fresh)"]})
    return {"tool": "ad_research", "status": "ok", "winners": len(res["winners"]), "concepts": len(concepts), "final": True}

def t_research_ads(turn, sid, c, user):
    from . import agent_meta, creative_jobs
    if not agent_meta._guard(turn, sid, user, "Making and launching ads"): return {"tool": "research_ads", "status": "not_allowed", "final": True}
    try: res, concepts, pr, niche, offer = _run_research(turn, sid, user)
    except Exception as e:
        traceback.print_exc(); turn.step(sid, label="Ad research failed", status="blocked", detail=str(e)[:160])
        turn.say("The ad research didn't finish, so I haven't written or launched anything. Try again in a minute."); return {"tool": "research_ads", "status": "error", "final": True}
    turn.emit(_card(res, concepts, pr))
    good = [x for x in concepts if not x.get("blocked")][:3]
    if not good:
        turn.say("Every concept failed the claims or originality check, so I stopped before making anything. Nothing was rendered or launched."); return {"tool": "research_ads", "status": "blocked", "final": True}
    turn.step(sid, label=f"Claims guard + originality check passed on {_pl.n(len(good), 'concept')}", status="done", detail="No income/results claims, testimonials, guarantees, scarcity or competitor wording")
    jobs = []
    # One generated execution per request. Other concepts stay editable until explicitly selected.
    from .api_mbang import _pro_on
    member = agent.client()
    pro = member and _pro_on()
    video = bool(re.search(r"\b(?:video|reel|footage)\b", turn.user_text, re.I))
    kind = "video" if video else "image"
    cp = next((x for x in good if x.get("kind") == kind), good[0])
    if member and not pro and not (creative_jobs._video_on() if video else creative_jobs.M.xai_image_on()):
        turn.say("The concepts are ready for review. Generation is unavailable in this workspace. No render or launch started.")
        return {"tool": "research_ads", "status": "not_available", "final": True}
    aspect = "9:16" if video else "1:1"
    copy = cp["copy"]
    from .ad_direction import facts
    saved = facts(user)
    if member_context.FOR_CLIENT.get() and not (saved["offer"] and (saved["avatar"] or saved["niche"])):
        turn.say("Confirm the offer and audience in My clients before rendering this ad. The research remains available.")
        return {"tool": "research_ads", "status": "needs_brief", "final": True}
    if offer == "your offer" or (not cp.get("ai") and not any(saved[x] for x in ("mechanism", "messaging", "pain", "deliverables"))):
        turn.say("The research is ready. Before rendering, save the offer and one detail we can show, such as the method or what buyers receive.")
        return {"tool": "research_ads", "status": "needs_brief", "final": True}
    from . import usage
    credits = agent._render_credits()
    need = round(credits + usage.answer_cap(), 2) if credits else 0
    if need and not usage.turn_reserve_or_extend(need, "render")[0]:
        turn.say(f"The concepts are ready. The render needs up to {need:g} credits. No render started.")
        return {"tool": "research_ads", "status": "no_credits", "final": True}
    reason = saved.get(cp.get("angle")) or saved["mechanism"] or copy.get("sub")
    direction = {"angle": cp.get("angle"), "reason": reason, "scene": cp.get("scene") or saved["messaging"] or saved["mechanism"],
                 "pattern": ", ".join(cp.get("borrowed", [])[:2])}
    brief = f"{niche}. Offer: {offer}. Visual direction: {saved['brand_style']}. Voice: {saved['tone']}."
    j = creative_jobs.start(kind, aspect, brief, user=user["username"], copy=copy, fallback=False,
                            ask=copy["headline"], inhouse=member and not pro, pro=pro, ai=True, direction=direction,
                            turn={"mid": getattr(turn, "mid", None), "credits": need} if need else None)
    if not j or not j.get("id") or j.get("status") not in (*agent.LIVE_JOB, "done"):
        turn.say((j or {}).get("message") or "The concepts are ready. No file was generated or launched.")
        return {"tool": "research_ads", "status": (j or {}).get("status") or "unavailable", "final": True}
    card = {"t": "card", "kind": "creative", "job": j, "headline": agent.safe(copy["headline"]),
            "angle": agent.safe(", ".join(cp["borrowed"][:2])), "spec": "AI video" if video else "AI image",
            "credits": agent._render_credits() if member else creative_jobs.C.HIGGSFIELD_QUALITY[kind]["credits"]}
    turn.emit(card); jobs.append((j["id"], card, cp))
    turn.step(sid, label="Rendering one concept from the research", status="running", detail=card["spec"])
    t0 = time.time()
    st = []
    while time.time() - t0 < 150:
        st = [(creative_jobs.get(jid) or {}).get("status") for jid, _, _ in jobs]
        if all(s not in agent.LIVE_JOB for s in st): break
        time.sleep(3)
    for jid, card, _ in jobs: turn.emit({**card, "job": creative_jobs.get(jid)})
    if not st or any(s != "done" for s in st):
        live = any(s in agent.LIVE_JOB for s in st)
        turn.say("The file is still rendering. No launch was prepared." if live else "Generation stopped. No launch was prepared.")
        return {"tool": "research_ads", "status": "rendering" if live else "failed", "final": True}
    crs = agent_meta.creative_inputs(turn.tid, user, job_ids=[jid for jid, _, _ in jobs], limit=3)
    by = {jid: cp for jid, _, cp in jobs}
    for x in crs:
        cp = by.get(x.get("job"))
        if cp and cp["copy"].get("primary_text"): x["text"] = agent.safe(cp["copy"]["primary_text"])[:1200]
    if not crs:
        turn.step(sid, label="The generated file is unavailable for launch", status="blocked")
        turn.say("The render finished but I couldn't prepare its file for approval. Nothing was launched.")
        return {"tool": "research_ads", "status": "missing_file", "final": True}
    turn.say(_summary(res, concepts))
    return agent_meta._propose_launch(turn, sid, user, turn.user_text, crs)

def brief_context(max_age=7 * 24 * 3600):
    """A short 'what's winning' block for any ad brief, from the latest research (never blocks on the network)."""
    r = AR.latest(max_age)
    if not r or not r.get("winners"): return ""
    p = r.get("patterns") or {}
    return ("WHAT'S WINNING IN THIS MARKET (public Ad Library research; borrow the structure, never the words): hooks " +
            ", ".join(k for k, _ in p.get("hook_types", [])) + "; angles " + ", ".join(k for k, _ in p.get("angles", [])) +
            "; formats " + ", ".join(k for k, _ in p.get("formats", [])) + "; offers " + ", ".join(k for k, _ in p.get("offers", [])) + ".")

TOOL_DOC = """- ad_research: research what ads are winning in the user's niche (Meta Ad Library public page, TikTok Creative Center public preview, competitor landing pages), shown as cited evidence cards, plus fresh concepts in the winners' structure. Use for "research winning ads in my niche", "what ads are working for business coaches". args: none
- research_ads: research winning ads first, then write fresh ads in their structure, claims-check, render them and put the launch on one-tap approval. Use for "make ads based on what's working in my niche". args: none
- replicate_ad: replicate one competitor ad for the member's own offer from an Ad Library link, a creative-center link, a landing page, a screenshot, or pasted ad text. Same structure, their own brand. args: none"""

def _wrap_brief():
    orig = agent._creative_brief
    if getattr(orig, "_w3", False): return
    def wrapped(kind, req, user, *, attachment=None):
        # The latest workspace research has no binding to this upload,
        # client or store brief. Preserve the writer's keyword-only contract.
        if attachment is not None:
            return orig(kind, req, user, attachment=attachment)
        from . import offer_scope
        if member_context.FOR_CLIENT.get() or offer_scope.CURRENT.get() or offer_scope.STORE.search(req or ""):
            return orig(kind, req, user)
        ctx = ""
        try: ctx = brief_context()
        except Exception: ctx = ""
        return orig(kind, f"{req}\n\n{ctx}" if ctx else req, user)
    wrapped._w3 = True; agent._creative_brief = wrapped

def register():
    agent.TOOLS.update({"ad_research": t_ad_research, "research_ads": t_research_ads})
    agent.LABELS.update({"ad_research": "Ad research", "research_ads": "Research-first ads"})
    try:
        from . import ad_replicate as _rp
        _rp.register()
    except Exception:
        pass
    _wrap_brief()

register()
