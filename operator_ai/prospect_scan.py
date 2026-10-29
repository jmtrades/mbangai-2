"""Prospect scan: real, PUBLIC prospects for the outreach skill (replaces the old 'search plan only' answer).

How it works (honest split):
- FINDING candidates is runner-based: the box-side agent runs web search / public-profile search (the app server has no search API
  key and cannot call MCP connectors) and writes a candidates JSON (see operator_ai/fixtures/prospect_candidates_*.json).
- VERIFYING is automated: scripts/prospect_scan.py (or verify()) fetches every profile URL and offer URL, drops anything that does not
  resolve, checks Instagram/TikTok pages are a real profile (page title names the handle, not the generic login wall), and records
  the public page title + description as evidence.
- The app reads the verified list (DATA_DIR/prospects/latest.json, falling back to the committed snapshot) and matches it to the request.

Only public business info is kept: name/handle, platform, profile URL, niche, stated follower count, offer + link, why they fit.
No emails, phones, logins, DMs or contact of anyone. Every row is labelled DEMO DATA."""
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

def _fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(400000).decode("utf-8", "ignore")

def _title(body):
    m = re.search(r"<title[^>]*>(.*?)</title>", body or "", re.S | re.I)
    return html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:200] if m else ""

def check(url, handle=""):
    """Return (ok, status, title). Social profiles must show the handle in the page title (generic login wall = not verified)."""
    try: st, body = _fetch(url)
    except Exception as e:
        st = getattr(e, "code", 0); return False, st, ""
    t = _title(body)
    if re.search(r"instagram\.com|tiktok\.com", url):
        h = (url.rstrip("/").rsplit("/", 1)[-1] or handle).lstrip("@").lower()
        if "instagram.com" in url and h not in t.lower(): return False, st, t          # generic "Instagram" title = login wall / no such profile
        if "tiktok.com" in url and f'"uniqueid":"{h}"' not in body.lower() and h not in t.lower(): return False, st, t
    return 200 <= st < 400, st, t

def clean(row):
    """Strip anything that looks like a personal email/phone: public business info only."""
    return {k: _PRIVATE.sub("[removed]", str(row.get(k) or "")) if isinstance(row.get(k), str) else row.get(k) for k in row}

def verify(candidates, sleep=0.3):
    out = []
    for c in candidates:
        ok, st, t = check(c["url"], c.get("handle", ""))
        if ok and c.get("offer_url") and c["offer_url"] != c["url"]:
            ok2, st2, _ = check(c["offer_url"]); ok = ok and ok2; st = st if ok2 else st2
        row = clean(dict(c, label=LABEL, page_title=t, verified_status=st, verified_at=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())))
        row["ok"] = ok; out.append(row); time.sleep(sleep)
    return out

def save(rows, csv_path=None):
    good = [r for r in rows if r.get("ok")]
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    LIVE.write_text(json.dumps({"label": LABEL, "generated": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "prospects": good, "dropped": [r for r in rows if not r.get("ok")]}, indent=1))
    if csv_path:
        with open(csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore"); w.writeheader(); [w.writerow(r) for r in good]
    return good

def load():
    for p in (LIVE, SNAPSHOT):
        try: return json.loads(p.read_text())
        except (OSError, ValueError): continue
    return {"label": LABEL, "prospects": []}

NICHE = {"fitness": r"fitness|trainer|pt\b|kettlebell|mobility|nutrition|dietitian|wellness|gym", "creator": r"creator|youtube|tiktok|instagram|content|brand|audience",
         "course": r"course|academy|certification|community|skool|membership", "business": r"business|consult|coach for coaches|mastermind|accelerator|agency"}

def match(text, n=12):
    """Rank verified prospects for a request (niche words in the request boost matching rows)."""
    d = load(); rows = d.get("prospects") or []
    t = (text or "").lower()
    want = [k for k, rx in NICHE.items() if re.search(rx, t)]
    def score(r):
        blob = " ".join(str(r.get(k, "")) for k in ("niche", "offer", "platform", "fit")).lower()
        return sum(2 for k in want if re.search(NICHE[k], blob)) + (1 if r.get("followers") and "not" not in str(r["followers"]) else 0)
    return sorted(rows, key=score, reverse=True)[:n], d.get("generated", "")

def section(text, n=10):
    rows, gen = match(text, n)
    if not rows: return ""
    md = [f"## Prospects found ({LABEL})", "", f"_Real public profiles found by web search and checked to resolve ({gen or 'snapshot'}). Public business info only. Nobody has been contacted._", "",
          "| # | Name | Platform | Profile | Niche | Audience (public) | Offer | Why they fit |", "|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        cell = lambda k: str(r.get(k) or "").replace("|", "/")[:140]
        md.append(f"| {i} | {cell('name')} | {cell('platform')} | {cell('url')} | {cell('niche')} | {cell('followers')} | {cell('offer')} | {cell('fit')} |")
    return "\n".join(md) + "\n"
