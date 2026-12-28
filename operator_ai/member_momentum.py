"""Upgrade round, phase F: reasons to come back, on the site only.

One read, home(user), feeds the panel on the member's landing page:
  first_win   one concrete thing to make in the first session, written from their own offer (only until they have made something)
  resume      pick up where you left off: the last chat and the last thing made
  next        today's next best actions (at most three), each with the plain reason it is suggested
  progress    their 90-day goal in their own words and what they have made
  momentum    which days this week they were here, and the last four weeks
  milestones  things they really did (first piece made, five made, a brand kit...), celebrated once
  checkin     one weekly question, answered with one tap
  recap       what they did last week

Everything is read from what the member did or said (their profile, the things they made, the days they were here). Nothing is
invented about them. Nothing here sends an email or a text: it is all shown inside the app. There is no countdown, no "don't lose
your streak", no guilt when a week is missed: a quiet week just shows as a quiet week.

owner(scans, now) adds the retention figures to the owner dashboard: who came back on day 1, 7 and 30, how long the first build
takes, and how many members use each feature. It reads the same per-workspace scan the dashboard already makes."""
import datetime as dt, hashlib, json, re, statistics, time
from collections import Counter
from .display_clip import clip

FLAG = "home.momentum"
DAY = 86400.0
DISMISS_DAYS = 7
ANSWERS = {"good": "A good week", "mixed": "A mixed week", "stuck": "I'm stuck"}
MILESTONES = [   # id, title, line: each is a plain fact about something the member did
    ("first_made", "First piece made", "You made your first piece here. It is saved under your work."),
    ("made_5", "Five pieces made", "That is five things made here so far."),
    ("made_10", "Ten pieces made", "Ten things made. You have a real library now."),
    ("made_25", "Twenty-five pieces made", "Twenty-five things made here."),
    ("brand_kit", "Brand kit saved", "Your colours, fonts and voice are saved, so new designs start in your brand."),
    ("first_research", "First research run finished", "Your first step-by-step research run finished with its sources."),
    ("week_3", "Three days in one week", "You were here on three days in one week."),
    ("weeks_4", "4+ week streak", "You have been here every week for four weeks."),
]


class RetentionError(ValueError):
    pass


def enabled():
    try:
        from . import member_features
        return member_features.visible(FLAG)
    except Exception: return False


# ---------------------------------------------------------------- what is kept (small, per member, in their own workspace)
def _file(username):
    from .agent_memory import scope_dir
    d = scope_dir("momentum"); d.mkdir(parents=True, exist_ok=True)
    return d / (hashlib.sha256(str(username or "").encode()).hexdigest()[:24] + ".json")

def _state(username):
    try: s = json.loads(_file(username).read_text(encoding="utf-8"))
    except Exception: s = {}
    return {"seen": list(s.get("seen") or []), "dismissed": dict(s.get("dismissed") or {}), "checkins": list(s.get("checkins") or [])[-60:], "first_win_at": s.get("first_win_at")}

def _save(username, s):
    p = _file(username); tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8"); tmp.replace(p)


# ---------------------------------------------------------------- reading what the member did
def _day(ts):
    from . import owner_analytics
    return owner_analytics.day_of(ts)

def _date(iso): return dt.date.fromisoformat(iso)

def active_days(username, now=None):
    """The days the member was here (the app already notes one 'active_day' per member per day). Use recorded activity only."""
    now = now or time.time(); out = set()
    try:
        from . import db
        for r in db.q("SELECT ts FROM audit WHERE action='active_day' AND actor=? AND ts>?", (username, now - 120 * DAY)):
            if r["ts"]: out.add(_day(r["ts"]))
    except Exception: pass
    return out

_KIND = (("creative_set:", "creative_set"), ("deck_design:", "deck"), ("brand_kit:", "brand_kit"), ("site:", "page"), ("dl:", "build"))

def made(username):
    """Everything made for the member, newest first: [{kind, title, at, thread}] (from the memory every builder already writes to)."""
    out = []
    try:
        from . import member_memory
        from . import threads
        saved = member_memory.list_(username, kinds=("deliverable",), limit=300)
        tids = {r["thread_id"] for r in saved if r.get("thread_id")}
        allowed = {r["id"] for r in threads.scoped([{"id":tid} for tid in tids])}
        for x in saved:
            if x.get("thread_id") and x["thread_id"] not in allowed: continue
            key = str(x.get("key") or ""); kind = next((k for p, k in _KIND if key.startswith(p)), "review" if str(x.get("text") or "").startswith("Review of") else "build")
            title = re.sub(r"\s*\((?:deliverable #\d+[^)]*|colours, fonts, logo, voice)\)\s*$", "", str(x.get("text") or "")).strip()
            title = re.sub(r"\s+(?:https?://|/sites/)\S+$", "", title)
            out.append({"kind": kind, "title": member_memory._clean(member_memory.plain_title(title),110), "at": float(x.get("created") or x.get("at") or 0), "thread": x.get("thread_id"), "href": x.get("link") or "#/deliverables"})
    except Exception: pass
    return sorted(out, key=lambda m: -m["at"])

def _research(username):
    try:
        from . import research_agent
        return [r for r in research_agent.recent(username, 20) if r.get("status") == "done"] if research_agent.enabled() else []
    except Exception: return []

def _profile(username):
    try:
        from . import member_context
        from .chat_capture import current
        profile = member_context.profile(username, settings_fallback=True) or {}
        return {**current(username), **{k:v for k,v in profile.items() if v}}
    except Exception: return {}

def _last_chat(username):
    try:
        from . import db, agent
        from . import threads
        recent = db.q("SELECT id, title, updated FROM threads WHERE username=? AND source=? AND COALESCE(archived,0)=0 ORDER BY updated DESC LIMIT 100", (username, agent.SOURCE))
        r = next(iter(threads.scoped(recent)), None)
        if r and (r["title"] or "").strip() and r["title"] != "New chat": return {"id": r["id"], "title": clip(r["title"], 90), "at": float(r["updated"] or 0)}
    except Exception: pass
    return None

def _has_kit(username):
    try:
        from . import brand_kit
        return bool(brand_kit.exists(username))
    except Exception: return False


# ---------------------------------------------------------------- momentum (no pressure: only what happened)
def weekly(username, today, things=None):
    start = week_start(today)
    dates = [_date(_day(t["at"])) for t in (made(username) if things is None else things) if t["at"]]
    return (sum(start <= d <= today for d in dates), sum(start - dt.timedelta(days=7) <= d < start for d in dates))


def week_start(d): return d - dt.timedelta(days=d.weekday())

def momentum(days, today):
    """days: set of ISO dates; today: date. This week day by day, the last four weeks, and how many weeks in a row had a visit."""
    ds = {_date(x) for x in days}; w0 = week_start(today)
    week = [{"day": (w0 + dt.timedelta(days=i)).strftime("%a"), "date": (w0 + dt.timedelta(days=i)).isoformat(), "on": (w0 + dt.timedelta(days=i)) in ds,
             "future": (w0 + dt.timedelta(days=i)) > today} for i in range(7)]
    weeks = []
    for k in range(3, -1, -1):
        s = w0 - dt.timedelta(days=7 * k); weeks.append({"start": s.isoformat(), "days": sum(1 for i in range(7) if s + dt.timedelta(days=i) in ds)})
    run = 0; s = w0
    while any(s + dt.timedelta(days=i) in ds for i in range(7)) and run < 52: run += 1; s -= dt.timedelta(days=7)
    best = max([sum(1 for i in range(7) if week_start(d) + dt.timedelta(days=i) in ds) for d in ds] or [0])
    n = sum(1 for x in week if x["on"])
    line = (f"{n} day{'s' if n != 1 else ''} here this week" + (f", {run} weeks running" if run >= 2 else "") + ".")
    return {"week": week, "this_week": n, "weeks": weeks, "weeks_running": run, "best_week": best, "line": line}


# ---------------------------------------------------------------- milestones (earned, then celebrated once)
def earned(things, research, days, today, has_kit):
    ids = set(); n = len(things)
    if n >= 1: ids.add("first_made")
    for k in (5, 10, 25):
        if n >= k: ids.add(f"made_{k}")
    if has_kit or any(t["kind"] == "brand_kit" for t in things): ids.add("brand_kit")
    if research: ids.add("first_research")
    m = momentum(days, today)
    if m["best_week"] >= 3: ids.add("week_3")
    if m["weeks_running"] >= 4: ids.add("weeks_4")
    return ids

def milestones(ids, seen):
    return [{"id": i, "title": t, "line": l, "new": i not in seen} for i, t, l in MILESTONES if i in ids]


# ---------------------------------------------------------------- next best actions
FOLLOW = {   # what usually comes next after the last thing made
    "brand_kit": ("Make ad creatives in your brand", "make me 3 ad creatives for my offer"),
    "creative_set": ("Write the ad copy to go with your creatives", "write the primary text and headlines for my new ad creatives"),
    "deck": ("Write the invite emails for your deck", "write 3 invite emails for my webinar"),
    "page": ("Write the emails that send people to your page", "write a 3-email sequence that sends people to my new page"),
    "review": ("Fix the first thing the review found", "rewrite it and fix the first problem you found"),
    "build": ("Turn your last piece into this week's posts", "turn the last thing you made for me into 3 posts"),
}

def _ago(ts, now):
    d = (_date(_day(now)) - _date(_day(ts))).days
    return "today" if d <= 0 else "yesterday" if d == 1 else f"{d} days ago" if d < 14 else f"{d // 7} weeks ago"

def first_win(prof, things):
    """One concrete thing to make right now, from their own offer. Only before anything has been made."""
    offer = re.sub(r"\s+", " ", str(prof.get("offer") or "")).strip().rstrip(".")
    if things or not offer: return None
    return {"title": "Your first win, in about a minute", "line": f"Three ad designs for {offer[:90]}, in three sizes, ready to download.",
            "prompt": f"make me 3 ad creatives for {offer[:140]}", "button": "Make them now"}

def next_actions(prof, things, research, has_kit, state, now, last_checkin=None):
    out = []; gone = {k for k, ts in (state.get("dismissed") or {}).items() if now - float(ts or 0) < DISMISS_DAYS * DAY}
    def add(i, title, why, prompt=None, href=None):
        if i not in gone and len(out) < 3 and not any(a["id"] == i for a in out): out.append({"id": i, "title": title, "why": why, **({"prompt": prompt} if prompt else {}), **({"href": href} if href else {})})
    offer = str(prof.get("offer") or "").strip(); niche = str(prof.get("niche") or "").strip(); goal = re.sub(r"\s+", " ", str(prof.get("goal_90d") or "")).strip()
    if not offer:
        add("profile", "Tell me what you sell", "Everything is written for your business once I know your offer.", href="#/settings")
    if last_checkin == "stuck":
        add("unstick", "Tell me where you're stuck", "You said last week felt stuck. One line is enough and we'll sort the first step.", prompt="Here is where I'm stuck: ")
    if things:
        t = things[0]; title, prompt = FOLLOW.get(t["kind"], FOLLOW["build"])
        add("follow:" + t["kind"], title, f"You made \"{clip(t['title'], 70)}\" {_ago(t['at'], now)}.", prompt=prompt)
    if research and not any(t["kind"] == "deck" for t in things[:3]):
        r = research[0]; add("research_deck", "Turn your research into a slide deck", f"Your research on \"{str(r.get('question') or '')[:60]}\" finished.", prompt=f"make a slide deck about {str(r.get('question') or '')[:140]}")
    if offer and not has_kit:
        add("brand_kit", "Save your brand kit", "Colours, fonts and voice saved once, so every design starts in your brand.", prompt="build my brand kit")
    if goal:
        add("goal_week", "Plan this week towards your goal", f"Your 90-day goal: {goal[:90]}.", prompt="plan my week towards my 90-day goal")
    elif offer:
        add("goal", "Set a 90-day goal", "With a goal saved, the next steps here are picked to move you towards it.", prompt="My 90-day goal is: ")
    if offer and not research:
        add("research", "See how others in your market price it", "A step-by-step look across several sites, with sources.", prompt=f"research how others price {(niche or offer)[:80]} across several sites")
    if offer:
        add("posts", "Write this week's posts", f"Written for {(niche or offer)[:70]}.", prompt="write 3 posts for this week")
    return out


# ---------------------------------------------------------------- weekly check-in and recap
def _week_id(d): return week_start(d).isoformat()

def checkin(state, days, today):
    """Asked once a week, and only once the member has been here before this week."""
    wk = _week_id(today); got = next((c for c in reversed(state["checkins"]) if c.get("week") == wk), None)
    before = any(_date(x) < week_start(today) for x in days)
    last = state["checkins"][-1] if state["checkins"] else None
    return {"due": bool(before and not got), "question": "How did last week go?", "options": [{"id": k, "label": v} for k, v in ANSWERS.items()],
            "answered": (got or {}).get("answer"), "last": (last or {}).get("answer")}

def recap(things, days, state, today):
    """Last week in plain facts. None when the member was not here last week."""
    w0 = week_start(today) - dt.timedelta(days=7); w1 = w0 + dt.timedelta(days=7)
    here = sorted(d for d in ({_date(x) for x in days}) if w0 <= d < w1)
    if not here: return None
    mine = [t for t in things if t["at"] and w0 <= _date(_day(t["at"])) < w1]
    lines = [f"You were here on {len(here)} day{'s' if len(here) != 1 else ''}."]
    from textwrap import shorten
    if mine: lines.append(f"You made {len(mine)} thing{'s' if len(mine) != 1 else ''}: " + "; ".join(shorten(t["title"], width=60, placeholder="…") for t in mine[:3]) + ("; and more." if len(mine) > 3 else "."))
    ans = next((c.get("answer") for c in reversed(state["checkins"]) if c.get("week") == _week_id(today)), None)   # this week's check-in is about last week
    if ans in ANSWERS: lines.append(f"Your check-in: {ANSWERS[ans].lower()}.")
    return {"id": "recap:" + w0.isoformat(), "week_of": w0.isoformat(), "title": "Last week", "lines": lines, "made": len(mine), "days": len(here)}


# ---------------------------------------------------------------- the one read for the home panel
def home(username, now=None):
    if not enabled(): raise RetentionError("not available")
    now = now or time.time(); today = _date(_day(now))
    state = _state(username); prof = _profile(username); things = made(username); research = _research(username)
    kit = _has_kit(username) or any(t["kind"] == "brand_kit" for t in things)
    # This member is on Home now. Never add this visit to aggregate scans.
    days = active_days(username, now) | {_day(now)}
    if things and not state.get("first_win_at"):
        state["first_win_at"] = min(t["at"] for t in things if t["at"]) if any(t["at"] for t in things) else now
        try: _save(username, state)
        except Exception: pass
    ck = checkin(state, days, today); gone = {k for k, ts in state["dismissed"].items() if now - float(ts or 0) < DISMISS_DAYS * DAY}
    rc = recap(things, days, state, today)
    chat = _last_chat(username)
    by = Counter(t["kind"] for t in things)
    return {
        "first_win": first_win(prof, things),
        "resume": ({"chat": {**chat, "when": _ago(chat["at"], now), "href": f"#/agent?t={chat['id']}"} if chat else None,
                    "made": ({"title": things[0]["title"], "when": _ago(things[0]["at"], now), "href": things[0].get("href") or "#/deliverables"} if things else None)} if (chat or things) else None),
        "next": next_actions(prof, things, research, kit, state, now, ck.get("last") if ck.get("last") == "stuck" else None),
        "progress": {"goal": re.sub(r"\s+", " ", str(prof.get("goal_90d") or "")).strip()[:160], "made_total": len(things),
                     "made_this_week": weekly(username, today, things)[0],
                     "by_kind": dict(by), "research_runs": len(research)},
        "momentum": momentum(days, today),
        "milestones": milestones(earned(things, research, days, today, kit), set(state["seen"])),
        "checkin": ck,
        "recap": rc if rc and rc["id"] not in gone else None,
        "note": "Shown here in the app only. Nothing is emailed or texted.",
    }

def mark_seen(username, ids):
    ok = {i for i, _, _ in MILESTONES}; s = _state(username)
    s["seen"] = sorted(set(s["seen"]) | {str(i) for i in (ids or []) if str(i) in ok}); _save(username, s)
    return s["seen"]

def dismiss(username, aid, now=None):
    aid = str(aid or "")
    if len(aid) > 80 or not re.fullmatch(r"[a-z_]+(?::[\w.-]+)?", aid): raise RetentionError("Unknown item.")
    s = _state(username); s["dismissed"] = {k: v for k, v in s["dismissed"].items() if (now or time.time()) - float(v or 0) < 60 * DAY}
    s["dismissed"][aid] = now or time.time(); _save(username, s)
    return aid

def answer_checkin(username, answer, now=None):
    if answer not in ANSWERS: raise RetentionError("Pick one of the three answers.")
    now = now or time.time(); s = _state(username); wk = _week_id(_date(_day(now)))
    s["checkins"] = [c for c in s["checkins"] if c.get("week") != wk] + [{"week": wk, "answer": answer, "ts": now}]; _save(username, s)
    reply = {"good": "Good to hear. The next steps below build on it.", "mixed": "Thanks. Pick one small step below and that is enough for today.",
             "stuck": "Thanks for saying so. Tell me where you're stuck, in one line, and we'll sort the first step."}[answer]
    return {"answer": answer, "reply": reply}


# ---------------------------------------------------------------- owner dashboard: retention figures from the per-workspace scans
def _pct(a, b): return round(100.0 * a / b, 1) if b else 0.0

def owner(scans, now=None, window_days=60):
    """Return rates for members who signed up in the last `window_days` (the activity history each scan holds).
    'Came back on day N' = was active on any day N or more days after the day they signed up. A member only counts towards
    day N once N days have passed since they signed up."""
    now = now or time.time(); today = _date(_day(now)); rows = []
    for s in scans:
        c = s.get("created")
        if not c or now - float(c) > window_days * DAY: continue
        d0 = _date(_day(c)); days = sorted(_date(x) for x in (s.get("active_days") or []))
        rows.append((d0, [(d - d0).days for d in days if d >= d0], s))
    out = {"cohort": len(rows), "window_days": window_days, "returns": []}
    for n, label in ((1, "Day 1"), (7, "Day 7"), (30, "Day 30")):
        elig = [r for r in rows if (today - r[0]).days >= n]; back = [r for r in elig if any(x >= n for x in r[1])]
        out["returns"].append({"day": n, "label": label, "eligible": len(elig), "returned": len(back), "pct": _pct(len(back), len(elig))})
    hours = [(float(s["first_made"]) - float(s["created"])) / 3600.0 for _, _, s in rows if s.get("first_made") and float(s["first_made"]) >= float(s["created"])]
    out["first_build"] = {"members": len(hours), "of": len(rows), "pct": _pct(len(hours), len(rows)), "within_first_hour": sum(1 for h in hours if h <= 1.0),
                          "median_hours": round(statistics.median(hours), 1) if hours else None}
    feats = Counter()
    for s in scans:
        for k in (s.get("tools") or {}): feats[str(k)] += 1
    out["feature_members"] = [{"name": k, "members": v} for k, v in feats.most_common(14)]
    out["means"] = ("Members who signed up in the last 60 days. Day N: active on any day N or more days after signing up, counted once N days have passed. "
                    "First build: time from sign-up to the first thing built. Feature use: how many members used each tool in chat.")
    return out
