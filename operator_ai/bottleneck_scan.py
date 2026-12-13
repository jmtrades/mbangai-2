"""Real bottleneck scan: what this workspace actually has, then the deterministic diagnostic.

gather(user) reads each source on its own short timeout and never invents a number. Status is one of
used | not_connected | empty | error. diagnose() still runs on whatever numbers came back.
"""
from __future__ import annotations

import concurrent.futures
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
    latest = rows[0]
    return _src("checkins", "used", {"weeks": len(rows), "latest": dict(latest)}, latest.get("ts") or latest.get("week"))


def _crm(user):
    from . import crm
    p = crm.provider()
    if p is None:
        return _src("crm", "not_connected", detail="No live CRM is connected.")
    start, end = crm.week_bounds()
    snap = p.week(start, end) if hasattr(p, "week") else {}
    if not snap:
        return _src("crm", "empty", {"provider": getattr(p, "label", "crm")})
    return _src("crm", "used", snap, time.time())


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
        rows = db.q("SELECT id, overall, leak, created FROM calls ORDER BY id DESC LIMIT 8")
    except Exception as e:
        return _src("calls", "error", detail=type(e).__name__)
    if not rows:
        return _src("calls", "empty")
    scores = [r.get("overall") for r in rows if r.get("overall") is not None]
    leaks = [str(r.get("leak") or "")[:80] for r in rows if r.get("leak")]
    return _src("calls", "used", {"n": len(rows), "scores": scores[:8], "leaks": leaks[:4]}, rows[0].get("created"))


def _ads(user):
    facts = {}
    try:
        from . import db
        n = db.q("SELECT COUNT(*) n FROM deliverables WHERE skill IN ('ads','media_buying','kpis')", one=True)
        facts["ad_deliverables"] = int((n or {}).get("n") or 0)
    except Exception:
        facts["ad_deliverables"] = None
    try:
        from . import db
        n = db.q("SELECT COUNT(*) n FROM ad_spend_audit", one=True)
        facts["audits"] = int((n or {}).get("n") or 0)
    except Exception:
        facts["audits"] = None
    if not any(facts.values()):
        return _src("ads", "empty", facts)
    return _src("ads", "used", facts, time.time())


def _leads(user):
    from . import db
    out = {}
    try:
        n = db.q("SELECT COUNT(*) n FROM leads", one=True)
        out["leads"] = int((n or {}).get("n") or 0)
    except Exception as e:
        return _src("leads", "error", detail=type(e).__name__)
    try:
        n = db.q("SELECT COUNT(*) n FROM deliverables", one=True)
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


def gather(user, timeout=SOURCE_TIMEOUT_S):
    """Parallel read. A source that blows its timeout is error, not a guessed zero."""
    sources = {}
    readers = [(name, globals().get(fn.__name__, fn)) for name, fn in _READERS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(readers), thread_name_prefix="bn") as ex:
        futs = {ex.submit(fn, user): name for name, fn in readers}
        try:
            for fut in concurrent.futures.as_completed(futs, timeout=timeout + 1.5):
                name = futs[fut]
                try:
                    sources[name] = fut.result()
                except Exception as e:
                    sources[name] = _src(name, "error", detail=type(e).__name__)
        except concurrent.futures.TimeoutError:
            for fut, name in futs.items():
                if name not in sources:
                    sources[name] = _src(name, "error", detail="timeout")
    ordered = [sources.get(name) or _src(name, "error", detail="missing") for name, _fn in _READERS]
    diag_input = to_diagnostic(ordered)
    diagnosis = None
    try:
        from . import diagnostic
        if _has_numbers(diag_input):
            diagnosis = diagnostic.diagnose(diag_input, retrieve=False)
    except Exception:
        diagnosis = None
    return {
        "sources": ordered,
        "as_of": time.time(),
        "input": diag_input,
        "diagnosis": _public_diagnosis(diagnosis),
        "label": _label(ordered),
    }


def _has_numbers(inp):
    for part in ("outbound", "webinar", "ads"):
        d = inp.get(part) or {}
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in d.values()):
            return True
    return False


def _num(v):
    try:
        if v in (None, ""):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def to_diagnostic(sources):
    """Map whatever was actually read into diagnostic.diagnose()'s outbound / webinar / ads shape. Missing stays missing."""
    by = {s["name"]: s for s in sources}
    outbound, webinar, ads = {}, {}, {}
    checks = (by.get("checkins") or {}).get("facts") or {}
    latest = checks.get("latest") or {}
    if by.get("checkins", {}).get("status") == "used":
        mapping = (("outreach", "sent"), ("conversations", "quality_conversation"), ("booked", "booked"),
                   ("shown", "showed"), ("closed", "closed"))
        for src, dst in mapping:
            n = _num(latest.get(src))
            if n is not None:
                outbound[dst] = n
        if "sent" in outbound and "quality_conversation" in outbound and "opened" not in outbound:
            outbound["opened"] = outbound["sent"]
    crm_f = (by.get("crm") or {}).get("facts") or {}
    if by.get("crm", {}).get("status") == "used":
        if _num(crm_f.get("new_contacts")) is not None and "sent" not in outbound:
            outbound["sent"] = _num(crm_f.get("new_contacts"))
        if _num(crm_f.get("appointments")) is not None:
            outbound["booked"] = _num(crm_f.get("appointments"))
        if _num(crm_f.get("showed")) is not None:
            outbound["showed"] = _num(crm_f.get("showed"))
        if _num(crm_f.get("won")) is not None:
            outbound["closed"] = _num(crm_f.get("won"))
    prof = (by.get("profile") or {}).get("facts") or {}
    show = _num(prof.get("show_rate"))
    close = _num(prof.get("close_rate"))
    if show is not None and show > 1:
        show = show / 100.0
    if close is not None and close > 1:
        close = close / 100.0
    if show is not None and outbound.get("booked") and "showed" not in outbound:
        outbound["showed"] = round(outbound["booked"] * show, 2)
    if close is not None and outbound.get("showed") and "closed" not in outbound:
        outbound["closed"] = round(outbound["showed"] * close, 2)
    spend = _num(prof.get("ad_spend"))
    if spend is not None:
        ads["spend"] = spend
    return {"outbound": outbound, "webinar": webinar, "ads": ads}


def _public_diagnosis(d):
    if not d:
        return None
    bn = d.get("bottleneck") or None
    out = {"bottleneck": None, "stages": []}
    if bn:
        out["bottleneck"] = {k: bn.get(k) for k in ("key", "label", "rate_pct", "status", "uplift_factor") if k in bn}
        fix = (d.get("prescription") or {}).get("rules_only_fix")
        if fix:
            out["fix"] = str(fix)[:500]
    for s in (d.get("stages") or [])[:8]:
        out["stages"].append({k: s.get(k) for k in ("key", "label", "rate_pct", "status") if k in s})
    return out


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
        return f"booked {f.get('appointments', 'n/a')}, showed {f.get('showed', 'n/a')}, won {f.get('won', 'n/a')}."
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


def voice(scan):
    """Deterministic, in-voice read of diagnose(). No lesson titles, no source tags."""
    used = [s["name"] for s in scan.get("sources") or [] if s.get("status") == "used"]
    names = {"profile": "your profile", "checkins": "your check-ins", "crm": "your CRM", "website": "your site",
             "calls": "your calls", "ads": "your ad history", "leads": "your leads"}
    lead = "Read " + ", ".join(names.get(n, n) for n in used) + "." if used else "I don't have live numbers on file yet."
    diag = scan.get("diagnosis") or {}
    bn = diag.get("bottleneck")
    if not bn:
        asks = missing_asks(scan)
        extra = " ".join(asks) if asks else "Paste the five funnel numbers and I'll run the maths."
        return f"Listen. {lead} I won't guess the bottleneck without the maths. {extra} Let's go."
    rate = bn.get("rate_pct")
    rate_s = f"{rate}%" if rate is not None else "no rate yet"
    fix = (diag.get("fix") or "Fix that one stage before you touch anything else.").split(". ")[0].rstrip(".") + "."
    ignore = "Ignore every other stage until this one moves."
    cost = "Leaving it costs you the deals that die at this step, every week you wait."
    return (f"Listen. {lead} The bottleneck is {bn.get('label') or 'the weakest stage'} at {rate_s}. "
            f"{fix} Test it for 7 days and watch that one number. {ignore} {cost} Let's go.")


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
        "label": scan.get("label") or "Your numbers.",
        "outbound": inp.get("outbound") or {},
        "webinar": inp.get("webinar") or {},
        "ads": inp.get("ads") or {},
        "sources": [{"name": s["name"], "status": s["status"]} for s in scan.get("sources") or []],
        "asks": missing_asks(scan),
    }
