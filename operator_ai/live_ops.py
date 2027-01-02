"""Real-owner versions of the rows that used to run on the demo cohort (SPEC §12 rows 5, 6, 10, 13, 31, 32, 35, 37).

Sources are Junior's own files, read-only, through live_data: lead tracker, send log, dossier Score lines, the Skool level log
(numbers only; notes never read) and the offer/bio strategy doc. Prospects appear only as anonymous ids (live_data.pid); member
counts only, no member names exist in any source. Zero AI: every number is counted, every flag is a stated rule."""
from . import plurals as _pl
import datetime as dt, re
from pathlib import Path
from . import db, live_data as L, settings

def STRATEGY():
    from . import tenancy
    if tenancy.is_client(): return Path("/nonexistent/owner-only")   # the owner's strategy doc is never read for a client tenant
    return Path(__import__("os").environ.get("OPERATOR_LIVE_STRATEGY", "/workspace/strategy/offer_and_bio_2026-10-18.md"))

PRODUCTION_VALUES = ("production", "prod", "live")
def production():
    """True on a production deployment: OPERATOR_ENV=production|prod|live set EXPLICITLY. Nothing infers production from
    hostnames or cookies, and nothing turns it off once set: development/test seed, reset, sample and simulate paths are refused."""
    return (__import__("os").environ.get("OPERATOR_ENV") or "").strip().lower() in PRODUCTION_VALUES

def real():
    """True on the real owner's database (split mode), and on EVERY non-demo database of a production deployment (so a production
    box accidentally left in the legacy single-file layout still behaves as real: no demo prefill, no demo rows shown).
    The demo database and legacy single-file tests (not production) keep the demo behaviour."""
    if db.is_demo_db(): return False
    return db.split() or production()

def no_fakes():
    """True wherever fictional sample rows must never be seeded or shown: the real owner database, every non-legacy tenant and
    everything in production. Only the pitch demo database and the legacy single-file test mode (outside production) keep the
    labelled practice fixtures."""
    if real() or production(): return True
    try:
        from . import tenancy
        t = tenancy.current()
        return bool(t and not t.get("legacy"))
    except Exception:
        return False

# ---------------------------------------------------------------- production isolation (addendum section 17)
# Every route that seeds, resets, samples or simulates fictional data is development/test scoped. In production
# (OPERATOR_ENV=production) the guard below answers 403 before the request reaches any handler or database. The list is
# explicit (reviewable) and tests/test_production_isolation.py fails if a new demo/seed/sample/simulate/practice route is added
# without being classified here or in DEV_REVIEWED_ALLOWED.
import re as _re
DEV_ONLY = [   # (methods, path regex, what it would fabricate)
    ({"POST"}, r"/api/auth/demo", "signs into the fictional pitch-demo workspace"),
    ({"POST", "GET"}, r"/api/auth/sample", "signs into the shared fictional sample workspace"),
    ({"POST"}, r"/api/demo/reset", "rebuilds the fictional demo cohort, leads and drafts"),
    ({"POST"}, r"/api/demo/run", "runs the end-to-end DEMO pipeline (fictional lead, mock ads)"),
    ({"POST", "GET"}, r"/api/burst(/.*)?", "creates hundreds of fictional DEMO leads (load demo)"),
    ({"POST"}, r"/api/ads/practice/reset", "re-seeds the mock practice ad account"),
    ({"POST"}, r"/api/profile/demo", "writes the fictional DEMO business profile"),
    ({"POST"}, r"/api/builder/reset", "resets the AI-departments pitch demo"),
    ({"POST"}, r"/api/outreach/practice/run", "creates fictional practice prospects and a mock outreach loop"),
    ({"POST"}, r"/api/outreach/loops/[^/]+/practice", "advances a loop with simulated prospect events"),
    ({"POST"}, r"/api/channels/[a-z]+/simulate", "injects simulated inbound channel messages"),
    ({"POST"}, r"/api/voice/phone/simulate", "injects a simulated phone call"),
    ({"POST"}, r"/api/owner/members/simulate-payment", "creates a member from a simulated payment"),
    ({"POST"}, r"/api/payments/mock/webhook", "accepts mock-signed payment events (fictional revenue/members)"),
    ({"GET"}, r"/api/mbang/ads-analysis/demo-thumb/[^/]+\.svg", "serves generated DEMO creative thumbnails of the fixture ad account"),
]
# Routes whose names match the audit words but which are NOT fixtures (reviewed; see docs/PRODUCTION_DATA_AUDIT.md).
DEV_REVIEWED_ALLOWED = {
    "/api/auth/reset/start": "password reset for a real account", "/api/auth/reset/verify": "password reset for a real account",
    "/api/tenant/voice/reset": "member resets their own voice settings", "/api/buyers/reset-code": "owner rotates a real join code",
    "/api/auth/reset": "password reset for a real account",
    "/api/owner/judgement/{rule_id}/reset": "owner resets one Autopilot rule to its default (JI-05; owner only, audited)",
    "/api/autopilot/rules/{rule_id}/reset": "workspace owner resets one of their own Autopilot rules to its default (L-09; own workspace, audited)",
    "/api/ops/practice-plan": "the member's own sales practice/training plan (real data, not a fixture)",
    "/api/ops/practice-plan/{action}": "the member's own sales practice/training plan (real data, not a fixture)",
    "/api/mbang/exec/areas/{aid}/practice": "explicit, per-area, labelled PRACTICE opt-in (off by default; never counted as live). "
                                            "Policy flag for Builder/Junior: move to DEV_ONLY if production must not offer practice mode",
    "/api/diagnostic/demo": "returns live_ops.prefill (real data) whenever live_ops.real(), which is always true in production",
    "/api/coaching/demo": "returns live_ops.prefill (real data) whenever live_ops.real(), which is always true in production",
    # P9 #12 member practice (operator_ai/member_practice.py): the member's own sales drills, text roasts of their own docs, text-only
    # rehearsal and opener practice. Real member work in their own workspace, nothing fictional is seeded and nothing is sent.
    "/api/practice/drills": "the member's own sales drills (real data, own workspace)", "/api/practice/drills/{cid}": "grades the member's own drill answer",
    "/api/practice/roast": "critiques the member's own pasted copy", "/api/practice/roast/docs": "lists the member's own docs to critique",
    "/api/practice/rehearsal": "text-only call rehearsal for the member (no paid transcription, nothing sent)",
    "/api/practice/openers": "the member's own opener practice (drafts only)",
    "/api/practice/roleplay": "the member's own offer, price and objections for a role-play brief (own workspace, read only)",
}
_DEV_RX = [(m, _re.compile(rx + r"/?"), why) for m, rx, why in DEV_ONLY]

def production_refusal(method, path):
    """The reason a request must be refused in production, or None. Pure function of (method, path) and OPERATOR_ENV."""
    if not production(): return None
    for methods, rx, why in _DEV_RX:
        if method.upper() in methods and rx.fullmatch(path or ""):
            return f"Development/test only: this route {why}. It is switched off in production (OPERATOR_ENV=production)."
    return None

class ProductionRefused(PermissionError):
    pass

def require_dev(what):
    """Defence in depth for seeders/resetters called outside HTTP (startup, scripts, background jobs)."""
    if production():
        raise ProductionRefused(f"refused in production (OPERATOR_ENV=production): {what} creates fictional data and is development/test only")

def install_production_guard(app):
    """Adds a pure-ASGI guard (outermost) that answers 403 for DEV_ONLY routes in production. Idempotent."""
    if getattr(app.state, "production_guard", False): return False
    import json as _json
    class _Guard:
        def __init__(self, inner): self.inner = inner
        async def __call__(self, scope, receive, send):
            if scope.get("type") == "http":
                why = production_refusal(scope.get("method", "GET"), scope.get("path", ""))
                if why:
                    body = _json.dumps({"detail": why, "production": True, "route_class": "dev_only"}).encode()
                    await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
                    await send({"type": "http.response.body", "body": body}); return
            await self.inner(scope, receive, send)
    app.add_middleware(_Guard); app.state.production_guard = True
    return True

def _d(s):
    try: return dt.datetime.fromisoformat(str(s)[:16].replace(" ", "T"))
    except ValueError: return None
def _week(d): y, w, _ = d.isocalendar(); return f"{y}-W{w:02d}"

# ---------------------------------------------------------------- row 5: business profile from the strategy doc + Skool
def profile_from_sources():
    """Fields Junior already wrote down. Each carries its source; every field stays editable on the Profile screen. No price (no-price rule)."""
    f, src = {}, {}
    try: t = STRATEGY().read_text(encoding="utf-8", errors="ignore")
    except OSError: t = ""
    def grab(key, pat, fmt=lambda m: m.group(1).strip(), where="offer_and_bio_2026-10-18.md"):
        m = re.search(pat, t, re.S | re.M)
        if m: f[key] = re.sub(r"\s+", " ", fmt(m))[:300]; src[key] = where
    grab("offer", r"\*\*Name:\s*(.+?)\*\*")
    grab("business_name", r"\*\*Name:\s*(.+?)\*\*")
    grab("mechanism", r"front end = \"?(.+?)\"?\.\s")
    grab("result", r"\*\*Promise[^*]*\*\*\s*\"(.+?)\"")
    grab("avatar", r"\*\*Who it's for:\*\*\s*(.+?)\.\s")
    grab("website", r"profile link is (https://\S+?)\.?\s")
    grab("deliverables", r"Back end = (.+?)\.\n")
    pillars = re.findall(r"^\d\.\s\*\*(Roots|Trunk|Fruit):\s*([^*]+)\.\*\*", t, re.M)
    if pillars: f["niche"] = "coaches and creators: " + " → ".join(p[1].strip() for p in pillars); src["niche"] = "offer_and_bio_2026-10-18.md (3 pillars)"
    if "DM \"SCALE\"" in t or "DM SCALE" in t: f["channels"] = "Instagram (DM SCALE), Skool"; src["channels"] = "offer_and_bio_2026-10-18.md §2"
    if "profile → DM SCALE → call → 1:1" in t: f["funnel"] = "profile → DM SCALE → call → 1:1, Skool as the DIY path"; src["funnel"] = "offer_and_bio_2026-10-18.md §2"
    f["crm"] = "lead tracker (spreadsheet) + send log"; src["crm"] = "growthops lead tracker"
    sa = L.setter_audit(); n = len([s for s in sa.get("counts", []) if s["name"] != "unrecorded"])
    if n: f["team"] = f"{n} sender{'s' if n != 1 else ''} on outreach"; src["team"] = "lead tracker Sender column (counted)"
    fu = L.funnel()
    if fu["sent"]:
        f["close_rate"] = round(100 * fu["closed"] / fu["showed"], 1) if fu["showed"] else None
        f["show_rate"] = round(100 * fu["showed"] / fu["booked"], 1) if fu["booked"] else None
        for k in ("close_rate", "show_rate"):
            if f[k] is None: f.pop(k)
            else: src[k] = "lead tracker (counted)"
        f["bottleneck"] = (L.diagnostic().get("bottleneck") or {}).get("label") or ""; src["bottleneck"] = "Live funnel diagnosis"
        if not f["bottleneck"]: f.pop("bottleneck"); src.pop("bottleneck")
    sk = L.skool()["latest"]
    if sk:
        f["community"] = f"Skool: {int(sk['members'] or 0)} members, {sk['engagement_pct'] or 0:.0f}% engagement, {sk['conversion_pct'] or 0:.1f}% about-page conversion"
        src["community"] = f"Skool level log ({sk['at']})"
    return {"fields": f, "sources": src, "editable": True, "price_note": "Price left blank on purpose: outreach copy never states a price.",
            "label": "Filled from your own files. Every field is editable; saving replaces it."}

# ---------------------------------------------------------------- weekly numbers (rows 37, 31; feature 3)
def weekly(weeks=8):
    ps = L.prospects(); by = {}
    def bump(w, k, n=1):
        r = by.setdefault(w, {"week": w, "sends_logged": 0, "first_dms": 0, "replied": 0, "quality_conversation": 0, "link_sent": 0, "booked": 0, "showed": 0, "closed": 0}); r[k] += n
    for r in L._rows(L.SEND_LOG()):
        d = _d(f"{r.get('date')} {r.get('time_uk') or '00:00'}")
        if d and L._is_sent(r):
            bump(_week(d), "sends_logged")
            w = by[_week(d)].setdefault("sends_by_account", {}); a = L._acct(r); w[a] = w.get(a, 0) + 1
    trk = {L.pid(r.get("IG handle") or ""): r for r in L._rows(L.TRACKER())}
    for p in ps:
        if not p["stages"]["sent"]: continue
        r = trk.get(p["id"], {}); d = L._date(r.get("DM sent at")) or _d(p["last_touch"] or "")
        if not d: continue
        w = _week(d); bump(w, "first_dms")
        for k in ("replied", "quality_conversation", "link_sent", "booked", "showed", "closed"):
            if p["stages"][k]: bump(w, k)
    sk = {}
    for s in L.skool()["series"]:
        d = _d(s["at"])
        if d: sk[_week(d)] = s
    for w, s in sk.items():
        r = by.setdefault(w, {"week": w, "sends_logged": 0, "first_dms": 0, "replied": 0, "quality_conversation": 0, "link_sent": 0, "booked": 0, "showed": 0, "closed": 0})
        r["skool_members"] = s["members"]; r["skool_engagement_pct"] = s["engagement_pct"]; r["skool_conversion_pct"] = s["conversion_pct"]
    rows = sorted(by.values(), key=lambda r: r["week"])[-weeks:]
    for r in rows: r["reply_rate"] = round(100 * r["replied"] / r["first_dms"], 1) if r["first_dms"] else None
    return rows

TARGETS = {"sends_per_week": 25, "replies_per_week": 3, "booked_per_week": 1, "skool_engagement_pct": 20}
def targets(): t = dict(TARGETS); t.update(settings.get("owner_targets", {}) or {}); return t

# ---------------------------------------------------------------- row 37: accountability on Junior's own numbers
def accountability():
    w = weekly(8); t = targets(); now = _week(dt.datetime.now())
    cur = next((r for r in w if r["week"] == now), {"week": now, "sends_logged": 0, "first_dms": 0, "replied": 0, "booked": 0})
    # Fix 13 Nov (billing/accountability P1): a workspace with no send/reply/booking history yet is a fresh start, not a failing
    # student. No risk score, no flags; the editable-targets note is the primary message.
    if not any((r.get("sends_logged") or r.get("first_dms") or r.get("replied") or r.get("booked")) for r in w) and not L.paused():
        return {"subject": "owner (your own numbers)", "week": now, "level": "none", "risk": 0, "flags": [], "weeks": w, "targets": t,
                "students": 0, "high_risk": 0, "medium_risk": 0, "empty": True, "source": "send log + lead tracker (nothing logged yet)",
                "note": "Nothing logged yet. Targets are yours to edit; they are not programme benchmarks. Your weekly picture appears here once you log sends, replies or bookings."}
    flags, score = [], 0
    sends = max(cur.get("sends_logged", 0), cur.get("first_dms", 0))
    dow = dt.datetime.now().isoweekday(); pace = t["sends_per_week"] * min(dow, 5) / 5
    if sends < pace: score += 35; flags.append(f"{sends} sends this week against a pace of {pace:.0f} (target {t['sends_per_week']}/week)")
    if cur.get("replied", 0) < t["replies_per_week"] and dow >= 4: score += 20; flags.append(f"{cur.get('replied', 0)} replies this week (target {t['replies_per_week']})")
    if cur.get("booked", 0) < t["booked_per_week"] and dow >= 5: score += 15; flags.append(f"{cur.get('booked', 0)} calls booked this week (target {t['booked_per_week']})")
    sk = L.skool()["latest"]
    if sk and (sk["engagement_pct"] or 0) < t["skool_engagement_pct"]: score += 15; flags.append(f"Skool engagement {sk['engagement_pct']:.0f}% (target {t['skool_engagement_pct']}%)")
    if L.paused(): flags.append("DM pause is ON: sends are expected to be 0 while it stays on"); score = max(0, score - 35)
    sa = L.setter_audit(); over = [d for d in sa.get("sends_per_day", []) if d["over_cap"]][-7:]
    if over: flags.append(f"{_pl.n(len(over), 'day')} over the 5-a-day account-safety cap (latest {over[-1]['date']})"); score += 15
    level = "high" if score >= 50 else "medium" if score >= 25 else "low"
    return {"subject": "owner (your own numbers)", "week": now, "level": level, "risk": min(score, 100), "flags": flags, "weeks": w, "targets": t,
            "students": 0, "high_risk": int(level == "high"), "medium_risk": int(level == "medium"),
            "source": "send log + lead tracker + Skool level log (counts only)", "note": "Targets are yours to edit; they are not programme benchmarks."}

# ---------------------------------------------------------------- row 31: engagement alerts from Skool + tracker
def alerts():
    out = []; ser = L.skool()["series"]; t = targets()
    def add(sev, kind, msg, src): out.append({"severity": sev, "kind": kind, "message": msg, "source": src})
    if ser:
        last = ser[-1]; prev = next((s for s in reversed(ser[:-1]) if (_d(last["at"]) or dt.datetime.now()) - (_d(s["at"]) or dt.datetime.now()) >= dt.timedelta(days=6)), ser[0])
        for k, lab, drop in (("engagement_pct", "Skool engagement", 5), ("conversion_pct", "about-page conversion", 1), ("members", "Skool members", 1)):
            a, b = prev.get(k), last.get(k)
            if a is not None and b is not None and b <= a - drop: add("high" if k == "members" else "medium", "skool_drop", f"{lab} is down. Recorded on {prev['at'][:10]}: {a:g}. Latest reading: {b:g}", "Skool level log")
        if (last.get("engagement_pct") or 0) < t["skool_engagement_pct"]: add("medium", "skool_low", f"Skool engagement {last['engagement_pct']:g}% is under your {t['skool_engagement_pct']}% target", "Skool level log")
        age = (dt.datetime.now() - (_d(last["at"]) or dt.datetime.now())).days
        if age >= 3: add("low", "stale", f"Skool log last updated {age} days ago", "Skool level log")
    ps = L.prospects()
    hot = [p for p in ps if p["stages"]["replied"] and not p["stages"]["link_sent"] and not p["stages"]["closed"] and p["outcome"] != "negative" and (p["days_quiet"] or 0) >= 2]
    if hot: add("high", "reply_waiting", f"{_pl.n(len(hot), 'prospect')} replied and have waited 2+ days for a next step: " + ", ".join(p["id"] for p in hot[:8]), "lead tracker")
    nos = [p for p in ps if p["stages"]["booked"] and not p["stages"]["showed"] and not p["stages"]["closed"]]
    if nos: add("high", "no_show", f"{_pl.n(len(nos), 'booked call')} without a show recorded: " + ", ".join(p["id"] for p in nos[:8]), "lead tracker")
    unclear = sum(p["unclear"] for p in ps)
    if unclear: add("low", "data", f"{_pl.n(unclear, 'tracker row')} {_pl.verb(unclear, 'has', 'have')} free text in a Y/N column; their stages are uncertain", "lead tracker")
    sa = L.setter_audit()
    if sa.get("warnings_logged"): add("medium", "send_warnings", f"{_pl.n(sa['warnings_logged'], 'send')} logged with a platform warning", "send log")
    if L.paused(): add("medium", "paused", "DM pause is ON (DM_PAUSE.flag present): nothing should be sent", "DM_PAUSE.flag")
    rank = {"high": 0, "medium": 1, "low": 2}; out.sort(key=lambda a: rank[a["severity"]])
    return {"alerts": out, "count": len(out), "combines": "Skool level log + lead tracker + send log (counts and anonymous ids only)", "live": True}

def digest_body():
    a = alerts(); acc = accountability()
    lines = [f"Weekly owner digest ({acc['week']})", "", f"Your week: {acc['level']} risk" + (": " + "; ".join(acc["flags"]) if acc["flags"] else ": on track"), ""]
    lines += [f"- [{x['severity']}] {x['message']}" for x in a["alerts"][:15]] or ["- No alerts."]
    return "\n".join(lines), a["count"]

# ---------------------------------------------------------------- row 32: onboarding from new Skool members
WELCOME = ("Welcome to the community. Read the welcome guide, then post one line in the intro thread: what you sell and the "
           "one number you want to move this month. Weekly live teardowns are where the questions get answered.")
def onboarding():
    ser = L.skool()["series"]; joins = []
    for a, b in zip(ser, ser[1:]):
        if a.get("members") is not None and b.get("members") is not None and b["members"] > a["members"]:
            joins.append({"at": b["at"], "new_members": int(b["members"] - a["members"]), "members_after": int(b["members"])})
    seen = float((settings.get("onboarding_seen_members") or 0))
    latest = int(ser[-1]["members"]) if ser and ser[-1].get("members") is not None else 0
    pending = max(0, latest - int(seen)) if seen else (joins[-1]["new_members"] if joins else 0)
    plan = ["Day 0: welcome post in Skool naming no one (you post it yourself)", "Day 1: point to Start Here + the intro thread",
            "Day 3: invite to the next live teardown", "Day 7: check the level log: did engagement move? If not, a nudge post"]
    return {"joins": joins[-12:], "members": latest, "pending_welcome": pending, "plan": plan, "welcome_draft": WELCOME,
            "privacy": "The Skool log holds counts only, so onboarding works on counts: no member is named.", "source": "Skool level log", "live": True}

def mark_onboarded(by):
    ser = L.skool()["series"]; n = int(ser[-1]["members"]) if ser and ser[-1].get("members") is not None else 0
    settings.put("onboarding_seen_members", n); db.audit(by, "onboarding_marked", "skool", f"members={n}"); return onboarding()

# ---------------------------------------------------------------- rows 6, 10, 13, 35: form prefill from Live
def prefill(kind):
    p = profile_from_sources()["fields"]; fu = L.funnel(); sk = L.skool()["latest"] or {}
    src = "Filled from your live data (lead tracker, send log, Skool log, offer doc). Edit before running."
    if kind == "diagnostic":
        return {"label": src, "demo": False, "outbound": {k: fu[k] for k in ("sent", "opened", "quality_conversation", "link_sent", "booked", "showed", "closed")} | {"channel": "cold"}}
    if kind == "webinar_ops":
        fu2 = L.funnel(); show = round(fu2["showed"] / fu2["booked"], 2) if fu2["booked"] else None
        return {"label": src + " Show rate is your call show rate when you have one, otherwise a stated 0.3 assumption. Ad costs need the Meta Business Manager admin login.", "demo": False,
                "fields": {"title": f"{p.get('offer', 'Your')} workshop", "registrants": 0, "days_left": 7,
                           "daily_registrations": round((sk.get("signups_30d") or 0) / 30, 1), "show_rate": show if show is not None else 0.3, "length_min": 75},
                "assumptions": [] if show is not None else ["show_rate 0.3 is an assumption (no booked calls with a show recorded yet)"]}
    if kind in ("webinar_funnel", "vsl"):
        return {"label": src + " Ads cost lines need the Meta Business Manager admin login.", "demo": False,
                "funnel": {"visitors": sk.get("visitors_30d"), "signups": sk.get("signups_30d"), "conversion_pct": sk.get("conversion_pct")},
                "offer": p.get("offer", ""), "avatar": p.get("avatar", ""), "result": p.get("result", ""), "mechanism": p.get("mechanism", "")}
    if kind == "ads_brief":
        return {"label": src, "demo": False, "brief": ": ".join(filter(None, (p.get("offer"), p.get("funnel")))) if p.get("offer") else ""}
    if kind == "chain":
        return {"label": src, "demo": False, "profile": p}
    if kind == "coaching":
        return {"label": "Paste one of your own scripts or DMs. Your latest sent openers are listed below (no names).", "demo": False, "kinds": None,
                "examples": [{"kind": "dm", "label": f"Opener: {o['opener']}", "text": o["example"]} for o in opener_examples()[:4]]}
    if kind == "brief":
        return {"label": src + " Free-text strategy needs AI budget.", "demo": False, "topic": p.get("offer", ""), "facts": list(filter(None, [p.get("community"), p.get("bottleneck")]))}
    return {"label": "Nothing to pre-fill for this form from your data: start blank.", "demo": False}

def opener_examples():
    """Distinct opening moves from the tracker with their preview line, names removed. Used for the critique/coaching prefill."""
    seen, out = set(), []
    for r in L._rows(L.TRACKER()):
        o = (r.get("Opening move") or "").strip(); pv = (r.get("Preview line (first ~40 chars)") or "").strip()
        if not o or o in seen or not pv: continue
        seen.add(o); out.append({"opener": o[:60], "example": _anon(pv, r)})
    return out

def _anon(text, r):
    for k in ("Business name", "IG handle"):
        v = (r.get(k) or "").strip().lstrip("@")
        if v: text = re.sub(re.escape(v), "[name]", text, flags=re.I)
        for part in v.split():
            if len(part) > 2: text = re.sub(r"\b" + re.escape(part) + r"\b", "[name]", text, flags=re.I)
    return re.sub(r"^(hey|hi|hello|yo)\s+[A-Z][a-z]+", r"\1 [name]", text, flags=re.I)

# ---------------------------------------------------------------- row 8: Live-change trigger fingerprint
def fingerprint():
    out = {}
    for s in L.sources(): out[s["key"]] = f"{s['rows']}|{s['updated']}"
    return out

# ---------------------------------------------------------------- row 13: the webinar chain on the owner's own offer
def chain_student():
    from . import console
    p = profile_from_sources()["fields"]; t = ""
    try: t = STRATEGY().read_text(encoding="utf-8", errors="ignore")
    except OSError: pass
    pillars = [f"{a}: {b.strip()}" for a, b in re.findall(r"^\d\.\s\*\*(Roots|Trunk|Fruit):\s*([^*]+)\.\*\*", t, re.M)] or ["the niche", "the AI departments", "the conversion engine"]
    host = console.owner_name()
    return {"demo": False, "label": "Your own offer, from your offer doc and Live data. Drafts only; nothing is published.",
            "name": "Your workshop", "brand": p.get("offer") or "Your offer", "host": host,
            "host_bio": f"{host} builds the growth engine behind coaching and creator businesses (edit this line before use).",
            "avatar": "coaches and creators who already have an offer", "result": "turn attention into booked calls and sales",
            "pain": "buying content, AI and funnels from three separate people whose handoffs leak", "mechanism": re.sub(r"^The\s+", "", p.get("mechanism") or p.get("offer") or "your method"),
            "steps": pillars, "timeframe_days": 90, "emotional": "stop guessing which part of the engine is broken",
            "not_for": "anyone without an offer yet (they start in the Skool community)", "offer": p.get("offer") or "Your offer", "price": None,
            "deliverables": [x.strip() for x in re.split(r",\s*(?:and\s+)?", p.get("deliverables") or "a weekly build call, a live funnel teardown, the shared dashboard") if x.strip()],
            "date": "date to be set", "time": "time to be set", "community": "Skool community", "replay_hours": 72,
            "old_way": "more content, another tool or another agency", "new_way": "one system where the niche, the AI and the funnel feed each other",
            "pillar2_say": "Show one AI department working on a real task (labelled demo if it's a demo); give one quick win they can set up tonight.",
            "ready_to": "who already have an offer and some audience", "live_bonus": "the 1-page funnel leak checklist", "replay_focus": "funnel leak"}
