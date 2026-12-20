"""Chat tools for the video ad pipeline: 'cut this into ads' on an attached video, and 'launch the A/B hook test' (Meta, one-tap
approval, practice account unless the owner connected Meta and switched live on). See video_ads.py for the editing itself."""
import re, time
from . import member_context   # P9 #13: the one member-context contract
from . import agent, uploads, video_ads as VA

VIDEO_INTENT = re.compile(r"\b(?:ugc|ads?|hooks?|cut|cuts|edit|edits|variants?|versions?|reels?|clips?|shorts?|tiktoks?|crops?|captions?|thumbnails?|a/?b)\b", re.I)
LAUNCH = re.compile(r"(?:\b(?:launch|run|start|set up|build|queue|test)\b.{0,40}\b(?:hook test|a/?b(?: hook)? test|hooks? against each other|video (?:ads|variants|cuts))\b)"
                    r"|(?:\ba/?b test (?:the |these |my )?(?:hooks|video))|(?:\b(?:launch|run)\b.{0,20}\b(?:these|the) (?:cuts|variants)\b)", re.I)

SCRIPT = re.compile(r"\b(?:script|shot ?list|what (?:should|do) i (?:film|record|shoot|say)|filming tips|help me (?:film|record))\b.{0,60}\b(?:film|filming|record|recording|shoot|shooting|camera|on camera)\b"
                    r"|\b(?:film|record|shoot)\w*\b.{0,40}\b(?:script|shot ?list)\b|\bwhat (?:should|do) i (?:film|record|shoot)\b|\bshot ?list\b", re.I)
TIKTOK = re.compile(r"\btik ?toks?\b", re.I)
TT_GO = re.compile(r"\b(?:launch|run|start|test|queue|upload|put|post|push|send|try)\b", re.I)

def _video_att(turn, user):
    """The video attached to this message, else the most recent video attached earlier in this chat."""
    from . import db
    import json
    for a in getattr(turn, "atts", None) or []:
        if (a.get("ext") or "").lower() in VA.VIDEO_EXT: return a
    # A new file or explicit link must never be silently replaced with old footage.
    from . import footage_import
    if getattr(turn, "atts", None) or footage_import.find_link(getattr(turn, "raw_text", "") or ""):
        return None
    try: rows = db.q("SELECT meta FROM messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 20", (turn.tid,))
    except Exception: rows = []
    for m in rows:
        for a in (json.loads(m["meta"] or "{}").get("attachments") or []):
            if (a.get("ext") or "").lower() in VA.VIDEO_EXT and uploads.load(user["username"], a.get("id", "")): return a
    return None

def wants_cut(turn):
    atts = getattr(turn, "atts", None) or []
    if any((a.get("ext") or "").lower() in VA.VIDEO_EXT for a in atts): return bool(VIDEO_INTENT.search(turn.raw_text or ""))
    # a GIF or other non-video sent with a clear "cut this into ads": answer straight (it isn't a video) instead of a planner guess
    img = [a for a in atts if a.get("kind") == "image" or (a.get("ext") or "").lower() in ("gif", "png", "jpg", "jpeg", "webp", "heic")]
    return bool(img) and bool(re.search(r"\bcut\b.{0,30}\b(?:ads?|reels?|variants?|hooks?|clips?)\b", turn.raw_text or "", re.I))

def fast(text, tid, user):
    """Text-only route: 'launch the A/B hook test' once a video package exists in this chat."""
    t = text or ""
    if "[Attached " in t or len(t) > 400: return None
    from . import footage_import as FI   # Phase 1B: a Drive / Dropbox / Vimeo / Loom / .mp4 link + "cut this into ads"; a filming script
    if FI.find_link(t) and VIDEO_INTENT.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "video_ads"}]}, "fast"
    if SCRIPT.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "video_script"}]}, "fast"
    tt = TIKTOK.search(t) and TT_GO.search(t) and re.search(r"\b(?:hooks?|variants?|cuts?|these|video|them|a/?b)\b", t, re.I)
    if not (LAUNCH.search(t) or tt): return None
    try:
        if not VA.latest(user["username"], tid): return None
    except Exception: return None
    return {"action": "tools", "say": "", "calls": [{"tool": "video_ads_tiktok" if TIKTOK.search(t) else "video_ads_launch"}]}, "fast"

def _profile(user):
    try: return member_context.profile(user["username"]) or {}
    except Exception: return {}

def _from_link(turn, sid, user):
    """Phase 1B: no file attached but a video link in the message: download it into the member's own uploads first."""
    from . import footage_import as FI
    url = FI.find_link(turn.raw_text or turn.user_text or "")
    if not url: return None, None
    turn.step(sid, label="Downloading your video", status="running", detail=f"From {FI.kind(url).title()}")
    try: rec = FI.fetch(user["username"], url)
    except FI.ImportError_ as e:
        turn.step(sid, label="Couldn't download that link", status="blocked", detail=e.msg[:160]); turn.say(e.msg)
        return None, {"tool": "video_ads", "status": "link_failed", "final": True}
    return {**rec, "owner": user["username"]}, None

def t_video_script(turn, sid, c, user):
    """Phase 1B: a script, shot list and filming tips for the member's angle; then they upload and I edit it."""
    from . import footage_ads as FA
    t = (turn.user_text or "").lower()
    angle = next((a for a in FA.ANGLES if a in t), "story" if "story" in t else "steps" if re.search(r"\bsteps?\b|how to", t) else "mistake")
    s = FA.filming_script(_profile(user), angle)
    turn.step(sid, label="Filming script ready", status="done", detail=s["title"])
    turn.emit({"t": "card", "kind": "filming_script", "script": s, "angles": list(FA.ANGLES)})
    turn.say(f"Here's a script for \"{s['title']}\", with a shot list and filming tips. Say it in your own words; anything in [brackets] is yours to fill. "
             "When you've filmed it, attach the video here (or paste a Drive, Dropbox, Vimeo or Loom link) and say 'cut this into ads'.")
    turn.emit({"t": "suggest", "items": ["Give me a script for a story angle", "Give me a script for 3 steps", "Give me a script for a myth angle"]})
    return {"tool": "video_script", "status": "done", "angle": angle, "final": True}

def t_video_ads(turn, sid, c, user):
    from . import footage_ads as _FA
    if not _FA.renders_enabled():   # launch FINAL A-1: no analysis, no hold, no render while renders are off on this server
        turn.say(_FA.RENDERS_OFF_MSG); return {"status": "renders_off", "charged": 0}
    clips = {}
    for file in getattr(turn, "atts", None) or []:
        if (file.get("ext") or "").lower() in VA.VIDEO_EXT and file.get("id"):
            clips.setdefault(file["id"], file)
    if len(clips) > 1:
        # One independent quote per clip. A stale or unusable file can't spend
        # credits, discard a usable cut, or authorise a render for its neighbours.
        results = []
        for index, file in enumerate(clips.values(), 1):
            if getattr(turn, "halt", False):
                raise agent.Stopped()
            turn.say(f"\n\nClip {index} of {len(clips)} · {file.get('name') or 'Video'}\n")
            results.append(_prepare_clip(turn, f"{sid}-clip-{index}", file, user, batch=True))
        ready = sum(r.get("status") == "awaiting_confirm" for r in results)
        status = "awaiting_confirm" if ready == len(results) else "partial" if ready else "failed"
        turn.step(sid, label=f"{ready} of {len(results)} clips ready for review",
                  status="done" if ready else "blocked")
        if ready:
            turn.say("\n\nEach clip has its own edit options and price. Approve only the cuts you want. Nothing has been rendered or launched.")
        return {"tool": "video_ads", "status": status, "clips": results,
                "credits": sum(r.get("credits") or 0 for r in results), "final": True}
    att = _video_att(turn, user)
    if not att:
        att, stop = _from_link(turn, sid, user)
        if stop: return stop
    if not att:
        other = [a for a in (getattr(turn, "atts", None) or []) if (a.get("ext") or "").lower() not in VA.VIDEO_EXT]
        turn.step(sid, label="No video attached", status="blocked")
        if other:
            x = other[0]; ext = (x.get("ext") or "file").upper()
            turn.say(f"{x.get('name') or 'That file'} is a{'n' if ext[:1] in 'AEIOU' else ''} {ext}, not a video I can cut (I need an MP4 or MOV with sound, up to 1 GB). "
                     "Export the original as MP4 from your phone or editor, attach it and say 'cut this into ads'.")
            return {"tool": "video_ads", "status": "wrong_format", "final": True}
        turn.say("Attach the raw video (MP4 or MOV, up to 1 GB) and say 'cut this into ads'. I'll find the strongest hooks and edit the variants.")
        return {"tool": "video_ads", "status": "no_video", "final": True}
    return _prepare_clip(turn, sid, att, user)


def _prepare_clip(turn, sid, att, user, batch=False):
    path = uploads.file_path(user["username"], att["id"])
    if not path:
        turn.step(sid, label="That video has expired", status="blocked"); turn.say("That video isn't on file any more. Attach it again.")
        return {"tool": "video_ads", "status": "expired", "final": True}
    pkg = VA.create(user["username"], att, path, thread_id=turn.tid, demo=bool(re.search(r"(?<![a-z])(?:demo|test)(?![a-z])", att.get("name") or "", re.I)))
    if att.get("owner") == user["username"]:
        pkg["chat_media"] = True
    turn.step(sid, label=f"Reading {att.get('name') or 'the video'}", status="running", detail="Transcribing with word timings, then looking for hook moments")
    try: pkg = VA.analyse(pkg, _profile(user), words_cache=path.with_suffix(".words.json"))
    except VA.VideoError as e:
        turn.step(sid, label="Couldn't cut this one", status="blocked", detail=e.msg[:160])
        turn.emit({"t": "card", "kind": "video_ads", "pkg": VA.public(VA.get(user["username"], pkg["id"]))})
        turn.say(f"{e.msg} {e.fix}".strip())
        return {"tool": "video_ads", "status": "failed", "kind": e.kind, "final": True}
    hooks = pkg["hooks"]
    turn.step(sid, label=f"Found {len(hooks)} hook moment{'s' if len(hooks) != 1 else ''}", status="done",
              detail=f"{pkg['words']} words · {pkg['speech_secs']:.0f}s of usable {'speech' if pkg['kind'] == 'speech' else 'footage'} · {len(pkg['variants'])} variants to edit")
    from . import footage_ads as FA   # Phase 1B: show the cost and the finishing options first; nothing renders until Go ahead
    from . import cost_confirm
    try:
        pkg = FA.await_confirm(user["username"], pkg)
    except cost_confirm.PriceUnavailable:
        message = "I couldn't check the price of this edit. Nothing was charged. Please try again shortly."
        pkg.update(status="failed", stage="Waiting for a price", error=message)
        VA._save(pkg)
        turn.step(sid, label="Editing price unavailable", status="blocked")
        turn.say(message)
        return {"tool": "video_ads", "status": "price_unavailable", "final": True}
    q = pkg["quote"]
    turn.emit({"t": "card", "kind": "video_ads", "pkg": VA.public(pkg)})
    lines = [f"{h['n']}. " + (f"“{h['text'][:90]}” " if h.get("text") else "") +
             f"({h['s']:.1f}s) {h['reason']}" for h in hooks]
    warn = (" " + " ".join(pkg["warnings"])) if pkg["warnings"] else ""
    cost = (f"That's {q['ads']} ads at {q['per_ad']:,.0f} credits each, about {q['credits']:,.0f} credits. " if q["charged"] else "Editing is included in this workspace. ")
    result = {"tool": "video_ads", "status": "awaiting_confirm", "pkg": pkg["id"], "hooks": len(hooks),
              "variants": len(pkg["variants"]), "credits": q["credits"], "final": True}
    if pkg["kind"] in ("silent", "music", "pauses"):
        turn.say("\n".join(lines) + f"\n{len(pkg['variants'])} cuts available. " + cost + warn +
                 " Review the framing and opening line before you approve an edit.")
        return result
    if batch:
        turn.say("\n".join(lines) + f"\n{len(pkg['variants'])} edit options. " + cost + warn)
        return result
    turn.say(f"I found {len(hooks)} hook{'s' if len(hooks) != 1 else ''} worth testing:\n" + "\n".join(lines) +
             f"\n\nI can edit {len(pkg['variants'])} ads from it (hook first, fillers and dead air cut, your words as captions, 9:16 plus 1:1 and 4:5 for the top hook, "
             f"and the lengths your footage supports), with an intro, end card and music around your footage. {cost}"
             f"Check the options in the card and tap Go ahead.{warn} Your voice and face stay exactly as filmed, and nothing is uploaded anywhere until you approve a launch.")
    return result

def t_video_ads_launch(turn, sid, c, user):
    from . import agent_meta as AM
    if not AM._guard(turn, sid, user, "Launching ads"): return {"tool": "video_ads_launch", "status": "not_allowed", "final": True}
    pkg = VA.latest(user["username"], turn.tid)
    if not pkg:
        turn.step(sid, label="No video ads in this chat yet", status="blocked"); turn.say("Attach a video and say 'cut this into ads' first.")
        return {"tool": "video_ads_launch", "status": "no_package", "final": True}
    text = turn.user_text or ""
    aspect = "1:1" if re.search(r"\b(?:1:1|square)\b", text, re.I) else "4:5" if re.search(r"\b(?:4:5|feed)\b", text, re.I) else "9:16"
    crs = VA.launch_creatives(pkg, aspect)
    if len(crs) < 2 and aspect != "9:16": aspect, crs = "9:16", VA.launch_creatives(pkg, "9:16")
    busy = pkg["status"] in ("analysing", "rendering")
    if pkg["status"] == "awaiting_confirm":   # Phase 1B: nothing is edited until the member taps Go ahead in the card
        turn.step(sid, label="Waiting for your go-ahead", status="blocked"); turn.say("The ads aren't edited yet. Check the options in the video card and tap Go ahead first.")
        return {"tool": "video_ads_launch", "status": "not_ready", "final": True}
    if not crs or (busy and len(crs) < 2):      # an A/B test needs 2+ finished cuts; don't launch one while the rest are still editing
        turn.step(sid, label="Variants still editing" if busy else "No finished variants", status="blocked")
        turn.say("The variants are still being edited. Ask again when the card shows them ready." if busy else (pkg.get("error") or "None of the cuts rendered.") + " " + (pkg.get("fix") or ""))
        return {"tool": "video_ads_launch", "status": "not_ready", "final": True}
    ma = AM._ma(); prof = _profile(user)
    spec = ma.build_spec(user, text, crs, prof)
    biz = (prof.get("business_name") or "My business")[:40]
    spec["name"] = f"Hook test · {biz} · {time.strftime('%d %b %Y')}"
    # Package 57: launch_creatives holds headline/text/CTA fixed to the control, so the hook really is the only change; if copy differs the set is
    # labelled multivariate. Separate auction ad sets are an observational comparison either way (no randomised assignment without Meta's split test).
    kept = {c.get("job") for c in spec["creatives"]}; arms = [c for c in crs if c.get("job") in kept]
    label = VA.comparison_label(arms)
    spec["comparison"] = label
    spec["structure"] = ("Hook test: one ad set per hook, same audience and budget on each (CBO off); headline, text and button held fixed to the control, so the opening line is the "
                         "only change. Observational comparison across separate auction ad sets, not a randomised split test." if label == "single_factor:hook" else
                         "Multivariate creative comparison: one ad set per cut, same audience and budget on each (CBO off); hook AND copy differ per ad, so no single factor is isolated. "
                         "Observational comparison, not a randomised split test.")
    summ = ma.summary(spec)
    from . import experiments as EX
    try:
        xp = EX.hook_test_plan(pkg, arms, member=user["username"], tenant=VA._tenant_id() or "owner", account=ma.status().get("ad_account_id") or spec["mode"],
                               max_spend=summ["max_total"], currency=spec["currency"], days=spec["days"])
        spec["experiment"] = EX.summary(xp)
    except EX.PlanError as e: spec["experiment"] = {"status": "invalid", "errors": e.errors}
    if spec["problems"]:
        turn.step(sid, label="Hook test needs a fix first", status="blocked", detail=spec["problems"][0][:160])
        pub = {"id": None, "kind": "launch", "status": "draft", "mode": spec["mode"], "spec": {**spec, "creatives": [{k: v for k, v in x.items() if k not in ("path", "thumb")} for x in spec["creatives"]]}, "summary": summ, "progress": []}
        turn.emit({"t": "card", "kind": "meta_preview", "action": pub, "problems": spec["problems"], "can_approve": False, "status": ma.status()})
        turn.say("Before I can queue the hook test: " + " ".join(spec["problems"]))
        return {"tool": "video_ads_launch", "status": "needs_fix", "problems": spec["problems"], "final": True}
    pub = ma.propose("launch", spec, summ, user, turn.tid)
    n = summ["adsets"]
    turn.step(sid, label=f"Hook test ready: {n} hooks, {summ['per_adset_txt']} each, most it can spend {summ['max_total_txt']}", status="done",
              detail=f"{aspect} cuts · one ad set per hook · ends {summ['end_txt']}")
    turn.emit({"t": "card", "kind": "meta_preview", "action": pub, "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    dropped = len(crs) - n
    extra = f" I kept {n} of the {len(crs)} hooks so each ad set gets at least {summ['per_adset_txt']}; raise the budget to test them all." if dropped > 0 else ""
    who = "Tap Approve" if ma.can_approve(user) else "The workspace owner needs to tap Approve (it's also in the approval queue)"
    what = ("same headline, text and button on every ad, so the opening line is the only change" if label == "single_factor:hook"
            else "each ad with its own copy, so this compares whole creatives (hook and copy together), not one factor")
    turn.say(f"Here's the A/B hook test: {n} ad set{"" if n == 1 else "s"}, one per hook, same audience, {what}, {summ['per_adset_txt']} each ({summ['daily_txt']} total) until {summ['end_txt']}, "
             f"so the most it can spend is {summ['max_total_txt']}.{extra} Separate ad sets compete in the same auction, so I'll read the result as a comparison, not proof of cause. "
             f"{who} and I'll upload the {aspect} videos and thumbnails to the ad account's library, "
             f"build the campaign paused, check it, then switch it on. Nothing has been uploaded or spent yet. {AM._mode_line(ma)}")
    return {"tool": "video_ads_launch", "status": "awaiting_approval", "action": pub["id"], "summary": summ, "final": True}

def t_video_ads_tiktok(turn, sid, c, user):
    """The same A/B hook test on TikTok through the executor hub: one ad group per hook, always behind the owner's tap (practice unless TikTok is connected + live)."""
    from . import agent_meta as AM, agent_exec as X, exec_hub as hub, meta_ads
    if not AM._guard(turn, sid, user, "Launching TikTok ads"): return {"tool": "video_ads_tiktok", "status": "not_allowed", "final": True}
    pkg = VA.latest(user["username"], turn.tid)
    if not pkg:
        turn.step(sid, label="No video ads in this chat yet", status="blocked"); turn.say("Attach a video and say 'cut this into ads' first.")
        return {"tool": "video_ads_tiktok", "status": "no_package", "final": True}
    crs = [x for x in VA.launch_creatives(pkg, "9:16") if x.get("job")]
    vs = {v["key"]: v for v in pkg["variants"]}
    if len(crs) < 2:
        if pkg["status"] == "awaiting_confirm":   # Phase 1B: nothing is edited until the member taps Go ahead in the card
            turn.step(sid, label="Waiting for your go-ahead", status="blocked"); turn.say("The ads aren't edited yet. Check the options in the video card and tap Go ahead first.")
            return {"tool": "video_ads_tiktok", "status": "not_ready", "final": True}
        busy = pkg["status"] in ("analysing", "rendering")
        turn.step(sid, label="Variants still editing" if busy else "Not enough finished 9:16 cuts", status="blocked")
        turn.say("The variants are still being edited. Ask again when the card shows them ready." if busy else "A hook test needs at least two finished 9:16 cuts.")
        return {"tool": "video_ads_tiktok", "status": "not_ready", "final": True}
    hub.load_areas(); r = meta_ads.parse_request(turn.user_text or ""); prof = _profile(user)
    link = next(iter(re.findall(r"https://\S+", turn.user_text or "")), "") or prof.get("website") or ""
    if hub.mode("tiktok_ads") == "practice": link = link or "https://example.com/your-landing-page"
    ads = []
    for x in crs[:5]:
        v = vs[x["job"].split(":", 1)[1]]
        txt = re.sub(r"[#{}]", "", x["text"]).strip()
        if len(txt) > 100: txt = txt[:100].rsplit(" ", 1)[0].rstrip(",;:") + "."
        ads.append({"hook": x["hook"], "file": v["file"], "thumb": v["thumb"], "duration": v["duration"], "ad_text": txt, "headline": x["headline"]})
    biz = (prof.get("business_name") or "My business")[:40]
    payload = {"name": f"Hook test · {biz} · {time.strftime('%d %b %Y')} · TikTok", "user": user["username"], "pkg": pkg["id"], "ads": ads,
               "per_adgroup": max(20, (r.get("daily") or 0) / max(1, len(ads))), "days": r.get("days") or 7, "countries": r.get("countries") or ["GB"],
               "landing_url": link, "display_name": biz, "comparison": VA.comparison_label(crs),   # ad_text/headline come fixed from launch_creatives (single factor: the hook)
               "causal_label": "observational comparison (separate ad groups, no randomised split)"}
    from .areas import tiktok_ads as TT
    from . import oauth_connect
    errs = TT.validate_hook_test(payload)
    if not link: errs.insert(0, "Which page should the ads send people to? Reply with the https:// link "
                                "(for example: test the hooks on TikTok to https://yoursite.com/offer).")
    if hub.mode("tiktok_ads") == "live" and not (oauth_connect.public_base(None) or "").startswith("https://"):
        errs.append("TikTok downloads each video from a public https link, and this workspace has no public address yet "
                    "(publish it on its https address, or upload the MP4s in TikTok Ads Manager yourself).")
    if errs:
        turn.step(sid, label="TikTok hook test needs a fix first", status="blocked", detail=errs[0][:160]); X.connect_card(turn, "tiktok_ads", user)
        turn.say("Before I can queue the TikTok hook test: " + " ".join(errs)); return {"tool": "video_ads_tiktok", "status": "needs_fix", "final": True}
    a = X.propose_and_report(turn, sid, user, "tiktok_ads", "hook_test", payload, "TikTok hook test")
    if hub.mode("tiktok_ads") == "live" and a["status"] == "awaiting":
        turn.say("TikTok fetches each video from a link, so when you approve I'll hand it a private link to each cut that expires in 3 hours.")
    return {"tool": "video_ads_tiktok", "status": a["status"], "action": a["id"], "final": True}

GATED = {"video_ads_launch", "video_ads_tiktok"}   # queues behind the one-tap approval card, so the blanket "I don't send" reply must not swallow it

TOOL_DOC = """- video_ads: cut the attached raw video into ad variants (hooks, crops, captions, lengths, thumbnails, copy). Use when a video is attached with "cut this into ads", "make reels from this", or with a Google Drive / Dropbox / Vimeo / Loom / .mp4 link in the message. Shows the cost and options first; nothing renders until the member taps Go ahead. args: none
- video_script: a script, shot list and filming tips for the member to film themselves ("what should I film", "give me a script to record", "shot list"). args: none
- video_ads_tiktok: the same A/B hook test on TikTok (one ad group per hook) behind one-tap approval. "test the hooks on TikTok". args: none
- video_ads_launch: queue an A/B hook test of this chat's video variants on Meta behind one-tap approval. "launch the A/B hook test". args: none"""

def register():
    agent.TOOLS.update({"video_ads": t_video_ads, "video_ads_launch": t_video_ads_launch, "video_ads_tiktok": t_video_ads_tiktok, "video_script": t_video_script})
    agent.LABELS.update({"video_ads": "Video ads", "video_ads_launch": "Hook test", "video_ads_tiktok": "TikTok hook test", "video_script": "Filming script"})

register()
