"""Audit 596beae5 item 8: ads across turns of one chat.

  1. Budget: "£5/day" typed in turn 1 became £20/day (£140) on "Launch it." The daily budget, the run length and the link are carried
     from this chat's own messages (latest wins). The 7-day maximum is always budget x 7. A launch that is already waiting with the same
     caps is shown again, never duplicated; any change (budget, days, link, creatives) CANCELS the waiting card and queues a NEW one:
     an approval card is never edited in place.
  2. Creative: turn 1 said "built and ready", then turn 2 found "no finished ad creative". "Set up a £5/day Meta ads test ..." now makes
     the creative in this chat and only then puts the launch on its card; "Launch it." reads THIS chat's creatives and waits while they
     render. If there is none it says so.
  3. The budget is never an offer price ("book the £5 assessment"): a reply that turns the member's daily budget into the price of the
     offer has the amount taken out, unless the workspace profile really holds that price.
  4. Headlines: see hook_lab.brief_from (the "The it plan for business owners" template) which asks this module for nothing; the audience
     comes from the profile / business_fit.
  5. The ads_launch goal plan gets a step that MAKES the creatives when none is finished (make_for_goal), so it no longer stops partial.

Nothing here creates anything in an ad account or spends: every launch is still only the one approval card the owner taps."""
import re, time
from . import db

# ---------------------------------------------------------------------------------------------------------------- 1. budget
def thread_request(tid, text):
    """meta_ads.parse_request for this message, with the daily budget, days and link it doesn't name carried from this chat (latest first)."""
    from . import meta_ads as MA
    r = MA.parse_request(text or "")
    if tid and not all(r.get(k) for k in ("daily", "days", "link")):
        try:
            from . import agent
            hist = agent._hist(tid, 40)
        except Exception: hist = []
        for h in reversed(hist):
            if h.get("role") != "user": continue
            p = MA.parse_request(str(h.get("text") or "")[:1200])
            for k in ("daily", "days", "link"):
                if not r.get(k) and p.get(k): r[k] = p[k]
    return r


def launch_text(tid, text):
    """The launch ask with this chat's budget written in, so meta_ads.build_spec reads the member's own figure and never the default."""
    from . import meta_ads as MA
    own = MA.parse_request(text or ""); r = thread_request(tid, text); add = []
    if r.get("daily") and not own.get("daily"): add.append(f"£{r['daily']:g}/day")
    if r.get("days") and not own.get("days"): add.append(f"for {int(r['days'])} days")
    if r.get("link") and not own.get("link"): add.append(str(r["link"]))
    return (text or "") + (" (from earlier in this chat: " + " ".join(add) + ")" if add else "")


def _open(tid):
    if not tid: return []
    try: return db.q("SELECT * FROM meta_actions WHERE thread_id=? AND kind='launch' AND status='awaiting' ORDER BY created DESC, id DESC", (tid,))
    except Exception: return []


def _caps(spec, summ):
    return (round(float(summ.get("daily") or 0), 2), int(summ.get("days") or 0), str(spec.get("link") or ""), str(spec.get("mode") or ""),
            tuple(sorted(str(c.get("job") or c.get("preview_url") or "") for c in spec.get("creatives") or [])))


def card_for(ma, tid, spec, summ, user):
    """(launch action, note). The same launch still waiting -> that card again. Anything changed -> the old card is cancelled (its queue
    row with it) and a new one is proposed. No card is ever edited."""
    import json
    note = ""
    for r in _open(tid):
        a = ma.public(r["id"])   # also expires a stale one
        if not a or a["status"] != "awaiting": continue
        try: old = _caps(json.loads(r["spec"] or "{}"), json.loads(r["summary"] or "{}"))
        except Exception: old = None
        if old == _caps(spec, summ) and not note:
            return a, " This is the same launch card as before: it is still waiting for your tap, so I haven't made a second one."
        ma._close(dict(r), "cancelled")
        osum = a.get("summary") or {}
        note = (f" The earlier launch card ({osum.get('daily_txt', 'the old budget')}) is cancelled: a change to the budget or the ads always needs a fresh approval, "
                "so this is a new card and the old one can no longer be approved.")
    return ma.propose("launch", spec, summ, user, tid), note


# ---------------------------------------------------------------------------------------------------------------- 2. creative
SETUP = re.compile(r"\b(?:set\s*up|setup|start|create|build|prepare|get|put together|sort)\b[^.?!\n]{0,60}\b(?:meta|facebook|fb|instagram|ig|paid)\s+ads?\b|"
                   r"\b(?:set\s*up|setup|start|create|build|prepare|put together)\b[^.?!\n]{0,60}\bads?\s+(?:tests?|campaigns?|launch)\b", re.I)


def is_setup(text):
    """'Set up a £5/day Meta ads test for my back pain assessment': an ads job with a typed daily budget -> make the creative, then the card."""
    from . import meta_ads as MA
    t = str(text or "")
    return bool(len(t) < 400 and SETUP.search(t) and MA.parse_request(t).get("daily"))


_BUDGET = re.compile(r"\s*(?:at|with|on|for|of)?\s*(?:a\s+)?(?:budget\s+of\s+)?(?:£|\$|€)\s?\d[\d,.]*\s*(?:/|a|per|each)?\s*(?:day|daily)\b(?:\s+budget)?|\s*\bfor\s+\d{1,2}\s*(?:days?|weeks?)\b", re.I)
_SETUP_LEAD = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:set\s*up|setup|start|create|build|prepare|get|launch|run|test|trial|do|make|put together|sort)\s+(?:me\s+)?(?:a|an|the|my|some)?\s*"
                         r"(?:new\s+|small\s+|paused\s+|quick\s+)?(?:(?:meta|facebook|fb|instagram|ig|paid)\s+)?ads?\s*(?:tests?|campaigns?|launch)?\s*", re.I)


def creative_brief(text):
    """What the ad is FOR, with the budget and the set-up words taken out, so a daily budget can never be read as part of the offer."""
    t = _BUDGET.sub(" ", str(text or ""))
    rest = _SETUP_LEAD.sub("", t).strip(" ,.-")
    rest = re.sub(r"^(?:for|about|promoting|to promote|on)\s+", "", rest, flags=re.I)
    rest = re.sub(r"\s+", " ", rest).strip(" ,.-")
    return ("An ad for " + rest) if rest else re.sub(r"\s+", " ", t).strip()


def launch_creatives(turn, sid, user, wait=90):
    """(creatives, early result). This chat's own creatives first, waiting while they render. When this chat made creatives and none is
    usable, the honest answer is returned as the result and nothing is proposed."""
    from . import agent, agent_meta as AM, creative_jobs
    jobs = AM._thread_jobs(turn.tid)
    if not jobs: return AM.creative_inputs(turn.tid, user), None
    t0 = time.time(); crs = []
    while True:
        crs = AM.creative_inputs(turn.tid, user)
        live = [j for j in jobs if (creative_jobs.get(j[0]) or {}).get("status") in agent.LIVE_JOB]
        if not live or time.time() - t0 > wait or (crs and time.time() - t0 > wait / 3): break
        turn.step(sid, label=f"Waiting for this chat's ads to finish rendering ({len(live)} still going)", status="running")
        time.sleep(2)
    if crs: return crs, None
    if live:
        turn.step(sid, label="This chat's ads are still rendering", status="blocked", detail="Nothing was launched or spent")
        turn.say(f"The {len(live)} ad{'s' if len(live) != 1 else ''} I made in this chat {'are' if len(live) != 1 else 'is'} still rendering, so there is nothing finished to launch yet. "
                 "Nothing was launched and nothing was spent. Say 'launch it' again in a minute and I'll build the launch from them at the budget you gave me.")
        turn.emit({"t": "suggest", "items": ["Launch it"]})
        return [], {"tool": "meta_launch", "status": "rendering", "final": True}
    return [], None   # they finished and none is usable: the launch plan says so and offers to make new ones


# ---------------------------------------------------------------------------------------------------------------- 3. budget is not a price
_NOUN = (r"(?:assessments?|sessions?|consultations?|consults?|offers?|class(?:es)?|calls?|programmes?|programs?|courses?|checks?|check-?ups?|trials?|packages?|plans?|treatments?|"
         r"appointments?|visits?|tasters?|workshops?|memberships?|deals?|vouchers?|services?|screenings?|reviews?|audits?|intro(?:duction)?s?|starter)")


def _budgets(turn):
    from . import meta_ads as MA
    texts = [str(getattr(turn, "raw_text", None) or getattr(turn, "user_text", "") or "")]
    try:
        from . import agent
        texts += [str(h.get("text") or "")[:1200] for h in agent._hist(getattr(turn, "tid", None), 30) if h.get("role") == "user"]
    except Exception: pass
    return {MA.parse_request(t).get("daily") for t in texts} - {None}


def _profile_price(turn):
    try:
        from . import member_context
        u = getattr(turn, "user", None) or {}
        p = member_context.profile(u.get("username") if isinstance(u, dict) else u) or {}
        m = re.search(r"\d[\d,]*(?:\.\d+)?", str(p.get("price") or ""))
        return float(m.group(0).replace(",", "")) if m else None
    except Exception: return None


def price_guard(text, turn):
    """'book the £5 assessment' when £5 was the member's DAILY AD BUDGET and no such price is on the profile -> 'book the assessment'."""
    if not text or not re.search(r"[£$€]\s?\d", text): return text
    try: amounts = _budgets(turn)
    except Exception: amounts = set()
    if not amounts: return text
    price = _profile_price(turn)
    out = text
    for a in amounts:
        if price is not None and abs(price - a) < 0.005: continue
        amt = re.escape(f"{a:g}") + r"(?:\.00)?"
        out = re.sub(rf"\s*\b(?:for|at)\s+(?:(?:a|only|just|the)\s+)*(?:flat\s+)?[£$€]\s?{amt}\s+(?:per|each|a|every)\s+(?!day\b)[a-z]+", "", out, flags=re.I)   # v5 P0-8: the whole price phrase, never "for a flat per participant"
        not_budget = r"(?!\s+(?:per|each|every)\b)(?![\d,.]*\d)(?!\s*(?:/|a\s+|per\s+|each\s+)?\s*(?:day|daily)\b)"
        out = re.sub(rf"[£$€]\s?{amt}{not_budget}\s+((?:[a-z][a-z'-]*\s+){{0,3}}?{_NOUN}\b)", r"\1", out, flags=re.I)
        out = re.sub(rf"\s*\b(?:for\s+(?:only|just)|costs?(?:\s+(?:only|just))?|priced\s+at(?:\s+(?:only|just))?|(?:at\s+)?(?:a|the)\s+price\s+of)\s+[£$€]\s?{amt}{not_budget}"
                     rf"(?=\s*(?:[.,;:!?)]|$|\s+(?:and|so|to|with)\b))", "", out, flags=re.I)
    return out


# ---------------------------------------------------------------------------------------------------------------- 5. goal engine
def make_for_goal(user, text, profile, n=2):
    """Finished in-house ad creatives for an ads_launch goal with none on file: made from the member's own offer and audience (profile,
    else the words of the goal), rendered here (free, no outside renderer), never invented results. -> [job ids that finished]."""
    from . import agent, business_fit, creative_jobs
    p = dict(profile or {})
    offer = str(p.get("offer") or "").strip()
    if not offer:
        m = re.search(r"\b(?:for|promot(?:e|ing))\s+(?:my|our|the)\s+([a-z0-9][\w' -]{3,60}?)(?=\s+(?:to|at|with|for|on)\b|\s*[.,;!?(\u2013\u2014-]|\s*$)", str(text or ""), re.I)
        offer = m.group(1).strip() if m else ""
    if not offer: return []
    p["offer"] = offer
    who = business_fit.audience(p, str(text or ""), default="")
    items = [{"angle": f"For {who}"[:48] if who else "The offer", "hook": offer, "headline": offer[:60], "cta": "Find out more", "aspect": "1:1"},
             {"angle": "Next step", "hook": f"Find out how {offer} works", "headline": f"See how {offer} works"[:60], "cta": "Find out more", "aspect": "4:5"}][:max(1, n)]
    done = []
    for it in items:
        try:
            cp = agent._ad_copy(it, p)
            j = creative_jobs.start("image", it["aspect"], f"Clean ad graphic for {offer}" + (f", for {who}" if who else "") + ". Bold headline, generous space, no people, no results claims.",
                                    user=(user or {}).get("username") or "-", sync=True, copy=cp, fallback=True, inhouse=True, ask=str(text or "")[:400])
            j = creative_jobs.get((j or {}).get("id")) or j or {}
            if j.get("status") == "done" and j.get("file"): done.append(j["id"])
        except Exception:
            import traceback; traceback.print_exc()
    return done
