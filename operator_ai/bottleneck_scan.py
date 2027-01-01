"""Real bottleneck scan: what this workspace actually has, then the deterministic diagnostic.

gather(user) reads each source on its own short timeout and never invents a number. Status is one of
used | not_connected | empty | error. diagnose() still runs on whatever numbers came back.
"""
from __future__ import annotations

import concurrent.futures
import contextvars
import datetime as dt
from . import measured_funnel as measured
import re
import time

SOURCE_TIMEOUT_S = 3.0
DIAG_SKILLS = ("optimise", "funnel", "kpis", "report")
_DIAG_Q = re.compile(
    r"\b(?:bottleneck|what(?:'s| is) (?:stuck|leaking|broken)|where am i leaking|what should i fix|"
    r"diagnose|diagnostic|funnel (?:math|numbers)|do the math)\b",
    re.I,
)
HOLDING = ("I'm on it, but the writing model is paused, so this is the maths from what I could actually read. "
           "Nothing was invented.")


def is_diagnostic(text):
    return bool(_DIAG_Q.search(text or ""))


def _user_name(user):
    if isinstance(user, str):
        return user
    return str((user or {}).get("username") or "")


def _src(name, status, facts=None, as_of=None, detail=""):
    return {"name": name, "status": status, "facts": facts or {}, "as_of": as_of, "detail": (detail or "")[:160]}


def _profile(user):
    name = _user_name(user)
    from . import member_context
    d = member_context.profile(name, settings_fallback=True) or {}
    keys = ("business_name", "niche", "offer", "price", "tone", "website", "funnel", "ad_spend", "close_rate",
            "show_rate", "goal_90d", "bottleneck", "channels")
    facts = {k: d.get(k) for k in keys if d.get(k) not in (None, "")}
    if not facts:
        return _src("profile", "empty")
    return _src("profile", "used", facts, d.get("updated"))


def _checkins(user):
    name = _user_name(user)
    from . import member_journey
    rows = member_journey.history(name, 8) or []
    if not rows:
        return _src("checkins", "empty")
    latest = dict(rows[0])
    week = dt.date.fromisoformat(latest["week"])
    if not 0 <= (dt.date.today() - week).days < 14:
        return _src("checkins", "empty", detail="No recent check-in")
    known = member_journey.measured_fields(name, latest)
    latest = {k:v for k,v in latest.items() if k in known or k in ("week", "ts")}
    return _src("checkins", "used", {"weeks": len(rows), "latest": dict(latest)}, latest.get("ts") or latest.get("week"))


def _crm(user):
    from . import crm
    p = crm.provider()
    if p is None:
        return _src("crm", "not_connected", detail="No live CRM is connected.")
    start, _ = crm.week_bounds()
    end = start - dt.timedelta(seconds=1)
    start -= dt.timedelta(days=7)
    counts = measured.appointments(p, start, end)
    n = counts["showed"] + counts["missed"]
    if not n or counts["pending"]:
        return _src("crm", "empty", detail="Attendance missing or incomplete for last week")
    return _src("crm", "used", {**counts, "resolved":n, "period":f"{start.date()} to {end.date()}"}, time.time())


def _website(user):
    prof = _profile(user)
    url = str((prof.get("facts") or {}).get("website") or "").strip()
    if not url:
        return _src("website", "empty", detail="No website saved on the profile.")
    from . import link_reader as LR
    url = LR.normalise_url(url)
    if not url:
        return _src("website", "empty")
    try:
        got = LR.read(url, member_paste=True)
    except LR.LinkError as e:
        return _src("website", "error", {"url": LR._host(url)}, detail=e.reason or "unreadable")
    except Exception as e:
        return _src("website", "error", {"url": LR._host(url)}, detail=type(e).__name__)
    words = int(got.get("words") or 0)
    if words < 8:
        return _src("website", "empty", {"url": LR._host(url), "title": (got.get("title") or "")[:80]})
    return _src("website", "used", {"url": LR._host(url), "title": (got.get("title") or "")[:80], "words": words}, time.time())


def _calls(user):
    from . import db
    try:
        rows = db.q("SELECT id, overall, leak, created FROM calls WHERE demo=0 ORDER BY id DESC LIMIT 8")
    except Exception as e:
        return _src("calls", "error", detail=type(e).__name__)
    if not rows:
        return _src("calls", "empty")
    scores = [r.get("overall") for r in rows if r.get("overall") is not None]
    leaks = [str(r.get("leak") or "")[:80] for r in rows if r.get("leak")]
    return _src("calls", "used", {"n": len(rows), "scores": scores[:8], "leaks": leaks[:4]}, rows[0].get("created"))


def _ads(user):
    from . import member_context
    facts = measured.live_ads(_user_name(user), member_context.FOR_CLIENT.get())
    return _src("ads", "used" if facts else "empty", facts, time.time())


def _leads(user):
    from . import db
    out = {}
    try:
        n = db.q("SELECT COUNT(*) n FROM leads WHERE demo=0", one=True)
        out["leads"] = int((n or {}).get("n") or 0)
    except Exception as e:
        return _src("leads", "error", detail=type(e).__name__)
    try:
        n = db.q("SELECT COUNT(*) n FROM deliverables WHERE demo=0 AND owner=?", (_user_name(user),), one=True)
        out["deliverables"] = int((n or {}).get("n") or 0)
    except Exception:
        out["deliverables"] = 0
    if not out["leads"] and not out["deliverables"]:
        return _src("leads", "empty", out)
    return _src("leads", "used", out, time.time())


_READERS = (
    ("profile", _profile),
    ("checkins", _checkins),
    ("crm", _crm),
    ("website", _website),
    ("calls", _calls),
    ("ads", _ads),
    ("leads", _leads),
)


_pool = concurrent.futures.ThreadPoolExecutor(max_workers=14, thread_name_prefix="bn")


def gather(user, timeout=SOURCE_TIMEOUT_S, message=""):
    """Snapshot request context in each worker. Never block on a slow reader after the deadline."""
    from . import member_context
    sources, futs = {}, {}
    client = member_context.FOR_CLIENT.get()
    for name, fn in _READERS:
        if (client and name not in ("profile", "website", "ads")) or (
                name in ("leads", "calls") and (not isinstance(user,dict) or user.get("role") not in ("coach","owner"))):
            sources[name] = _src(name, "empty", detail="Outside this client or member scope")
            continue
        reader = globals().get(fn.__name__, fn)
        futs[_pool.submit(contextvars.copy_context().run, reader, user)] = name
    done, late = concurrent.futures.wait(futs, timeout=timeout)
    for f in late:
        f.cancel()
        sources[futs[f]] = _src(futs[f], "error", detail="timeout")
    for f in done:
        try:
            sources[futs[f]] = f.result()
        except Exception as e:
            sources[futs[f]] = _src(futs[f], "error", detail=type(e).__name__)
    ordered = [sources.get(name) or _src(name, "error", detail="missing") for name, _fn in _READERS]
    diag_input, origins = measured.select(ordered, message)
    diagnosis = None
    try:
        from . import diagnostic
        if _has_numbers(diag_input):
            diagnosis = diagnostic.diagnose(diag_input, retrieve=False)
    except Exception:
        diagnosis = None
    typed = bool(measured.from_message(message))
    return {
        "question": measured.question(message),   # B6: one count with two different bases is asked about, never picked
        "stated": {} if client and not measured.stated_rates(message) else measured.said_rates([] if typed or client else ordered, message, () if typed or client else member_context.THREAD_SAID.get()),
        "sources": ordered,
        "as_of": time.time(),
        "input": diag_input,
        "measurement_sources": origins,
        "diagnosis": _public_diagnosis(diagnosis, diag_input),
        "label": _label(ordered),
    }


def _has_numbers(inp):
    for part in ("outbound", "webinar", "ads"):
        d = inp.get(part) or {}
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in d.values()):
            return True
    return False


def to_diagnostic(sources):
    return measured.select(sources)[0]


def _public_diagnosis(d, inp=None):
    if not d:
        return None
    def stage(row):
        bench = row.get("benchmark")
        return {**{k: row.get(k) for k in ("key","label","rate_pct","status","numerator","denominator","funnel")},
                "min_pct":bench.get("min_pct") if isinstance(bench,dict) else None}
    bn = d.get("bottleneck")
    result = {"bottleneck":stage(bn) if bn else None, "stages":[stage(s) for s in d["stages"]],
              "invalid":any(s.get("invalid") for s in d["unknowns"]["stages"]), "costs":[]}
    if result["invalid"]:
        result["bottleneck"] = None
    elif bn:
        result["fix"] = measured.TESTS[bn["key"]]
    for name, row in d["ads"].items():
        if name in ("cpl", "cpa", "cost_per_call"):
            ads = (inp or {}).get("ads", {})
            volume = ads.get({"cpl":"leads","cpa":"purchases","cost_per_call":"booked_calls"}[name])
            if volume:
                if row.get("vs_target") == "above target":
                    result["costs"].append(f"{name.upper()} is above target ({row['value']:g} versus {row['your_target']:g}).")
                result["costs"].append(f"{row['label']} · {ads['spend']:g} ÷ {volume:g} = {row['value']:g} in account currency")
    return result


def _label(sources):
    used = [s["name"] for s in sources if s.get("status") == "used"]
    if not used:
        return "Nothing connected yet. Add a website, connect the CRM, or enter the five funnel numbers."
    names = {"profile": "your profile", "checkins": "weekly check-ins", "crm": "your CRM", "website": "your site",
             "calls": "call reviews", "ads": "ad history", "leads": "leads"}
    return "Read " + ", ".join(names.get(n, n) for n in used) + "."


def evidence_block(scan):
    """What the model may quote: scanned vs missing. No lesson names, no provider names."""
    lines = ["EVIDENCE (only these were read; say so; never invent a missing number):"]
    for s in scan.get("sources") or []:
        if s.get("status") == "used":
            lines.append(f"- {s['name']}: read. { _brief(s) }")
        elif s.get("status") == "not_connected":
            lines.append(f"- {s['name']}: not connected.")
        elif s.get("status") == "empty":
            lines.append(f"- {s['name']}: nothing stored.")
        else:
            lines.append(f"- {s['name']}: couldn't read ({s.get('detail') or 'error'}).")
    lines.append(measured.explain(scan))
    diag = scan.get("diagnosis") or {}
    bn = diag.get("bottleneck")
    if bn:
        lines.append(f"DETERMINISTIC BOTTLENECK: {bn.get('label')} at {bn.get('rate_pct')}% ({bn.get('status')}).")
        if diag.get("fix"):
            lines.append("FIX FROM THE METHOD (paraphrase, do not name a lesson): " + diag["fix"][:400])
    else:
        lines.append("DETERMINISTIC BOTTLENECK: not enough numbers to pick one. Ask for at most 3 missing items.")
    lines.append("Ask for at most 3 missing items, each with one action: connect CRM, paste the website, paste or upload a call, or enter 5 numbers "
                 "(leads, booked, showed, closed, and either ad spend or conversations). Never ask what to analyse.")
    return "\n".join(lines)


def _brief(s):
    f = s.get("facts") or {}
    if s["name"] == "website":
        return f"site {f.get('url') or ''} ({f.get('words') or 0} words)."
    if s["name"] == "crm":
        return f"resolved {f.get('resolved')}, showed {f.get('showed')}, {f.get('period')}."
    if s["name"] == "calls":
        return f"{f.get('n')} reviewed calls."
    if s["name"] == "checkins":
        lat = f.get("latest") or {}
        return f"latest week booked {lat.get('booked', 'n/a')}, showed {lat.get('shown', 'n/a')}, closed {lat.get('closed', 'n/a')}."
    if s["name"] == "leads":
        return f"{f.get('leads', 0)} leads, {f.get('deliverables', 0)} saved pieces."
    if s["name"] == "profile":
        return "offer and rates on file." if f else "profile on file."
    return ""


def missing_asks(scan):
    """At most 3 one-tap asks. Never 'what should I analyse?'."""
    by = {s["name"]: s.get("status") for s in scan.get("sources") or []}
    asks = []
    if by.get("crm") == "not_connected":
        asks.append("Connect your CRM and I'll read the pipeline.")
    if by.get("website") in ("empty", "error"):
        asks.append("Paste your website and I'll read the funnel.")
    if by.get("calls") in ("empty", "error"):
        asks.append("Paste or upload one sales call and I'll score the close.")
    if not _has_numbers(scan.get("input") or {}):
        asks.append("Enter 5 numbers: leads, calls booked, shows, closes, and ad spend or conversations.")
    return asks[:3]


def report(turn, sid, user, scan):
    """Keep the actual calculation in chat and Library. No second writer can turn missing data into an outcome."""
    from . import agent, mbang
    answer = measured.explain(scan)
    diag = scan.get("diagnosis") or {}
    ids, docs = [], []
    if not diag.get("invalid") and (diag.get("stages") or diag.get("costs")):
        name = "Funnel review · " + time.strftime("%d %b %Y", time.gmtime())
        did = mbang.save(user["username"], "optimise", name, agent.scrub(turn.user_text or "") or name, answer, [],
                         {"measurement_sources":scan["measurement_sources"],"diagnostic":diag,"no_ai":True}, None, False)
        ids.append(did)
        doc = agent._dl(did, agent._ownf(user))
        docs.append(doc)
        turn.deliverables.append(doc)
        turn.emit({"t":"deliverable", **doc})
    turn.say(answer, facts=answer)
    return {"tool":"build", "skill":"optimise", "ids":ids, "deliverables":docs, "final":True, "ai":False}


def voice(scan):
    return "Listen. " + measured.explain(scan)


def blocked_voice(user):
    """Spend-blocked diagnostic: holding line plus the deterministic numbers. Never raw lesson headings."""
    try:
        scan = gather(user)
    except Exception:
        scan = {"sources": [], "diagnosis": None, "input": {}}
    return HOLDING + "\n\n" + voice(scan)


def form_input(scan):
    """Shape the Diagnostic screen already posts. Demo stays false: these are the member's own figures or blanks."""
    inp = scan.get("input") or {}
    return {
        "demo": False,
        "label": " · ".join(dict.fromkeys((scan.get("measurement_sources") or {}).values())) or "Start with your own numbers.",
        "outbound": inp.get("outbound") or {},
        "webinar": inp.get("webinar") or {},
        "ads": inp.get("ads") or {},
        "sources": [{"name": s["name"], "status": s["status"]} for s in scan.get("sources") or []],
        "asks": missing_asks(scan),
    }
