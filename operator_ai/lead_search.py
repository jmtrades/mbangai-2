"""G23: prospecting ("find 10 fitness coaches on Instagram") through a sanctioned search API, never the committed demo snapshot for members.

Switch (Junior: CLAUDE_ADDENDUM_GAPS section 7 item 6). Env only, never printed:
    OPERATOR_SEARCH_PROVIDER=brave    and  BRAVE_SEARCH_API_KEY=<key>
    OPERATOR_SEARCH_PROVIDER=serpapi  and  SERPAPI_API_KEY=<key>
Unset / unknown / key missing (the default): lead search is NOT connected. Members are told so in plain words and get no rows. The
owner's own workspace may still be shown the saved verified list, but only labelled DEMO (prospect_scan.LABEL) and never saved as leads.

When connected: the search results go through prospect_finder.find (public pages only: login walls and private hosts refused, no
contact details taken from snippets, fit scored with reasons). Each result is saved to the member's Leads as a prospect (status 'new',
tier 'prospect') with its evidence URLs, and one opener per new lead is drafted into the approval queue from the member's own profile
(the built-in template, no AI, no credits). Nothing is sent: drafts wait for approval like every other outgoing item.
"""
import json, os, re, time, urllib.parse, urllib.request

from . import db

PROVIDERS = {"brave": "BRAVE_SEARCH_API_KEY", "serpapi": "SERPAPI_API_KEY"}
NOT_CONNECTED = ("Lead search isn't connected yet, so I haven't searched for anyone and no leads were added. Add leads yourself "
                 "(Leads > Add leads, or import a CSV) and I'll draft openers for them.")
LABEL = "Public profiles from a live web search · not contacted"
PLAT_WORDS = {"instagram": ("instagram", "insta", " ig "), "tiktok": ("tiktok", "tik tok"), "youtube": ("youtube", "youtuber"),
              "x": ("twitter", " x "), "facebook": ("facebook", " fb "), "website": ("website", "websites", "site", "google")}


def provider():
    """(name, env var) when configured, else (None, reason). Never returns the key itself."""
    p = (os.environ.get("OPERATOR_SEARCH_PROVIDER") or "").strip().lower()
    if not p: return None, "OPERATOR_SEARCH_PROVIDER is not set"
    if p not in PROVIDERS: return None, f"OPERATOR_SEARCH_PROVIDER={p} is not one of {', '.join(PROVIDERS)}"
    if not (os.environ.get(PROVIDERS[p]) or "").strip(): return None, f"{PROVIDERS[p]} is not set"
    return p, PROVIDERS[p]


def connected(): return provider()[0] is not None


def status():
    """For owner screens / env self-check: names and present/missing only."""
    p, why = provider()
    return {"connected": bool(p), "provider": p, "detail": why if not p else f"{why} present", "settings": {"OPERATOR_SEARCH_PROVIDER": "brave | serpapi",
            **{v: "present" if (os.environ.get(v) or "").strip() else "missing" for v in PROVIDERS.values()}}}


def _get(url, headers=None, timeout=15):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "MBangAI-lead-search/1", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(2_000_000).decode("utf-8", "ignore") or "{}")


def search(q, n=10):
    """One web search through the configured provider -> [{'title', 'url', 'snippet'}]. Raises RuntimeError when not connected."""
    p, env = provider()
    if not p: raise RuntimeError(NOT_CONNECTED)
    key = os.environ.get(env, "").strip(); n = max(1, min(20, int(n)))
    if p == "brave":
        j = _get("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": q, "count": n}), {"X-Subscription-Token": key})
        rows = ((j.get("web") or {}).get("results") or [])
        return [{"title": str(r.get("title") or "")[:200], "url": str(r.get("url") or ""), "snippet": re.sub(r"<[^>]+>", "", str(r.get("description") or ""))[:300]}
                for r in rows if str(r.get("url") or "").startswith("http")][:n]
    j = _get("https://serpapi.com/search.json?" + urllib.parse.urlencode({"engine": "google", "q": q, "num": n, "api_key": key}))
    return [{"title": str(r.get("title") or "")[:200], "url": str(r.get("link") or ""), "snippet": str(r.get("snippet") or "")[:300]}
            for r in (j.get("organic_results") or []) if str(r.get("link") or "").startswith("http")][:n]


def parse_request(text, default_n=10):
    """'find 10 fitness coaches on Instagram' -> ({'niche': 'fitness coaches'}, ['instagram'], 10)."""
    t = " " + re.sub(r"\s+", " ", str(text or "")).lower() + " "
    m = re.search(r"\b(\d{1,2})\b", t); n = max(1, min(20, int(m.group(1)))) if m else default_n
    plats = [p for p, ws in PLAT_WORDS.items() if any(w in t for w in ws)] or ["instagram", "website"]
    niche = re.sub(r"\b(?:find|get|pull|search|look|for|me|some|a|an|the|list|of|leads?|prospects?|on|in|from|who|that|and|or|please|"
                   r"instagram|insta|ig|tiktok|tik tok|youtube|twitter|x|facebook|fb|websites?|site|google|\d+)\b", " ", t)
    niche = re.sub(r"[^\w\s'-]", " ", niche); niche = re.sub(r"\s+", " ", niche).strip()[:80]
    return {"niche": niche or "online coaches"}, plats, n


def _member_owner():
    try:
        r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
        return r["username"] if r else None
    except Exception:
        return None


def _save_lead(r):
    """One prospect into this workspace's Leads (deduplicated by profile URL). Returns (lead_id, new?)."""
    url = str(r.get("url") or "")[:300]
    ex = db.q("SELECT id FROM leads WHERE source=?", (f"Lead search: {url}",), one=True)
    if ex: return ex["id"], False
    ev = sorted({f.get("source_url") for f in r.get("facts") or [] if f.get("source_url")} | ({url} if url else set()))
    answers = {"prospect": {"platform": r.get("platform"), "handle": r.get("handle"), "url": url, "followers": r.get("followers"), "offer": r.get("offer"),
                            "fit": r.get("fit"), "reasons": r.get("reasons"), "evidence_urls": ev, "source_limitation": r.get("source_limitation"),
                            "found_via": r.get("found_via"), "label": LABEL, "contacted": False}}
    name = str(r.get("name") or r.get("handle") or url)[:120]
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
               (name, "", f"Lead search: {url}"[:300], f"Found by lead search ({r.get('platform') or 'web'}): {r.get('reasons') or ''}"[:500],
                json.dumps(answers), r.get("fit"), "prospect", "new", time.time()))
    return lid, True


def _opener(lid, r, prof):
    """One opener draft (built-in template from the member's profile, no AI, no credits) into the approval queue. None when the profile
    doesn't say what they sell / who for yet."""
    from . import outreach_loop as OL
    if not prof: return None
    v = OL.member_voice(prof)
    if v["missing"]: return None
    brand = str(r.get("name") or "").split("|")[0].strip()[:60] or (r.get("handle") and f"@{r['handle']}") or "your business"
    op = OL._member_opener(brand, "", prof)
    to = (r.get("handle") and f"@{r['handle']}") or r.get("url") or brand
    return db.enqueue(None, "outreach", "opener", "dm (approval needed)", to, f"First message to {brand}"[:160], op["body"],
                      meta={"prospect_facing": True, "lead_id": lid, "draft_only": True, "transport": "none until approved", "outreach": True, "opener": True,
                            "ai": False, "template": True, "label": OL.TEMPLATE_LABEL, "source_url": r.get("url"), "lead_search": True})


def find(text, n=None, user=None, save=True, search_fn=None, platforms=None):
    """Run one lead search. Returns {'connected', 'rows', 'saved', 'openers', 'message', 'label', 'provider'}. Not connected -> no rows."""
    p, why = provider()
    if not p and search_fn is None:
        return {"connected": False, "rows": [], "saved": [], "openers": [], "message": NOT_CONNECTED, "label": None, "provider": None, "why": why}
    from . import prospect_finder as pf
    icp, plats, n0 = parse_request(text)
    n = int(n or n0); plats = platforms or plats
    try:
        rows = pf.find(icp, plats, limit=n, enrich_pages=False, search=search_fn or search)
    except Exception as e:
        return {"connected": True, "rows": [], "saved": [], "openers": [], "message": f"Lead search didn't answer just now ({type(e).__name__}). Nothing was added.",
                "label": LABEL, "provider": p}
    for r in rows: r["label"] = LABEL
    saved, openers = [], []
    if save and rows:
        prof = None
        try:
            from . import member_context as _mc; prof = _mc.profile((user or {}).get("username") if isinstance(user, dict) else (user or _member_owner() or "-"))
        except Exception: prof = None
        for r in rows:
            lid, new = _save_lead(r)
            saved.append({"lead_id": lid, "name": r.get("name"), "url": r.get("url"), "new": new})
            if new:
                try:
                    q = _opener(lid, r, prof)
                    if q: openers.append(q)
                except Exception: pass
        try: db.audit((user or {}).get("username", "lead_search") if isinstance(user, dict) else "lead_search", "lead_search",
                      "leads", f"{len(rows)} found, {sum(1 for s in saved if s['new'])} new, {len(openers)} opener drafts; nothing sent")
        except Exception: pass
    new = sum(1 for s in saved if s["new"])
    msg = (f"Found {len(rows)} public profile{'s' if len(rows) != 1 else ''}" + (f"; {new} new saved to your Leads" if save else "") +
           (f", with {len(openers)} opener draft{'s' if len(openers) != 1 else ''} in your approval queue" if openers else "") +
           ". Nobody has been contacted." if rows else "The search found no public profiles that fit. Nothing was added.")
    if save and rows and not openers and new:
        msg += " Add what you sell and who it's for to your Business profile and I'll draft openers for them."
    return {"connected": True, "rows": rows, "saved": saved, "openers": openers, "message": msg, "label": LABEL, "provider": p}
