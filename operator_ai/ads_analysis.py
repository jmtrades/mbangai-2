"""Real ad-account analysis (W2 · goal I). "Analyse my ads" pulls the account itself; it never asks the user for numbers.

Pipeline: source (LIVE provider call or PRACTICE simulator) -> raw provider-shaped JSON -> per-platform parser -> one normalised row model
-> bottleneck detectors -> findings, each with evidence, a specific fix and one-tap gated actions (pause / scale +20% / duplicate).

 - Meta: Marketing API insights (level=ad, time_increment=1 for trends + one range-level call for true reach/frequency), ad sets
   (daily_budget in minor units, learning_stage_info), ads with creative{title,body,thumbnail_url}. Graph paging followed.
 - Google: GAQL through googleAds:searchStream (campaign by segments.date with budget + lost impression share; ad_group_ad copy).
   Money arrives in micros, int64 as strings, ctr as a fraction.
 - TikTok: report/integrated/get (AUCTION_AD, ad_id x stat_time_day and a range-level pass), adgroup/get for budgets. HTTP 200 with a
   non-zero "code" on errors; page_info paging.
LIVE only when the platform's own switches are on (Meta: live/meta.gates; Google/TikTok: exec_hub area live). Otherwise the PRACTICE
simulator answers the SAME requests with clearly labelled DEMO data (names start "DEMO |", account "DEMO · Practice ..."), with known
problems planted so every detector has something real to find. Nothing here writes: actions go through exec_hub (areas/ads_fix.py),
behind the owner's approval tap.
Edge cases: not connected (practice + connect card), empty account, partial permissions (analyse what we can, list what's missing),
rate limits (backoff + retry, then a partial result), expired login (reconnect card)."""
from __future__ import annotations
import datetime as dt, json, random, re, secrets, statistics, time
from . import db

DEMO_TAG = "DEMO data from a simulated practice account. No real ad account was read or changed."
PLATFORMS = ("meta", "google", "tiktok")
LABEL = {"meta": "Meta Ads", "google": "Google Ads", "tiktok": "TikTok Ads"}
AREA = {"meta": "adsfix_meta", "google": "adsfix_google", "tiktok": "adsfix_tiktok"}
CONN = {"meta": "meta_ads", "google": "google_ads", "tiktok": "tiktok_ads"}
PRACTICE_ACCT = {"meta": "act_100000000000001", "google": "1234567890", "tiktok": "7000000000000000000"}
SLEEP = time.sleep          # tests patch this
MAX_DAYS = 90
META_V = "v21.0"

try:
    from .diagnostic import MIN_SAMPLE          # house rule shared with the diagnostic: a rate on fewer events is "too few to judge"
except Exception:                                # pragma: no cover - diagnostic is always present; keep the analysis importable regardless
    MIN_SAMPLE = 20

# What each provider's numbers MEAN. Normalising the metric names does not make the metrics comparable; this says why not.
# window: the provider's default attribution window the conversion columns are reported under. counted: click-through only, or
# click + view-through. conversion_time: whether a conversion is dated on the day of the click/impression or the day it happened.
ATTRIBUTION = {
    "meta": {"window": "7d_click_1d_view", "counted": "click_and_view", "conversion_time": "impression_time",
             "conversions_from": "actions[] (lead / fb_pixel_lead / purchase / schedule / complete_registration)", "value_from": "action_values[] (purchase)",
             "ctr_basis": "inline link clicks / impressions (not all clicks)", "video_view_basis": "3-second views",
             "note": "Meta counts a conversion if someone clicked within 7 days or viewed within 1 day; Google and TikTok defaults differ, so CPA is not like-for-like."},
    "google": {"window": "conversion_action_default (typically 30d_click)", "counted": "click_only", "conversion_time": "click_time",
               "conversions_from": "metrics.conversions (fractional, data-driven/last-click per conversion action)", "value_from": "metrics.conversions_value",
               "ctr_basis": "all clicks / impressions", "video_view_basis": None,
               "note": "Google reports a conversion on the date of the click, so recent days under-report until the window closes."},
    "tiktok": {"window": "7d_click_1d_view", "counted": "click_and_view", "conversion_time": "impression_time",
               "conversions_from": "metrics.conversion (advertiser's optimisation event)", "value_from": None,
               "ctr_basis": "all clicks / impressions", "video_view_basis": "2-second views",
               "note": "TikTok's view-through window is 1 day by default; hook rate uses 2-second views where Meta uses 3-second views."},
}
DATA_STATES = ("disconnected", "empty", "zero", "partial", "delayed", "real", "demo")   # one of these labels sits on every platform row and every finding
# disconnected: nothing read. empty: read in full, no objects/delivery exist. zero: objects exist and the complete pull MEASURED zero delivery
# (an actual zero, not missing data). partial: part of the pull missing / rate-limited (unknown, never zero). delayed: a complete live pull
# whose window ends inside the provider's conversion-reporting lag (spend is final, conversions may still arrive: not judged as final).
REPORTING_LAG_DAYS = {"meta": 7, "google": 30, "tiktok": 7}   # the click windows: conversions can still be attributed back this far

def _tenant():
    """The workspace this run belongs to (kept on every row and result so a number can never be shown in another tenant's context)."""
    try:
        from . import tenancy
        t = tenancy.current()
        return (t.get("id") if isinstance(t, dict) else t) or None
    except Exception: return None

class SourceError(Exception):
    """kind: auth | permission | rate_limit | disconnected | provider"""
    def __init__(self, msg, kind="provider", code=None, fix=""):
        super().__init__(msg); self.kind, self.code, self.fix = kind, code, fix

# ------------------------------------------------------------------ storage
def _init():
    db.x("""CREATE TABLE IF NOT EXISTS ads_analysis_runs(id TEXT PRIMARY KEY, created REAL, by TEXT, client TEXT, platforms TEXT,
            since TEXT, until TEXT, demo INTEGER, result TEXT)""")
    db.x("""CREATE TABLE IF NOT EXISTS ads_practice_state(platform TEXT, obj TEXT, status TEXT, budget REAL, extra TEXT, updated REAL,
            PRIMARY KEY(platform, obj))""")

def practice_state(platform):
    _init()
    return {r["obj"]: {"status": r["status"], "budget": r["budget"], "extra": json.loads(r["extra"] or "{}")}
            for r in db.q("SELECT * FROM ads_practice_state WHERE platform=?", (platform,))}

def set_practice(platform, obj, status=None, budget=None, extra=None):
    _init(); cur = practice_state(platform).get(obj) or {}
    db.x("INSERT OR REPLACE INTO ads_practice_state(platform,obj,status,budget,extra,updated) VALUES(?,?,?,?,?,?)",
         (platform, obj, status or cur.get("status"), budget if budget is not None else cur.get("budget"),
          json.dumps(extra if extra is not None else cur.get("extra") or {}), time.time()))

def reset_practice():
    _init(); db.x("DELETE FROM ads_practice_state")

# ------------------------------------------------------------------ request parsing (chat)
def parse_range(text, today=None):
    """-> (since, until, label). Complete days only (until = yesterday) unless 'today' is asked. Default: last 14 days."""
    today = today or dt.date.today(); t = (text or "").lower(); y = today - dt.timedelta(days=1)
    m = re.search(r"\b(?:last|past|previous)\s+(\d{1,3})\s*(day|week|month)s?\b", t)
    if m:
        n = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2)]
        n = max(1, min(n, MAX_DAYS)); return y - dt.timedelta(days=n - 1), y, f"last {n} days"
    if re.search(r"\btoday\b", t): return today, today, "today"
    if re.search(r"\byesterday\b", t): return y, y, "yesterday"
    if re.search(r"\bthis week\b", t): s = today - dt.timedelta(days=today.weekday()); return s, max(s, y), "this week"
    if re.search(r"\blast week\b", t):
        s = today - dt.timedelta(days=today.weekday() + 7); return s, s + dt.timedelta(days=6), "last week"
    if re.search(r"\bthis month\b", t): s = today.replace(day=1); return s, max(s, y), f"{s:%B} so far"
    if re.search(r"\blast month\b", t):
        e = today.replace(day=1) - dt.timedelta(days=1); return e.replace(day=1), e, f"{e:%B %Y}"
    if re.search(r"\b(?:last|this) quarter\b|\b90 days\b|\bthree months\b", t): return y - dt.timedelta(days=89), y, "last 90 days"
    if re.search(r"\b(?:last|past) (?:fortnight|two weeks)\b", t): return y - dt.timedelta(days=13), y, "last 14 days"
    return y - dt.timedelta(days=13), y, "last 14 days"

def parse_platforms(text):
    t = (text or "").lower(); out = []
    if re.search(r"\b(?:meta|facebook|fb|instagram|ig)\b", t): out.append("meta")
    if re.search(r"\b(?:google|adwords|search ads|pmax|youtube)\b", t): out.append("google")
    if re.search(r"\btik ?tok\b", t): out.append("tiktok")
    return out

# ------------------------------------------------------------------ which source answers
def _meta_acct():
    from . import connections
    try: a = connections.get("meta_ads", "ad_account_id") or ""
    except Exception: a = ""
    a = str(a).strip()
    return a if not a or a.startswith("act_") else f"act_{a}"

def source_mode(platform):
    """-> {"mode": live|practice|setup, "connected": bool, "why": str}. Never raises. On a real workspace a non-live source is
    'setup' (nothing is read, no DEMO numbers) unless the owner explicitly opted that area into labelled practice (realify)."""
    r = _source_mode(platform)
    if r["mode"] != "live":
        try:
            from . import live_ops, exec_hub as hub
            if live_ops.no_fakes() and not hub.practice_on(AREA[platform]): r = {**r, "mode": "setup"}
        except Exception: pass
    return r

def _source_mode(platform):
    from . import connections, exec_hub as hub
    try: conn = connections.has(CONN[platform])
    except Exception: conn = False
    if platform == "meta":
        if not conn: return {"mode": "practice", "connected": False, "why": "Meta isn't connected"}
        try:
            from .live import meta as LM
            g = LM.gates(_meta_acct())
        except Exception as e: g = {"ok": False, "reasons": [type(e).__name__]}
        return {"mode": "live" if g["ok"] else "practice", "connected": True,
                "why": "live" if g["ok"] else "Meta is connected but live reads are switched off (" + "; ".join(g.get("reasons") or []) + ")"}
    hub.load_areas()
    aid = "google_ads" if platform == "google" else "tiktok_ads"
    m = hub.mode(aid)
    return {"mode": m, "connected": conn, "why": "live" if m == "live" else (f"{LABEL[platform]} is connected but live is switched off" if conn else f"{LABEL[platform]} isn't connected")}

# ------------------------------------------------------------------ PRACTICE simulator (deterministic, labelled DEMO, planted problems)
def _a(i, n, pair):
    lo, hi = pair if isinstance(pair, (tuple, list)) else (pair, pair)
    t = i / (n - 1) if n > 1 else 1.0
    return lo + (hi - lo) * t

META_BOOK = [
    dict(cid="120200000000000101", campaign="DEMO | Cold | Lead form", objective="OUTCOME_LEADS", sid="120200000000001001", adset="DEMO | Broad 25-55",
         budget=40.0, cpm=11.0, rfreq=4.1, learning="SUCCESS", ads=[
            dict(id="120200000000010001", name="DEMO | Video | Hook: stuck at 20 clients", share=.7, video=True, ctr=(2.2, .7), dfreq=(1.1, 1.9),
                 hook=.31, hold=.42, cvr=.10, title="Free 20-minute scaling audit", body="(Demo copy) Stuck at 20 clients and fully booked? Here's the 3-step system that gets coaches past it."),
            dict(id="120200000000010002", name="DEMO | Static | 5-step checklist", share=.3, video=False, ctr=(1.3, 1.25), dfreq=(1.1, 1.2), cvr=.09,
                 title="The 5-step client checklist", body="(Demo copy) Download the checklist to fill your calendar.")]),
    dict(cid="120200000000000101", campaign="DEMO | Cold | Lead form", objective="OUTCOME_LEADS", sid="120200000000001002", adset="DEMO | Lookalike 1% bookers",
         budget=15.0, cpm=14.0, rfreq=1.7, learning="SUCCESS", ads=[
            dict(id="120200000000010003", name="DEMO | Video | Walkthrough: the offer change", share=1, video=True, ctr=(2.6, 2.5), dfreq=(1.1, 1.2),
                 hook=.36, hold=.47, cvr=.17, title="The offer change, explained", body="(Demo copy) A 4-minute breakdown of the offer structure.")]),
    dict(cid="120200000000000101", campaign="DEMO | Cold | Lead form", objective="OUTCOME_LEADS", sid="120200000000001003", adset="DEMO | Interest stack",
         budget=60.0, cpm=12.0, rfreq=2.2, learning="SUCCESS", ads=[
            dict(id="120200000000010004", name="DEMO | Video | Talking head intro", share=1, video=True, ctr=(.95, .9), dfreq=(1.1, 1.3),
                 hook=.11, hold=.30, cvr=.045, title="Grow your coaching business", body="(Demo copy) Hi, I'm a business coach and today I want to talk about growth.")]),
    dict(cid="120200000000000101", campaign="DEMO | Cold | Lead form", objective="OUTCOME_LEADS", sid="120200000000001004", adset="DEMO | Retarget 7d engagers",
         budget=12.0, cpm=41.0, rfreq=7.4, learning="SUCCESS", ads=[
            dict(id="120200000000010005", name="DEMO | Static | Last chance", share=1, video=False, ctr=(1.4, 1.0), dfreq=(1.6, 2.4), cvr=.07,
                 title="Still thinking about it?", body="(Demo copy) Your audit slot is still open this week.")]),
    dict(cid="120200000000000101", campaign="DEMO | Cold | Lead form", objective="OUTCOME_LEADS", sid="120200000000001005", adset="DEMO | Test | Calendly event",
         budget=10.0, cpm=18.0, rfreq=1.5, learning="FAIL", ads=[
            dict(id="120200000000010006", name="DEMO | Static | Book a call", share=1, video=False, ctr=(1.1, 1.1), dfreq=(1.1, 1.1), cvr=.035,
                 title="Book your strategy call", body="(Demo copy) Pick a time that suits you.")]),
    dict(cid="120200000000000102", campaign="DEMO | Website | Book a call (VSL)", objective="OUTCOME_LEADS", sid="120200000000001006", adset="DEMO | Broad | VSL page",
         budget=35.0, cpm=13.0, rfreq=1.9, learning="SUCCESS", ads=[
            dict(id="120200000000010007", name="DEMO | Video | Watch the 9-minute training", share=1, video=True, ctr=(2.5, 2.4), dfreq=(1.1, 1.3),
                 hook=.29, hold=.38, lpv=.46, cvr=.015, title="Free training: the 3-call close", body="(Demo copy) Watch the 9-minute training, then book a call if it fits.")]),
]
GOOGLE_BOOK = [
    dict(id="20000000001", name="DEMO | Search | Brand", budget=20.0, util=.75, ctr=.092, cpc=.8, cvr=.12, lost_b=.03, lost_r=.08,
         headlines=["DEMO Coaching Co", "Official site", "Book a free call"]),
    dict(id="20000000002", name="DEMO | Search | Business coach near me", budget=25.0, util=1.0, ctr=.055, cpc=2.1, cvr=.09, lost_b=.41, lost_r=.10,
         headlines=["Business coach for coaches", "Fill your calendar", "Free 20-min audit"]),
    dict(id="20000000003", name="DEMO | Search | Broad match test", budget=40.0, util=.98, ctr=.011, cpc=3.4, cvr=.006, lost_b=.02, lost_r=.55,
         headlines=["Coaching", "Learn more", "Click here"]),
]
TIKTOK_BOOK = [
    dict(gid="1800000000000001", group="DEMO | Broad 18-44 A", cid="1790000000000001", campaign="DEMO | Traffic | UGC", budget=30.0, cpm=7.0, rfreq=1.6,
         ads=[dict(id="1810000000000001", name="DEMO | UGC | Hook A 'I was stuck'", ctr=(.6, .55), dfreq=(1.1, 1.2), hook=.08, hook6=.03, cvr=.03,
                   text="(Demo copy) I was stuck for two years until I changed one thing.")]),
    dict(gid="1800000000000002", group="DEMO | Broad 18-44 B", cid="1790000000000001", campaign="DEMO | Traffic | UGC", budget=20.0, cpm=7.5, rfreq=1.5,
         ads=[dict(id="1810000000000002", name="DEMO | UGC | Hook B 'The 3 calls'", ctr=(1.6, 1.55), dfreq=(1.1, 1.2), hook=.34, hook6=.17, cvr=.09,
                   text="(Demo copy) The 3 calls that booked my calendar out.")]),
    dict(gid="1800000000000003", group="DEMO | Interest | Business", cid="1790000000000002", campaign="DEMO | Traffic | Evergreen", budget=25.0, cpm=8.0, rfreq=3.9,
         ads=[dict(id="1810000000000003", name="DEMO | Talking head | Old creative", ctr=(1.4, .5), dfreq=(1.1, 1.8), hook=.24, hook6=.10, cvr=.06,
                   text="(Demo copy) Three mistakes new coaches make.")]),
]

def _days(since, until):
    n = (until - since).days + 1
    return [since + dt.timedelta(days=i) for i in range(max(0, n))]

def _jit(r, k=.08): return 1 + r.uniform(-k, k)
def _int(r, x): f = int(x); return f + (1 if r.random() < (x - f) else 0)

class Practice:
    """Answers the same requests the live transports make, from the DEMO books above.
    scenario: full | empty | partial | rate_limited | hard_rate_limited | auth | disabled"""
    mode = "practice"
    def __init__(self, platform, scenario="full"):
        self.platform, self.scenario, self.calls, self._seen = platform, scenario, [], {}
    def _hit(self, key):
        self._seen[key] = self._seen.get(key, 0) + 1; return self._seen[key]
    def _common(self, key):
        code = {"meta": 80004, "google": 429, "tiktok": 40100}[self.platform]
        if self.scenario == "auth": raise SourceError("The login was rejected (expired or revoked).", "auth", 190 if self.platform == "meta" else 401)
        if self.scenario == "rate_limited" and key == "insights" and self._hit(key) <= 2: raise SourceError("Rate limited by the platform.", "rate_limit", code)
        if self.scenario == "hard_rate_limited" and key == "insights": raise SourceError("Rate limited by the platform.", "rate_limit", code)

    # ---- Meta Graph
    def meta(self, path, **p):
        self.calls.append({"method": "GET", "url": f"https://graph.facebook.com/{META_V}/{path}", "params": sorted(p)})
        acct = PRACTICE_ACCT["meta"]; st = practice_state("meta")
        self._common("insights" if path.endswith("/insights") else path.split("/")[-1])
        empty = self.scenario == "empty"
        if path == acct:
            return {"id": acct, "name": "DEMO · Practice ad account (simulated)", "currency": "GBP", "timezone_name": "Europe/London",
                    "account_status": 2 if self.scenario == "disabled" else 1}
        if path == f"{acct}/adsets":
            out = [] if empty else [{"id": b["sid"], "name": b["adset"], "campaign_id": b["cid"], "campaign": {"id": b["cid"], "name": b["campaign"], "objective": b["objective"]},
                    "daily_budget": str(int(round((st.get(b["sid"], {}).get("budget") or b["budget"]) * 100))),
                    "effective_status": st.get(b["sid"], {}).get("status") or "ACTIVE", "learning_stage_info": {"status": b["learning"]}} for b in META_BOOK]
            out += [{"id": k, "name": v["extra"].get("name"), "campaign_id": v["extra"].get("campaign_id"), "daily_budget": str(int((v["budget"] or 0) * 100)),
                     "effective_status": v["status"] or "PAUSED", "learning_stage_info": {"status": "LEARNING"}}
                    for k, v in st.items() if v["extra"].get("copy_of") and not empty]
            return {"data": out, "paging": {"cursors": {"before": "MA", "after": "MQ"}}}
        if path == f"{acct}/ads":
            if self.scenario == "partial" and "creative" in str(p.get("fields", "")):
                raise SourceError("(#200) Requires pages_read_engagement permission to read creatives", "permission", 200)
            out = []
            for b in ([] if empty else META_BOOK):
                for a in b["ads"]:
                    row = {"id": a["id"], "name": a["name"], "adset_id": b["sid"], "campaign_id": b["cid"],
                           "effective_status": st.get(a["id"], {}).get("status") or st.get(b["sid"], {}).get("status") or "ACTIVE"}
                    if "creative" in str(p.get("fields", "")):
                        row["creative"] = {"id": "9" + a["id"][1:], "title": a["title"], "body": a["body"], "object_type": "VIDEO" if a["video"] else "SHARE",
                                           "thumbnail_url": f"/api/mbang/ads-analysis/demo-thumb/{a['id']}.svg"}
                    out.append(row)
            return {"data": out, "paging": {"cursors": {"before": "MA", "after": "MQ"}}}
        if path == f"{acct}/insights":
            tr = json.loads(p.get("time_range") or "{}"); since, until = dt.date.fromisoformat(tr["since"]), dt.date.fromisoformat(tr["until"])
            return {"data": [] if empty else self._meta_rows(since, until, bool(p.get("time_increment")), st), "paging": {"cursors": {"before": "MA", "after": "MQ"}}}
        raise SourceError(f"Unsupported practice path {path}", "provider", 100)

    def _meta_rows(self, since, until, daily, st):
        days = _days(since, until); n = len(days); rows = []
        for b in META_BOOK:
            for a in b["ads"]:
                r = random.Random(a["id"]); agg = None
                paused = (st.get(a["id"], {}).get("status") or st.get(b["sid"], {}).get("status")) == "PAUSED"
                bud = st.get(b["sid"], {}).get("budget") or b["budget"]
                for i, d in enumerate(days):
                    spend = 0.0 if paused and i == n - 1 else bud * a["share"] * _jit(r)
                    cpm = b["cpm"] * _jit(r, .06); imp = _int(r, spend * 1000 / cpm); ctr = _a(i, n, a["ctr"]) / 100 * _jit(r, .05)
                    lc = _int(r, imp * ctr); clicks = _int(r, lc * 1.55); lpv = _int(r, lc * a["lpv"]) if a.get("lpv") else None
                    conv = _int(r, (lpv if lpv is not None else lc) * a["cvr"] * _jit(r, .2))
                    v3 = _int(r, imp * a["hook"]) if a["video"] else 0; tp = _int(r, v3 * a.get("hold", 0)) if a["video"] else 0
                    m = {"spend": spend, "imp": imp, "lc": lc, "clicks": clicks, "lpv": lpv, "conv": conv, "v3": v3, "tp": tp, "freq": _a(i, n, a["dfreq"])}
                    if daily: rows.append(self._meta_row(b, a, m, d, d))
                    else: agg = m if agg is None else {k: ((agg[k] or 0) + (m[k] or 0) if m[k] is not None else None) if k != "freq" else m[k] for k in m}
                if not daily and agg: agg["freq"] = b["rfreq"]; rows.append(self._meta_row(b, a, agg, days[0], days[-1]))
        return rows

    @staticmethod
    def _meta_row(b, a, m, d0, d1):
        acts = [{"action_type": "link_click", "value": str(m["lc"])}]
        if m["lpv"] is not None: acts.append({"action_type": "landing_page_view", "value": str(m["lpv"])})
        lead_key = "offsite_conversion.fb_pixel_lead" if a.get("lpv") else "lead"
        if m["conv"]: acts.append({"action_type": lead_key, "value": str(m["conv"])})
        if m["v3"]: acts.append({"action_type": "video_view", "value": str(m["v3"])})
        s, imp = m["spend"], m["imp"]
        row = {"account_id": PRACTICE_ACCT["meta"][4:], "campaign_id": b["cid"], "campaign_name": b["campaign"], "adset_id": b["sid"], "adset_name": b["adset"],
               "ad_id": a["id"], "ad_name": a["name"], "date_start": d0.isoformat(), "date_stop": d1.isoformat(),
               "spend": f"{s:.2f}", "impressions": str(imp), "reach": str(int(imp / max(m["freq"], 1))), "frequency": f"{m['freq']:.6f}",
               "clicks": str(m["clicks"]), "inline_link_clicks": str(m["lc"]),
               "ctr": f"{(m['clicks'] / imp * 100) if imp else 0:.6f}", "inline_link_click_ctr": f"{(m['lc'] / imp * 100) if imp else 0:.6f}",
               "cpc": f"{(s / m['clicks']) if m['clicks'] else 0:.6f}", "cpm": f"{(s * 1000 / imp) if imp else 0:.6f}", "actions": acts,
               "cost_per_action_type": [{"action_type": lead_key, "value": f"{s / m['conv']:.6f}"}] if m["conv"] else []}
        if m["tp"]: row["video_thruplay_watched_actions"] = [{"action_type": "video_view", "value": str(m["tp"])}]
        return row

    # ---- Google GAQL searchStream
    def gaql(self, customer, query):
        q = " ".join(query.split())
        self.calls.append({"method": "POST", "url": f"https://googleads.googleapis.com/v26/customers/{customer}/googleAds:searchStream", "query": q[:300]})
        st = practice_state("google")
        if self.scenario == "auth": raise SourceError("Google rejected the login (UNAUTHENTICATED).", "auth", 401)
        if self.scenario == "partial" and "FROM ad_group_ad" in q: raise SourceError("PERMISSION_DENIED: the login can't read ads in this account.", "permission", 403)
        if "FROM campaign " in q: self._common("insights")
        if self.scenario == "empty": return [{"results": [], "fieldMask": "", "requestId": "demo"}]
        m = re.search(r"segments\.date BETWEEN '(\d{4}-\d\d-\d\d)' AND '(\d{4}-\d\d-\d\d)'", q)
        since, until = dt.date.fromisoformat(m.group(1)), dt.date.fromisoformat(m.group(2))
        res = []
        if "FROM ad_group_ad" in q:
            for c in GOOGLE_BOOK:
                res.append({"campaign": {"resourceName": f"customers/{customer}/campaigns/{c['id']}", "id": c["id"], "name": c["name"]},
                            "adGroup": {"resourceName": f"customers/{customer}/adGroups/{c['id']}1", "id": c["id"] + "1", "name": c["name"].replace("DEMO | Search | ", "DEMO | AG | ")},
                            "adGroupAd": {"resourceName": f"customers/{customer}/adGroupAds/{c['id']}1~{c['id']}11", "status": "ENABLED",
                                          "ad": {"id": c["id"] + "11", "finalUrls": ["https://example.com/demo-landing"], "type": "RESPONSIVE_SEARCH_AD",
                                                 "responsiveSearchAd": {"headlines": [{"text": h} for h in c["headlines"]], "descriptions": [{"text": "(Demo copy) Book a free 20-minute audit."}]}}},
                            "metrics": {"impressions": "0"}})
            return [{"results": res, "fieldMask": "campaign.id,adGroupAd.ad.responsiveSearchAd.headlines", "requestId": "demo"}]
        days = _days(since, until); n = len(days)
        for c in GOOGLE_BOOK:
            r = random.Random(c["id"]); stc = st.get(c["id"], {}); bud = stc.get("budget") or c["budget"]; paused = stc.get("status") == "PAUSED"
            for i, d in enumerate(days):
                cost = 0 if paused and i == n - 1 else bud * c["util"] * _jit(r); clicks = _int(r, cost / (c["cpc"] * _jit(r, .05))); imp = _int(r, clicks / (c["ctr"] * _jit(r, .05)))
                conv = round(clicks * c["cvr"] * _jit(r, .3), 2) if r.random() > .15 else 0.0
                res.append({"campaign": {"resourceName": f"customers/{customer}/campaigns/{c['id']}", "id": c["id"], "name": c["name"],
                                         "status": "PAUSED" if paused else "ENABLED", "advertisingChannelType": "SEARCH"},
                            "campaignBudget": {"resourceName": f"customers/{customer}/campaignBudgets/9{c['id']}", "amountMicros": str(int(bud * 1e6))},
                            "metrics": {"costMicros": str(int(cost * 1e6)), "impressions": str(imp), "clicks": str(clicks), "ctr": (clicks / imp) if imp else 0,
                                        "averageCpc": (cost * 1e6 / clicks) if clicks else 0, "averageCpm": (cost * 1e9 / imp) if imp else 0,
                                        "conversions": conv, "conversionsValue": 0.0, "searchImpressionShare": max(.1, 1 - c["lost_b"] - c["lost_r"]),
                                        "searchBudgetLostImpressionShare": c["lost_b"], "searchRankLostImpressionShare": c["lost_r"]},
                            "segments": {"date": d.isoformat()}})
        return [{"results": res[k:k + 10000], "fieldMask": "campaign.id,metrics.cost_micros,segments.date", "requestId": "demo"} for k in range(0, max(len(res), 1), 10000)]

    # ---- TikTok
    def tiktok(self, path, **p):
        self.calls.append({"method": "GET", "url": f"https://business-api.tiktok.com/open_api/v1.3/{path}", "params": sorted(p)})
        st = practice_state("tiktok")
        if self.scenario == "auth": return {"code": 40105, "message": "Access token is invalid", "request_id": "demo"}
        if path.startswith("report/"):
            try: self._common("insights")
            except SourceError: return {"code": 40100, "message": "Too many requests", "request_id": "demo", "data": {}}
        if self.scenario == "partial" and path.startswith("adgroup/get"):
            return {"code": 40001, "message": "No permission to operate this advertiser's ad groups", "request_id": "demo"}
        empty = self.scenario == "empty"
        if path.startswith("adgroup/get"):
            lst = [] if empty else [{"adgroup_id": g["gid"], "adgroup_name": g["group"], "campaign_id": g["cid"], "budget": st.get(g["gid"], {}).get("budget") or g["budget"],
                                     "budget_mode": "BUDGET_MODE_DAY", "operation_status": "DISABLE" if st.get(g["gid"], {}).get("status") == "PAUSED" else "ENABLE",
                                     "secondary_status": "ADGROUP_STATUS_DELIVERY_OK"} for g in TIKTOK_BOOK]
            return {"code": 0, "message": "OK", "request_id": "demo", "data": {"list": lst, "page_info": {"page": 1, "page_size": 100, "total_number": len(lst), "total_page": 1}}}
        if path.startswith("report/integrated/get"):
            since, until = dt.date.fromisoformat(p["start_date"]), dt.date.fromisoformat(p["end_date"])
            daily = "stat_time_day" in json.loads(p["dimensions"]); days = _days(since, until); n = len(days); lst = []
            for g in ([] if empty else TIKTOK_BOOK):
                for a in g["ads"]:
                    r = random.Random(a["id"]); bud = st.get(g["gid"], {}).get("budget") or g["budget"]; paused = st.get(g["gid"], {}).get("status") == "PAUSED"; agg = None
                    for i, d in enumerate(days):
                        s = 0 if paused and i == n - 1 else bud * _jit(r); imp = _int(r, s * 1000 / (g["cpm"] * _jit(r, .06))); cl = _int(r, imp * _a(i, n, a["ctr"]) / 100)
                        m = {"spend": s, "imp": imp, "cl": cl, "conv": _int(r, cl * a["cvr"] * _jit(r, .2)), "v2": _int(r, imp * a["hook"]), "v6": _int(r, imp * a["hook6"]), "freq": _a(i, n, a["dfreq"])}
                        if daily: lst.append(self._tt_row(g, a, m, d))
                        else: agg = m if agg is None else {k: agg[k] + m[k] if k != "freq" else m[k] for k in m}
                    if not daily and agg: agg["freq"] = g["rfreq"]; lst.append(self._tt_row(g, a, agg, None))
            size = int(p.get("page_size", 1000)); page = int(p.get("page", 1)); chunk = lst[(page - 1) * size: page * size]
            return {"code": 0, "message": "OK", "request_id": "demo", "data": {"list": chunk, "page_info": {"page": page, "page_size": size, "total_number": len(lst), "total_page": max(1, -(-len(lst) // size))}}}
        return {"code": 40002, "message": f"unsupported practice path {path}", "request_id": "demo"}

    @staticmethod
    def _tt_row(g, a, m, d):
        dims = {"ad_id": a["id"]}
        if d: dims["stat_time_day"] = f"{d.isoformat()} 00:00:00"
        imp, s = m["imp"], m["spend"]
        return {"dimensions": dims, "metrics": {
            "campaign_id": g["cid"], "campaign_name": g["campaign"], "adgroup_id": g["gid"], "adgroup_name": g["group"], "ad_name": a["name"], "ad_text": a["text"],
            "spend": f"{s:.2f}", "impressions": str(imp), "clicks": str(m["cl"]), "ctr": f"{(m['cl'] / imp * 100) if imp else 0:.2f}",
            "cpc": f"{(s / m['cl']) if m['cl'] else 0:.2f}", "cpm": f"{(s * 1000 / imp) if imp else 0:.2f}", "reach": str(int(imp / max(m["freq"], 1))),
            "frequency": f"{m['freq']:.2f}", "conversion": str(m["conv"]), "cost_per_conversion": f"{(s / m['conv']) if m['conv'] else 0:.2f}",
            "video_play_actions": str(int(imp * .9)), "video_watched_2s": str(m["v2"]), "video_watched_6s": str(m["v6"])}}

# ------------------------------------------------------------------ LIVE transports (read-only)
class Live:
    mode = "live"
    def __init__(self, platform):
        self.platform, self.calls = platform, []
    def meta(self, path, **p):
        from .live import meta as LM, net
        self.calls.append({"method": "GET", "url": f"{LM.BASE}/{LM.GRAPH_VERSION}/{path}"})
        try: cl = LM.client_for_tenant(_meta_acct())
        except LM.MetaDisabled as e: raise SourceError("Meta live reads are switched off: " + "; ".join(e.reasons), "disconnected")
        try: return cl.get(path, **p)
        except net.LiveError as e:
            c = getattr(e, "code", None)
            if c == 190 or getattr(e, "status", None) == 401: raise SourceError("Meta rejected the login (expired or revoked).", "auth", 190, "Reconnect Meta in Connections.")
            if c in LM.RATE_LIMIT_CODES: raise SourceError("Meta is rate-limiting this ad account.", "rate_limit", c)
            if c == 10 or (isinstance(c, int) and 200 <= c <= 299) or getattr(e, "status", None) == 403:
                raise SourceError(f"Meta permission missing ({net.redact(str(e))[:160]}).", "permission", c, "Grant ads_read (and pages_read_engagement for creatives), then reconnect.")
            raise SourceError(f"Meta error: {net.redact(str(e))[:160]}", "provider", c)
    def _hub(self, aid):
        from . import exec_hub as hub
        hub.load_areas(); return hub, hub.Http(aid, "live"), hub._live_conn(aid)
    @staticmethod
    def _map(e):
        k = {"auth": "auth", "permission": "permission", "rate_limit": "rate_limit", "rate": "rate_limit"}.get(e.kind, "provider")
        return SourceError(str(e), k, e.code, e.fix)
    def gaql(self, customer, query):
        from .areas import google_ads as GA
        hub, h, c = self._hub("google_ads")
        try:
            hd = GA.headers(h, c)
            j = h.req("POST", f"{GA.BASE}/customers/{customer}/googleAds:searchStream", headers=hd, json_body={"query": query})
        except hub.ExError as e: raise self._map(e)
        finally: self.calls += h.calls
        return j if isinstance(j, list) else [j]
    def tiktok(self, path, **p):
        from .areas import tiktok_ads as TT
        hub, h, c = self._hub("tiktok_ads")
        try: return h.req("GET", f"{TT._base(c)}/{path}", headers={"Access-Token": c.get("access_token") or ""}, params=p) or {}
        except hub.ExError as e: raise self._map(e)
        finally: self.calls += h.calls

def account_id(platform, src):
    if src.mode != "live": return PRACTICE_ACCT[platform]
    from . import connections
    if platform == "meta": return _meta_acct()
    if platform == "google":
        from .areas import google_ads as GA
        return GA._cid(connections.get("google_ads", "customer_id"))
    return str(connections.get("tiktok_ads", "advertiser_id") or "")

def _retry(fn, notes, what, tries=4):
    for i in range(tries):
        try: return fn()
        except SourceError as e:
            if e.kind != "rate_limit" or i == tries - 1: raise
            notes.append(f"{what}: rate-limited, waited and retried"); SLEEP(min(30, 2 ** i))

# ------------------------------------------------------------------ normalised model
KEYS = ("spend", "impressions", "clicks", "link_clicks", "lpv", "conversions", "value", "v3", "thru")
def blank(): return {k: 0.0 for k in KEYS} | {"lpv_known": False, "video": False}
def add(a, b):
    for k in KEYS: a[k] += float(b.get(k) or 0)
    a["lpv_known"] |= bool(b.get("lpv_known")); a["video"] |= bool(b.get("video")); return a
def derive(m, freq=None):
    # A measured zero link clicks is distinct from clicks on the rest of an ad.
    lc = m.get("link_clicks") if m.get("link_clicks") is not None else m.get("clicks") or 0
    m = {**blank(), **m}
    imp, s = m["impressions"], m["spend"]
    d = dict(m); d["spend"] = round(m["spend"], 2)
    d["ctr"] = round(lc / imp * 100, 2) if imp else None
    d["cpc"] = round(s / lc, 2) if lc else None
    d["cpm"] = round(s * 1000 / imp, 2) if imp else None
    d["cpa"] = round(s / m["conversions"], 2) if m["conversions"] else None
    d["roas"] = round(m["value"] / s, 2) if s and m["value"] else None
    d["hook_rate"] = round(m["v3"] / imp * 100, 1) if imp and m["video"] else None
    d["hold_rate"] = round(m["thru"] / m["v3"] * 100, 1) if m["v3"] else None
    d["lp_rate"] = round(m["lpv"] / lc * 100, 1) if lc and m["lpv_known"] else None
    base = m["lpv"] if m["lpv_known"] else lc
    d["cvr"] = round(m["conversions"] / base * 100, 2) if base else None
    d["frequency"] = round(freq, 2) if freq else None
    return d

def _f(x):
    try: return float(x)
    except (TypeError, ValueError): return 0.0
def _act(acts, *names):
    return sum(_f(a.get("value")) for a in acts or [] if a.get("action_type") in names)
CONV_TYPES = ("lead", "offsite_conversion.fb_pixel_lead", "onsite_conversion.lead_grouped", "offsite_conversion.fb_pixel_complete_registration",
              "offsite_conversion.fb_pixel_purchase", "purchase", "schedule", "offsite_conversion.fb_pixel_custom")

def _meta_metrics(r):
    acts = r.get("actions") or []
    conv = max(_act(acts, "lead", "offsite_conversion.fb_pixel_lead", "onsite_conversion.lead_grouped"),
               _act(acts, "offsite_conversion.fb_pixel_purchase", "purchase"), _act(acts, "schedule", "offsite_conversion.fb_pixel_complete_registration"))
    has_lpv = any(a.get("action_type") == "landing_page_view" for a in acts)
    return {"spend": _f(r.get("spend")), "impressions": _f(r.get("impressions")), "clicks": _f(r.get("clicks")),
            "link_clicks": _f(r["inline_link_clicks"]) if r.get("inline_link_clicks") not in (None, "") else _act(acts, "link_click"), "lpv": _act(acts, "landing_page_view"), "lpv_known": has_lpv,
            "conversions": conv, "value": _act(r.get("action_values"), "offsite_conversion.fb_pixel_purchase", "purchase"),
            "v3": _act(acts, "video_view"), "thru": _act(r.get("video_thruplay_watched_actions"), "video_view"),
            "video": any(a.get("action_type") == "video_view" for a in acts)}

def _thirds(series, key):
    """Trend: first-third vs last-third value of a ratio metric, recomputed from sums."""
    n = len(series)
    if n < 6: return None
    k = max(2, n // 3); first, last = blank(), blank()
    for d in series[:k]: add(first, d)
    for d in series[-k:]: add(last, d)
    return derive(first).get(key), derive(last).get(key)

def _assemble(platform, acct, ads, groups, notes, missing):
    """ads: {id: {..., "series": {date: metrics}, "range": metrics, "freq": x}}; groups: {id: {...}} -> normalised result.
    Every ad and group row carries platform, account_id and tenant; the result carries the platform's attribution semantics."""
    out_ads, out_groups = [], []; tenant = _tenant()
    for g in groups.values(): g.update(m=blank(), ads=[])
    for a in ads.values():
        days = [a["series"][k] for k in sorted(a["series"])]
        tot = add(blank(), a["range"]) if a.get("range") else blank()
        if not a.get("range"):
            for d in days: add(tot, d)
        m = derive(tot, a.get("freq"))
        tr = {}
        for key in ("ctr", "cpm", "cpa", "hook_rate"):
            t = _thirds(days, key)
            if t and None not in t: tr[key] = [t[0], t[1]]
        fq = [d.get("freq") for d in days if d.get("freq")]
        if len(fq) >= 6: k = max(2, len(fq) // 3); tr["frequency"] = [round(sum(fq[:k]) / k, 2), round(sum(fq[-k:]) / k, 2)]
        row = {k: a.get(k) for k in ("id", "name", "group_id", "campaign_id", "status", "creative")}
        g = groups.get(a.get("group_id"))
        if not row.get("campaign_id") and g is not None: row["campaign_id"] = g.get("campaign_id")
        row.update(group=(g or {}).get("name") or a.get("group_name"), campaign=a.get("campaign") or (g or {}).get("campaign"), m=m, trend=tr,
                   daily=[{"date": k, "spend": round(a["series"][k]["spend"], 2), "ctr": derive(a["series"][k]).get("ctr")} for k in sorted(a["series"])],
                   platform=platform, account_id=acct.get("id"), tenant=tenant)
        out_ads.append(row)
        if g is not None: add(g["m"], tot); g["ads"].append(a["id"]); g.setdefault("_freq", []).append((tot["impressions"], a.get("freq") or 0))
    for g in groups.values():
        w = sum(i for i, _ in g.get("_freq", [])); fr = sum(i * f for i, f in g.pop("_freq", [])) / w if w else None
        g["m"] = derive(g["m"], g.get("freq") or fr); g.update(platform=platform, account_id=acct.get("id"), tenant=tenant); out_groups.append(g)
    out_ads.sort(key=lambda r: -r["m"]["spend"]); out_groups.sort(key=lambda r: -r["m"]["spend"])
    tot = blank()
    for a in out_ads: add(tot, {k: a["m"][k] for k in KEYS} | {"lpv_known": a["m"]["lpv_known"], "video": a["m"]["video"]})
    if not acct.get("currency"):   # a note, not a gap in the numbers: the amounts are complete, only the unit label is unknown
        notes.append("account currency not returned by the provider: amounts are shown without a currency symbol; compare within this platform only")
    attribution = {**ATTRIBUTION[platform], "currency": acct.get("currency") or None, "currency_known": bool(acct.get("currency"))}
    return {"platform": platform, "account": acct, "ads": out_ads, "groups": out_groups, "totals": derive(tot), "notes": notes, "missing": missing,
            "attribution": attribution, "tenant": tenant, "account_id": acct.get("id")}

def fetch_meta(src, since, until, notes):
    acct_id = account_id("meta", src); missing = []
    if not acct_id: raise SourceError("No Meta ad account id is saved.", "disconnected", fix="Add the ad account id on the Meta card.")
    acc = src.meta(acct_id, fields="id,name,currency,account_status,timezone_name")
    if int(acc.get("account_status") or 1) != 1:
        raise SourceError(f"The ad account isn't active (status {acc.get('account_status')}).", "account", acc.get("account_status"), "Fix billing or the account review in Ads Manager.")
    def paged(path, **p):
        out, j = [], _retry(lambda: src.meta(path, **p), notes, "Meta " + path.split("/")[-1])
        for i in range(30):
            out += j.get("data") or []
            pg = j.get("paging") or {}
            if not pg.get("next"): break
            if i == 29:   # stopped before the end: say so, don't pass a truncated pull off as the whole account
                missing.append({"what": f"{path.split('/')[-1]} beyond page 30", "why": "the pull stopped at the paging cap", "fix": "Analyse a shorter date range."}); break
            after = (pg.get("cursors") or {}).get("after"); j = _retry(lambda after=after: src.meta(path, **{**p, "after": after}), notes, "Meta paging")
        return out
    groups = {}
    for s in paged(f"{acct_id}/adsets", fields="id,name,campaign_id,campaign{id,name,objective},daily_budget,lifetime_budget,effective_status,learning_stage_info", limit=200):
        groups[s["id"]] = {"id": s["id"], "name": s.get("name"), "campaign_id": s.get("campaign_id"), "campaign": (s.get("campaign") or {}).get("name"),
                           "budget": _f(s.get("daily_budget")) / 100 if s.get("daily_budget") else None, "status": s.get("effective_status"),
                           "learning": (s.get("learning_stage_info") or {}).get("status")}
    try:
        raw_ads = paged(f"{acct_id}/ads", fields="id,name,adset_id,campaign_id,effective_status,creative{id,title,body,thumbnail_url,object_type}", limit=200)
    except SourceError as e:
        if e.kind != "permission": raise
        missing.append({"what": "creatives (thumbnails and copy)", "why": str(e), "fix": e.fix or "Grant pages_read_engagement, then reconnect Meta."})
        raw_ads = paged(f"{acct_id}/ads", fields="id,name,adset_id,campaign_id,effective_status", limit=200)
    ads = {}
    for a in raw_ads:
        cr = a.get("creative") or {}
        ads[a["id"]] = {"id": a["id"], "name": a.get("name"), "group_id": a.get("adset_id"), "campaign_id": a.get("campaign_id"), "status": a.get("effective_status"),
                        "creative": {"title": cr.get("title"), "body": cr.get("body"), "thumb": cr.get("thumbnail_url"), "type": cr.get("object_type")} if cr else None,
                        "series": {}}
    tr = json.dumps({"since": since.isoformat(), "until": until.isoformat()})
    fields = "ad_id,ad_name,adset_id,adset_name,campaign_id,campaign_name,spend,impressions,reach,frequency,clicks,inline_link_clicks,ctr,cpc,cpm,actions,action_values,cost_per_action_type,video_thruplay_watched_actions"
    for r in paged(f"{acct_id}/insights", level="ad", time_range=tr, time_increment=1, fields=fields, limit=500):
        a = ads.setdefault(r["ad_id"], {"id": r["ad_id"], "name": r.get("ad_name"), "group_id": r.get("adset_id"), "campaign_id": r.get("campaign_id"), "series": {}, "creative": None})
        a["group_name"], a["campaign"] = r.get("adset_name"), r.get("campaign_name")
        a["series"][r["date_start"]] = _meta_metrics(r) | {"freq": _f(r.get("frequency"))}
    try:
        for r in paged(f"{acct_id}/insights", level="ad", time_range=tr, fields=fields, limit=500):
            if r.get("ad_id") in ads: ads[r["ad_id"]]["range"] = _meta_metrics(r); ads[r["ad_id"]]["freq"] = _f(r.get("frequency"))
    except SourceError as e:   # the daily series is in hand; losing the range-level pass makes the result PARTIAL (summed days, no true reach/frequency), not a failure
        if e.kind != "rate_limit": raise
        missing.append({"what": "range-level reach and frequency", "why": str(e), "fix": "Totals are summed from daily rows; frequency is the daily average. Re-run in a few minutes for true reach."})
    ads = {k: v for k, v in ads.items() if v["series"] or v.get("range")}
    acct = {"id": acc.get("id"), "name": acc.get("name"), "currency": acc.get("currency") or "GBP"}
    return _assemble("meta", acct, ads, groups, notes, missing)

GAQL_CAMPAIGN = ("SELECT campaign.id, campaign.name, campaign.status, campaign.advertising_channel_type, campaign_budget.amount_micros, "
                 "metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.ctr, metrics.average_cpc, metrics.average_cpm, metrics.conversions, "
                 "metrics.conversions_value, metrics.search_impression_share, metrics.search_budget_lost_impression_share, metrics.search_rank_lost_impression_share, "
                 "segments.date FROM campaign WHERE segments.date BETWEEN '{s}' AND '{u}' AND campaign.status != 'REMOVED'")
GAQL_ADS = ("SELECT campaign.id, campaign.name, ad_group.id, ad_group.name, ad_group_ad.status, ad_group_ad.ad.id, ad_group_ad.ad.final_urls, "
            "ad_group_ad.ad.responsive_search_ad.headlines, ad_group_ad.ad.responsive_search_ad.descriptions, metrics.impressions FROM ad_group_ad "
            "WHERE segments.date BETWEEN '{s}' AND '{u}' AND ad_group_ad.status = 'ENABLED'")

def fetch_google(src, since, until, notes):
    cust = account_id("google", src); missing = []
    if not cust: raise SourceError("No Google Ads customer id is saved.", "disconnected", fix="Add the customer id on the Google Ads card.")
    chunks = _retry(lambda: src.gaql(cust, GAQL_CAMPAIGN.format(s=since, u=until)), notes, "Google campaigns")
    ads, groups, lost = {}, {}, {}
    for ch in chunks:
        for r in ch.get("results") or []:
            c, m = r["campaign"], r.get("metrics") or {}; cid = str(c["id"])
            groups.setdefault(cid, {"id": cid, "name": c.get("name"), "campaign_id": cid, "campaign": c.get("name"), "status": c.get("status"),
                                        "budget": _f((r.get("campaignBudget") or {}).get("amountMicros")) / 1e6 or None, "learning": None,
                                        "budget_resource": (r.get("campaignBudget") or {}).get("resourceName")})
            a = ads.setdefault(cid, {"id": cid, "name": c.get("name"), "group_id": cid, "campaign_id": cid, "status": c.get("status"), "creative": None, "series": {}})
            a["series"][r["segments"]["date"]] = {"spend": _f(m.get("costMicros")) / 1e6, "impressions": _f(m.get("impressions")), "clicks": _f(m.get("clicks")),
                                                  "link_clicks": _f(m.get("clicks")), "conversions": _f(m.get("conversions")), "value": _f(m.get("conversionsValue"))}
            lb, lr = m.get("searchBudgetLostImpressionShare"), m.get("searchRankLostImpressionShare")
            if lb is not None or lr is not None: lost.setdefault(cid, []).append((_f(m.get("impressions")), _f(lb), _f(lr)))
    for cid, xs in lost.items():
        w = sum(i for i, _, _ in xs) or len(xs)
        groups[cid]["lost_budget"] = round(sum((i or 1) * b for i, b, _ in xs) / w, 3)
        groups[cid]["lost_rank"] = round(sum((i or 1) * r for i, _, r in xs) / w, 3)
    try:
        for ch in _retry(lambda: src.gaql(cust, GAQL_ADS.format(s=since, u=until)), notes, "Google ads"):
            for r in ch.get("results") or []:
                cid = str(r["campaign"]["id"]); ad = (r.get("adGroupAd") or {}).get("ad") or {}; rsa = ad.get("responsiveSearchAd") or {}
                if cid in ads and not ads[cid]["creative"]:
                    ads[cid]["creative"] = {"title": " | ".join(h.get("text", "") for h in (rsa.get("headlines") or [])[:3]),
                                            "body": " ".join(d.get("text", "") for d in (rsa.get("descriptions") or [])[:2]), "thumb": None, "type": ad.get("type") or "SEARCH",
                                            "url": (ad.get("finalUrls") or [None])[0]}
    except SourceError as e:
        if e.kind != "permission": raise
        missing.append({"what": "ad copy (headlines)", "why": str(e), "fix": "Give the login Standard access to this customer, then reconnect."})
    acct = {"id": cust, "name": "DEMO · Practice Google Ads customer (simulated)" if src.mode != "live" else f"Google Ads {cust}", "currency": "GBP" if src.mode != "live" else ""}
    return _assemble("google", acct, ads, groups, notes, missing)

TT_METRICS = ["campaign_id", "campaign_name", "adgroup_id", "adgroup_name", "ad_name", "ad_text", "spend", "impressions", "clicks", "ctr", "cpc", "cpm",
              "reach", "frequency", "conversion", "cost_per_conversion", "video_play_actions", "video_watched_2s", "video_watched_6s"]

def _tt(src, path, notes, **p):
    def once():
        j = src.tiktok(path, **p); code = int(j.get("code", 0) or 0)
        if code == 0: return j.get("data") or {}
        msg = str(j.get("message") or "error")[:160]
        if code in (40100, 40016, 51021): raise SourceError(f"TikTok rate limit ({msg}).", "rate_limit", code)
        if code in (40104, 40105): raise SourceError(f"TikTok rejected the access token ({msg}).", "auth", code, "Re-authorise and paste a fresh token on the TikTok card.")
        if code in (40001, 40002): raise SourceError(f"TikTok permission missing ({msg}).", "permission", code, "Grant the Ads Management + Reporting scopes, then re-authorise.")
        raise SourceError(f"TikTok said: {msg} (code {code}).", "provider", code)
    return _retry(once, notes, "TikTok " + path.split("/")[0])

def fetch_tiktok(src, since, until, notes):
    adv = account_id("tiktok", src); missing = []
    if not adv: raise SourceError("No TikTok advertiser id is saved.", "disconnected", fix="Add the advertiser id on the TikTok card.")
    def report(dims):
        out, page = [], 1
        while True:
            d = _tt(src, "report/integrated/get/", notes, advertiser_id=adv, report_type="BASIC", data_level="AUCTION_AD", dimensions=json.dumps(dims),
                    metrics=json.dumps(TT_METRICS), start_date=since.isoformat(), end_date=until.isoformat(), page=page, page_size=1000)
            out += d.get("list") or []
            total = int((d.get("page_info") or {}).get("total_page") or 1)
            if page >= total: return out
            if page >= 50:
                missing.append({"what": f"report rows beyond page 50 of {total}", "why": "the pull stopped at the paging cap", "fix": "Analyse a shorter date range."}); return out
            page += 1
    ads, groups = {}, {}
    def tt_m(m):
        return {"spend": _f(m.get("spend")), "impressions": _f(m.get("impressions")), "clicks": _f(m.get("clicks")), "link_clicks": _f(m.get("clicks")),
                "conversions": _f(m.get("conversion")), "v3": _f(m.get("video_watched_2s")), "thru": _f(m.get("video_watched_6s")), "video": True}
    for r in report(["ad_id", "stat_time_day"]):
        d, m = r["dimensions"], r["metrics"]; aid = str(d["ad_id"])
        a = ads.setdefault(aid, {"id": aid, "name": m.get("ad_name"), "group_id": str(m.get("adgroup_id")), "group_name": m.get("adgroup_name"),
                                 "campaign_id": str(m.get("campaign_id")), "campaign": m.get("campaign_name"), "status": None, "series": {},
                                 "creative": {"title": m.get("ad_name"), "body": m.get("ad_text"), "thumb": None, "type": "VIDEO"}})
        groups.setdefault(a["group_id"], {"id": a["group_id"], "name": m.get("adgroup_name"), "campaign_id": a["campaign_id"], "campaign": m.get("campaign_name"),
                                          "budget": None, "status": None, "learning": None})
        a["series"][d["stat_time_day"][:10]] = tt_m(m) | {"freq": _f(m.get("frequency"))}
    try:
        for r in report(["ad_id"]):
            aid = str(r["dimensions"]["ad_id"])
            if aid in ads: ads[aid]["range"] = tt_m(r["metrics"]); ads[aid]["freq"] = _f(r["metrics"].get("frequency"))
    except SourceError as e:   # daily rows are in hand: PARTIAL, not a failure and not a zero
        if e.kind != "rate_limit": raise
        missing.append({"what": "range-level reach and frequency", "why": str(e), "fix": "Totals are summed from daily rows. Re-run in a few minutes for true reach."})
    try:
        d = _tt(src, "adgroup/get/", notes, advertiser_id=adv, page_size=100)
        for g in d.get("list") or []:
            gid = str(g["adgroup_id"])
            if gid in groups: groups[gid].update(budget=_f(g.get("budget")) or None, status="PAUSED" if g.get("operation_status") == "DISABLE" else "ACTIVE")
    except SourceError as e:
        if e.kind != "permission": raise
        missing.append({"what": "ad group budgets", "why": str(e), "fix": e.fix})
    acct = {"id": adv, "name": "DEMO · Practice TikTok advertiser (simulated)" if src.mode != "live" else f"TikTok advertiser {adv}", "currency": "GBP" if src.mode != "live" else ""}
    return _assemble("tiktok", acct, ads, groups, notes, missing)

FETCH = {"meta": fetch_meta, "google": fetch_google, "tiktok": fetch_tiktok}

# ------------------------------------------------------------------ bottleneck detectors
def _money(v, cur="GBP"):
    sym = {"GBP": "£", "USD": "$", "EUR": "€"}.get((cur or "").upper(), "")
    return f"{sym}{v:,.2f}" if sym else f"{v:,.2f} {cur}".strip()

PROPOSAL = {"execute": False, "approval_required": True, "proposal": True}   # every action is a proposal; nothing here runs anything

def _bind(obj):
    """The identity a fix is bound to: the exact account, campaign and object the finding was made on."""
    return {"account_id": obj.get("account_id"), "campaign_id": obj.get("campaign_id"), "tenant": obj.get("tenant")}
def _act_pause(p, level, obj, why):
    return {"op": "pause", "platform": p, "level": level, "id": obj["id"], "name": obj.get("name"), "label": f"Pause {level.replace('adgroup', 'ad group').replace('adset', 'ad set')}", "why": why,
            **_bind(obj), **PROPOSAL}
def _act_scale(p, level, g, why):
    was = float(g.get("budget") or 0)
    if was <= 0: return None
    return {"op": "scale", "platform": p, "level": level, "id": g["id"], "name": g.get("name"), "was": round(was, 2), "daily_budget": round(was * 1.2, 2),
            "budget_resource": g.get("budget_resource"), "label": f"Scale +20% ({was:,.2f} → {was * 1.2:,.2f}/day)", "why": why, **_bind(g), **PROPOSAL}
def _act_dup(p, g, why):
    if p != "meta": return None
    return {"op": "duplicate", "platform": p, "level": "adset", "id": g["id"], "name": g.get("name"), "label": "Duplicate ad set (created paused)", "why": why, **_bind(g), **PROPOSAL}

GROUP_LEVEL = {"meta": "adset", "google": "campaign", "tiktok": "adgroup"}
AD_LEVEL = {"meta": "ad", "google": "campaign", "tiktok": "ad"}
MIN_CONV = max(3, MIN_SAMPLE // 4)   # house rule: a CPA judged on fewer conversions than this is too few to judge (follows MIN_SAMPLE)

def target_cpa_for(data):
    t = data["totals"]
    return t.get("cpa")

def is_profitable(m, tcpa=None):
    """The profitable-ad exception: an ad or group that returns its spend (ROAS >= 1) or converts at or under the target CPA is never a kill
    candidate, however ugly its CTR, hook rate or frequency look. Unknown economics (no conversions, no target) are NOT 'profitable'."""
    if not m or not m.get("spend"): return False
    if m.get("roas") is not None and m["roas"] >= 1: return True
    return bool(tcpa and m.get("cpa") is not None and m["conversions"] >= MIN_CONV and m["cpa"] <= tcpa)

# what counts as "enough events" for each judgement: (the metric the rule reads, the event count it rests on, the minimum)
SAMPLE_RULES = {
    "ctr": ("link_clicks|clicks", MIN_SAMPLE), "cvr": ("base", MIN_SAMPLE), "lp_rate": ("link_clicks|clicks", MIN_SAMPLE),
    "hook_rate": ("impressions", MIN_SAMPLE * 10), "cpm": ("impressions", MIN_SAMPLE * 10), "frequency": ("impressions", MIN_SAMPLE * 10),
    "cpa": ("conversions", MIN_CONV),
}
def sample_ok(m, *metrics):
    """-> (ok, reason). A rate read on fewer events than the house minimum is 'too few to judge', so it cannot be a bottleneck."""
    for key in metrics:
        what, need = SAMPLE_RULES[key]
        if what == "base":
            n = (m.get("lpv") or 0) if m.get("lpv_known") else m.get("link_clicks",m.get("clicks")) or 0
        elif "|" in what: n = next((m.get(k) for k in what.split("|") if m.get(k) is not None), 0)
        else: n = m.get(what) or 0
        if n < need: return False, f"{key} rests on {int(n)} {what.split('|')[0].replace('_', ' ')} (house minimum {need}): too few to judge"
    return True, ""

def detect(platform, data, target_cpa=None):
    """-> findings. Each is a diagnosis with evidence and PROPOSED actions (never executed here). Findings whose evidence rests on too few
    events are moved to data["suppressed"] with the reason; profitable objects keep their diagnosis but lose any pause action (protected)."""
    cur = data["account"].get("currency") or "GBP"; M = lambda v: _money(v, cur)
    off = lambda o: str(o.get("status") or "").upper() in ("PAUSED", "DISABLE", "CAMPAIGN_PAUSED", "ADSET_PAUSED", "REMOVED", "ARCHIVED")
    ads, groups, tot = [a for a in data["ads"] if not off(a)], [g for g in data["groups"] if not off(g)], data["totals"]   # never re-recommend what's already off
    suppressed = data.setdefault("suppressed", [])
    spend_all = tot["spend"] or 0
    if spend_all <= 0: return []
    tcpa = target_cpa or target_cpa_for(data); F = []
    ident = {"tenant": data.get("tenant"), "account_id": (data.get("account") or {}).get("id")}
    def f(kind, sev, title, obj, evidence, fix, actions=(), impact=0.0, chips=(), needs=()):
        m = (obj or {}).get("m") or {}
        row = {"type": kind, "severity": sev, "platform": platform, "title": title, "object": {"id": obj.get("id"), "name": obj.get("name"), "campaign_id": obj.get("campaign_id")} if obj else None,
               "evidence": list(evidence), "fix": fix, "actions": [a for a in actions if a], "impact": round(max(impact, 0), 2), "chips": list(chips), **ident}
        if obj is not None and needs:
            ok, why = sample_ok(m, *needs)
            if not ok:
                suppressed.append({**row, "actions": [], "suppressed": "too_few_to_judge", "why": why, "sample_minimum": MIN_SAMPLE}); return
        if obj is not None and is_profitable(m, tcpa):
            row["protected"] = {"reason": "profitable", "cpa": m.get("cpa"), "target_cpa": tcpa, "roas": m.get("roas"),
                                "note": "Still returning its spend, so it is not paused; fix the diagnosis alongside it."}
            row["actions"] = [a for a in row["actions"] if not (a["op"] == "pause" and a["id"] == obj.get("id"))]
            row["fix"] = f"Keep it running: it still converts at {M(m['cpa'])} against {M(tcpa)} average." + (" " + fix if fix else "")
        F.append(row)
    glevel = GROUP_LEVEL[platform]; alevel = AD_LEVEL[platform]

    # 1) creative fatigue: CTR falling while frequency climbs, on an ad that still takes real spend
    for a in ads:
        tr, m = a["trend"], a["m"]
        if platform == "google" or "ctr" not in tr or m["spend"] < .08 * spend_all: continue
        c0, c1 = tr["ctr"]; fq = tr.get("frequency") or [None, None]
        if c0 and c1 <= c0 * .65 and ((fq[1] and fq[0] and fq[1] >= fq[0] * 1.2) or (m.get("frequency") or 0) >= 3):
            drop = round((1 - c1 / c0) * 100)
            ev = [f"CTR fell {drop}% ({c0:.2f}% → {c1:.2f}%) across the period"]
            if fq[0]: ev.append(f"daily frequency rose {fq[0]:.1f} → {fq[1]:.1f}")
            if m.get("frequency"): ev.append(f"{m['frequency']:.1f} frequency over the range")
            if "cpa" in tr: ev.append(f"CPA {M(tr['cpa'][0])} → {M(tr['cpa'][1])}")
            siblings = [x for x in ads if x["group_id"] == a["group_id"] and x["id"] != a["id"]]
            f("creative_fatigue", "high", f"Creative fatigue: {a['name']}", a, ev,
              "Ship 2-3 new versions that keep the angle but change the first 3 seconds and the thumbnail; pause this one once a new version is live"
              + (" (another ad in this set is still carrying delivery)." if siblings else ".") ,
              [_act_pause(platform, alevel, a, "fatigued creative")], m["spend"] * (1 - c1 / c0) / 2, ["Write 3 new hooks for this ad", "Show me this ad's daily CTR"], needs=("ctr",))

    gm = [g["m"]["cpm"] for g in groups if g["m"].get("cpm") and g["m"]["spend"] > 0]
    med_cpm = statistics.median(gm) if gm else None
    for g in groups:
        m = g["m"]
        if m["spend"] <= 0: continue
        # 2) audience saturation: expensive reach + high frequency
        if platform != "google" and med_cpm and m.get("cpm") and m["cpm"] >= med_cpm * 1.6 and (m.get("frequency") or 0) >= 3.5:
            f("audience_saturation", "high" if m["frequency"] >= 5 else "medium", f"Audience saturation: {g['name']}", g,
              [f"CPM {M(m['cpm'])} vs {M(med_cpm)} account median ({m['cpm'] / med_cpm:.1f}×)", f"frequency {m['frequency']:.1f} over the range",
               f"{M(m['spend'])} spent" + (f", CPA {M(m['cpa'])}" if m.get("cpa") else "")],
              "The audience is too small for this budget: widen it (longer retargeting window, add video viewers / page engagers), exclude people who already converted, "
              "and cap the budget until reach grows. New creative helps; a bigger audience fixes it.",
              [_act_pause(platform, glevel, g, "saturated audience")], m["spend"] * (1 - med_cpm / m["cpm"]) / 2, ["Widen this audience", "Show frequency by ad set"], needs=("cpm", "frequency"))
        # 6) learning limited
        if platform == "meta" and str(g.get("learning") or "").upper() in ("FAIL", "LEARNING_LIMITED"):
            f("learning_limited", "medium", f"Learning limited: {g['name']}", g,
              [f"Meta reports learning status {g['learning']}", f"{int(m['conversions'])} conversions in the range (Meta needs ~50/week per ad set)", f"{M(m['spend'])} spent"],
              "Consolidate: fold this ad set into a bigger one with the same goal, or optimise for an earlier event that happens 50+ times a week (e.g. landing page view → lead). "
              "Splitting budget across tiny ad sets keeps all of them guessing.",
              [_act_pause(platform, glevel, g, "consolidate learning-limited ad set")], m["spend"] * .3, ["Which ad set should this merge into?"])
        # 7/8) Google impression share
        if platform == "google":
            lb, lr = g.get("lost_budget") or 0, g.get("lost_rank") or 0
            if lb >= .2 and m.get("cpa") and tcpa and m["cpa"] <= tcpa:
                f("budget_limited", "high", f"Winner capped by budget: {g['name']}", g,
                  [f"{lb * 100:.0f}% of impressions lost to budget", f"CPA {M(m['cpa'])} vs {M(tcpa)} account average", f"daily budget {M(g.get('budget') or 0)}"],
                  "This campaign converts below your average cost but runs out of budget. Raise it 20% now, check CPA after 3 days, repeat while it holds. "
                  "Fund it from the worst campaign rather than adding new money.",
                  [_act_scale(platform, glevel, g, "budget-limited winner")], (g.get("budget") or 0) * lb * 7, ["Where should the extra budget come from?"], needs=("cpa",))
            if lr >= .4 and (m.get("ctr") or 0) < 2:
                f("rank_limited", "medium", f"Low ad rank: {g['name']}", g,
                  [f"{lr * 100:.0f}% of impressions lost to rank", f"CTR {m.get('ctr') or 0:.2f}%", f"CPA {M(m['cpa'])}" if m.get("cpa") else f"{int(m['conversions'])} conversions"],
                  "Low quality and relevance, not budget. Tighten broad match to phrase/exact on the converting terms, add negatives from the search terms report, "
                  "and rewrite headlines so the keyword appears in headline 1. Don't raise bids to fix this.",
                  [_act_pause(platform, glevel, g, "rank-limited, low CTR")] if (m.get("cpa") or 1e9) > (tcpa or 0) * 1.5 else [], m["spend"] * lr / 2,
                  ["Pull the search terms report", "Rewrite these headlines"], needs=("ctr",))
        # 9) no results
        if tcpa and m["conversions"] == 0 and m["spend"] >= 2 * tcpa:
            f("no_results", "high", f"Spending with no results: {g['name']}", g, [f"{M(m['spend'])} spent, 0 conversions", f"that's {m['spend'] / tcpa:.1f}× your average CPA"],
              "Pause it and check tracking first (is the conversion event firing for this campaign?). If tracking is fine, the offer/audience match is wrong.",
              [_act_pause(platform, glevel, g, "spend with no results")], m["spend"])

    # 3) landing page drop-off and 4) weak hook (ad level)
    for a in ads:
        m = a["m"]
        if m["spend"] < .05 * spend_all: continue
        lp_bad = m.get("lp_rate") is not None and m["lp_rate"] < 65
        if (m.get("ctr") or 0) >= 1.2 and (lp_bad or (m.get("cvr") is not None and m["cvr"] < 3)):
            ev = [f"CTR {m['ctr']:.2f}% (the ad is doing its job)"]
            if m.get("lp_rate") is not None: ev.append(f"only {m['lp_rate']:.0f}% of clicks loaded the page (healthy: 75%+)")
            if m.get("cvr") is not None: ev.append(f"{m['cvr']:.1f}% of {'page views' if m.get('lp_rate') is not None else 'clicks'} converted")
            if m.get("cpa"): ev.append(f"CPA {M(m['cpa'])}")
            fix = ("The ad is fine; the drop-off is after the click. " + ("Page load first: compress the hero video, lazy-load the rest, test on 4G (aim for under 2.5s). " if lp_bad else "")
                   + "Then match the page headline to the ad's promise, put the booking button above the fold, and cut the form to 3 fields. Don't touch the ad until the page converts.")
            f("landing_page_dropoff", "high", f"Landing-page drop-off: {a['name']}", a, ev, fix, [], m["spend"] * .4, ["Audit the landing page", "Write a page headline that matches this ad"], needs=("ctr", "cvr"))
        hook_min = {"meta": 20, "tiktok": 15}.get(platform)
        if hook_min and m.get("hook_rate") is not None and m["hook_rate"] < hook_min:
            f("weak_hook", "medium", f"Weak hook: {a['name']}", a,
              [f"hook rate {m['hook_rate']:.0f}% ({'3-second views' if platform == 'meta' else '2-second views'} ÷ impressions; aim for {hook_min + 10}%+)",
               f"CTR {m.get('ctr') or 0:.2f}%", f"{M(m['spend'])} spent" + (f", CPA {M(m['cpa'])}" if m.get("cpa") else "")],
              "People scroll past in the first second. Open on the outcome or a pattern-break (a bold on-screen claim about the problem, movement in frame one), "
              "not an introduction. Test 3 new openings on the same body.",
              [_act_pause(platform, alevel, a, "weak hook")], m["spend"] * .3, ["Write 3 new hooks for this ad"], needs=("hook_rate",))

    # 5) budget misallocation: worst CPA group takes a big share while a much cheaper one is starved
    conv_groups = [g for g in groups if g["m"]["spend"] > 0]
    if tcpa and len(conv_groups) >= 2:
        # Google: only a campaign that's actually losing impressions to budget can take more money (brand terms usually can't)
        pool = [g for g in conv_groups if g["m"].get("cpa") and (platform != "google" or (g.get("lost_budget") or 0) >= .1)]
        pool = [g for g in pool if g["m"]["conversions"] >= MIN_CONV]   # a "best CPA" on a handful of conversions is noise, not a winner
        best = min(pool, key=lambda g: g["m"]["cpa"], default=None)
        worst = max(conv_groups, key=lambda g: (g["m"].get("cpa") or g["m"]["spend"] * 10))
        if best and worst is not best:
            wc = worst["m"].get("cpa"); share = worst["m"]["spend"] / spend_all
            if best["m"]["cpa"] <= tcpa * .75 and (wc is None or wc >= tcpa * 1.4) and share >= .15:
                f("budget_misallocation", "high", f"Budget in the wrong place: {worst['name']} → {best['name']}", worst,
                  [f"{worst['name']}: {share * 100:.0f}% of spend, CPA {M(wc) if wc else 'no results'}", f"{best['name']}: CPA {M(best['m']['cpa'])} on {M(best['m']['spend'])}",
                   f"account average CPA {M(tcpa)}"],
                  f"Move money from the worst to the best: pause {worst['name']}, raise {best['name']} by 20% (Meta/TikTok re-enter learning above ~20%/day)"
                  + (", and duplicate the winner to test a second budget without resetting it." if platform == "meta" else "."),
                  [_act_scale(platform, glevel, best, "cheapest CPA"), _act_dup(platform, best, "scale the winner horizontally"), _act_pause(platform, glevel, worst, "worst CPA")],
                  worst["m"]["spend"] - (worst["m"]["conversions"] * tcpa), ["What happens if I pause it?"])
    order = {"high": 0, "medium": 1, "low": 2}
    F.sort(key=lambda x: (order[x["severity"]], -x["impact"]))
    return F

# ------------------------------------------------------------------ orchestration
STATUS_FOR = {"auth": "reconnect", "permission": "no_permission", "rate_limit": "rate_limited", "disconnected": "disconnected", "account": "account_issue"}

def _choose(platforms, explicit):
    modes = {p: source_mode(p) for p in PLATFORMS}
    if explicit: use = [p for p in PLATFORMS if p in explicit]
    elif any(m["mode"] == "live" for m in modes.values()): use = [p for p in PLATFORMS if modes[p]["mode"] == "live"]
    else: use = list(PLATFORMS)
    return use, modes

def analyse(platforms=None, since=None, until=None, user=None, scenario="full", client=None, sources=None, target_cpa=None, range_label=None, step=None, as_of=None):
    """Pull, normalise, diagnose. Never raises for provider trouble: each platform gets a status and the rest still runs.
    Every platform row and the result carry tenant + account identity and a data_state label (disconnected / empty / partial / real / demo)."""
    _init(); tenant = _tenant()
    if since is None or until is None: since, until, range_label = parse_range("")
    if (until - since).days + 1 > MAX_DAYS: since = until - dt.timedelta(days=MAX_DAYS - 1)
    use, modes = _choose(platforms, platforms)
    if sources: use = [p for p in PLATFORMS if p in sources]
    out, findings = [], []
    for p in use:
        if not (sources or {}).get(p) and modes[p]["mode"] == "setup":   # real workspace, not live: read nothing, show no DEMO numbers
            row = {"platform": p, "label": LABEL[p], "mode": "setup", "connected": modes[p]["connected"], "why": modes[p]["why"], "notes": [],
                   "status": "switched_off" if modes[p]["connected"] else "disconnected", "message": modes[p]["why"] + ". Nothing was read.",
                   "fix": "Switch it live on its card" if modes[p]["connected"] else f"Connect {LABEL[p]} to analyse the real account",
                   "totals": None, "groups": [], "ads": [], "missing": [], "calls": 0, "data_state": "disconnected", "complete": False,
                   "tenant": tenant, "account_id": None, "attribution": ATTRIBUTION[p], "suppressed": []}
            if step: step(p, "failed", _status_line(row))
            out.append(row); continue
        src = (sources or {}).get(p) or (Live(p) if modes[p]["mode"] == "live" else Practice(p, scenario))
        notes = []; row = {"platform": p, "label": LABEL[p], "mode": src.mode, "connected": modes[p]["connected"], "why": modes[p]["why"], "notes": notes,
                           "tenant": tenant, "account_id": None, "attribution": ATTRIBUTION[p], "suppressed": [], "missing": []}
        if step: step(p, "running", f"Reading {LABEL[p]} ({'live' if src.mode == 'live' else 'DEMO practice account'})")
        try:
            data = FETCH[p](src, since, until, notes)
            row.update(account=data["account"], totals=data["totals"], groups=data["groups"], ads=data["ads"], missing=data["missing"],
                       attribution=data["attribution"], account_id=data["account_id"])
            if data["ads"] and not data["totals"]["spend"] and not data["missing"]:
                row["status"] = "zero"; row["message"] = ("The account was read in full: the ads exist but delivered nothing in this date range. "
                                                          "That is a measured zero, not missing data, and not profit.")
            elif not data["ads"] or not data["totals"]["spend"]:
                row["status"] = "empty"; row["message"] = "No delivery in this date range: nothing has spent, so there's nothing to diagnose yet."
                row["message"] += (" Zero spend with zero results is nothing, not profit." if not row["missing"]
                                   else " Part of the pull was also missing: " + ", ".join(m["what"] for m in row["missing"]) + ".")
            else:
                row["status"] = "partial" if data["missing"] else "ok"
                lag = REPORTING_LAG_DAYS.get(p, 7)
                if src.mode == "live" and ((as_of or dt.date.today()) - until).days < lag:   # as_of: the reading date (tests pin it)
                    row["delayed"] = True
                    notes.append(f"the last {lag} days can still gain attributed conversions ({ATTRIBUTION[p]['window']}): CPA/ROAS here are provisional")
                fs = detect(p, data, target_cpa)
                if row.get("delayed"):
                    for x in fs: x["provisional"] = True
                for x in fs: x["mode"] = src.mode
                findings += fs; row["suppressed"] = data.get("suppressed") or []
                if notes and any("rate-limited" in n for n in notes):
                    row["note"] = "Hit a rate limit; waited and retried, data is complete." if not row["missing"] else "Hit a rate limit; part of the pull is missing (see missing)."
        except SourceError as e:
            row.update(status=STATUS_FOR.get(e.kind, "error"), message=str(e), fix=e.fix, code=e.code, totals=None, groups=[], ads=[], missing=[])
        row["calls"] = len(getattr(src, "calls", []))
        row["data_state"], row["complete"] = data_state(row)
        if step: step(p, "done" if row["status"] in ("ok", "partial", "empty", "zero") else "failed", _status_line(row))
        out.append(row)
    findings += _cross(out)
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda x: (order[x["severity"]], -x["impact"]))
    seen = set()
    for i, x in enumerate(findings):
        x["id"] = f"f{i + 1}"; keep = []
        for a in x["actions"]:
            k = (a["platform"], a["op"], a["id"])
            if k in seen: continue
            seen.add(k); keep.append(a)
        x["actions"] = keep
        x.setdefault("tenant", tenant)
        for j, a in enumerate(x["actions"]): a["key"] = f"{x['id']}#{j}"; a.update(PROPOSAL); a.setdefault("tenant", tenant)
    demo = any(r["mode"] == "practice" for r in out)
    res = {"id": "aa_" + secrets.token_hex(5), "created": time.time(), "by": (user or {}).get("username") or "owner", "client": client,
           "range": {"since": since.isoformat(), "until": until.isoformat(), "label": range_label or f"{since:%d %b} to {until:%d %b %Y}", "days": (until - since).days + 1},
           "platforms": out, "findings": findings, "demo": demo, "demo_tag": DEMO_TAG if demo else "", "scenario": scenario if demo else None,
           "tenant": tenant, "accounts": {r["platform"]: r.get("account_id") for r in out}, "data_states": {r["platform"]: r["data_state"] for r in out},
           "suppressed": [s for r in out for s in (r.get("suppressed") or [])], "auto_executed": False,
           "proposals_only": "Every action is a proposal (execute: False). It runs only after the owner approves it in exec_hub, never from here."}
    res["headline"] = headline(res)
    db.x("INSERT INTO ads_analysis_runs(id,created,by,client,platforms,since,until,demo,result) VALUES(?,?,?,?,?,?,?,?,?)",
         (res["id"], res["created"], res["by"], client, ",".join(use), res["range"]["since"], res["range"]["until"], 1 if demo else 0, json.dumps(res, default=str)))
    return res

def data_state(row):
    """-> (state, complete). disconnected: nothing was read (not connected, switched off, login rejected, account inactive, permission refused outright).
    empty: the account was read in full and nothing spent. partial: something was read but not everything (missing list, or a rate limit / paging
    cap stopped the pull) - never shown as a zero or as success. real: a complete pull of the live account. demo: a complete pull of the practice
    simulator (labelled DEMO). A rate-limited pull is partial even when it returned nothing: the spend is unknown, not zero."""
    s, mode = row.get("status"), row.get("mode")
    if s in ("disconnected", "switched_off", "reconnect", "account_issue", "no_permission", "error"): return "disconnected", False
    if s == "rate_limited": return "partial", False
    if s == "partial" or row.get("missing"): return "partial", False
    if s == "empty": return "empty", True
    if s == "zero": return "zero", True
    if s == "ok" and row.get("delayed"): return "delayed", False
    if s == "ok": return ("real" if mode == "live" else "demo"), True
    return "disconnected", False

def _status_line(r):
    s = r["status"]
    if s in ("ok", "partial"):
        t = r["totals"]; cur = (r.get("account") or {}).get("currency") or "GBP"
        line = f"{len(r['ads'])} ads, {_money(t['spend'], cur)} spent" + (f", CPA {_money(t['cpa'], cur)}" if t.get("cpa") else "")
        return line + (f" (missing: {', '.join(m['what'] for m in r['missing'])})" if r["missing"] else "")
    return r.get("message") or s

def _comparable_key(r):
    """Two platforms' CPAs are one comparable ratio only with the same mode, the same KNOWN currency, the same attribution window and
    the same period. Anything else is shown side by side, never collapsed into one ratio."""
    cur = (r.get("account") or {}).get("currency") or None
    return (r["mode"], cur, (r.get("attribution") or {}).get("window"))

def _cross(rows):
    """Cross-platform budget comparison, only between platforms in the same mode (never mix demo and live numbers), the same known
    currency and the same attribution window. Incomparable platforms get a labelled side-by-side note with no ratio and no budget move."""
    F = []
    for mode in ("live", "practice"):
        pool = [r for r in rows if r["mode"] == mode and r["status"] in ("ok", "partial") and r["totals"].get("cpa")]
        groups = {}
        for r in pool: groups.setdefault(_comparable_key(r), []).append(r)
        if len(pool) >= 2 and len(groups) > 1:
            why = []
            curs = {k[1] for k in groups}; wins = {k[2] for k in groups}
            if len(curs) > 1 or None in curs: why.append("currencies differ or are unknown (" + ", ".join(sorted(str(c) for c in curs)) + "): no FX rate is assumed")
            if len(wins) > 1: why.append("attribution windows differ (" + "; ".join(sorted(str(w) for w in wins)) + ")")
            F.append({"type": "platform_mix", "comparable": False, "severity": "low", "platform": "all", "mode": mode,
                      "title": "Platforms are not like-for-like: " + " and ".join(why), "object": None,
                      "evidence": [f"{r['label']}: CPA {_money(r['totals']['cpa'], (r.get('account') or {}).get('currency') or '')} "
                                   f"({(r.get('attribution') or {}).get('window')})" for r in pool],
                      "fix": "Compare each platform against its own target CPA. Don't move budget between them on a single ratio.",
                      "actions": [], "impact": 0.0, "chips": []})
        for key, xs in groups.items():
            if len(xs) < 2 or key[1] is None: continue
            best = min(xs, key=lambda r: r["totals"]["cpa"]); worst = max(xs, key=lambda r: r["totals"]["cpa"])
            if worst["totals"]["cpa"] < best["totals"]["cpa"] * 1.8: continue
            cur = key[1]
            F.append({"comparable": True, "window": key[2], "currency": cur, "type": "platform_mix", "severity": "low", "platform": "all", "mode": mode, "title": f"{worst['label']} costs {worst['totals']['cpa'] / best['totals']['cpa']:.1f}× more per result than {best['label']}",
                      "object": None, "evidence": [f"{r['label']}: CPA {_money(r['totals']['cpa'], cur)} on {_money(r['totals']['spend'], cur)}" for r in xs],
                      "fix": f"Before moving budget between platforms, check both count the same conversion (lead vs booked call). If they do, shift 10-20% from {worst['label']} to {best['label']} and re-check in a week.",
                      "actions": [], "impact": 0.0, "chips": []})
    return F

def headline(res):
    ok = [r for r in res["platforms"] if r["status"] in ("ok", "partial")]
    if not ok:
        if any(r["status"] in ("empty", "zero") for r in res["platforms"]) and not any(r.get("data_state") == "partial" for r in res["platforms"]):
            return "No ad delivery in that date range, so there's nothing to diagnose yet."
        return "I couldn't read any ad account: " + "; ".join(f"{r['label']}: {r.get('message')}" for r in res["platforms"])
    hi = [f for f in res["findings"] if f["severity"] == "high"]
    lead = f"{len(res['findings'])} bottleneck{'s' if len(res['findings']) != 1 else ''} across {', '.join(r['label'] for r in ok)} ({res['range']['label']})"
    if res["findings"]: lead += f". Biggest: {res['findings'][0]['title']}"
    if hi: lead += f" ({len(hi)} high priority)"
    return lead + "."

def get_run(rid):
    _init(); r = db.q("SELECT result FROM ads_analysis_runs WHERE id=?", (rid,), one=True)
    return json.loads(r["result"]) if r else None

def recent_runs(limit=10, client=None):
    _init()
    rows = db.q("SELECT id,created,by,client,platforms,since,until,demo FROM ads_analysis_runs" + (" WHERE client=?" if client else "") + " ORDER BY created DESC LIMIT ?",
                ((client, limit) if client else (limit,)))
    return [dict(r) for r in rows]

def find_action(run, key):
    for f in run.get("findings") or []:
        for a in f.get("actions") or []:
            if a.get("key") == key: return f, a
    return None, None

def action_payload(run, a):
    acct = next((r.get("account") or {} for r in run["platforms"] if r["platform"] == a["platform"]), {})
    p = {k: a.get(k) for k in ("platform", "level", "id", "name", "was", "daily_budget", "budget_resource", "campaign_id") if a.get(k) is not None}
    p.update(account=a.get("account_id") or acct.get("id"), currency=acct.get("currency"), run=run["id"], key=a["key"], why=a.get("why"),
             tenant=a.get("tenant") or run.get("tenant"))
    return p

def propose_fix(run, key, user, thread_id=None):
    """One tap -> exec_hub proposal behind the approval gate. The area re-checks mode at run time (a demo run can never write live)."""
    from . import exec_hub as hub
    f, a = find_action(run, key)
    if not a: raise KeyError(key)
    p = a["platform"]; mode_now = source_mode(p)["mode"]
    src_mode = next((r["mode"] for r in run["platforms"] if r["platform"] == p), "practice")
    if src_mode != mode_now:
        raise hub.ExError("This analysis was made in a different mode than the account is in now.", "Run the analysis again, then tap the fix.", "stale")
    hub.load_areas()
    return hub.propose(AREA[p], a["op"], action_payload(run, a), user, thread_id)
