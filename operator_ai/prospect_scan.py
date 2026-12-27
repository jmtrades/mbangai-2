"""Prospect scan: real, PUBLIC prospects for the outreach skill (replaces the old 'search plan only' answer).

How it works (honest split):
- FINDING candidates is runner-based: the box-side agent runs web search / public-profile search (the app server has no search API
  key and cannot call MCP connectors) and writes a candidates JSON (see operator_ai/fixtures/prospect_candidates_*.json).
- VERIFYING is automated: scripts/prospect_scan.py (or verify()) fetches every profile URL and offer URL, drops anything that does not
  resolve, checks Instagram/TikTok pages are a real profile (page title names the handle, not the generic login wall), and records
  the public page title + description as evidence.
- The app reads the verified list (DATA_DIR/prospects/latest.json, falling back to the committed snapshot) and matches it to the request.

Only public business info is kept: name/handle, platform, profile URL, niche, stated follower count, offer + link, why they fit.
No emails, phones, logins, DMs or contact of anyone. Every row is labelled DEMO DATA.

Package 08: verify() refuses login/sign-in URLs and private/internal hosts BEFORE any fetch (flagged refused_private_url / login_wall, never
bypassed), records fetched_at + source_limitation per row, and load()/match() flag a snapshot older than STALE_DAYS as stale_snapshot
(every row then carries source_limitation='stale_snapshot' and the section says so). The fetcher is injectable so tests use fixture HTML."""
import csv
import html
import json
import re
import time
import urllib.request
from pathlib import Path
from .config import DATA_DIR

LABEL = "DEMO DATA, public sources, not contacted"
HERE = Path(__file__).parent / "fixtures"
SNAPSHOT = HERE / "prospects_verified_2026-10-29.json"
LIVE = DATA_DIR / "prospects" / "latest.json"
FIELDS = ["label", "name", "handle", "platform", "url", "niche", "followers", "offer", "offer_url", "fit", "found_via", "page_title", "verified_status", "verified_at"]
UA = "Mozilla/5.0"   # plain UA: Instagram serves the public profile title (a full browser UA gets the login shell)
_PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\+?\d[\d\s().-]{8,}\d")
STALE_DAYS = 30
TIME_FIELDS = ("verified_at", "fetched_at", "generated")   # timestamps are never 'cleaned': the phone pattern used to eat the date part
LOGIN_PATH = re.compile(r"/(?:accounts/)?(?:login|signin|sign-in|signup|sign-up|authwall|checkpoint|auth|oauth|session)(?:/|$|\?)|[?&](?:next|redirect_to|return_to)=", re.I)

def _stamp(): return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())

def refusal(url):
    """(limitation, note) when a URL must NOT be fetched: login/sign-in surfaces, and internal/private/tunnel hosts (browser_service's
    SSRF guard, without DNS). None when it is a plain public http(s) page we may try."""
    if LOGIN_PATH.search(url or ""): return "login_wall", "login/sign-in URL: not fetched, not bypassed"
    from . import browser_service as bs
    try: bs.guard_url(url, resolve=False)
    except bs.BrowseError as e: return "refused_private_url", f"refused, not fetched: {str(e)[:100]}"
    return None

def _fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(400000).decode("utf-8", "ignore")

def _title(body):
    m = re.search(r"<title[^>]*>(.*?)</title>", body or "", re.S | re.I)
    return html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:200] if m else ""

def check(url, handle="", fetch=None):
    """Return (ok, status, title). Login/private URLs are refused before any request (status 0). Social profiles must show the handle
    in the page title (generic login wall = not verified). `fetch(url) -> (status, body)` is injectable for offline tests."""
    if refusal(url): return False, 0, ""
    try: st, body = (fetch or _fetch)(url)
    except Exception as e:
        st = getattr(e, "code", 0); return False, st, ""
    t = _title(body)
    if re.search(r"instagram\.com|tiktok\.com", url):
        h = (url.rstrip("/").rsplit("/", 1)[-1] or handle).lstrip("@").lower()
        if "instagram.com" in url and h not in t.lower(): return False, st, t          # generic "Instagram" title = login wall / no such profile
        if "tiktok.com" in url and f'"uniqueid":"{h}"' not in body.lower() and h not in t.lower(): return False, st, t
    return 200 <= st < 400, st, t

def limitation(ok, st, title, url):
    """Name why a row is not fully verified: refused up front, unreachable, a login wall / generic shell, or an HTTP error."""
    if ok: return None
    r = refusal(url)
    if r: return r[0]
    if st == 0: return "unreachable"
    if 200 <= st < 400: return "login_wall"      # page answered but showed the generic shell, not the profile
    if st in (401, 403, 429): return "blocked"
    return "unreachable"

def clean(row):
    """Strip anything that looks like a personal email/phone from free-text fields: public business info only. Timestamp fields are kept
    verbatim (the phone pattern used to turn '2026-10-29 13:24 UTC' into '[removed]:24 UTC')."""
    return {k: _PRIVATE.sub("[removed]", str(row.get(k) or "")) if isinstance(row.get(k), str) and k not in TIME_FIELDS else row.get(k) for k in row}

def verify(candidates, sleep=0.3, fetch=None):
    """Check every candidate's profile (and offer) URL. Each row records fetched_at, source_limitation (None when verified) and the URL a
    person can open to check it. Nothing is written to a CRM here and nobody is contacted."""
    out = []
    for c in candidates:
        when = _stamp()
        ok, st, t = check(c["url"], c.get("handle", ""), fetch)
        lim = limitation(ok, st, t, c["url"])
        if ok and c.get("offer_url") and c["offer_url"] != c["url"]:
            ok2, st2, _ = check(c["offer_url"], "", fetch); ok = ok and ok2; st = st if ok2 else st2
            if not ok2: lim = limitation(False, st2, "", c["offer_url"])
        row = clean(dict(c, label=LABEL, page_title=t, verified_status=st, verified_at=when, fetched_at=when, source_limitation=lim, evidence_url=c["url"]))
        row["ok"] = ok; out.append(row)
        if sleep: time.sleep(sleep)
    return out

def save(rows, csv_path=None):
    good = [r for r in rows if r.get("ok")]
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    LIVE.write_text(json.dumps({"label": LABEL, "generated": _stamp(), "prospects": good, "dropped": [r for r in rows if not r.get("ok")]}, indent=1))
    if csv_path:
        with open(csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore"); w.writeheader(); [w.writerow(r) for r in good]
    return good

def _parse_stamp(s):
    import calendar
    for fmt in ("%Y-%m-%d %H:%M UTC", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try: return calendar.timegm(time.strptime(str(s or "").strip(), fmt))
        except ValueError: continue
    return None

def snapshot_status(d, now=None, stale_days=None):
    """{source, generated, age_days, stale}: a verified list older than STALE_DAYS (or with no date) is a stale snapshot and is flagged as such."""
    gen = d.get("generated") or ""; ts = _parse_stamp(gen); now = time.time() if now is None else now
    age = None if ts is None else max(0.0, (now - ts) / 86400)
    return {"source": d.get("source") or ("snapshot" if d.get("prospects") else "none"), "generated": gen, "age_days": None if age is None else round(age, 1),
            "stale": age is None or age > (STALE_DAYS if stale_days is None else stale_days)}

def load():
    for p, src in ((LIVE, "live"), (SNAPSHOT, "snapshot")):
        try: d = json.loads(p.read_text())
        except (OSError, ValueError): continue
        d["source"] = src; d["status"] = snapshot_status(d)
        return d
    return {"label": LABEL, "prospects": [], "source": "none", "status": {"source": "none", "generated": "", "age_days": None, "stale": True}}

NICHE = {"fitness": r"fitness|trainer|pt\b|kettlebell|mobility|nutrition|dietitian|wellness|gym", "creator": r"creator|youtube|tiktok|instagram|content|brand|audience",
         "course": r"course|academy|certification|community|skool|membership", "business": r"business|consult|coach for coaches|mastermind|accelerator|agency"}

def match(text, n=12):
    """Rank verified prospects for a request (niche words in the request boost matching rows). Rows from a stale snapshot carry
    source_limitation='stale_snapshot'; every row keeps evidence_url (the public page a person can open) and verified_at."""
    d = load(); rows = d.get("prospects") or []
    st = d.get("status") or snapshot_status(d)
    t = (text or "").lower()
    want = [k for k, rx in NICHE.items() if re.search(rx, t)]
    def score(r):
        blob = " ".join(str(r.get(k, "")) for k in ("niche", "offer", "platform", "fit")).lower()
        return sum(2 for k in want if re.search(NICHE[k], blob)) + (1 if r.get("followers") and "not" not in str(r["followers"]) else 0)
    out = []
    for r in sorted(rows, key=score, reverse=True)[:n]:
        r = dict(r); r.setdefault("evidence_url", r.get("url")); r.setdefault("fetched_at", r.get("verified_at") or d.get("generated", ""))
        if st.get("stale"): r["source_limitation"] = "stale_snapshot"
        else: r.setdefault("source_limitation", None)
        out.append(r)
    return out, d.get("generated", "")

_ASKED = re.compile(r"\b(?:find|get|give|show|pull|source|build|list)\b[^.?!\n]{0,40}\b(?:prospects?|leads?|people\s+to\s+(?:message|contact|dm)|accounts\s+to\s+(?:message|contact|dm))\b|\b(?:prospect|lead)\s+list\b|\blist\s+of\s+(?:\w+\s+){0,3}(?:prospects|leads)\b", re.I)
_SCRIPT = re.compile(r"\b(?:dms?|messages?|scripts?|emails?|openers?|sequence)\b[^.?!\n]{0,30}\b(?:to|for)\b[^.?!\n]{0,30}\b(?:prospects?|leads?)\b", re.I)
def asked(text):
    """v5 P0-7: the request is for a list of people, not for the words to send them."""
    return bool(_ASKED.search(text or "")) and not (_SCRIPT.search(text or "") and not re.search(r"\blist\b|\bfind\b", text or "", re.I))

def stale():
    """True when the saved list is older than STALE_DAYS (or undated): it is never shown."""
    d = load(); return bool((d.get("status") or snapshot_status(d)).get("stale"))

def section(text, n=10):
    rows, gen = match(text, n)
    if not rows: return ""
    stale = any(r.get("source_limitation") == "stale_snapshot" for r in rows)
    note = (f" **Stale snapshot**: this list was verified on {gen or 'an unknown date'}, more than {STALE_DAYS} days ago; re-check each profile URL before relying on it." if stale else "")
    md = [f"## Prospects found ({LABEL})", "", f"_Real public profiles found by web search and checked to resolve ({gen or 'snapshot'}). Public business info only. Nobody has been contacted._{note}", "",
          "| # | Name | Platform | Profile | Niche | Audience (public) | Offer | Why they fit |", "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        cell = lambda k, r=r: str(r.get(k) or "").replace("|", "/")[:140]
        md.append(f"| {i} | {cell('name')} | {cell('platform')} | {cell('url')} | {cell('niche')} | {cell('followers')} | {cell('offer')} | {cell('fit')} |")
    return "\n".join(md) + "\n"
