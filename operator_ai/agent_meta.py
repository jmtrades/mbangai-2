"""Agent tools that run Meta ads end to end (31 Oct): connect, launch (with a one-tap spend approval), monitor, pause losers,
scale winners by at most 20% a day, the daily optimisation check and its schedule, and 'make me ads and run them'.
All Graph work is in meta_ads/meta_graph. Without a connected, switched-on live account everything runs on the labelled
PRACTICE Meta account (simulated, no real money). Nothing spends without the owner's approval unless the owner set a standing cap."""
from . import plurals as _pl
import re, time, json, subprocess, traceback
from . import member_context   # P9 #13: the one member-context contract
from . import agent, cta_dest, db

NOT_ASK = re.compile(r"^\s*(?:how (?:do|to|can|should|would)|should i|what(?:'s| is| are)? (?:the )?(?:best|a good)|why|when should|is it worth|explain)\b", re.I)
OTHER_CHANNEL = re.compile(r"\b(?:email|e-mail|outreach|dm|dms|webinar|sms|cold|newsletter|linkedin|tiktok|google ads?|youtube ads?)\b", re.I)
ADS = r"(?:meta |facebook |fb |instagram |ig )?(?:ads?|creatives?|campaigns?|ad sets?)"
MAKE_RUN = re.compile(r"\b(?:make|create|generate|build|design|do)\b[^.?!\n]{0,50}\b(?:ads?|creatives?)\b[^.?!\n]{0,60}\b(?:run|launch|publish|go live|put (?:them|it) live|live on (?:meta|facebook|instagram)|spend)\b", re.I)
LAUNCH = re.compile(r"\b(?:launch|run|publish|start|activate|go live with|push live|put live|turn on)\b[^.?!\n]{0,25}\b(?:these|those|this|the|my|them|it|new|an?)?\s*" + ADS + r"\b|"
                    r"\b(?:launch|run|publish|start)\s+(?:them|it|these|those)\b|\b(?:launch|run)\b[^.?!\n]{0,30}\b(?:on|in) (?:meta|facebook|instagram)\b|"
                    r"\brun (?:this|a|the|my|it)\b[^.?!\n]{0,20}\bat\s*[£$€]\s?\d", re.I)
PERF = re.compile(r"\bhow (?:are|is|'re|'s)\s+(?:my|the|our)\s+" + ADS + r"\b|\b(?:ads?|campaign|ad set)s? (?:performance|results|stats|numbers|report)\b|"
                  r"\b(?:show|check|see)\s+(?:me\s+)?(?:my|the|our)\s+(?:live\s+)?(?:meta |facebook )?(?:ads?|campaigns?)(?:\s+(?:performance|results|stats))?\s*[?.!]?\s*$|"
                  r"\bstatus of (?:my|the) (?:meta )?(?:launch|campaign|ads?)\b", re.I)
PAUSE = re.compile(r"\b(?:pause|kill|turn off|switch off|stop)\b[^.?!\n]{0,30}\b(?:losers?|losing|worst|underperform\w*|bad ones|ads?|ad sets?|campaigns?|everything)\b", re.I)
PAUSE_ALL = re.compile(r"\b(?:pause|stop|turn off|kill)\b[^.?!\n]{0,15}\b(?:everything|all(?: (?:my|the))? (?:ads?|campaigns?|ad sets?)|(?:my|the) (?:whole )?campaigns?)\b", re.I)
SCALE = re.compile(r"\bscale\b[^.?!\n]{0,30}\b(?:winners?|winning|best|ads?|ad sets?|campaigns?|it|up)\b|\b(?:increase|raise|boost|bump)\b[^.?!\n]{0,25}\b(?:ad )?(?:budget|spend)\b", re.I)
DAILY = re.compile(r"^\s*(?:please\s+)?(?:run|do)\b[^.?!\n]{0,10}\b(?:my\s+|the\s+)?daily (?:meta )?ads? (?:check|optimi[sz]ation)|\boptimi[sz]e my (?:meta |facebook )?ads\b(?![^.?!\n]{0,30}\b(?:every|daily)\b)", re.I)
SCHED = re.compile(r"\b(?:every (?:day|morning)|daily|each day)\b[^.?!\n]{0,40}\b(?:check|optimi[sz]e|review|watch|manage)\b[^.?!\n]{0,20}\bads?\b|"
                   r"\b(?:check|optimi[sz]e|watch|manage|review)\b[^.?!\n]{0,25}\bads?\b[^.?!\n]{0,25}\b(?:every (?:day|morning)|daily|each day)\b|"
                   r"\b(?:schedule|set up|turn on)\b[^.?!\n]{0,10}\b(?:a |the )?daily (?:meta )?(?:ads? )?(?:check|optimi[sz]ation)\b", re.I)
CONNECT = re.compile(r"\bconnect\b[^.?!\n]{0,20}\b(?:meta|facebook|fb|instagram|ad account)\b|\b(?:meta|facebook) (?:ads )?(?:connection|login|setup|settings|account)\b(?![^.?!\n]{0,20}\b(?:doing|performing)\b)", re.I)
BUDGET = re.compile(r"\b(?:set|change|lower|reduce|cut|drop|decrease|raise|increase|up|bump|move|put)\b[^.?!\n]{0,40}\bbudgets?\b[^.?!\n]{0,40}\bto\s*[£$€]?\s?\d|"
                    r"\bbudgets?\b[^.?!\n]{0,30}\bto\s*[£$€]\s?\d", re.I)
RESUME = re.compile(r"\bturn\b[^.?!\n]{1,30}\bback on\b|\b(?:resume|unpause|un-pause|restart|turn (?:back )?on|switch (?:back )?on|reactivate|re-?enable)\b[^.?!\n]{0,30}\b(?:ads?|ad sets?|campaigns?|test \d+|it|them)\b", re.I)
CAP = re.compile(r"\b(?:auto[- ]?(?:optimi[sz]\w*|pilot)|standing|spend|budget) cap\b|\bauto[- ]?optimi[sz]\w*\b[^.?!\n]{0,30}\b(?:under|below|up to|off|on)\b", re.I)

_QUOTED_COPY = re.compile(r"'[^'\n]{3,}'|\u2018[^\u2019\n]{3,}\u2019|\u201c[^\u201d\n]{3,}\u201d|\"[^\"\n]{3,}\"")
# "Helping coaches scale with ads", "my headline is Scale your agency with ads": copy, or about somebody else's business
_SCALE_COPY = re.compile(r"\b(?:headline|tagline|slogan|bio|caption|hook|subject line)\b|\b(?:help(?:s|ing|ed)?|for)\s+(?:[\w'-]+\s+){0,4}?scale\b|\bscale\s+(?:your|their|his|her)\b", re.I)
_REVIEW_VERB = re.compile(r"\b(?:rate|review|critique|score|rewrite|feedback on|grade|improve)\b[^.?!\n]{0,30}\b(?:hook|headline|ad|ads|copy|vsl|script|funnel|opening|email)\b", re.I)
def fast(text, tid, user):
    t = (text or "").strip()
    if not t or "[Attached " in t or len(t) > 600: return None
    from . import ask_shape   # v6 P1-7: a bio, a headline or an email that says "scale with ads" is copy, never a change to their live ads
    if ask_shape.review_paste(t) or (ask_shape.written(t) and not SCHED.search(t)): return None
    if user.get("role") not in ("owner", "coach"): return None
    def go(tool, **kw): return {"action": "tools", "say": "", "calls": [{"tool": tool, **kw}]}, "fast"
    if CAP.search(t): return go("meta_cap")
    if CONNECT.search(t) and not PERF.search(t): return go("meta_connect")
    if DAILY.search(t): return go("meta_daily")
    if SCHED.search(t): return go("meta_schedule")
    if OTHER_CHANNEL.search(t) and not re.search(r"\b(?:meta|facebook|instagram)\b", t, re.I): return None
    if MAKE_RUN.search(t) and not NOT_ASK.search(t): return go("meta_make_run")
    from . import ads_thread as _AT   # audit 596 item 8: "set up a £5/day Meta ads test for X" makes the creative in this chat, then the launch card
    if _AT.is_setup(t) and not NOT_ASK.search(t): return go("meta_launch" if _thread_jobs(tid) else "meta_make_run")
    if BUDGET.search(t) and not NOT_ASK.search(t) and not OTHER_CHANNEL.search(t): return go("meta_budget")   # t945
    if RESUME.search(t) and not NOT_ASK.search(t) and re.search(r"\b(?:ads?|ad sets?|campaigns?|test \d+|meta|facebook|instagram)\b", t, re.I): return go("meta_resume")
    _tq = _QUOTED_COPY.sub(" ", t)   # t919u: "Rate this hook: 'Stop wasting money on ads'" is a review of quoted copy, not "pause my ads"
    if PAUSE.search(_tq) and not NOT_ASK.search(t) and not _REVIEW_VERB.search(_tq): return go("meta_pause")
    if SCALE.search(_tq) and not NOT_ASK.search(t) and not _REVIEW_VERB.search(_tq) and not _SCALE_COPY.search(_tq) and re.search(r"\b(?:winners?|winning|ads?|ad sets?|campaigns?|budget|spend|it)\b", t, re.I): return go("meta_scale")
    if PERF.search(t): return go("meta_perf")
    if LAUNCH.search(t) and not NOT_ASK.search(t):
        # A bare "launch them" / "run them" is an ad launch. "publish it" is the page in this chat unless the chat is already about ads.
        if not re.search(r"\b" + ADS + r"\b|\b(?:meta|facebook|instagram)\b", t, re.I):
            if len(t.split()) > 8: return None
            bare_ads = re.search(r"\b(?:launch|run)\s+(?:them|it|these|those)\b", t, re.I)
            if not bare_ads and not _ads_thread(tid): return None   # t984u: "publish it" under a landing-page card is not a Meta launch
        return go("meta_launch")
    return None

def _ads_thread(tid):
    """True when this chat is about ads: it made ad creatives or showed a Meta launch / ad card."""
    if not tid: return False
    if _thread_jobs(tid): return True
    try: rows = db.q("SELECT meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 12", (tid,))
    except Exception: return False
    return any('"meta_preview"' in (r["meta"] or "") or '"tool": "meta_' in (r["meta"] or "") for r in rows)

def _ma():
    from . import meta_ads; meta_ads.init(); return meta_ads

def _st(ma):
    s = ma.status(); return {k: v for k, v in s.items()}

def _who(user): return user.get("username") or "owner"

def _guard(turn, sid, user, what):
    if user.get("role") not in ("owner", "coach"):
        turn.step(sid, label=f"{what} is for the workspace owner", status="blocked")
        turn.say("Running ads touches the workspace's Meta account and money, so it's for the owner (and coaches can prepare it).")
        return False
    return True

def _mode_line(ma):
    s = ma.status()
    if s["mode"] == "practice":
        why = "Meta isn't connected yet" if not s["connected"] else ("live is switched off" if not s["live_enabled"] else "; ".join(s["live_blockers"][:2]) or "setup isn't finished")
        return f"This runs on the PRACTICE Meta account (simulated, no real money), because {why}. Say 'connect Meta' to run it for real."
    return f"This runs on your live Meta ad account {s.get('ad_account_name') or s.get('ad_account_id')}."

# ---------------- creatives for a launch ----------------
def _thread_jobs(tid):
    ids, seen = [], set()
    try: rows = db.q("SELECT meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 40", (tid,))
    except Exception: rows = []
    for r in rows:
        try: evs = json.loads(r["meta"] or "{}").get("events") or []
        except Exception: continue
        for e in reversed(evs):
            j = (e.get("job") or {}) if e.get("kind") == "creative" else {}
            if j.get("id") and j["id"] not in seen: seen.add(j["id"]); ids.append((j["id"], e.get("headline") or "", e.get("angle") or ""))
    return ids

def _recent_jobs(user, hours=24):
    from . import creative_jobs
    try: raw = creative_jobs._view()   # read-only cached parse
    except Exception: return []
    xs = [j for j in raw.values() if j.get("user") == user.get("username") and j.get("status") == "done" and time.time() - j.get("created", 0) < hours * 3600]
    return [(j["id"], "", "") for j in sorted(xs, key=lambda j: -j.get("created", 0))[:4]]

def _thumb(path):
    out = path.with_name(path.stem + "_thumb.jpg")
    if out.exists(): return out
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(path), "-frames:v", "1", "-q:v", "3", str(out)], timeout=40, check=True)
        return out if out.exists() else None
    except Exception: return None

def creative_inputs(tid, user, job_ids=None, limit=4):
    """Finished ad creatives -> launch inputs. Thread creatives first (newest), then the user's finished jobs from the last day."""
    from . import creative_jobs, creatives
    ma = _ma(); out = []
    cands = [(j, "", "") for j in job_ids] if job_ids else (_thread_jobs(tid) or _recent_jobs(user))
    for jid, head, angle in cands:
        j = creative_jobs.get(jid)
        if not j or j.get("status") != "done" or not j.get("file"): continue
        f = j["file"]
        for v in j.get("variants") or []:
            if j["kind"] == "image" and v.get("aspect") in ("1:1", "4:5") and v.get("file"): f = v["file"]; break
        p = creatives.path(f) or creatives.path(j["file"])
        if not p: continue
        cp = j.get("copy") or {}
        head = cp.get("headline") or head or ""
        text = "\n\n".join(x for x in [cp.get("sub") or angle, (" · ".join(cp.get("bullets") or [])[:200] if cp.get("bullets") else ""), cp.get("cta") or ""] if x)
        thumb = _thumb(p) if j["kind"] == "video" else None
        if j["kind"] == "video" and not thumb: continue
        out.append({"kind": j["kind"], "path": str(p), "thumb": str(thumb) if thumb else None, "headline": head, "text": text or head,
                    "cta": ma.cta_type(f"{cp.get('cta') or ''} {head}"), "preview_url": f"/api/assistant/creatives/{f}", "job": jid})
        if len(out) >= limit: break
    return out

# ---------------- tools ----------------
def t_meta_connect(turn, sid, c, user):
    ma = _ma(); s = ma.status()
    turn.step(sid, label="Meta connection", status="done", detail=("Live: " + (s.get("ad_account_name") or s.get("ad_account_id") or "")) if s["mode"] == "live" else s["practice_label"])
    turn.emit({"t": "card", "kind": "meta_connect", "status": s, "can_edit": user.get("role") == "owner"})
    if not s["oauth_ready"]:
        turn.say("Meta Ads connection isn't available yet — please contact support.")
    elif not s["connected"]: turn.say("Tap 'Continue with Facebook' to connect, then pick the ad account, Page and pixel. Live spend stays off until you switch it on.")
    else: turn.say("Connected. Pick the ad account, Page and pixel on the card. Live spend stays off until you switch it on, and every launch still asks you first.")
    return {"tool": "meta_connect", "final": True}

def _propose_launch(turn, sid, user, text, crs):
    ma = _ma()
    try: prof = member_context.profile(user["username"]) or {}
    except Exception: prof = {}
    from . import ads_thread as _AT   # audit 596 item 8: the budget typed earlier in this chat is carried (never the £20 default)
    text = _AT.launch_text(turn.tid, text)
    spec = ma.build_spec(user, text, crs, prof); summ = ma.summary(spec)
    if spec["problems"]:
        turn.step(sid, label="Launch plan needs a fix first", status="blocked", detail=spec["problems"][0][:160])
        pub = {"id": None, "kind": "launch", "status": "draft", "mode": spec["mode"], "spec": {**spec, "creatives": [{k: v for k, v in x.items() if k not in ("path", "thumb")} for x in spec["creatives"]]}, "summary": summ, "progress": []}
        turn.emit({"t": "card", "kind": "meta_preview", "action": pub, "problems": spec["problems"], "can_approve": False, "status": ma.status()})
        if not spec["creatives"]:
            # R11 (real-model review of b789e869): no finished creative is not the end of the job. Offer the next step and arm it, so
            # "yes" makes the ads and brings the launch back on one approval card (nothing is launched or spent by making them).
            others = [p for p in spec["problems"] if not p.startswith("No finished ad creative")]
            turn.say("There's no finished ad creative yet, so there is nothing to launch and nothing was spent. Next step: I can make the ads for you now "
                     "from your offer, then bring the launch back here on one approval card. Shall I make them? Say yes, or 'make me ads and run them'."
                     + ((" Also needed before launch: " + " ".join(others)) if others else "") + _send_note(text))
            turn.emit({"t": "offer_build", "say": "On it. Making the ads now; the launch comes back here for your approval.",
                       "calls": [{"tool": "meta_make_run", "prompt": text}]})
        else:
            turn.say("Before I can launch: " + " ".join(spec["problems"]) + _send_note(text))
        sug = ["Make me ads and run them"] if not spec["creatives"] else []
        if any("link" in p for p in spec["problems"]): sug.append("Run them to https://")
        turn.emit({"t": "suggest", "items": sug + ["Connect Meta"]})
        return {"tool": "meta_launch", "status": "needs_fix", "problems": spec["problems"], "final": True}
    pub, _same = _AT.card_for(ma, turn.tid, spec, summ, user)   # same launch still waiting: that card again; anything changed: old card cancelled, a NEW one
    turn.step(sid, label=f"Launch plan ready: {summ['daily_txt']}, {summ['days']} days, most it can spend {summ['max_total_txt']}", status="done",
              detail=f"{_pl.n(summ['adsets'], 'ad set')}, one ad each · ends {summ['end_txt']}")
    turn.emit({"t": "card", "kind": "meta_preview", "action": pub, "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    who = "Tap Approve" if ma.can_approve(user) else "The workspace owner needs to tap Approve (it's also in the approval queue)"
    turn.say(f"Here's the launch: {summ['adsets']} ad set{'s' if summ['adsets'] != 1 else ''} at {summ['per_adset_txt']} each, {summ['daily_txt']} in total, "
             + (f"starting {summ['start_txt']}, " if summ.get("start_txt") else "") +
             f"ending {summ['end_txt']}, so the most it can ever spend is {summ['max_total_txt']}. {who} and I'll upload the creatives, build the campaign paused, "
             f"check it, then switch it on. Nothing has been created or spent yet. {_mode_line(ma)}" + ("" if spec.get("link") else cta_dest.ASK_PAGE) + _same + _send_note(text))
    return {"tool": "meta_launch", "status": "awaiting_approval", "action": pub["id"], "summary": summ, "final": True}

def t_meta_launch(turn, sid, c, user):
    if not _guard(turn, sid, user, "Launching ads"): return {"tool": "meta_launch", "status": "not_allowed", "final": True}
    turn.step(sid, label="Collecting your finished ad creatives", status="running")
    from . import ads_thread as _AT   # audit 596 item 8: this chat's own creatives, waiting while they render
    crs, early = _AT.launch_creatives(turn, sid, user)
    if early: return early
    return _propose_launch(turn, sid, user, turn.user_text, crs)

def t_meta_make_run(turn, sid, c, user):
    """'Make me ads and run them': generate creatives, wait for them, then put a launch on one-tap approval."""
    if not _guard(turn, sid, user, "Launching ads"): return {"tool": "meta_make_run", "status": "not_allowed", "final": True}
    from . import creative_jobs
    text = str(c.get("prompt") or "") or turn.user_text or ""   # R11: an accepted "shall I make them?" carries the original ask, not the word "yes"
    kind = "video" if re.search(r"\bvideos?\b", text, re.I) else "image"
    n = 1 if kind == "video" or not re.search(r"\b(?:ads|creatives|a few|some|two|2|three|3|couple)\b", text, re.I) else 2
    brief = re.split(r"\b(?:and|then)\s+(?:run|launch|publish|put)\b", text, maxsplit=1, flags=re.I)[0]
    from . import ads_thread as _AT   # audit 596 item 8: the daily budget is not part of what the ad is about (it became "the £5 assessment")
    if _AT.is_setup(text): brief = _AT.creative_brief(text)
    jobs = []
    for i in range(n):
        r = agent.t_creative(turn, f"{sid}c{i}", {"kind": kind, "prompt": brief + ("" if i == 0 else " (a different angle from the first one)")}, user)
        if r.get("status") in ("not_allowed", "needs_key", "cap", "busy"):
            turn.step(sid, label="Couldn't make the creative", status="blocked", detail=str(r.get("message") or r.get("status"))[:160])
            if not (turn.text or "").strip():
                turn.say(f"I couldn't make the ad creative yet: {str(r.get('message') or r.get('status'))[:200].rstrip('. ')}. Nothing was launched or spent.")
            return {"tool": "meta_make_run", "status": r.get("status"), "final": True}
        jobs.append(r)
    turn.step(sid, label="Waiting for the creatives to finish before building the launch", status="running")
    t0 = time.time(); crs = []
    while time.time() - t0 < 240:
        crs = creative_inputs(turn.tid, user, limit=n)
        if len(crs) >= n or (crs and time.time() - t0 > 120): break
        ids = [j[0] for j in _thread_jobs(turn.tid)][:n]
        if ids and all((creative_jobs.get(i) or {}).get("status") not in agent.LIVE_JOB for i in ids) and not crs: break
        time.sleep(4)
    if not crs and ids_done(turn.tid, n):
        turn.step(sid, label="The creatives finished but none can be used for an ad", status="blocked", detail="Their files are missing or they failed the quality check")
        turn.say("The creatives finished, but none of them came out usable for a Meta ad, so I haven't built a launch. Say 'make me ads and run them' to try again.")
        return {"tool": "meta_make_run", "status": "no_usable_creatives", "final": True}
    if not crs:
        turn.step(sid, label="The creatives aren't ready yet", status="blocked", detail="Say 'launch these ads' when they land and I'll pick them up")
        turn.say("The ads are still rendering. When they land here, say 'launch these ads' and I'll build the launch from them.")
        turn.emit({"t": "suggest", "items": ["Launch these ads", f"Launch these ads at {_sym(user)}20/day"]})
        return {"tool": "meta_make_run", "status": "rendering", "final": True}
    turn.step(sid, label=f"{len(crs)} creative{'s' if len(crs) != 1 else ''} ready", status="done")
    return _propose_launch(turn, f"{sid}l", user, text, crs)

def ids_done(tid, n):
    from . import creative_jobs
    ids = [j[0] for j in _thread_jobs(tid)][:n]
    return bool(ids) and all((creative_jobs.get(i) or {}).get("status") not in agent.LIVE_JOB for i in ids)

def _res(n, label):
    label = label or "results"; return f"{n} {label[:-1] if n == 1 and label.endswith('s') else label}"

PLURAL = {"loser": "losers", "winner": "winners", "keep": "keep", "rotate": "to rotate", "hold": "on hold", "learning": "still learning"}

def _perf_card(turn, ma, p, user, note=""):
    turn.emit({"t": "card", "kind": "meta_perf", "perf": p, "status": ma.status(), "can_act": user.get("role") in ("owner", "coach"), "can_approve": ma.can_approve(user), "note": note})

def t_meta_perf(turn, sid, c, user):
    if not _guard(turn, sid, user, "Ad results"): return {"tool": "meta_perf", "final": True}
    ma = _ma(); turn.step(sid, label="Pulling results from Meta", status="running")
    try: p = ma.performance()
    except Exception as e: return _fail(turn, sid, "meta_perf", e)
    if not p["rows"]:
        turn.step(sid, label="No campaigns launched from here yet", status="done")
        turn.say(f"Nothing is running from here yet. Make some ads and say 'launch these ads', or 'make me ads and run them at {_sym(user)}20/day'. " + _mode_line(ma))
        turn.emit({"t": "suggest", "items": [f"Make me ads and run them at {_sym(user)}20/day", "Connect Meta"]})
        return {"tool": "meta_perf", "rows": 0, "final": True}
    from . import turn_evidence
    turn_evidence.record("ads_report", "ok" if p.get("mode") == "live" else "empty", p["totals"])
    t = p["totals"]; cur = p["currency"]
    from .meta_graph import money
    turn.step(sid, label=f"{_pl.n(len(p['rows']), 'ad set')}: {money(t['spend'], cur)} spent, {_res(t['results'], p['rows'][0]['result_label'])}", status="done",
              detail=f"Cost per result {money(t['cpr'], cur) if t['cpr'] else 'n/a'} · target {money(p['target'], cur)}")
    _perf_card(turn, ma, p, user)
    v = {}
    for r in p["rows"]: v[r["verdict"]] = v.get(r["verdict"], 0) + 1
    sing = {"keep": "to keep", "rotate": "to rotate", "hold": "on hold", "learning": "still learning"}
    bits = [f"{n} {PLURAL.get(k, k) if n != 1 else sing.get(k, k)}" for k, n in v.items()]
    turn.say(f"So far: {money(t['spend'], cur)} spent for {_res(t['results'], p['rows'][0]['result_label'])}" + (f" at {money(t['cpr'], cur)} each" if t["cpr"] else "") +
             f". Recommendations: {', '.join(bits)}." + (" " + _mode_line(ma) if p["mode"] == "practice" else ""))
    sug = (["Pause the losers"] if v.get("loser") else []) + (["Scale the winner"] if v.get("winner") else []) + ["Check my ads every day"]
    turn.emit({"t": "suggest", "items": sug})
    return {"tool": "meta_perf", "rows": len(p["rows"]), "verdicts": v, "final": True}

def _fail(turn, sid, tool, e):
    from .meta_graph import MetaError
    if isinstance(e, MetaError):
        pe = e.public(); turn.step(sid, label=pe.get("title") or "Meta said no", status="blocked", detail=(pe.get("fix") or pe.get("message") or "")[:200])
        turn.say(f"Meta returned an error: {pe.get('message')}. {pe.get('fix') or ''}".strip())
    else:
        traceback.print_exc(); turn.step(sid, label="Couldn't reach Meta", status="blocked", detail=str(e)[:160])
        turn.say("That didn't go through. Nothing changed. Try again in a minute.")
    return {"tool": tool, "status": "error", "final": True}

def _pause_mine(text):
    """A bare "pause my ads" / "stop my campaigns" means every active ad set, not only the losers."""
    from . import control_intent
    return control_intent.live_ads(text)

def _sym(user):
    from . import member_context
    return member_context.sym_for(user)


def _job_note(user):
    """One line when Autopilot's ads job is still on, so pausing the ads never hides that it could make more."""
    try:
        from . import operator_brain
        if operator_brain.ads_job_on((user or {}).get("username")): return " Your Autopilot ads job is still on. Say \"pause my ads job\" to pause that too."
    except Exception: pass
    return ""

def t_meta_pause(turn, sid, c, user):
    if user.get("role") not in ("owner", "coach"):   # v6 P0-2: a member gets who can do it and what they can do now; nothing starts and nothing changes
        turn.step(sid, label="Pausing live ads is for the workspace owner", status="blocked")
        turn.say("Only the workspace owner can pause live ads, because that changes the Meta ad account. Nothing has changed.\n\n"
                 "I can help you decide what to ask them to pause: paste each ad set with its spend, leads, booked calls and new clients, and I'll tell you which to stop, fix or keep.")
        return {"tool": "meta_pause", "status": "blocked", "final": True}
    ma = _ma(); turn.step(sid, label="Checking which ad sets to pause", status="running")
    try:
        p = ma.performance()
        if not p["rows"]:
            turn.step(sid, label="Nothing is running", status="done"); turn.say("There's nothing running from here to pause." + _job_note(user)); return {"tool": "meta_pause", "paused": 0, "final": True}
        named = ma.rows_named(turn.user_text, [r for r in p["rows"] if r["status"] == "ACTIVE"]) if not PAUSE_ALL.search(turn.user_text or "") else []
        if named and not re.search(r"\blos(?:er|ing)", turn.user_text or "", re.I):   # t945: "pause Test 2" / "pause the Glow ad set"
            act = ma.request_pause(named, user, "owner asked to pause " + ", ".join(str(r.get("name")) for r in named)[:120], p["mode"], turn.tid); n = len(named) if act else 0
            label = f"Pause for {n} ad set{'s' if n != 1 else ''} is ready for your approval"
        elif PAUSE_ALL.search(turn.user_text or "") or _pause_mine(turn.user_text):
            rows = [r for r in p["rows"] if r["status"] == "ACTIVE"]
            act = ma.request_pause(rows, user, "owner asked to pause everything", p["mode"], turn.tid); n = len(rows) if act else 0
            label = f"Pause for all {_pl.n(n, 'active ad set')} is ready for your approval"
        else:
            out = ma.pause_losers(user, p, thread_id=turn.tid); act = out["action"]; n = len(out["proposed"]) if act else 0
            label = f"Pause for {n} loser{'s' if n != 1 else ''} is ready for your approval" if n else "No losers to pause yet"
        done = list(range(n))
    except Exception as e: return _fail(turn, sid, "meta_pause", e)
    turn.step(sid, label=label, status="done", detail="Nothing changes in your ad account until you approve")
    if act: turn.emit({"t": "card", "kind": "meta_preview", "action": act, "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    _perf_card(turn, ma, p, user)
    if done and (PAUSE_ALL.search(turn.user_text or "") or _pause_mine(turn.user_text)): turn.say(f"{label}. Nothing has changed in Meta yet: tap Approve and I'll pause {'it' if n == 1 else 'them'}." + _job_note(user))
    elif done: turn.say(f"{label}. Nothing has changed in Meta yet: tap Approve and I'll pause it. The rule: {ma.kb_text(ma.KB['judge'])}.")
    elif PAUSE_ALL.search(turn.user_text or "") or _pause_mine(turn.user_text): turn.say("None of your ad sets are on right now, so there's nothing to pause." + _job_note(user))
    else: turn.say("Nothing qualifies as a loser yet: each ad set has to spend at least your target cost per result before it's judged, and profitable ads stay on.")
    return {"tool": "meta_pause", "paused": len(done), "final": True}

def t_meta_scale(turn, sid, c, user):
    if not _guard(turn, sid, user, "Scaling ads"): return {"tool": "meta_scale", "final": True}
    ma = _ma(); turn.step(sid, label="Finding winners and working out a safe raise (max 20% a day)", status="running")
    m = re.search(r"\b(\d{1,2})\s*%", turn.user_text or ""); pct = min(0.20, int(m.group(1)) / 100) if m else 0.20
    try: out = ma.scale_winners(user, turn.tid, pct=pct)
    except Exception as e: return _fail(turn, sid, "meta_scale", e)
    plan = out["plan"]; asked = int(m.group(1)) if m else None
    cl = f" You asked for {asked}%; the rule caps it at 20% a day." if asked and asked > 20 else ""
    if out["status"] == "nothing":
        sk = [i for i in plan["items"] if i.get("skip")]
        turn.step(sid, label="No winner to scale right now" if not sk else "Already raised in the last 24 hours", status="done")
        turn.say(("Already raised by the 20% daily maximum in the last 24 hours. Try again tomorrow." if sk else
                  "No ad set qualifies as a winner yet (under target cost per result with CTR over 2%). I won't raise spend on a guess.") + cl)
        return {"tool": "meta_scale", "status": "nothing", "final": True}
    if out["status"] == "auto":
        a = out["action"]; turn.step(sid, label=f"Raised within your standing cap: {a['summary']['change_txt']}", status="done")
        turn.emit({"t": "card", "kind": "meta_status", "action": a, "status": ma.status()})
        turn.say(f"Done automatically because the new total ({a['summary']['daily_txt']}) is within your standing cap.{cl}")
        return {"tool": "meta_scale", "status": "auto", "final": True}
    a = out["action"]; s = a["summary"]
    turn.step(sid, label=f"Raise ready for approval: {s['was_txt']} → {s['daily_txt']}", status="done", detail=s["change_txt"][:200])
    turn.emit({"t": "card", "kind": "meta_preview", "action": a, "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    turn.say(f"Raising spend needs your tap: {s['change_txt']}. New total {s['daily_txt']} (was {s['was_txt']}); the most it can spend to the end date is {s['max_total_txt']}.{cl}")
    return {"tool": "meta_scale", "status": "awaiting_approval", "action": a["id"], "final": True}

def t_meta_daily(turn, sid, c, user):
    if not _guard(turn, sid, user, "The ads check"): return {"tool": "meta_daily", "final": True}
    ma = _ma(); turn.step(sid, label="Daily ads check: results, losers, winners", status="running")
    try: out = ma.daily_check(user, turn.tid)
    except Exception as e: return _fail(turn, sid, "meta_daily", e)
    p = out["perf"]
    if not p["rows"]:
        turn.step(sid, label="Nothing running yet", status="done"); turn.say("Daily check: nothing is running from here yet, so there's nothing to optimise.")
        return {"tool": "meta_daily", "rows": 0, "final": True}
    losers = [r for r in p["rows"] if r["verdict"] == "loser"]
    turn.step(sid, label=f"Checked {_pl.n(len(p['rows']), 'ad set')}", status="done",
              detail=("Auto mode (standing cap on)" if out["auto"] else "Proposals only: auto-optimise is off"))
    _perf_card(turn, ma, p, user, note="daily")
    sc = out.get("scale") or {}
    if sc.get("status") == "approval": turn.emit({"t": "card", "kind": "meta_preview", "action": sc["action"], "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    if sc.get("status") == "auto": turn.emit({"t": "card", "kind": "meta_status", "action": sc["action"], "status": ma.status()})
    msg = []
    if out["paused"]: msg.append(f"paused {_pl.n(len(out['paused']), 'loser')} automatically")
    elif losers: msg.append(f"{_pl.n(len(losers), 'loser')} to pause: tap 'Pause losers' and approve the card")
    if sc.get("status") == "approval": msg.append("a winner is ready to scale by up to 20%, waiting for your approval")
    elif sc.get("status") == "auto": msg.append("scaled the winner within your standing cap")
    turn.say("Daily check: " + ("; ".join(msg) if msg else "nothing to change today, everything is learning or on track") + ".")
    return {"tool": "meta_daily", "rows": len(p["rows"]), "final": True}

def t_meta_schedule(turn, sid, c, user):
    from . import agent_schedules as AS
    xs = [s for s in AS.items(user["username"]) if s.get("prompt") == "Run my daily Meta ads check" and s.get("active")]
    if xs: s = xs[-1]
    else:
        hh = 9; m = re.search(r"\bat\s+(\d{1,2})\s*(am|pm)?\b", turn.user_text or "", re.I)
        if m: hh = int(m.group(1)) % 12 + (12 if (m.group(2) or "").lower() == "pm" else 0) if m.group(2) else int(m.group(1)) % 24
        s = AS.create(user, {"freq": "daily", "dow": 0, "dom": 1, "hour": hh, "minute": 0, "kind": "prompt", "title": "Daily Meta ads check", "prompt": "Run my daily Meta ads check"}, turn.tid)
    cap = _ma().status()["auto_cap"]
    turn.step(sid, label=f"Daily ads check: {AS.label(s)}", status="done")
    turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(s)})
    turn.say(f"Every day I'll pull the results, pause losers and line up a ≤20% raise for winners. " +
             ("Your standing cap is on, so changes within it happen by themselves." if cap else
              "Every pause and every raise waits for your tap: I'll show you what to change and ask first."))
    return {"tool": "meta_schedule", "final": True}

def t_meta_cap(turn, sid, c, user):
    ma = _ma(); t = turn.user_text or ""
    if user.get("role") != "owner":
        turn.step(sid, label="Only the owner can set a spend cap", status="blocked"); turn.say("Only the workspace owner can set the standing spend cap."); return {"tool": "meta_cap", "final": True}
    off = re.search(r"\b(?:off|remove|disable|turn off|no cap|clear)\b", t, re.I)
    m = re.search(r"[£$€]\s?(\d{1,6}(?:\.\d{1,2})?)|(\d{1,6}(?:\.\d{1,2})?)\s*(?:pounds|gbp|a day|/day|per day)", t, re.I)
    if off or not m:
        if off: ma.set_auto_cap(0, _who(user))
        s = ma.status()
        turn.step(sid, label="Auto-optimise is off" if not s["auto_cap"] else f"Standing cap: {s['auto_cap']}/day", status="done")
        turn.emit({"t": "card", "kind": "meta_connect", "status": s, "can_edit": True})
        turn.say("Auto-optimise is off: every pause and every raise needs your tap." if not s["auto_cap"] else
                 f"Say a number to change it, like 'set my auto-optimise cap to {_sym(user)}100/day', or 'turn auto-optimise off'.")
        return {"tool": "meta_cap", "final": True}
    amt = float(m.group(1) or m.group(2))
    if getattr(ma, "AUTO_LOCKED", False):
        s = ma.status(); turn.step(sid, label="Auto-optimise is locked to approval", status="blocked", detail="Anything that touches ad spend waits for your tap")
        turn.emit({"t": "card", "kind": "meta_connect", "status": s, "can_edit": True})
        turn.say("Auto-optimise is locked for now: pausing and every budget change on your ad account wait for your tap, so nothing moves without you. "
                 "Say 'run my daily ads check' and I'll line up what to pause and raise for you to approve.")
        return {"tool": "meta_cap", "final": True, "locked": True}
    ma.set_auto_cap(amt, _who(user)); s = ma.status()
    from .meta_graph import money
    turn.step(sid, label=f"Standing cap set: {money(amt, s['currency'])}/day", status="done")
    turn.emit({"t": "card", "kind": "meta_connect", "status": s, "can_edit": True})
    turn.say(f"Set. While total daily spend stays at or under {money(amt, s['currency'])}/day, the daily check pauses losers and raises winners (max 20% a day) by itself. "
             "Launches and anything that would go over the cap still ask you first.")
    return {"tool": "meta_cap", "final": True}

def _money_amount(t):
    m = re.search(r"[£$€]\s?(\d{1,6}(?:\.\d{1,2})?)|(\d{1,6}(?:\.\d{1,2})?)\s*(?:pounds|quid|dollars|euros|gbp|usd|eur)\b", t or "", re.I)
    return float(m.group(1) or m.group(2)) if m else None

def t_meta_budget(turn, sid, c, user):
    """t945: 'set the Test 2 budget to £15/day', 'lower my ad budget to £10 a day'. Every budget change is an approval card (spend_guard)."""
    if not _guard(turn, sid, user, "Changing ad budgets"): return {"tool": "meta_budget", "final": True}
    ma = _ma(); t = turn.user_text or ""; amt = c.get("daily") or _money_amount(t)
    if not amt:
        turn.say("What daily budget should it be? For example: 'set the budget to " + _sym(user) + "15 a day'."); return {"tool": "meta_budget", "status": "ask", "final": True}
    turn.step(sid, label="Finding the ad sets to change", status="running")
    try:
        p = ma.performance(); live = [r for r in p["rows"] if r["status"] == "ACTIVE"] or p["rows"]
        rows = ma.rows_named(t, live) or live
        out = ma.request_budget(rows, amt, user, p["mode"], turn.tid, each=bool(re.search(r"\b(?:each|per ad ?set|every ad ?set)\b", t, re.I)))
    except Exception as e: return _fail(turn, sid, "meta_budget", e)
    if not out:
        turn.step(sid, label="Nothing running to change", status="done"); turn.say("There's nothing running from here whose budget I can change.")
        return {"tool": "meta_budget", "status": "nothing", "final": True}
    if out.get("status") == "same":
        turn.step(sid, label="Already at that budget", status="done"); turn.say("That's already the budget, so nothing needs changing.")
        return {"tool": "meta_budget", "status": "same", "final": True}
    a = out["action"]; s_ = a.get("summary") or {}
    if a.get("status") == "failed":
        e = a.get("error") or {}
        turn.step(sid, label="Budget change refused by your spend limits", status="blocked", detail=str(e.get("message") or "")[:200])
        turn.say(f"I couldn't line that up: {str(e.get('message') or 'it is over your spend limits')[:240]} Nothing changed.")
        return {"tool": "meta_budget", "status": "refused", "final": True}
    turn.step(sid, label=f"Budget change ready for approval: {s_.get('was_txt')} → {s_.get('daily_txt')}", status="done", detail=str(s_.get("change_txt") or "")[:200])
    turn.emit({"t": "card", "kind": "meta_preview", "action": a, "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    turn.say(("Raising spend needs your tap" if out["up"] else "Here's the lower budget, ready for your tap") + f": {s_.get('change_txt')}. New total {s_.get('daily_txt')} "
             f"(was {s_.get('was_txt')}). Nothing has changed in Meta yet. {_mode_line(ma) if s_.get('mode') == 'practice' else ''}".rstrip())
    return {"tool": "meta_budget", "status": "awaiting_approval", "action": a["id"], "final": True}

def t_meta_resume(turn, sid, c, user):
    """t945: 'turn Test 2 back on' / 'resume my ads'. Restarting delivery restarts spend, so it waits for the tap."""
    if not _guard(turn, sid, user, "Resuming ads"): return {"tool": "meta_resume", "final": True}
    ma = _ma(); turn.step(sid, label="Finding paused ad sets", status="running")
    try:
        p = ma.performance(); paused = [r for r in p["rows"] if r["status"] != "ACTIVE"]
        rows = ma.rows_named(turn.user_text, paused) or paused
        a = ma.request_resume(rows, user, p["mode"], turn.tid)
    except Exception as e: return _fail(turn, sid, "meta_resume", e)
    if not a:
        turn.step(sid, label="Nothing is paused", status="done"); turn.say("Nothing from here is paused, so there's nothing to turn back on.")
        return {"tool": "meta_resume", "status": "nothing", "final": True}
    if a.get("status") == "failed":
        turn.step(sid, label="Resume refused by your spend limits", status="blocked"); turn.say(f"I couldn't line that up: {str((a.get('error') or {}).get('message') or '')[:240]} Nothing changed.")
        return {"tool": "meta_resume", "status": "refused", "final": True}
    s_ = a.get("summary") or {}
    turn.step(sid, label=f"Resume ready for approval ({s_.get('daily_txt')})", status="done", detail=str(s_.get("change_txt") or "")[:200])
    turn.emit({"t": "card", "kind": "meta_preview", "action": a, "problems": [], "can_approve": ma.can_approve(user), "status": ma.status()})
    turn.say(f"Turning these back on restarts spend ({s_.get('daily_txt')}), so it needs your tap: {s_.get('change_txt')}. Nothing has changed in Meta yet.")
    return {"tool": "meta_resume", "status": "awaiting_approval", "action": a["id"], "final": True}

TOOL_DOC = """- meta_launch: put the finished ad creatives in this chat on a one-tap spend approval and, once approved, run them on Meta (upload, campaign, ad sets, ads, launch). Use for "launch these ads", "run this campaign at £50/day". args: none
- meta_make_run: make ad creatives then launch them on Meta (one approval). Use for "make me ads and run them". args: none
- meta_perf: live Meta ad results with a verdict per ad set. "how are my ads doing". args: none
- meta_pause: line up a pause of losing ad sets for the owner's approval. "pause the losers". args: none
- meta_scale: raise winners' budgets by at most 20%/day (needs approval unless under the owner's standing cap). "scale the winner". args: none
- meta_budget: set the daily budget of named ad sets (or all), up or down, as an approval card. "set Test 2 to £15/day". args: daily (number, optional)
- meta_resume: turn paused ad sets back on (approval card, restarts spend). "turn Test 2 back on". args: none
- meta_daily: run the daily Meta optimisation check now. meta_schedule: schedule it daily. meta_connect: connect Meta / pick ad account, Page, pixel. meta_cap: set or clear the standing auto-optimise spend cap. args: none"""

def register():
    agent.TOOLS.update({"meta_connect": t_meta_connect, "meta_launch": t_meta_launch, "meta_make_run": t_meta_make_run, "meta_perf": t_meta_perf,
                        "meta_pause": t_meta_pause, "meta_scale": t_meta_scale, "meta_daily": t_meta_daily, "meta_schedule": t_meta_schedule, "meta_cap": t_meta_cap,
                        "meta_budget": t_meta_budget, "meta_resume": t_meta_resume})
    agent.LABELS.update({"meta_connect": "Meta", "meta_launch": "Meta launch", "meta_make_run": "Meta launch", "meta_perf": "Meta results", "meta_pause": "Meta",
                         "meta_scale": "Meta", "meta_daily": "Meta daily check", "meta_schedule": "Schedule", "meta_cap": "Meta", "meta_budget": "Meta budget", "meta_resume": "Meta"})

register()


SEND_ASK = re.compile(r"\b(?:send|post|dm|message|email|text)\s+(?:that|the|my|this|our)\s+(?:reply|message|dm|email|text|response)\b(?:\s+to\s+\w+)?", re.I)
def _send_note(text):
    """fix5: 'send that reply and launch my ads' answered only the ads half; the send half gets an honest line."""
    if not SEND_ASK.search(text or ""): return ""
    # fix7: the old line read like a dead end ("I don't message leads for you"); the reply is already queued, so say where and what's next
    return ("\n\nOn the reply: it's sitting in your approval queue with the day-2 and day-6 follow-ups, so nothing goes out until you say. "
            "Approve it there and paste it into your inbox or DMs (your own accounts send it, not me), then tell me \"sent\" and I'll log it on "
            "their contact and start the follow-up clock.")
