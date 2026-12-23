"""addendum c87a9f85 section 0c, OB-1 ... OB-9: the operator brain. Every running job is a loop, not a one-shot build:

    measure (read the real account) -> diagnose the stage -> pick the play from the training (playbook.py) -> act -> read it back
    -> write down why on the member's timeline -> schedule the next check.

* OB-1  one loop per job (ads daily; funnel, webinar, outreach and organic on their own schedule) until the member pauses it.
* OB-2  every decision cites its playbook rule (lesson file + line in the internal trail, a neutral lesson title for the member) or
        is labelled "judgement, not from a lesson" and takes the conservative option.
* OB-3  each decision writes one plain-English timeline entry in MBang AI's voice. Every number in it is a value that was read from
        the account (or the member's own target / cap / the taught step), recorded with the decision (provenance, as P0-7).
* OB-4  reads and changes go through a connector for the member's own account. Changes are read back; a change that didn't take is
        reported as such, never as done. No connected account -> one honest BLOCKED step, 0 credits, resumes when connected.
* OB-5  internal steps never ask. Pausing, publishing and sending wait in the approval queue (or, in PRACTICE mode under the
        member's standing approval, a pause runs without a tap). Every budget raise waits for a tap until Junior switches standing
        spend approval (d4) on. Outside the member's caps, a platform warning, or a spend spike: stop and ask.
* OB-6  kill / fix / scale thresholds are data (playbook.RULES); no decision on too little data.
* OB-7  diagnosis names the stage (traffic, click-through, opt-in, show-up, reply) from real numbers before acting.
* OB-8  winners and losers are remembered per member and the next fix starts from the best one so far.
* OB-9  weekly operator report: what I did, what worked, what I killed, what I'm scaling, what's next, what needs you.
No AI calls here: the loop costs no credits."""
from __future__ import annotations

import hashlib
import json
import re
import statistics
import time

from fastapi import APIRouter, Body, Depends, HTTPException

from . import auth, db, playbook, revenue_actions

DAY = 86400.0
EVERY = {"ads": 1.0, "funnel": 1.0, "webinar": 1.0, "outreach": 1.0, "organic": 1.0}   # days between checks
STANDING_SPEND = False   # d4 is Junior's switch: until it's on, every budget raise waits for the owner's tap
SPIKE = 1.5              # judgement default (ap.j.spike); the live value comes from judgement.get, owner-editable (JI-05)


def is_spike(spend, budget):
    """JI-05: a day's spend above the owner's ap.j.spike multiple (default 1.5x) of the daily budget is a spike."""
    try:
        from . import judgement
        x = float(judgement.value("ap.j.spike", "x", SPIKE))
    except Exception: x = SPIKE
    return float(spend or 0) > x * float(budget or 0)


def scale_step():
    """JI-05: the owner's largest single scaling step (ap.j.max_step_default), kept inside the playbook's 10-30% range."""
    base = playbook.rule("ads.scale")["step_pct"]
    try:
        from . import judgement
        v = float(judgement.value("ap.j.max_step_default", "pct", base))
    except Exception: v = float(base)
    lo, hi = playbook.rule("ads.scale").get("step_range", [10, 30])
    return int(v) if float(v).is_integer() and lo <= v <= hi else max(lo, min(hi, v))


def pause_standing_on():
    """JI-05: ap.j.pause_standing. Off = even a practice pause under standing approval waits for a tap."""
    try:
        from . import judgement
        return bool(judgement.value("ap.j.pause_standing", "on", True))
    except Exception: return True


def readback_tolerance():
    """JI-05: ap.j.budget_readback_tolerance (% of the target a read-back may differ by)."""
    try:
        from . import judgement
        return float(judgement.value("ap.j.budget_readback_tolerance", "pct", 20))
    except Exception: return 20.0
AREA = {"ads": "meta_ads", "funnel": "hosting", "webinar": "hosting", "outreach": "social_meta", "organic": "social_meta"}
# MASTER_ALL NEW-09: a connect target is a provider id /api/oauth/<id>/start accepts (Meta -> 303 to Facebook Login); a domain whose
# reader isn't built has none (it says so instead of sending the member to a dead end).
CONNECT = {"ads": "meta", "funnel": None, "webinar": None, "outreach": None, "organic": None}
SYM = {"USD": "$", "GBP": "£", "EUR": "€", "AUD": "A$", "CAD": "C$"}

router = APIRouter()
auth.ACCESS["operator"] = set(auth.ROLES)


# ================================================================ storage
def init():
    db.x("CREATE TABLE IF NOT EXISTS brain_jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, member TEXT, domain TEXT, name TEXT, goal TEXT, caps TEXT, "
         "source TEXT, mode TEXT DEFAULT 'practice', status TEXT, blocked TEXT, next_check REAL, started REAL, created REAL, updated REAL)")
    db.x("CREATE TABLE IF NOT EXISTS brain_snaps(job_id INTEGER, day INTEGER, variant TEXT, data TEXT, ts REAL, PRIMARY KEY(job_id, day, variant))")
    # AP-20: the platform's own per-day rows, upserted by (object, date) so a restated day replaces the old numbers
    db.x("CREATE TABLE IF NOT EXISTS brain_daily(job_id INTEGER, variant TEXT, date TEXT, day INTEGER, data TEXT, ts REAL, PRIMARY KEY(job_id, variant, date))")
    db.x("CREATE TABLE IF NOT EXISTS brain_decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER, ts REAL, day INTEGER, stage TEXT, "
         "variant TEXT, rule TEXT, trail TEXT, action TEXT, params TEXT, shown TEXT, approval TEXT, queue_id INTEGER, status TEXT, readback TEXT, entry TEXT)")
    db.x("CREATE TABLE IF NOT EXISTS brain_memory(id INTEGER PRIMARY KEY AUTOINCREMENT, member TEXT, domain TEXT, kind TEXT, value TEXT, "
         "outcome TEXT, metric TEXT, score REAL, ts REAL)")
    db.x("CREATE TABLE IF NOT EXISTS brain_sandbox(job_id INTEGER, variant TEXT, status TEXT, budget REAL, since_day INTEGER, PRIMARY KEY(job_id, variant))")


def _j(v, d=None):
    try: return json.loads(v) if isinstance(v, str) and v else (v if v is not None else d)
    except ValueError: return d


def job(jid):
    init(); r = db.q("SELECT * FROM brain_jobs WHERE id=?", (jid,), one=True)
    if not r: return None
    r = dict(r)
    for k in ("goal", "caps", "source", "blocked"): r[k] = _j(r[k], {})
    return r


def _set(jid, **f):
    f["updated"] = time.time()
    db.x("UPDATE brain_jobs SET " + ",".join(f"{k}=?" for k in f) + " WHERE id=?",
         tuple(json.dumps(v) if isinstance(v, (dict, list)) else v for v in f.values()) + (jid,))


def decisions(jid):
    init(); out = []
    for r in db.q("SELECT * FROM brain_decisions WHERE job_id=? ORDER BY id", (jid,)):
        r = dict(r)
        for k in ("trail", "params", "shown", "readback"): r[k] = _j(r[k], {})
        out.append(r)
    return out


# ================================================================ connectors (OB-4)
class Blocked(Exception):
    def __init__(self, reason, connect=None, not_built=False):
        super().__init__(reason); self.reason = reason; self.connect = connect; self.not_built = not_built


class Sandbox:
    """Scripted metrics for tests and the practice account: {"variants": {vid: {"name", "budget", "status", "days": [{counters}]}},
    "warnings": {"<day>": ["..."]}}. Counters accrue only while the variant is ACTIVE; status / budget changes persist per job."""
    mode = "practice"

    def __init__(self, jid, spec):
        self.jid, self.spec = jid, spec

    def connected(self): return True

    def _st(self, vid):
        r = db.q("SELECT * FROM brain_sandbox WHERE job_id=? AND variant=?", (self.jid, vid), one=True)
        v = self.spec["variants"][vid]
        return {"status": r["status"] if r else v.get("status", "ACTIVE"), "budget": r["budget"] if r else v.get("budget"), "since": r["since_day"] if r else None}

    def read(self, day):
        out = []
        for vid, v in self.spec["variants"].items():
            st = self._st(vid); tot = {}
            for d, row in enumerate(v.get("days") or []):
                if d >= day: break
                # a variant paused on day p accrues nothing from p on; one launched later accrues from its start day
                if st["status"] != "ACTIVE" and st["since"] is not None and d >= st["since"]: break
                if d < int(v.get("start", 0)): continue
                for k, x in row.items(): tot[k] = tot.get(k, 0) + x
            out.append({"id": vid, "name": v.get("name", vid), "status": st["status"], "budget": st["budget"], "angle": v.get("angle"), **tot})
        return {"variants": out, "warnings": list((self.spec.get("warnings") or {}).get(str(day - 1), [])), "currency": self.spec.get("currency", "USD")}

    def get(self, vid):
        st = self._st(vid); return {"id": vid, "status": st["status"], "budget": st["budget"]}

    def apply(self, op, vid, params, day):
        st = self._st(vid)
        status = "PAUSED" if op == "pause" else st["status"]
        budget = float(params["budget"]) if op == "set_budget" else st["budget"]
        db.x("INSERT OR REPLACE INTO brain_sandbox(job_id, variant, status, budget, since_day) VALUES(?,?,?,?,?)",
             (self.jid, vid, status, budget, day if op == "pause" else st["since"]))
        return self.get(vid)


class AdsAccount:
    """The member's ad account through the same adapter (and spend guard) as every other ad tool: Meta when its gates are open,
    the practice account otherwise. AP-20: a live account is read as the platform's own per-day rows (the last 3 full days in the
    account's time zone, re-read every check because platforms restate recent days); status and budget come from the object endpoints;
    money stays in the account currency. The practice account has no per-day rows, so its totals are diffed (labelled practice)."""
    REREAD = 3
    BAD_STATUS = ("DISAPPROVED", "WITH_ISSUES")

    def __init__(self, jid, spec):
        self.jid, self.spec = jid, spec
        from .adapters import ads as A
        from . import connectors
        try: self.ad = A.get_adapter(spec.get("account"))
        except connectors.NeedsLogin as e: raise Blocked(str(e), CONNECT["ads"])
        self.mode = "practice" if getattr(self.ad, "name", "mock") == "mock" or type(self.ad).__name__.startswith("Mock") else "live"

    def connected(self): return True

    def read(self, day, at=None):
        acct = self.ad.account() or {}
        cur = acct.get("currency") or "USD"
        if not hasattr(self.ad, "daily"):
            rows = self.ad.insights("adset")
            return {"variants": [{"id": r["id"], "name": r["name"], "status": r["status"], "budget": r.get("daily_budget"),
                                  "spend": float(r.get("spend") or 0), "impressions": int(r.get("impressions") or 0), "clicks": int(r.get("clicks") or 0),
                                  "results": int(r.get("booked_calls") or r.get("leads") or 0)} for r in rows],
                    "warnings": [], "currency": cur}
        import datetime as _dt
        verified = bool(acct.get("currency") and acct.get("timezone_name") and acct.get("id")
                        and str(acct["id"]).removeprefix("act_") == str(self.spec.get("account")).removeprefix("act_"))
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(acct.get("timezone_name") or "UTC")
        except Exception: tz, verified = _dt.timezone.utc, False
        start = _dt.datetime.fromtimestamp(float(job(self.jid)["started"]), tz).date()
        today = _dt.datetime.fromtimestamp(at,tz).date() if at is not None else start + _dt.timedelta(days=day)
        observations = {}
        since, until = today - _dt.timedelta(days=self.REREAD), today - _dt.timedelta(days=1)
        now = time.time()
        for r in self.ad.daily("adset", since.isoformat(), until.isoformat()) or []:
            if not r.get("id") or not r.get("date"): continue
            observations.setdefault(r["id"], []).append(r)
            rec = {"spend": float(r.get("spend") or 0), "impressions": int(r.get("impressions") or 0), "clicks": int(r.get("clicks") or 0),
                   "link_clicks": int(r.get("link_clicks") or 0), "leads": int(r.get("leads") or 0), "purchases": int(r.get("purchases") or 0),
                   "revenue": float(r.get("revenue") or 0), "results": int(r.get("leads") or 0), "results_source": "platform"}
            idx = (_dt.date.fromisoformat(r["date"]) - start).days
            db.x("INSERT OR REPLACE INTO brain_daily(job_id, variant, date, day, data, ts) VALUES(?,?,?,?,?,?)",
                 (self.jid, r["id"], r["date"], idx, json.dumps(rec), now))
        warnings = []
        st = acct.get("account_status")
        if st not in (None, 1, "1"):
            warnings.append(f"Your ad account is restricted on the platform ({acct.get('account_status_label') or st}).")
        camps = {o.get("id"): o for o in self.ad.list_objects("campaign") or []}
        out = []
        for o in self.ad.list_objects("adset") or []:
            eff = str(o.get("effective_status") or o.get("status") or "").upper()
            if eff in self.BAD_STATUS: warnings.append(f"{o.get('name')}: {eff.replace('_', ' ').lower()}.")
            budget = o.get("daily_budget")
            if budget is None: budget = (camps.get(o.get("parent")) or {}).get("daily_budget")   # CBO: the campaign holds the budget
            tot = {}
            for x in db.q("SELECT data FROM brain_daily WHERE job_id=? AND variant=?", (self.jid, o.get("id"))):
                for k, v in _j(x["data"], {}).items():
                    if isinstance(v, (int, float)): tot[k] = tot.get(k, 0) + v
            out.append({"id": o.get("id"), "name": o.get("name"), "status": eff or "UNKNOWN", "budget": budget, "shared_budget": o.get("daily_budget") is None, **tot})
        for o in self.ad.list_objects("ad") or []:
            eff = str(o.get("effective_status") or "").upper()
            if eff in self.BAD_STATUS: warnings.append(f"{o.get('name')}: {eff.replace('_', ' ').lower()}.")
        return {"variants": out, "warnings": warnings, "currency": cur, "observations": observations,
                "verified_account": verified, "dates": [(since + _dt.timedelta(days=i)).isoformat() for i in range(self.REREAD)]}

    def get(self, vid):
        r = self.ad.get(vid) or {}; return {"id": vid, "status": r.get("status"), "budget": r.get("daily_budget")}

    def apply(self, op, vid, params, day):
        if op == "pause": self.ad.set_status(vid, "PAUSED")
        elif op == "set_budget": self.ad.set_budget(vid, float(params["budget"]))
        return self.get(vid)


class WebinarRuns:
    """Our own hosted webinar: registrations, attendance and bookings per webinar (webinarrun.stats). Page visits aren't counted yet,
    so opt-in rate decisions wait (honest: no number is guessed)."""
    mode = "live"

    def __init__(self, jid, spec):
        self.jid, self.spec = jid, spec

    def connected(self): return True

    def read(self, day):
        from . import webinarrun
        out = []
        for slug in self.spec.get("slugs") or []:
            try: m = webinarrun.load(slug)   # AP-19: the module has load(slug) + stats(m); there is no get()
            except Exception: continue       # a webinar that no longer exists is skipped, never invented
            s = webinarrun.stats(m)
            title = ((m.get("copy") or {}).get("web") or {}).get("title") or m.get("title") or slug
            out.append({"id": slug, "name": title, "status": "ACTIVE", "budget": None, "regs": s["registered"],
                        "attended": s["attended"], "booked": s["booked"], "offer_clicks": s.get("offer_clicks", 0),
                        "applied": s.get("applied", 0), "replay": s.get("watched_replay", 0)})
        return {"variants": out, "warnings": [], "currency": self.spec.get("currency", "USD")}

    def get(self, vid): return {"id": vid, "status": "ACTIVE", "budget": None}

    def apply(self, op, vid, params, day): raise Blocked("Changing a webinar from here isn't built yet; the change is drafted for you.")


NOT_BUILT = {"funnel": "I can't run this part yet: the funnel page-visit reader isn't built.",
             "outreach": "I can't run this part yet: the reader for replies in your connected inbox isn't built.",
             "organic": "I can't run this part yet: the reader for your post stats isn't built.",
             "webinar": "I can't run this part yet: linking a goal to one of your webinars isn't built. Open the webinar to see its numbers."}


def _member_ad_account():
    """NEW-09: the member's connected Meta ad account, from the same connection store Meta uses. None when not connected."""
    try:
        from . import meta_ads
        c = meta_ads._conn() or {}
        return c.get("ad_account_id") if c.get("access_token") and c.get("ad_account_id") else None
    except Exception: return None


def connector(j):
    src = j.get("source") or {}
    kind = src.get("kind")
    if kind == "sandbox": return Sandbox(j["id"], src)
    if kind == "ads_account": return AdsAccount(j["id"], src)
    if kind == "webinar": return WebinarRuns(j["id"], src)
    if j["domain"] == "ads":   # NEW-09: resolved when the job is created and again at every check
        acct = _member_ad_account()
        if acct:
            src = {**src, "kind": "ads_account", "account": acct}
            db.x("UPDATE brain_jobs SET source=? WHERE id=?", (json.dumps(src), j["id"])); j["source"] = src
            return AdsAccount(j["id"], src)
        raise Blocked("Connect your Meta ad account so I can read the numbers.", CONNECT["ads"])
    raise Blocked(NOT_BUILT.get(j["domain"], "I can't run this part yet: its reader isn't built."), None, not_built=True)


# ================================================================ jobs
def start(member, domain, name, *, goal=None, caps=None, source=None, now=None):
    """A new job: no question asked beyond what onboarding already set (goal / caps). First check runs immediately."""
    if domain not in EVERY: raise ValueError("Unknown job type.")
    init(); now = time.time() if now is None else now
    from . import member_context
    if not isinstance(goal or {}, dict) or not isinstance(caps or {}, dict):
        raise ValueError("Send the goal and limits as fields.")
    goal = dict(goal or {})
    if domain == "ads":
        revenue_actions.validate(goal, caps or {})
    goal.pop("_draft_client", None)
    if member_context.FOR_CLIENT.get():
        goal["_draft_client"] = member_context.FOR_CLIENT.get()
    jid = db.x("INSERT INTO brain_jobs(member, domain, name, goal, caps, source, status, blocked, next_check, started, created, updated) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (member, domain, name[:80], json.dumps(goal or {}), json.dumps(caps or {}), json.dumps(source or {}),
                                                   "running", "{}", now, now, now, now))
    if not isinstance(jid, int):
        jid = db.q("SELECT MAX(id) n FROM brain_jobs", one=True)["n"]
    db.audit(member, "brain_job_start", f"brain:{jid}", f"{domain}: {name[:80]}")
    return jid


# LB-09 (F-12 + N10) / AP-07: a chat goal (or the Start card, or onboarding) starts the operator jobs for each measurable part.
_CUR = {"$": "USD", "£": "GBP", "€": "EUR"}
_DAILY = re.compile(r"([$£€])\s?(\d+(?:\.\d+)?)\s*(?:/|per|a)\s*day", re.I)
_MONTHLY = re.compile(r"([$£€])\s?(\d+(?:[.,]\d+)?)\s*(?:/|per|a)\s*month", re.I)
_CALLS = re.compile(r"\b(\d{1,4})\s+(?:booked\s+|sales\s+|discovery\s+|strategy\s+)?(?:calls?|appointments?|bookings?)\b", re.I)


def goal_jobs(text):
    """-> (domains, goal, caps) parsed from the member's own words. No AI, no invented numbers."""
    t = text or ""; goal, caps = {"text": t[:300]}, {}
    m = _CALLS.search(t)
    if m:
        goal["calls"] = int(m.group(1))
        near = re.search(r"\b(week|month)\b", t[m.end():m.end() + 24], re.I)   # the period said right after the number of calls
        goal["period"] = near.group(1).lower() if near else ("month" if re.search(r"\bmonth\b", t, re.I) else ("week" if re.search(r"\bweek\b", t, re.I) else None))
    d = _DAILY.search(t)
    if d: caps["daily_budget_cap"] = float(d.group(2)); goal["currency"] = _CUR[d.group(1)]
    mo = _MONTHLY.search(t)
    if mo: caps["monthly_spend_cap"] = float(mo.group(2).replace(",", "")); goal.setdefault("currency", _CUR[mo.group(1)])
    # L-06 (NEW-10): a job only for an area the member names to RUN. A build ask ("write me a blog post", "build a sales page") makes
    # no job (it's a build offer); a vague outcome ("more clients") makes none either (one question instead, goal_question). Areas
    # hidden at launch (member_features) are never created.
    if is_build_ask(t) and not RUN_ASK.search(t): return [], goal, caps
    rate = revenue_actions.target(t)
    if rate:
        goal["target_roas"] = rate
    named = []
    if rate or _AD_AREA.search(t) or d or mo: named.append("ads")
    if re.search(r"\b(?:outreach|dms?|cold (?:email|messages?|outreach))\b", t, re.I): named.append("outreach")
    if re.search(r"\b(?:follow[\s-]?ups?|show[\s-]?(?:up|rate)|no[\s-]?shows?|my funnel)\b", t, re.I): named.append("funnel")
    if re.search(r"\bwebinars?\b", t, re.I): named.append("webinar")
    if re.search(r"\b(?:organic|posting|reels?)\b", t, re.I): named.append("organic")
    from . import member_features
    ok = set(member_features.autopilot_domains())
    return [x for x in named if x in ok], goal, caps


_AD_AREA = re.compile(r"\b(?:ads?|ad\s+spend|meta|facebook|instagram\s+ads|tiktok\s+ads|google\s+ads|campaigns?)\b", re.I)
BUILD_ASK = re.compile(r"^\s*(?:(?:can|could|would)\s+you\s+|please\s+|i\s+(?:want|need)\s+(?:you\s+)?to\s+)?(?:write|build|make|draft|create|design|generate)\b", re.I)
RUN_ASK = re.compile(r"\b(?:run|manage|handle|optimi[sz]e|scale|monitor|watch|look after|take over)\s+(?:my\s+|the\s+)?(?:meta\s+|facebook\s+|google\s+)?(?:ads?|campaigns?|outreach|funnel|webinars?|posting)\b", re.I)


# C-17: a build ask anywhere in a short message, not only at its start ("Hey, can you write me a blog post?", "I would like a sales page",
# "sales page please"). The thing to build must be named; "I want more clients" is a goal, not a build.
_DELIV = (r"(?:blog\s+posts?|sales\s+pages?|landing\s+pages?|opt[\s-]?in\s+pages?|thank[\s-]?you\s+pages?|squeeze\s+pages?|pages?|emails?|email\s+"
          r"(?:sequences?|series|campaigns?)|sequences?|vsls?(?:\s+scripts?)?|scripts?|webinar(?:\s+scripts?|\s+slides?|\s+decks?)?|slides?|decks?|"
          r"lead\s+magnets?|headlines?|hooks?|captions?|posts?|threads?|offer(?:\s+docs?)?|funnels?|ad\s+(?:copy|scripts?|creatives?)|"
          r"copy|newsletters?|proposals?|case\s+stud(?:y|ies)|outlines?|plans?|checklists?|guides?|ebooks?|quizz?(?:es)?|surveys?|bios?)")
_BUILD_VERB = re.compile(r"\b(?:write|build|make|draft|create|design|generate|put\s+together|whip\s+up)\b", re.I)
_WANT_DELIV = re.compile(r"\b(?:i(?:'d|\s+would)\s+like|i\s+(?:want|need)|give\s+me|get\s+me|send\s+me)\s+(?:a|an|my|the|some|\d+)?\s*(?:[\w-]+\s+){0,3}?"
                         + _DELIV + r"\b", re.I)
_DELIV_PLEASE = re.compile(r"\b(?:(?:a|an|my|the)\s+)?(?:[\w-]+\s+){0,2}?" + _DELIV + r"\s*(?:please|pls|plz)\b", re.I)


def is_build_ask(text):
    t = (text or "").strip()
    if not t: return False
    if BUILD_ASK.search(t): return True
    if len(t) > 400: return False
    if _BUILD_VERB.search(t) and re.search(r"\b" + _DELIV + r"\b", t, re.I): return True
    return bool(_WANT_DELIV.search(t) or _DELIV_PLEASE.search(t))


# C-03 / B-3: a vague growth goal ("more clients", "grow my business") gets ONE free question in chat, like the Start card, never the Planner.
VAGUE_GOAL = re.compile(r"^\W*(?:(?:hey|hi|hello|ok|so|please)\W+)*(?:(?:i\s+(?:want|need|would\s+like)|help\s+me|how\s+(?:do|can)\s+i|can\s+you\s+help\s+me|"
                        r"i'?d\s+like)\s+(?:to\s+)?)?(?:get|grow|scale|increase|boost|double|triple|find|more|win|land)\s+(?:my\s+|more\s+|some\s+)?"
                        r"(?:more\s+)?(?:clients?|customers?|leads?|sales|revenue|business|income|money|bookings?|calls?|students?|members?|sign[\s-]?ups?)"
                        r"(?:\s+(?:please|pls|now|fast|quickly))?\W*$", re.I)


def vague_goal(text):
    t = (text or "").strip()
    if not t or len(t) > 80 or is_build_ask(t) or RUN_ASK.search(t): return False
    if goal_jobs(t)[0]: return False
    if re.search(r"\bfirst\s+\d+|\b\d+\s+paying\b", t, re.I): return False   # t963u: "first 10 paying clients" gets a plan, not a deadline/area question
    return bool(VAGUE_GOAL.search(t))


def _symbol(member=None):
    """C-14: the workspace's currency symbol (the member's profile currency, else the price book's), never a hard-coded "$"."""
    try:
        from . import member_context, workers
        cur = str((member_context.profile(member) or {}).get("currency") or "").upper() if member else ""
        if not cur:
            from . import credits
            cur = str(credits.currency() or "").upper()
        return workers.SYMBOL.get(cur, "£")
    except Exception:
        return "£"


def goal_question(text, symbol=None, member=None):
    """L-06: the one question for a goal that names no area to run (vague: "more clients"), or None when it names one or is a build."""
    t = text or ""
    if is_build_ask(t) and not RUN_ASK.search(t): return None
    if goal_jobs(t)[0]:
        if re.search(r"\b(?:ROAS|return on ad spend)\b", t, re.I):
            if not revenue_actions.target(t):
                return "What return should I target? For example, manage Meta ads with a target of 3x ROAS."
            if len(set(re.findall(r"[$£€]",t)))>1:
                return "Which single currency does this Meta account use for its spend limits?"
        return None
    sym = symbol or _symbol(member)
    return ("Which part should I run for that? Right now I can run your Meta ads toward it: tell me the result and the budget, "
            f"for example \"book 5 calls this month from Meta ads, {sym}20 a day max\".")


CHAT_GOAL_FREE = " This question cost nothing."


def chat_goal_question(text, member=None):
    """C-03: the chat reply for a vague goal: one question, free. What they sell decides everything else, so ask that when the profile
    lacks it; otherwise the same question the Start card asks."""
    try:
        from . import member_context
        prof = member_context.profile(member) or {}
    except Exception:
        prof = {}
    if not str(prof.get("offer") or "").strip():
        return ("Happy to. One question first, so I build the right thing: what do you sell, and who is it for? For example "
                "\"12-week fat loss coaching for dads over 40\"." + CHAT_GOAL_FREE)
    if re.search(r"\b(?:clients?|customers?|leads?|sales|business|bookings?|calls?|students?|members?|sign[\s-]?ups?|income|money|revenue)\b", text or "", re.I):
        try:   # t980u: a vague "get clients" gets a balanced outreach + content + ads plan fitted to the profile (free, no model), never a Meta-ads-only question
            from . import coach_followup
            return coach_followup.balanced_reply(prof, _symbol(member)) + CHAT_GOAL_FREE
        except Exception:
            pass
    return goal_question(text, member=member) + CHAT_GOAL_FREE


GOAL_JOB_NAME = {"ads": "Ads", "outreach": "Outreach", "funnel": "Follow-up and show-up", "webinar": "Webinar", "organic": "Organic posts"}


def start_from_goal(member, text, *, goal_id=None, source="chat", now=None):
    """Create (or link, never duplicate) one job per measurable part of the goal and run its first check at once: a missing account is one
    honest Blocked step with its Connect target and 0 credits. Returns the job ids."""
    init(); doms, goal, caps = goal_jobs(text)
    if goal_id: goal["goal_id"] = goal_id
    out = []
    for dom in doms:
        ex = None
        for r in db.q("SELECT id, goal FROM brain_jobs WHERE member=? AND domain=? AND status!='stopped'", (member, dom)):
            g = _j(r["goal"], {}) or {}
            if (goal_id and g.get("goal_id") == goal_id) or g.get("text") == goal["text"]: ex = r["id"]; break
        if ex: out.append(ex); continue
        jid = start(member, dom, GOAL_JOB_NAME.get(dom, dom.title()), goal=goal, caps=caps, source={"from": source}, now=now)
        try: check(jid, now)
        except Exception as e: db.audit("system", "brain_check_error", f"brain:{jid}", f"{type(e).__name__}")
        out.append(jid)
    return out


def pause(jid, by):
    """t985u: only a job that is still going can be paused. Pausing a stopped job used to turn it into a paused one, which Resume then
    started again although its approval cards were already void."""
    j = job(jid)
    if not j or j["status"] not in CONTROL_FROM["pause"]: return False
    _set(jid, status="paused"); db.audit(by, "brain_job_pause", f"brain:{jid}", ""); return True


def resume(jid, by, now=None):
    j = job(jid)
    if not j or j["status"] == "stopped": return False   # t985u: stopped is final
    _set(jid, status="running", blocked={}, next_check=time.time() if now is None else now); db.audit(by, "brain_job_resume", f"brain:{jid}", ""); return True


STOPPED_NOTE = ("You stopped this job. Everything on your accounts is left as they are: nothing is paused, deleted or changed by stopping. "
                "I won't check or change anything for it again; start a new job when you want me back on it.")


def stop(jid, by, now=None):
    """AP-07: stop = no future checks. Platform objects are left as they are (no write of any kind happens here)."""
    j = job(jid); now = time.time() if now is None else now
    if not j or j["status"] == "stopped": return
    _set(jid, status="stopped", next_check=now + 3650 * DAY)
    # A-01: approval cards this job queued are void now (a stopped job's pause / send can't still be approved)
    db.xn("UPDATE queue SET status='rejected', decided=?, decided_by=?, note='job stopped' WHERE status IN ('pending','blocked_guardrail') AND id IN "
          "(SELECT queue_id FROM brain_decisions WHERE job_id=? AND queue_id IS NOT NULL)", (now, by, jid))
    _decide(j, _day(j, now), now, stage="control", variant="", rule=None, action="stopped", params={}, shown={}, entry=STOPPED_NOTE, status="applied")
    db.audit(by, "brain_job_stop", f"brain:{jid}", "")


CONTROL_FROM = {"pause": ("running", "blocked", "needs_member"), "resume": ("paused",), "stop": ("running", "blocked", "needs_member", "paused")}


def control_all(member, op, by, now=None, domain=None):
    """Pause / resume / stop every job of this member (optionally one area). Returns the ids that changed."""
    init(); changed = []
    for r in db.q("SELECT id, status, domain FROM brain_jobs WHERE member=? ORDER BY id", (member,)):
        if r["status"] not in CONTROL_FROM[op] or (domain and r["domain"] != domain): continue
        if op == "pause": pause(r["id"], by)
        elif op == "resume":
            resume(r["id"], by, now)
            try: check(r["id"], now)
            except Exception as e: db.audit("system", "brain_check_error", f"brain:{r['id']}", type(e).__name__)
        else: stop(r["id"], by, now)
        changed.append(r["id"])
    return changed


# AP-07 / FULL_AUTONOMY A-01: chat controls, recognised once in control_intent.parse (whole short commands only, so "how do I stop my
# ads from fatiguing?" is never a control). Always free: no model call, no charge, and they run before any credit gate.
_DEICTIC = re.compile(r"^\W*(?:(?:ok|okay|no|nah|please|pls|actually|just|yes|hey|wait|sorry)\W+)*(?:cancel|stop|abort|halt|kill)\s+(?:that|this|it)\W*(?:please|pls|now)?\W*$", re.I)


def _deictic_stop(text, op, area, c, turn):
    """A bare "cancel that" / "stop it" names nothing, so it must not stop every Autopilot job. It only counts as an Autopilot control when the
    last reply in this chat was about Autopilot or the jobs themselves."""
    if op != "stop" or area or c.get("kill") or not _DEICTIC.match(text or ""): return False
    try:
        tid = getattr(turn, "tid", None)
        if not tid: return False
        last = db.q("SELECT text FROM messages WHERE thread_id=? AND role='assistant' AND TRIM(COALESCE(text,''))!='' ORDER BY id DESC LIMIT 1", (tid,))
        return not re.search(r"autopilot|\bjobs?\b|\bgoal run|running now", (last[0]["text"] if last else "") or "", re.I)
    except Exception:
        return False


_EXPLAIN = re.compile(r"^\W*(?:(?:hey|ok|okay|so|and)\W+)?(?:what(?:'s|\s+is|\s+are|s)|explain|tell\s+me\s+about|what\s+does|how\s+does|whats)\s+(?:the\s+|my\s+|this\s+)?auto[\s-]?pilot"
                      r"(?:\s+(?:do|mean|work|actually\s+do|for|feature|thing))?\W*$", re.I)


def explain_turn(turn, text, user):
    """t984u: "what is autopilot" was answered by the model as a sleep-tech bed sheet. A fixed, free, accurate answer instead."""
    if len(text or "") > 60 or not _EXPLAIN.match(text or ""): return False
    turn.emit({"t": "plan", "how": "rules", "tools": []})
    turn.say("Autopilot is the part of MBang AI that keeps your work moving without you having to ask each time. You give it a goal, it works "
             "through the steps (drafting, checking your ads, following up), and anything it would send or spend on your behalf follows your "
             "approval settings. You stay in control: say \"show my Autopilot jobs\" to see what's running, \"pause autopilot\" to hold it, or "
             "\"stop autopilot\" to stop it, or open the Autopilot page for the detail. This cost nothing.")
    try:
        from . import credits as _cr
        _cr.no_charge("Autopilot explained", (user or {}).get("username") or "")
    except Exception: pass
    return True


def ads_job_on(username):
    """True when the member's Autopilot ads job is running (paused and stopped ones don't count)."""
    init()
    return bool(username and db.q("SELECT 1 FROM brain_jobs WHERE member=? AND domain='ads' AND status NOT IN ('stopped','paused')", (username,), one=True))


def control_turn(turn, text, user):
    from . import control_intent
    c = control_intent.parse(text)
    if not c: return None
    op, area = c["op"], c["area"]
    who = user.get("username") or ""
    if op == "status":   # L-01: "show my Autopilot jobs" / "what is autopilot doing": a free read, nothing changes
        init(); rows = db.q("SELECT name, domain, status FROM brain_jobs WHERE member=? AND status!='stopped' ORDER BY id", (who,))
        if not rows:   # C-20: say what is stopped too, not just "none running"
            n_stop = (db.q("SELECT COUNT(*) n FROM brain_jobs WHERE member=? AND status='stopped'", (who,), one=True) or {}).get("n") or 0
            turn.say("You have no Autopilot jobs running right now" + (f". {n_stop} {'are' if n_stop != 1 else 'is'} stopped" if n_stop else "")
                     + ". This cost nothing.")
        else: turn.say(f"You have {len(rows)} Autopilot job{'s' if len(rows) != 1 else ''}: "
                       + "; ".join(f"{r['name'] or r['domain']} ({r['status']})" for r in rows) + ". The Autopilot page shows the detail. This cost nothing.")
        try:
            from . import credits as _cr
            _cr.no_charge("Autopilot status", who)
        except Exception: pass
        return True
    if _deictic_stop(text, op, area, c, turn):   # t980u live: "cancel that" after a script stopped ALL the member's Autopilot jobs and goal runs
        turn.say("Cancel what? Nothing is running from this chat right now, and nothing has been sent. If you mean the draft I just made, it's saved in your "
                 "deliverables: tell me to change it or leave it. To stop your Autopilot jobs, say \"stop autopilot\". This cost nothing.")
        try:
            from . import credits as _cr
            _cr.no_charge("Cancel that: nothing to cancel", who)
        except Exception: pass
        return True
    changed = control_all(who, op, who, domain=area)
    goals_stopped = []
    if op == "stop" and not area:   # "stop everything" / kill switch: the member's goal runs stop too (F-14), their steps and cards cancelled
        try:
            from . import goals as _g
            goals_stopped = _g.stop_runs(who, by=who)
        except Exception as e: db.audit("system", "goal_stop_error", who, type(e).__name__)
    if op in ("pause", "resume") and not area:   # t988u live: "pause autopilot" right after starting a goal said "nothing to pause"; the member's goal runs pause/resume too
        try:
            from . import goals as _g
            _g._ensure(); _now = time.time()
            _from, _to = (("queued", "running", "waiting_approval"), "paused") if op == "pause" else (("paused",), "running")
            for _r in db.q(f"SELECT id FROM goal_runs WHERE username=? AND status IN ({','.join('?' * len(_from))})", (who, *_from)):
                if db.xn(f"UPDATE goal_runs SET status=?, updated=? WHERE id=? AND status IN ({','.join('?' * len(_from))})", (_to, _now, _r["id"], *_from)):
                    goals_stopped.append(_r["id"])
                    _g._ev(_r["id"], "blocker" if op == "pause" else "milestone", f"{'Paused' if op == 'pause' else 'Resumed'} by {who} from chat.", f"{op}{int(_now)}", actor=who)
        except Exception as e: db.audit("system", "goal_pause_error", who, type(e).__name__)
    try:
        from . import credits as _cr
        _cr.no_charge(f"Autopilot {op}" + (f" ({area})" if area else ""), who)
    except Exception: pass
    db.audit(who, "autopilot_control", who, f"op={op} area={area or 'all'} kill={int(bool(c.get('kill')))} jobs={len(changed)} goals={len(goals_stopped)}")
    label = f"{area} jobs" if area else "Autopilot jobs"   # C-20: "none of your ads jobs are"
    if changed or goals_stopped:
        from . import action_claims
        action_claims.back(turn, {"pause": "paused", "resume": "resumed", "stop": "cancelled"}[op])
    g = len(goals_stopped)
    _gv = {"pause": "paused", "resume": "resumed"}.get(op)
    gs = ((f" I {_gv} {g} goal{'s' if g != 1 else ''}" + (" that " + ("were" if g != 1 else "was") + " running; nothing more runs until you say \"resume autopilot\"." if op == "pause" else ", so it picks up where it left off."))
          if _gv else (f" I also stopped {g} goal{'s' if g != 1 else ''} that {'were' if g != 1 else 'was'} running and cancelled what they had waiting.")) if g else ""
    if not changed:
        if gs: turn.say(gs.strip() + " This cost nothing."); turn.emit({"t": "suggest", "items": ["Show my Autopilot jobs"]}); return True
        has = db.q("SELECT 1 FROM brain_jobs WHERE member=?" + (" AND domain=?" if area else ""), (who, area) if area else (who,), one=True)
        turn.say((f"You have no {area} job running, so there was nothing to {op}." if area and not has
                  else f"Nothing to {op}: none of your {label} are in a state that can be {'resumed' if op == 'resume' else op + 'ped' if op == 'stop' else op + 'd'}.")
                 + " This cost nothing.")
        return True
    n = len(changed); s = "s" if n != 1 else ""
    if op == "pause": turn.say(f"Paused {n} job{s}. I won't check or change anything until you say \"resume autopilot\" or tap Resume on the Autopilot page.{gs} This cost nothing.")
    elif op == "resume": turn.say(f"Resumed {n} job{s}. I've run a check now; the Autopilot page shows what I saw.{gs} This cost nothing.")
    else: turn.say(f"Stopped {n} job{s}. " + STOPPED_NOTE.split(". ", 1)[1] + gs + " Anything they had waiting for your approval is cancelled. This cost nothing.")
    turn.emit({"t": "suggest", "items": ["Show my Autopilot jobs"]})
    return True


def _day(j, now): return int((now - float(j["started"])) // DAY)


def tick_due(now=None):
    """The background loop (goals ticker, every workspace): run each due job once. Blocked jobs re-check their connection."""
    init(); now = time.time() if now is None else now; n = 0
    for r in db.q("SELECT id FROM brain_jobs WHERE status IN ('running','blocked') AND next_check<=?", (now,)):
        try: check(r["id"], now); n += 1
        except Exception as e: db.audit("system", "brain_check_error", f"brain:{r['id']}", f"{type(e).__name__}: {str(e)[:200]}")
    return n


def check(jid, now=None):
    """One turn of the loop: measure -> decide -> act -> read back -> write down why -> next check."""
    j = job(jid); now = time.time() if now is None else now
    if not j or j["status"] not in ("running", "blocked"): return []
    if j["domain"] == "pipeline":
        from . import revenue_pipeline
        return revenue_pipeline.check(j,now)
    day = _day(j, now)
    try: c = connector(j)
    except Blocked as b:
        if j["status"] != "blocked" or (j["blocked"] or {}).get("reason") != b.reason:
            entry = (f"{b.reason} Nothing was charged." if b.not_built else
                     f"I can't run this yet: {b.reason} Nothing was charged. I'll start by myself as soon as it's connected.")
            _decide(j, day, now, stage="connect", variant="", rule=None, action="blocked", params={"connect": b.connect}, shown={}, entry=entry, status="blocked")
        bl = {"reason": b.reason, "connect": b.connect, "charged": 0, **({"not_built": True} if b.not_built else {})}
        # only while the job is still one this check may touch: a Stop or Pause that landed while the check was reading is never undone
        db.x("UPDATE brain_jobs SET status='blocked', blocked=?, next_check=?, updated=? WHERE id=? AND status IN ('running','blocked')",
             (json.dumps(bl), now + DAY, time.time(), jid))
        return []
    if j["status"] == "blocked":
        _set(jid, status="running", blocked={}); j["status"] = "running"
        _decide(j, day, now, stage="connect", variant="", rule=None, action="resumed", params={}, shown={},
                entry="Your account is connected now, so I've picked this back up.", status="applied")
    data = c.read(day, at=now) if j["goal"].get("target_roas") and isinstance(c, AdsAccount) else c.read(day)
    if job(jid)["status"] != "running":
        return []
    for v in data["variants"]:
        db.x("INSERT OR REPLACE INTO brain_snaps(job_id, day, variant, data, ts) VALUES(?,?,?,?,?)", (jid, day, v["id"], json.dumps(v), now))
    j["currency"] = data.get("currency") or (j.get("goal") or {}).get("currency") or "USD"
    out = []
    if data.get("warnings"):
        w = "; ".join(str(x) for x in data["warnings"])[:200]
        out.append(_decide(j, day, now, stage="warning", variant="", rule=None, action="ask", params={"warning": w}, shown={},
                           entry=f"The platform flagged something: \"{w}\". I've stopped making changes until you've looked at it.", status="waiting"))
        _stop(j, "platform warning", now); return out
    out += {"ads": _ads, "funnel": _funnel, "webinar": _webinar, "outreach": _outreach, "organic": _organic}[j["domain"]](j, c, data, day, now)
    jj = job(jid)
    if jj["status"] == "running": _set(jid, next_check=now + EVERY[j["domain"]] * DAY)
    return out


def _stop(j, why, now):
    _set(j["id"], status="needs_member", blocked={"reason": why})
    try:
        from . import notifications
        notifications.add(j["member"], f"Your {j['domain']} job needs you: {why}", href="/autopilot", kind="alert")
    except Exception: pass


# ================================================================ daily series from snapshots
def _daily(jid, vid, upto):
    """Per-day numbers for one variant, days before `upto`. A live ad account (AP-20) has the platform's own per-day rows; the
    practice account and the scripted sandbox report lifetime totals, so their days are the difference of consecutive snapshots."""
    rows = db.q("SELECT day, data FROM brain_daily WHERE job_id=? AND variant=? AND day<? ORDER BY day", (jid, vid, upto))
    if rows:
        return [{k: v for k, v in _j(r["data"], {}).items() if isinstance(v, (int, float))} | {"day": r["day"]} for r in rows]
    snaps = {r["day"]: _j(r["data"], {}) for r in db.q("SELECT day, data FROM brain_snaps WHERE job_id=? AND variant=? AND day<=?", (jid, vid, upto))}
    days = sorted(snaps); out = []
    for a, b in zip(days, days[1:]):
        if b != a + 1: continue
        out.append({k: (snaps[b].get(k) or 0) - (snaps[a].get(k) or 0) for k in snaps[b] if isinstance(snaps[b].get(k), (int, float))
                    and k not in ("budget",)} | {"day": a})
    return out


def derived(s):
    """AP-20: derived metrics from summed counts, never an average of daily ratios. None when the denominator is 0 (no made-up number)."""
    def q(a, b, k=1.0):
        a, b = s.get(a), s.get(b)
        return (float(a) / float(b) * k) if a is not None and b not in (None, 0, 0.0) else None
    return {"cpm": q("spend", "impressions", 1000), "ctr": q("link_clicks", "impressions"), "cpc": q("spend", "link_clicks"),
            "cpl": q("spend", "leads"), "cost_per_booked": q("spend", "booked"), "cpa": q("spend", "purchases"), "roas": q("revenue", "spend"),
            "show_rate": q("showed", "booked"), "close_rate": q("won", "showed"), "optin_rate": q("optins", "visitors")}


def _since_last(jid, vid):
    r = db.q("SELECT MAX(day) d FROM brain_decisions WHERE job_id=? AND variant=? AND action IN ('pause','set_budget','cut_budget','draft')", (jid, vid), one=True)
    return r["d"] if r and r["d"] is not None else -1


# ================================================================ decisions (OB-2, OB-3)
def _money(j, x):
    s = SYM.get((j.get("currency") or "USD").upper(), "")
    n = f"{x:,.0f}" if abs(x - round(x)) < 0.005 else f"{x:,.2f}"
    return f"{s}{n}" if s else f"{n} {j.get('currency')}"


def _next(j):
    d = EVERY[j["domain"]]; return "tomorrow" if d == 1 else f"in {d:g} days"


# next-da246 N12: what each draft kind becomes, and whether it faces the public (then publishing / sending waits for one approval card)
DRAFT_CHANGE = {"creative": "a new hook and opening line on the same offer; keep the audience and budget the same",
                "show-up reminders": "a reminder sequence: on booking, the day before, 1 hour before (what to bring, the outcome they asked for)",
                "messages": "the winning opener, used for the next round of messages",
                "posts": "new posts on the winning angle",
                "title": "a new title that keeps the promise and drops the weakest qualifier",
                "opener": "a new opener that changes one thing from the current one",
                "page": "a new page version that changes the headline only"}


# NEW-02: what approving a brain-draft card really does today (no publish / send handler exists for these kinds yet): it marks the draft
# ready and nothing goes out. Never say "publishes or sends" until a handler does that (LB-08 (a)).
DRAFT_APPROVE_NOTE = "Approving marks this draft ready for you to use. Nothing goes out to anyone."
DRAFT_APPROVED = "Marked ready. Nothing was published or sent."


# Keep measured winners in the workspace that produced them. Existing member
# jobs retain their original kind keys and use the personal workspace.
def _memory_kind(j, kind):
    key = {"posts": "angle", "messages": "opener"}.get(kind, kind)
    cid = (j.get("goal") or {}).get("_draft_client")
    return f"client:{cid}:{key}" if cid else key


def _real_builder(j, kind, vname, best):
    """-> (deliverable_id, builder, card_subject) or (None, None, question_or_None)."""
    if kind == "creative" and j.get("domain") == "ads":
        from . import ad_pack
        u = {"username": j["member"], "role": "owner"}
        pk = ad_pack.save(u)
        if pk.get("deliverable_id"):
            if best:   # OB-8 / AP-06: the pack starts from the best version so far, said at the top of the deliverable
                try:
                    from . import mbang as _mb
                    d = _mb.deliverable(pk["deliverable_id"])
                    md = f"Starting from your best creative so far: \"{best}\".\n\n" + (d.get("markdown") or "")
                    db.x("UPDATE deliverables SET markdown=? WHERE id=?", (md, pk["deliverable_id"]))
                except Exception: pass
            return pk["deliverable_id"], "ad_pack", f"Ad pack ready: {vname}"
        return None, None, pk.get("question")
    from . import member_context as mc, operator_drafts, mbang
    if kind in operator_drafts.DOMAINS and j.get("domain") == operator_drafts.DOMAINS[kind]:
        ctx = mc.get(j["member"])
        unconfirmed = set((ctx.get("client") or {}).get("unverified", ()))
        profile = {k: v for k, v in mc.public(ctx).items() if k not in unconfirmed}
        builder, body = operator_drafts.checked(kind, profile, best)
        if not builder:
            return None, None, body
        source = f"\n\nBest recorded version — {best}" if best else ""
        md = mc.stamp(f"# {vname}{source}\n\n{body}\n\n{DRAFT_APPROVE_NOTE}", ctx)
        title = f"Draft {kind} ready: {vname}"
        did = mbang.save(j["member"], builder, title[:90], f"operator brain {j['domain']} job {j['id']}", md, [],
                         {"kind": builder, "brain": {"job": j["id"], "kind": kind, "variant": vname}}, None, bool(db.is_demo_db()))
        if not did: raise RuntimeError("draft not saved")
        return did, builder, title
    return None, None, None


def _make_draft(j, variant, params, entry):
    from . import member_context
    with member_context.for_saved_client(j["member"], (j.get("goal") or {}).get("_draft_client")):
        return _save_draft(j, variant, params, entry)


def _save_draft(j, variant, params, entry):
    """N12: a `draft` decision really builds the draft (an internal step, no ask) and queues ONE approval card that marks it ready (NEW-02:
    approving it publishes and sends nothing).
    Built from the member's own results and the best version so far (OB-8); no AI, no invented figures. Returns (deliverable_id, queue_id)."""
    from . import mbang
    kind = str(params.get("kind") or "version")
    vname = variant.split(":", 1)[-1] if ":" in str(variant) else str(variant)
    best = params.get("from")
    try: mem = best_memory(j["member"], j.get("domain"), _memory_kind(j, kind))
    except Exception: mem = None
    if mem and not best: best = mem.get("value")
    params["memory_id"] = mem["id"] if mem else None
    rdid, builder, subj_or_q = _real_builder(j, kind, vname, params.get("angle") or best)
    if rdid:
        params["builder"] = builder
        qid = db.enqueue(None, "operator_brain", "brain-draft", f"your {j['domain']}", vname, subj_or_q,
                         f"{subj_or_q} (deliverable #{rdid}). {DRAFT_APPROVE_NOTE}",
                         meta={"brain": {"job": j["id"], "deliverable": rdid, "kind": kind, "variant": variant, "builder": builder},
                               "prospect_facing": False, "internal": True, "deliverable_id": rdid})
        return rdid, qid
    if subj_or_q: params["builder_question"] = str(subj_or_q)[:300]
    md = "\n".join([f"# Draft {kind}: {vname}", "", "## Why", re.sub(r"\s*\((?:[^()]*lesson|My judgement)[^)]*\)\s*$", "", entry), "",
                    "## Start from", (f"Your best version so far: \"{best}\"." if best else "Your current version (no earlier winner recorded yet)."), "",
                    "## What changes", DRAFT_CHANGE.get(kind, f"one change to the {kind}, nothing else, so the next numbers show what worked"), "",
                    "## Next", DRAFT_APPROVE_NOTE])
    if subj_or_q:
        md = f"## Input needed\n{subj_or_q}\n\n" + md
    did = mbang.save(j["member"], "operator_draft", f"Draft {kind}: {vname}"[:90], f"operator brain {j['domain']} job {j['id']}", md, [],
                     {"brain": {"job": j["id"], "kind": kind, "variant": variant}, "source_label": "Built from your results"}, None, bool(db.is_demo_db()))
    if not did: raise RuntimeError("draft not saved")
    intro = f"Brief only. {subj_or_q}" if subj_or_q else f"Review the {kind} brief for {vname}."
    qid = db.enqueue(None, "operator_brain", "brain-draft", f"your {j['domain']}", vname, f"Draft {kind} ready: {vname}",
                     f"{intro} (deliverable #{did}). {DRAFT_APPROVE_NOTE}",
                     meta={"brain": {"job": j["id"], "deliverable": did, "kind": kind, "variant": variant}, "prospect_facing": False, "internal": True,
                           "deliverable_id": did})
    return did, qid


def _decide(j, day, now, *, stage, variant, rule, action, params, shown, entry, status, approval="none", queue_id=None, readback=None):
    if action == "draft" and status == "applied":   # N12: never claim a draft that doesn't exist
        try:
            did_, qid_ = _make_draft(j, variant, params, entry)
            params = {**params, "deliverable_id": did_, "queue_id": qid_}; queue_id = queue_id or qid_; approval = "queued"
            if params.get("builder_question"):
                entry = entry.replace("I'm drafting", "I've outlined") + f" The draft is saved as a brief only. {params['builder_question']}"
            else:
                entry = entry.replace("I'm drafting", "I've drafted") + " The draft is saved in Deliverables and its card is in your queue."
        except Exception as e:
            status = "failed"; params = {**params, "error": type(e).__name__}
            entry = f"I tried to draft a new {params.get('kind') or 'version'} for {variant}, but it didn't save, so nothing is waiting for you yet."
    r = playbook.rule(rule) if rule else None
    trail = playbook.trail(r) if r else {"rule": None}
    cite = playbook.cite(r) if r else ""
    text = entry + (f" ({cite}.)" if cite and cite != playbook.JUDGEMENT else (" (My judgement: the training doesn't give a number for this.)" if cite else ""))
    did = db.x("INSERT INTO brain_decisions(job_id, ts, day, stage, variant, rule, trail, action, params, shown, approval, queue_id, status, readback, entry) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (j["id"], now, day, stage, variant, rule, json.dumps(trail), action, json.dumps(params),
                                                         json.dumps(shown), approval, queue_id, status, json.dumps(readback or {}), text))
    if not isinstance(did, int): did = db.q("SELECT MAX(id) n FROM brain_decisions WHERE job_id=?", (j["id"],), one=True)["n"]
    return {"id": did, "action": action, "variant": variant, "rule": rule, "status": status, "entry": text, "shown": shown}


def _standing(j):
    try:
        from . import autonomy
        return autonomy.allows(AREA[j["domain"]])
    except Exception: return False


def _no_tap(op, c, j):
    return op == "pause" and getattr(c, "mode", "live") == "practice" and pause_standing_on() and _standing(j)


def _act(j, c, day, now, *, stage, v, rule, op, params, shown, entry_done, entry_queued, risk):
    """Do one account change: a pause in practice under standing approval runs now (read back); anything else waits for a tap."""
    no_tap = _no_tap(op, c, j)
    if no_tap:
        try:
            if isinstance(c, AdsAccount):
                from . import spend_guard as SG
                with SG.no_spend("operator_brain", f"brain:{j['id']}:{v['id']}:{day}:{op}", op, params, account=str((j['source'] or {}).get('account') or ''), mode="practice", by="operator_brain"):
                    after = c.apply(op, v["id"], params, day)
            else:
                after = c.apply(op, v["id"], params, day)
        except Exception as e:
            return _decide(j, day, now, stage=stage, variant=v["id"], rule=rule, action=op, params=params, shown=shown,
                           entry=f"I tried to {op.replace('_', ' ')} {v['name']} but it didn't go through, so nothing changed. I'll try again at the next check.",
                           status="failed", readback={"error": type(e).__name__})
        ok = _confirmed(op, params, after, before=v.get("budget"))
        return _decide(j, day, now, stage=stage, variant=v["id"], rule=rule, action=op, params=params, shown=shown, approval="standing",
                       entry=entry_done if ok else f"I asked the account to {op.replace('_', ' ')} {v['name']} but reading it back it hasn't changed. I'll check again {_next(j)}.",
                       status="applied" if ok else "failed", readback=after)
    d = _decide(j, day, now, stage=stage, variant=v["id"], rule=rule, action=op, params=params, shown=shown, entry=entry_queued, status="queued", approval="queued")
    qid = _queue(j, d, v, op, params, risk)
    db.x("UPDATE brain_decisions SET queue_id=? WHERE id=?", (qid, d["id"])); d["queue_id"] = qid
    return d


def _confirmed(op, params, after, before=None):
    """A change counts only when the account reads it back. Budgets: within the owner's read-back tolerance of the target
    (ap.j.budget_readback_tolerance, JI-05), and never when the read-back is still the old budget."""
    if op == "pause": return str((after or {}).get("status") or "").upper() == "PAUSED"
    if op == "set_budget":
        try:
            got, want = float((after or {}).get("budget") or 0), float(params["budget"])
            if before is not None and abs(want - float(before)) >= 0.01 and abs(got - float(before)) < 0.01: return False   # unchanged
            return abs(got - want) < 0.01 or abs(got - want) <= abs(want) * readback_tolerance() / 100.0
        except (TypeError, ValueError): return False
    return True


def _queue(j, d, v, op, params, risk):
    """The approval card. Ad writes register with the spend guard first (owner tap, fingerprint, caps), like every other ad tool."""
    kind = "brain-ads" if j["domain"] == "ads" else "brain-change"
    meta = {"brain": {"job": j["id"], "decision": d["id"], "op": op, "variant": v["id"], "params": params}, "prospect_facing": False, "internal": True,
            "provenance": [{"value": x, "source": f"read from your {j['domain']} account"} for x in (d.get("shown") or {}).values() if isinstance(x, (int, float))]}
    ref = f"brain:{d['id']}"
    if isinstance_ads(j):
        from . import spend_guard as SG
        before = v.get("budget"); after = params.get("budget", before)
        delta = (float(after or 0) - float(before or 0)) if op == "set_budget" else None
        pct = (100.0 * delta / float(before)) if delta is not None and before else None
        SG.register("operator_brain", ref, op, {"variant": v["id"], **params}, risk=risk, amount_after=after if op == "set_budget" else None, delta=delta, pct=pct,
                    currency=j.get("currency") or "", account=str((j["source"] or {}).get("account") or ""), mode=getattr(_conn_safe(j), "mode", "practice"),
                    by="operator_brain", before=before, after=after, text=d["entry"])
    qid = db.enqueue(None, "operator_brain", kind, f"your {j['domain']} account", v["name"], f"[APPROVE] {op.replace('_', ' ')}: {v['name']}", d["entry"], meta=meta)
    if isinstance_ads(j):
        from . import spend_guard as SG
        SG.link_queue("operator_brain", ref, qid)
    return qid


def isinstance_ads(j): return (j.get("source") or {}).get("kind") == "ads_account"


def _conn_safe(j):
    try: return connector(j)
    except Blocked: return None


def _fp(j, d):
    from . import spend_guard as SG
    p = d["params"]; return SG.fingerprint("operator_brain", d["action"], {"variant": d["variant"], **p}, str((j["source"] or {}).get("account") or ""),
                                          getattr(_conn_safe(j), "mode", "practice"))


def on_queue_decision(item, decision, by=""):
    """db.decide hook (inside the owner's tap): an approved ad card records the spend-guard approval; a rejection closes the decision."""
    meta = _j(item.get("meta"), {}); b = meta.get("brain") or {}
    if not b: return
    did = b.get("decision"); d = db.q("SELECT * FROM brain_decisions WHERE id=?", (did,), one=True)
    if not d: return
    if decision != "approved":
        db.x("UPDATE brain_decisions SET status='rejected', approval='rejected' WHERE id=?", (did,))
        if (item.get("kind") or "") == "brain-ads":
            from . import spend_guard as SG
            try: SG.reject("operator_brain", f"brain:{did}", {"username": by})
            except Exception: pass
        return
    db.x("UPDATE brain_decisions SET approval='approved' WHERE id=?", (did,))
    j = job(d["job_id"])
    if j and isinstance_ads(j):
        from . import spend_guard as SG
        dd = dict(d); dd["params"] = _j(d["params"], {})
        SG.approve("operator_brain", f"brain:{did}", {"username": by}, _fp(j, dd))


def deliver(row):
    """The approved card's one delivery: make the change, read it back, record what really happened."""
    meta = _j(row.get("meta"), {}); b = meta.get("brain") or {}
    d = db.q("SELECT * FROM brain_decisions WHERE id=?", (b.get("decision"),), one=True)
    if not d: return "Nothing to change: that decision no longer exists."
    d = dict(d); d["params"] = _j(d["params"], {})
    j = job(d["job_id"])
    c = connector(j); day = int(d["day"])   # the change belongs to the check that decided it
    if isinstance(c, AdsAccount):
        from . import spend_guard as SG
        if j["goal"].get("target_roas") and not revenue_actions.revalidate(j,c,d,time.time()):
            db.x("UPDATE brain_decisions SET status='expired' WHERE id=?", (d["id"],))
            raise RuntimeError("Ad measurements, limits or job status changed. Wait for a fresh review.")
        with SG.execute("operator_brain", f"brain:{d['id']}", _fp(j, d)):
            after = c.apply(d["action"], d["variant"], d["params"], day)
    else:
        after = c.apply(d["action"], d["variant"], d["params"], day)
    ok = _confirmed(d["action"], d["params"], after, before=(_j(d.get("shown"), {}) or {}).get("budget") if d.get("shown") else None)
    db.x("UPDATE brain_decisions SET status=?, readback=? WHERE id=?", ("applied" if ok else "failed", json.dumps(after), d["id"]))
    name = row.get("recipient") or d["variant"]; j["currency"] = j.get("currency") or (j.get("goal") or {}).get("currency") or "USD"
    if ok and d["action"] == "pause": txt, shown = f"You approved it: {name} is now off. I read it back from the account to make sure.", {}
    elif ok: txt, shown = f"You approved it: {name} is now on {_money(j, float(after['budget']))} a day. I read it back from the account to make sure.", {"budget": float(after["budget"])}
    else: txt, shown = f"You approved the change to {name}, but reading the account back it hasn't taken effect, so I'm not counting it as done.", {}
    _decide(j, day, time.time(), stage="confirm", variant=d["variant"], rule=None, action="confirmed" if ok else "not_confirmed", params={"decision": d["id"]},
            shown=shown, entry=txt, status="applied" if ok else "failed", readback=after)
    if not ok: raise RuntimeError("the account didn't show the change when read back")
    return f"Done and checked on the account: {d['action'].replace('_', ' ')} for {row.get('recipient') or d['variant']}."


# ================================================================ ads (OB-6, OB-7)
def _cpr(x): return (x["spend"] / x["results"]) if x.get("results") else None


def _ads(j, c, data, day, now):
    goal = j.get("goal") or {}; caps = j.get("caps") or {}
    if goal.get("target_roas"):
        return revenue_actions.run(j,c,data,day,now)
    target = float(goal.get("target_cpr") or 0)
    if target <= 0:
        return [_decide(j, day, now, stage="setup", variant="", rule=None, action="ask", params={}, shown={},
                        entry="I need your target cost per result before I can judge these ads. Set it once in your goal and I'll take it from there.", status="waiting")]
    out = []; win = playbook.rule("ads.refresh")["of_days"]
    active = [v for v in data["variants"] if str(v.get("status")).upper() == "ACTIVE"]
    verdict = {}
    for v in active:
        sl = _since_last(j["id"], v["id"])   # a variant changed on day d is judged again only on numbers from day d on
        series = [x for x in _daily(j["id"], v["id"], day) if x["day"] >= sl]
        last = series[-1] if series else None
        if last and v.get("budget") and is_spike(last.get("spend", 0), v["budget"]):
            out.append(_decide(j, day, now, stage="spend", variant=v["id"], rule=None, action="ask", params={},
                               shown={"spend": round(last["spend"], 2), "budget": v["budget"]},
                               entry=f"{v['name']} spent {_money(j, last['spend'])} yesterday on a {_money(j, v['budget'])} daily budget. That's a spike, so I've stopped changing anything until you've checked it.",
                               status="waiting"))
            _stop(j, "spend spike", now); return out
        if len(series) < win: verdict[v["id"]] = ("wait", series); continue
        w = series[-win:]
        good = bad = 0
        for x in w:
            cp = _cpr(x)
            if cp is not None: good, bad = (good + 1, bad) if cp <= target else (good, bad + 1)
            elif x.get("spend", 0) >= target: bad += 1        # ads.zero_result_day (judgement): spent a full target with nothing
        tot = {k: sum(x.get(k, 0) for x in w) for k in ("spend", "results", "clicks", "impressions")}
        cp = _cpr(tot)
        if bad >= playbook.rule("ads.refresh")["bad_days"] and not (cp is not None and cp <= target): verdict[v["id"]] = ("loser", tot)
        elif good >= playbook.rule("ads.keep")["good_days"]: verdict[v["id"]] = ("winner", tot)
        else: verdict[v["id"]] = ("keep", tot)
    by = {v["id"]: v for v in active}
    winners = sorted([vid for vid, (k, _) in verdict.items() if k == "winner"], key=lambda vid: _cpr(verdict[vid][1]) or 1e18)
    losers = [vid for vid, (k, _) in verdict.items() if k == "loser"]
    if all(k == "wait" for k, _ in verdict.values()) and active and not db.q("SELECT 1 FROM brain_decisions WHERE job_id=? AND action='wait'", (j["id"],), one=True):
        out.append(_decide(j, day, now, stage="measure", variant="", rule="ads.window", action="wait", params={}, shown={"days": win},
                           entry=f"Your ads are running. I judge them on {win} full days of numbers, so I'm not changing anything yet. Next check: {_next(j)}.", status="applied"))
    step = scale_step()   # JI-05: the owner's ap.j.max_step_default (default 20%)
    raised = set()
    for vid in losers:
        v = by[vid]; t = verdict[vid][1]; res = t["results"]
        shown = {"spend": round(t["spend"], 2), "results": res, "target": target, "days": win}
        what = f"{_money(j, t['spend'])} over the last {win} days with {res} result{'s' if res != 1 else ''}" + (f" ({_money(j, t['spend'] / res)} each)" if res else "")
        out.append(_mem(j, "creative", v["name"], "lost", "cost per result", (t["spend"] / res) if res else None))
        if winners:
            out.append(_act(j, c, day, now, stage="cost per result", v=v, rule="ads.refresh", op="pause", params={}, shown=shown, risk="reduce",
                            entry_done=f"{v['name']} spent {what}, against your target of {_money(j, target)}. It had more bad days than good in the window, so I've paused it. Next check: {_next(j)}.",
                            entry_queued=f"{v['name']} spent {what}, against your target of {_money(j, target)}. It had more bad days than good in the window, so I want to pause it. Waiting for your OK."))
        else:
            cut = playbook.rule("ads.cpa_high")["cut_pct"]; nb = round(float(v.get("budget") or 0) * (1 - cut / 100.0), 2)
            out.append(_act(j, c, day, now, stage="cost per result", v=v, rule="ads.cpa_high", op="set_budget", params={"budget": nb}, risk="change",
                            shown={**shown, "budget": v.get("budget"), "new_budget": nb, "cut_pct": cut},
                            entry_done=f"{v['name']} spent {what}, above your {_money(j, target)} target, and there's no better ad to move money to. I've cut its daily budget {cut}% to {_money(j, nb)} while new creative is tested.",
                            entry_queued=f"{v['name']} spent {what}, above your {_money(j, target)} target, and there's no better ad to move money to. I want to cut its daily budget {cut}% to {_money(j, nb)}. Waiting for your OK."))
            out.append(_draft(j, day, now, v, "creative", stage="creative"))
    for vid in winners:
        v = by[vid]; t = verdict[vid][1]; cp = _cpr(t)
        if v.get("budget") is None: continue
        nb = round(float(v["budget"]) * (1 + step / 100.0), 2)
        cap_d = float(caps.get("daily_budget_cap") or 0); cap_m = float(caps.get("monthly_spend_cap") or 0)
        others = sum(float(x.get("budget") or 0) for x in active if x["id"] != vid and x["id"] not in losers)
        if (cap_d and nb > cap_d) or (cap_m and (nb + others) * 30 > cap_m):
            out.append(_decide(j, day, now, stage="scale", variant=vid, rule="ads.scale", action="ask", params={"budget": nb},
                               shown={"budget": v["budget"], "new_budget": nb, "daily_cap": cap_d, "monthly_cap": cap_m, "step_pct": step},
                               entry=f"{v['name']} is beating your target, and the next {step}% step would take it to {_money(j, nb)} a day, which goes past the limits you set. I've held it where it is; raise your cap if you want me to keep scaling.",
                               status="waiting"))
            _stop(j, "next scale step is outside your caps", now); continue
        out.append(_mem(j, "creative", v["name"], "won", "cost per result", cp))
        out.append(_act(j, c, day, now, stage="scale", v=v, rule="ads.scale", op="set_budget", params={"budget": nb}, risk="spend",
                        shown={"spend": round(t["spend"], 2), "results": t["results"], "cpr": round(cp, 2), "target": target, "budget": v["budget"], "new_budget": nb, "step_pct": step},
                        entry_done=f"{v['name']} got {t['results']} results at {_money(j, cp)} each, under your {_money(j, target)} target, so I've raised its daily budget {step}% to {_money(j, nb)}.",
                        entry_queued=f"{v['name']} got {t['results']} results at {_money(j, cp)} each, under your {_money(j, target)} target, so I want to raise its daily budget {step}% from {_money(j, v['budget'])} to {_money(j, nb)}. Waiting for your OK."))
        raised.add(vid)
    for vid, (k, t) in verdict.items():
        if k != "keep" or not t.get("impressions"): continue
        ctr = 100.0 * t["clicks"] / t["impressions"]; cp = _cpr(t)
        if ctr < playbook.rule("ads.ctr_low")["below"] and not (cp is not None and cp <= target):
            v = by[vid]
            out.append(_decide(j, day, now, stage="click-through", variant=vid, rule="ads.ctr_low", action="diagnose", params={},
                               shown={"ctr": round(ctr, 2), "clicks": t["clicks"], "impressions": t["impressions"], "floor": playbook.rule("ads.ctr_low")["below"]},
                               entry=f"{v['name']} has {t['clicks']} clicks from {t['impressions']} impressions ({ctr:.2f}%). Under 2% the message isn't stopping people, so the next step is new creative, not a new audience.",
                               status="applied"))
            out.append(_draft(j, day, now, v, "creative", stage="click-through"))
    return [x for x in out if x]


def _draft(j, day, now, v, kind, stage):
    """An internal step (no ask): brief a fresh version, starting from the best one this member has had so far (OB-8)."""
    best = best_memory(j["member"], j["domain"], _memory_kind(j, kind))
    base = f" I'm starting from your best one so far, \"{best['value']}\"." if best else ""
    return _decide(j, day, now, stage=stage, variant=v["id"], rule="ads.ctr_low" if j["domain"] == "ads" else None, action="draft",
                   params={"kind": kind, "from": (best or {}).get("value")}, shown={},
                   entry=f"I'm drafting a new {kind} for {v['name']}.{base} Approval marks it ready for you to use.", status="applied")


# ================================================================ funnel / webinar / outreach / organic
def _rate_variants(j, data, num, den, min_den):
    out = []
    for v in data["variants"]:
        if str(v.get("status")).upper() != "ACTIVE": continue
        n, d = v.get(num) or 0, v.get(den) or 0
        out.append((v, n, d, (100.0 * n / d) if d >= min_den else None))
    return out


def _versions(j, c, data, day, now, *, rid, num, den, min_den, min_rule, label, metric, unit, fix_kind):
    out = []; rule = playbook.rule(rid); floor = rule.get("below")
    rows = _rate_variants(j, data, num, den, min_den)
    measured = [r for r in rows if r[3] is not None]
    if not measured:
        if rows and not db.q("SELECT 1 FROM brain_decisions WHERE job_id=? AND action='wait'", (j["id"],), one=True):
            out.append(_decide(j, day, now, stage="measure", variant="", rule=min_rule, action="wait", params={}, shown={"min": min_den},
                               entry=f"I'm waiting for {min_den} {den} on each {label} before I judge it. Next check: {_next(j)}.", status="applied"))
        return out
    above = [r for r in measured if r[3] >= floor]; below = [r for r in measured if r[3] < floor]
    done = {d["variant"] for d in decisions(j["id"]) if d["action"] in ("pause", "route_all")}
    best = max(above, key=lambda r: r[3]) if above else None
    for v, n, d, rate in below:
        if v["id"] in done: continue
        shown = {num: n, den: d, metric: round(rate, 1), "floor": floor, **({"best": round(best[3], 1)} if best else {})}
        _mem(j, fix_kind, v["name"], "lost", metric, rate)
        if best:
            out.append(_act(j, c, day, now, stage=metric, v=v, rule=rid, op="pause", params={}, shown=shown, risk="reduce",
                            entry_done=f"{v['name']} got {n} {unit} from {d} {den} ({rate:.1f}%), under the {floor:g}% it should reach, while {best[0]['name']} is at {best[3]:.1f}%. I've switched it off and everything now goes to {best[0]['name']}.",
                            entry_queued=f"{v['name']} got {n} {unit} from {d} {den} ({rate:.1f}%), under the {floor:g}% it should reach, while {best[0]['name']} is at {best[3]:.1f}%. I want to switch it off and send everything to {best[0]['name']}. Waiting for your OK."))
        else:
            out.append(_decide(j, day, now, stage=metric, variant=v["id"], rule=rid, action="diagnose", params={}, shown=shown,
                               entry=f"{v['name']} got {n} {unit} from {d} {den} ({rate:.1f}%), under the {floor:g}% it should reach, so the message isn't landing.", status="applied"))
            out.append(_draft(j, day, now, v, fix_kind, stage=metric))
    if best and best[0]["id"] not in {d["variant"] for d in decisions(j["id"]) if d["action"] == "keep_winner"}:
        v, n, d, rate = best
        _mem(j, fix_kind, v["name"], "won", metric, rate)
        out.append(_decide(j, day, now, stage=metric, variant=v["id"], rule=rid, action="keep_winner", params={},
                           shown={num: n, den: d, metric: round(rate, 1), "floor": floor},
                           entry=f"{v['name']} is working: {n} {unit} from {d} {den} ({rate:.1f}%). I'm keeping it and using it as the base for what's next.", status="applied"))
    return out


def _funnel(j, c, data, day, now):
    out = _versions(j, c, data, day, now, rid="funnel.optin", num="optins", den="visits", min_den=playbook.rule("funnel.min_visits")["min_visits"],
                    min_rule="funnel.min_visits", label="page version", metric="opt-in rate", unit="opt-ins", fix_kind="page")
    r = playbook.rule("funnel.no_show")
    for v in data["variants"]:
        booked, showed = v.get("booked") or 0, v.get("showed")
        if showed is None or booked < 10: continue
        ns = 100.0 * (booked - showed) / booked
        if ns > r["above"] and v["id"] not in {d["variant"] for d in decisions(j["id"]) if d["rule"] == "funnel.no_show"}:
            out.append(_decide(j, day, now, stage="show-up", variant=v["id"], rule="funnel.no_show", action="draft", params={"kind": "show-up reminders"},
                               shown={"booked": booked, "showed": showed, "no_show": round(ns, 1), "limit": r["above"]},
                               entry=f"{booked - showed} of {booked} booked calls didn't show ({ns:.1f}%). Above {r['above']:g}% is too many, so I'm drafting a tighter show-up reminder sequence for you to approve.",
                               status="applied"))
    return out


def _webinar(j, c, data, day, now):
    return _versions(j, c, data, day, now, rid="webinar.optin", num="regs", den="visits", min_den=playbook.rule("webinar.min_regs")["min_visits"],
                     min_rule="webinar.min_regs", label="title", metric="registration rate", unit="registrations", fix_kind="title")


def _outreach(j, c, data, day, now):
    playbook.rule("outreach.reply")
    out = _versions(j, c, data, day, now, rid="outreach.reply", num="replies", den="sent", min_den=playbook.rule("outreach.min_sent")["min_sent"],
                    min_rule="outreach.min_sent", label="opener", metric="reply rate", unit="replies", fix_kind="opener")
    step = playbook.rule("outreach.scale")["step_pct"]
    for d in list(out):
        if d and d["action"] == "keep_winner":
            v = next(x for x in data["variants"] if x["id"] == d["variant"])
            n = int(round((v.get("sent") or 0) / max(day, 1) * (1 + step / 100.0))) or 1
            out.append(_decide(j, day, now, stage="volume", variant=v["id"], rule="outreach.scale", action="draft", params={"kind": "messages", "count": n},
                               shown={"step_pct": step, "count": n},
                               entry=f"I'm drafting a sequence for {v['name']}. Suggested volume is up {step}% ({n} a day). It waits for your approval and stays internal.",
                               status="applied"))
    return out


def _organic(j, c, data, day, now):
    posts = [v for v in data["variants"] if v.get("views") is not None]
    if len(posts) < 3: return []
    med = statistics.median(v["views"] for v in posts)
    if med <= 0: return []
    out = []; seen = {d["variant"] for d in decisions(j["id"])}
    win, lose = playbook.rule("organic.winner"), playbook.rule("organic.loser")
    angles = {}
    for v in posts: angles.setdefault(v.get("angle") or v["name"], []).append(v)
    for a, vs in angles.items():
        key = f"angle:{a}"
        if key in seen: continue
        avg = sum(x["views"] for x in vs) / len(vs)
        if avg >= win["vs_median"] * med:
            _mem(j, "angle", a, "won", "views", avg)
            out.append(_decide(j, day, now, stage="reach", variant=key, rule="organic.winner", action="draft", params={"kind": "posts", "angle": a},
                               shown={"views": round(avg), "median": round(med)},
                               entry=f"Posts on \"{a}\" average {avg:,.0f} views against your usual {med:,.0f}, so I'm drafting more on that angle. Approval keeps the drafts internal.",
                               status="applied"))
        elif len(vs) >= lose["min_posts"] and avg < lose["vs_median"] * med:
            _mem(j, "angle", a, "lost", "views", avg)
            out.append(_decide(j, day, now, stage="reach", variant=key, rule="organic.loser", action="drop", params={"angle": a},
                               shown={"views": round(avg), "median": round(med), "posts": len(vs)},
                               entry=f"{len(vs)} posts on \"{a}\" average {avg:,.0f} views against your usual {med:,.0f}, so I'm dropping that angle from the plan.",
                               status="applied"))
    return out


# ================================================================ memory (OB-8)
def _mem(j, kind, value, outcome, metric, score):
    db.x("INSERT INTO brain_memory(member, domain, kind, value, outcome, metric, score, ts) VALUES(?,?,?,?,?,?,?,?)",
         (j["member"], j["domain"], _memory_kind(j, kind), str(value)[:200], outcome, metric, score, time.time()))
    return None


def best_memory(member, domain, kind):
    init()
    rows = db.q("SELECT * FROM brain_memory WHERE member=? AND domain=? AND kind=? AND outcome='won'", (member, domain, kind))
    if not rows: return None
    low_wins = domain == "ads" and kind.split(":")[-1] != "roas_creative"   # cost per result: lower is better; rates and views: higher is better
    r = sorted(rows, key=lambda r: (r["score"] if r["score"] is not None else (1e18 if low_wins else -1e18)), reverse=not low_wins)[0]
    return dict(r)


# ================================================================ weekly operator report (OB-9)
def weekly_report(member, now=None, queue=True):
    init(); now = time.time() if now is None else now; since = now - 7 * DAY
    jobs = [dict(r) for r in db.q("SELECT * FROM brain_jobs WHERE member=?", (member,))]
    did, worked, killed, scaling, nexts, needs, prov = [], [], [], [], [], [], []
    for jr in jobs:
        for d in decisions(jr["id"]):
            if d["ts"] < since: continue
            line = d["entry"]
            for v in (d["shown"] or {}).values():
                if isinstance(v, (int, float)): prov.append({"value": v, "source": f"read from your {jr['domain']} account"})
            if d["status"] == "applied" and d["action"] in ("pause", "set_budget", "draft", "drop", "review_pipeline"): did.append(line)
            if d["action"] in ("keep_winner",) or (d["rule"] == "ads.scale" and d["action"] == "set_budget"): worked.append(line)
            if d["action"] in ("pause", "drop") and d["status"] in ("applied", "queued"): killed.append(line)
            if d["action"] == "set_budget" and d["rule"] == "ads.scale" or d["rule"] in ("outreach.scale", "organic.winner"): scaling.append(line)
            if d["status"] in ("queued", "waiting"): needs.append(line)
        if jr["status"] in ("running",): nexts.append(f"{jr['name']}: next check {time.strftime('%a %d %b', time.gmtime(jr['next_check']))}.")
        if jr["status"] in ("needs_member", "blocked"): needs.append(f"{jr['name']}: {(_j(jr['blocked'], {}) or {}).get('reason') or 'waiting for you'}.")
    try:   # K-8: each connected integration gets a line from a read of it (or "connected, nothing to report")
        from . import agent_integrations as _ai
        # addendum-1 item 9: only the queued weekly run reads the connected tools; the report page (queue=False) shows the kept lines
        tools = [x["line"] for x in _ai.weekly_lines({"role": "owner", "username": member}, fresh=bool(queue))]
    except Exception: tools = []
    rep = {"did": did, "worked": worked, "killed": killed, "scaling": scaling, "next": nexts, "needs_you": needs, "provenance": prov, "tools": tools}
    if queue and any(rep[k] for k in ("did", "worked", "killed", "scaling", "needs_you")):
        sec = [("What I did", did), ("What worked", worked), ("What I stopped", killed), ("What I'm scaling", scaling), ("What's next", nexts), ("What needs you", needs),
               ("Your connected tools", tools)]
        body = "\n\n".join(f"{h}\n" + "\n".join(f"- {x}" for x in xs) for h, xs in sec if xs)
        rep["queue_id"] = db.enqueue(None, "operator_brain", "weekly operator report", "internal (not sent)", member, "Your weekly operator report", body,
                                     meta={"report": True, "internal": True, "prospect_facing": False, "provenance": prov})
    return rep


# ================================================================ routes
_ME = auth.require("operator")


def _mine(jid, u):
    j = job(jid)
    if not j or (j["member"] != u["username"] and u.get("role") != "owner"): raise HTTPException(404, "No such job.")
    return j


def _view(j):
    return {"id": j["id"], "domain": j["domain"], "name": j["name"], "status": j["status"], "next_check": j["next_check"],
            "caps": {k: v for k, v in (j.get("caps") or {}).items() if k in ("daily_budget_cap", "monthly_spend_cap", "max_step_pct")},
            "goal": {k: v for k, v in (j.get("goal") or {}).items() if k in ("calls", "period", "currency", "target_cpr", "target_roas")},
            "blocked": {k: v for k, v in (j.get("blocked") or {}).items() if k in ("reason", "connect", "charged", "not_built")},
            "timeline": [{"at": d["ts"], "text": d["entry"], "status": d["status"]} for d in decisions(j["id"])]}


@router.get("/api/operator/jobs")
def api_jobs(all: int = 0, u=Depends(_ME)):
    """C-18: stopped jobs of a job type members can't run (made before L-06: "the ... reader isn't built") are left out of the default
    list; hidden_stopped says how many, and ?all=1 shows them."""
    init(); rows = db.q("SELECT id, domain, status FROM brain_jobs WHERE member=? ORDER BY id DESC", (u["username"],))
    if not all:
        from . import member_features
        ok = set(member_features.autopilot_domains()) | {"pipeline"}
        hide = [r for r in rows if r["status"] == "stopped" and r["domain"] not in ok]
        rows = [r for r in rows if r not in hide]
        return {"jobs": [_view(job(r["id"])) for r in rows], "hidden_stopped": len(hide)}
    return {"jobs": [_view(job(r["id"])) for r in rows], "hidden_stopped": 0}


@router.get("/api/operator/setter")
def api_setter(u=Depends(_ME)):
    from . import dm_setter,exec_hub
    exec_hub.load_areas()
    return dm_setter.status(u)


@router.post("/api/operator/setter")
def api_setter_update(p: dict = Body(...),u=Depends(_ME)):
    from . import dm_setter,exec_hub
    exec_hub.load_areas()
    return dm_setter.configure(u,p)


@router.post("/api/operator/pipeline")
def api_pipeline(p: dict = Body(...), u=Depends(_ME)):
    from . import revenue_pipeline
    return revenue_pipeline.start(u,p.get("source"))


@router.post("/api/operator/jobs")
def api_start(p: dict = Body(...), u=Depends(_ME)):
    dom = str(p.get("domain") or "")
    src = p.get("source") or {}
    if not isinstance(src, dict) or src.get("kind") not in (None, "ads_account", "webinar"): raise HTTPException(400, "That source can't be used here.")
    try: jid = start(u["username"], dom, str(p.get("name") or dom.title()), goal=p.get("goal") or {}, caps=p.get("caps") or {}, source=src)
    except ValueError as e: raise HTTPException(400, str(e))
    check(jid)
    return _view(job(jid))


@router.post("/api/operator/start")
def api_start_goal(p: dict = Body(...), u=Depends(_ME)):
    """LB-09 / AP-07: the Start Autopilot card (and onboarding's last step): the member's goal in their own words -> one job per part."""
    text = str(p.get("goal") or "").strip()[:300]
    from . import member_context as _mcs
    if not text: raise HTTPException(400, "Tell me the goal, for example: book 5 calls this month with a " + _mcs.sym_for(u["username"]) + "20/day ad spend cap.")
    return start_goal(u["username"], text, source=str(p.get("source") or "start_card")[:20])


def start_goal(member, text, source="start_card", now=None, goal_id=None):
    """L-06 / L-31: only areas named to run, only visible job types, and only jobs that can run now. -> {"jobs", "question", "needs"}:
    a vague goal gets one question; a job that would only sit blocked is not left behind, the member sees what it needs instead
    ("Connect Meta"). 0 credits either way."""
    q = goal_question(text)
    if q: return {"jobs": [], "question": q, "needs": []}
    if not goal_jobs(text)[0]: return {"jobs": [], "question": None, "needs": [], "build": True}
    jobs, needs = [], []
    for x in start_from_goal(member, text, goal_id=goal_id, source=source, now=now):
        j = job(x)
        b = (j or {}).get("blocked") or {}
        if j and j["status"] == "blocked" and b.get("connect"):
            needs.append({"domain": j["domain"], "reason": b.get("reason"), "connect": b.get("connect")})
            db.x("DELETE FROM brain_decisions WHERE job_id=?", (x,)); db.x("DELETE FROM brain_jobs WHERE id=?", (x,))
            db.audit(member, "brain_job_not_started", f"brain:{x}", f"needs {b.get('connect')}")
        elif j: jobs.append(_view(j))
    return {"jobs": jobs, "question": None, "needs": needs}


@router.get("/api/operator/jobs/{jid}")
def api_job(jid: int, u=Depends(_ME)): return _view(_mine(jid, u))


@router.post("/api/operator/jobs/{jid}/pause")
def api_pause(jid: int, u=Depends(_ME)):
    j = _mine(jid, u)
    if j["status"] == "stopped": raise HTTPException(409, "This job was stopped, so there is nothing to pause. Start a new one when you want me back on it.")
    pause(jid, u["username"]); return _view(job(jid))


@router.post("/api/operator/jobs/{jid}/resume")
def api_resume(jid: int, u=Depends(_ME)):
    j = _mine(jid, u)
    if j["status"] == "stopped": raise HTTPException(409, "This job was stopped. Start a new one when you want me back on it.")
    resume(jid, u["username"]); check(jid); return _view(job(jid))


@router.post("/api/operator/jobs/{jid}/stop")
def api_stop(jid: int, u=Depends(_ME)): _mine(jid, u); stop(jid, u["username"]); return _view(job(jid))


@router.post("/api/operator/all/{op}")
def api_all(op: str, u=Depends(_ME)):
    if op not in CONTROL_FROM: raise HTTPException(404, "Not found")
    ids = control_all(u["username"], op, u["username"])
    return {"changed": len(ids), "jobs": [_view(job(x)) for x in ids]}


@router.get("/api/operator/report")
def api_report(u=Depends(_ME)):
    r = weekly_report(u["username"], queue=False); r.pop("provenance", None); return r


def input_hash(v): return hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:16]
