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
import json, os, re, time, traceback, urllib.error, urllib.parse, urllib.request

from . import db
from .clean_text import decode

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


class RateLimited(RuntimeError):
    """Brave or SerpAPI answered 429 or 5xx after retries. browse.search may fall through; any other error stays a hard failure."""


def _get(url, headers=None, timeout=15):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "MBangAI-lead-search/1", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(2_000_000).decode("utf-8", "ignore") or "{}")


def _get_retry(url, headers=None, timeout=15, attempts=3):
    """Backoff on 429 and 5xx. The key never appears in the exception text."""
    delay = 0.35
    last = None
    for i in range(max(1, attempts)):
        try:
            return _get(url, headers, timeout)
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and i + 1 < attempts:
                time.sleep(delay)
                delay *= 2
                continue
            if e.code in (429, 500, 502, 503, 504):
                raise RateLimited(f"search HTTP {e.code}") from None
            raise
    raise RateLimited("search failed") from last


def search(q, n=10):
    """One web search through the configured provider -> [{'title', 'url', 'snippet'}]. Raises RuntimeError when not connected."""
    p, env = provider()
    if not p: raise RuntimeError(NOT_CONNECTED)
    key = os.environ.get(env, "").strip(); n = max(1, min(20, int(n)))
    if p == "brave":
        j = _get_retry("https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": q, "count": n}), {"X-Subscription-Token": key})
        rows = ((j.get("web") or {}).get("results") or [])
        return [{"title": decode(str(r.get("title") or ""))[:200], "url": str(r.get("url") or ""), "snippet": decode(re.sub(r"<[^>]+>", "", str(r.get("description") or "")))[:300]}
                for r in rows if str(r.get("url") or "").startswith("http")][:n]
    j = _get_retry("https://serpapi.com/search.json?" + urllib.parse.urlencode({"engine": "google", "q": q, "num": n, "api_key": key}))
    return [{"title": decode(str(r.get("title") or ""))[:200], "url": str(r.get("link") or ""), "snippet": decode(str(r.get("snippet") or ""))[:300]}
            for r in (j.get("organic_results") or []) if str(r.get("link") or "").startswith("http")][:n]


# ---------------------------------------------------------------- P0-5 (fix-all 81b79317): one parser for every lead-search ask
# "find 10 fitness coaches doing $20k/mo on Instagram" sent "fitness coaches doing $20k/mo" to search as a literal and labelled every row
# with it. The qualifiers are parsed OUT of the niche: revenue ("$20k/mo", "20k a month", "6-figure"), followers ("10k+ followers",
# "5k-50k followers"), platform; the niche is the bare noun phrase ("fitness coaches", "fitness coaches for busy dads").
_PERIOD = r"(?P<per>\s*/\s*(?:mo|mth|month|yr|year)\b|\s+(?:a|an|per|each)\s+(?:month|year)\b|\s*(?:monthly|yearly|annually)\b|\s+(?:months?|years?)\b)"
_REV_VERB = r"(?:\b(?:doing|making|earning|generating|turning over|bringing in|clearing|hitting|at|on|with|over|above)\s+)?(?:(?:over|above|at least|more than)\s+)?"
_REV_CUR = re.compile(_REV_VERB + r"(?P<amt>[$£€]\s?\d[\d,.]*(?:\s*[kKmM]\b)?)\+?" + _PERIOD + r"?(?:\s+(?:in\s+)?(?:revenue|sales|turnover|income))?"
                      r"(?!\s*(?:followers|subs|subscribers|fans))", re.I)
_REV_BARE = re.compile(_REV_VERB + r"(?P<amt>\b\d[\d,.]*\s*[kKmM])\+?(?:" + _PERIOD + r"|(?P<rev>\s+(?:in\s+)?(?:revenue|sales|turnover|income)\b))"
                       r"(?:\s+(?:in\s+)?(?:revenue|sales|turnover|income)\b)?", re.I)
_REV_FIG = re.compile(r"(?:\b(?:doing|making|earning|at|with|running|over)\s+)?(?:a\s+)?\b(?P<n>5|five|6|six|7|seven|8|eight)[- ]figures?\b"
                      r"(?:\s+(?:in\s+)?(?:revenue|a year|per year|businesses|business))?", re.I)
_FIG_N = {"5": 10_000, "five": 10_000, "6": 100_000, "six": 100_000, "7": 1_000_000, "seven": 1_000_000, "8": 10_000_000, "eight": 10_000_000}
_FOL_RANGE = re.compile(r"(?:with\s+)?(\d[\d,.]*[km]?)\s*(?:-|to|–)\s*(\d[\d,.]*[km]?)\s*(?:followers|subs|subscribers)", re.I)
_FOL_MIN = re.compile(r"(?:with\s+)?(?:over|more than|at least|min(?:imum)?|>)\s*(\d[\d,.]*[km]?)\s*(?:followers|subs|subscribers)|(?:with\s+)?(\d[\d,.]*[km]?)\s*\+\s*(?:followers|subs|subscribers)", re.I)
_FOL_MAX = re.compile(r"(?:with\s+)?(?:under|less than|below|max(?:imum)?|<)\s*(\d[\d,.]*[km]?)\s*(?:followers|subs|subscribers)", re.I)


def _num(s):
    s = str(s).lower().replace(",", "").strip(); m = 1000 if s.endswith("k") else 1_000_000 if s.endswith("m") else 1
    try: return int(float(s.rstrip("km").strip()) * m)
    except ValueError: return None


def revenue_of(text):
    """-> {'revenue_min', 'revenue_period', 'revenue_text', 'span'} for the revenue qualifier in an ask, or {} when there is none."""
    t = str(text or "")
    m = _REV_CUR.search(t) or _REV_BARE.search(t)
    if m:
        amt = re.sub(r"[^\d.,kKmM]", "", m.group("amt")); v = _num(amt)
        per = (m.group("per") or "").lower()
        period = "year" if re.search(r"yr|year|annual", per) else "month" if per else ("month" if re.search(r"\bmonth|/mo", t[m.end():m.end() + 12], re.I) else None)
        shown = (m.group("amt").strip() + (m.group("per") or "")).strip()
        return {"revenue_min": v, "revenue_period": period, "revenue_text": re.sub(r"\s+", " ", shown), "span": m.span()}
    m = _REV_FIG.search(t)
    if m:
        return {"revenue_min": _FIG_N[m.group("n").lower()], "revenue_period": "year", "revenue_text": f"{m.group('n')}-figure", "span": m.span()}
    return {}


def parse_icp(text, default_n=10):
    """-> (icp, platforms, n). icp = {niche, keywords, min_followers, max_followers, revenue_min, revenue_period, revenue_text}."""
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    t = raw
    rev = revenue_of(t)
    if rev: t = (t[:rev["span"][0]] + " " + t[rev["span"][1]:]).strip()
    lo = hi = None
    m = _FOL_RANGE.search(t)
    if m: lo, hi = _num(m.group(1)), _num(m.group(2)); t = t[:m.start()] + " " + t[m.end():]
    else:
        m = _FOL_MIN.search(t)
        if m: lo = _num(m.group(1) or m.group(2)); t = t[:m.start()] + " " + t[m.end():]
        m = _FOL_MAX.search(t)
        if m: hi = _num(m.group(1)); t = t[:m.start()] + " " + t[m.end():]
    nm = re.search(r"\b(\d{1,2})\s+(?:prospects|leads|coaches|creators|people|profiles|accounts|brands|businesses)", t, re.I) \
        or re.search(r"\b(?:find|get|pull|source|search(?:\s+for)?|list)\s+(?:me\s+|us\s+)?(\d{1,2})\b", t, re.I)
    n = max(1, min(20, int(nm.group(1)))) if nm else default_n
    lo_t = " " + raw.lower() + " "
    plats = [p for p, ws in PLAT_WORDS.items() if any(w in lo_t for w in ws)] or ["instagram", "website"]
    niche = re.sub(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:find|get|search(?:\s+for)?|look\s+for|pull|source|scrape|list|prospect(?:\s+for)?)\s+"
                   r"(?:me\s+|us\s+)?(?:some\s+|a\s+few\s+)?(?:\d{1,2}\s+)?", "", t, flags=re.I)
    niche = re.sub(r"\b(?:prospects?|leads?)\b\s*(?:who are|that are|like)?", "", niche, flags=re.I)
    niche = re.split(r"\s+(?:on|from|across|via|using|with|that|who|whose|matching|and score|in the)\s+|\s*,\s*|[.?!\n]", " " + niche + " ", maxsplit=1, flags=re.I)[0]
    niche = re.sub(r"\b(?:instagram|insta|ig|tiktok|tik tok|youtube|twitter|facebook|fb|websites?)\b", " ", niche, flags=re.I)
    niche = re.sub(r"[^\w\s'&-]", " ", niche); niche = re.sub(r"\s+", " ", niche).strip(" -'")[:80]
    aud = re.search(r"\b(?:who\s+(?:coach(?:es)?|help(?:s)?|work\s+with|serve(?:s)?|train(?:s)?)|for|helping|serving)\s+((?:[a-z][\w'-]*\s?){1,4}?)(?=\s+(?:on|from|with|who|and|in|at)\b|[.?!,\n]|$)", raw, re.I)
    kw = [aud.group(1).strip()] if aud and not re.search(r"\b(?:instagram|tiktok|youtube|facebook|twitter|me|my|us|our)\b", aud.group(1), re.I) else []
    icp = {"niche": niche or "online coaches", "keywords": kw, "min_followers": lo, "max_followers": hi}
    if rev: icp.update({k: rev[k] for k in ("revenue_min", "revenue_period", "revenue_text")})
    return icp, plats, n


def parse_request(text, default_n=10):
    """'find 10 fitness coaches on Instagram' -> ({'niche': 'fitness coaches', ...}, ['instagram'], 10). See parse_icp."""
    return parse_icp(text, default_n)


MIN_FIT = 40
REVENUE_LINE = ("Revenue can't be verified from public profiles, so I didn't filter on {rev}; I kept profiles that show signs of an established offer "
                "(booking link, programme page).")
REVENUE_NONE = ("Revenue can't be verified from public profiles, so I didn't filter on {rev}. None of these show a booking link or programme page "
                "in public, so check each one before you reach out.")


# MASTER_f630 LB-12 / LP1-03 (F-13): a person-type ICP (coaches, consultants, trainers, creators...) never keeps a store, supplier, chain or
# company page, even when its fit score passes. No AI.
# CORRECTIONS_d108d5db NEW-05: judged on the public NAME only (never the URL's TLD / path or the handle: "coachdee.com/shop", "@lee_store",
# ".co.uk" are real coaches), and a name that also carries the person word ("Founder of Strong Co | Fitness Coach") is a person, not a business.
PERSON_ICP = re.compile(r"\b(?:coach(?:es|ing)?|consultants?|trainers?|creators?|influencers?|mentors?|therapists?|freelancers?|founders?|experts?|"
                        r"teachers?|tutors?|nutritionists?|advisers?|advisors?|speakers?|authors?)\b", re.I)
BUSINESS_PAGE = re.compile(r"\b(?:supply|supplies|suppliers?|stores?|shops?|wholesale|outlets?|warehouse|equipment|apparel|gyms|chain|franchise|"
                           r"inc|ltd|llc|plc|gmbh|corp|corporation|company|co)\b\.?", re.I)


def _business_page(r):
    name = str(r.get("name") or "")
    if not name.strip() or PERSON_ICP.search(name): return False
    return bool(BUSINESS_PAGE.search(re.sub(r"[._/-]+", " ", name)))


def qualify(rows, icp, n):
    """P0-5: keep only rows whose niche was found in the public text and whose fit is at least MIN_FIT. When the ask had a revenue
    qualifier, prefer rows with a public offer (booking link / programme page). -> (kept, notes[])."""
    off = [r for r in rows if r.get("niche_match") is False]
    ok = [r for r in rows if r.get("niche_match") is not False]
    biz = [r for r in ok if PERSON_ICP.search(str(icp.get("niche") or "")) and _business_page(r)] if icp else []
    ok = [r for r in ok if r not in biz]
    low = [r for r in ok if (r.get("fit") or 0) < MIN_FIT]
    ok = [r for r in ok if (r.get("fit") or 0) >= MIN_FIT]
    notes = []
    if off: notes.append(f"I left out {len(off)} that didn't clearly match \"{icp.get('niche')}\" in their public profile.")
    if biz: notes.append(f"I left out {len(biz)} business page{'s' if len(biz) != 1 else ''} (a shop, supplier or company), not {icp.get('niche')}.")
    if low: notes.append(f"I left out {len(low)} weak match{'es' if len(low) != 1 else ''} (fit under {MIN_FIT}).")
    if icp.get("revenue_text"):
        offer = [r for r in ok if r.get("offer")]
        if offer:
            if len(offer) < len(ok): notes.append(f"I left out {len(ok) - len(offer)} with no public sign of an established offer.")
            ok = offer
            notes.insert(0, REVENUE_LINE.format(rev=icp["revenue_text"]))
        else:
            notes.insert(0, REVENUE_NONE.format(rev=icp["revenue_text"]))
    for r in ok: r["niche"] = icp.get("niche", "")   # matched rows only carry the requested niche
    return ok[:n], notes


def _member_owner():
    try:
        r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
        return r["username"] if r else None
    except Exception:
        return None


BASIS = "legitimate interest (B2B outreach)"
LIA_NOTE = ("Public business profile, found by a search the member ran for prospects in their niche; used only for one approved business "
            "message with an opt-out; removed and suppressed on request.")


def _suppressed(r):
    """F-18: the found prospect is on a never-contact / erased list (by email, phone or profile URL / handle)."""
    try:
        from . import action_safety, erasure
        for k in ("email", "phone"):
            if r.get(k) and action_safety.never_contact(r[k]): return True
        hp = f"{str(r.get('platform') or '').lower()}.com/{str(r['handle']).lstrip('@')}" if r.get("handle") and r.get("platform") else None
        for u in (r.get("url"), hp):
            if u and erasure.is_profile_erased(u, strict=True): return True
    except Exception as e:   # NEW-04: a compliance check fails CLOSED: skip the insert and tell the owner (exception class only)
        r["skipped"] = SKIP_UNCHECKED
        try:
            from . import ops_alerts
            ops_alerts.alert("lead_suppression_check", f"Lead search skipped a prospect: the do-not-contact check failed ({type(e).__name__}).")
        except Exception: pass
        return True
    return False

SKIP_UNCHECKED = "skipped: couldn't check the do-not-contact list"

# CLAUDE_JUNIOR_ITEMS_d108d5db JI-04 (NJ-LIA): found leads are SUGGESTED (status 'suggested': not in the CRM, never picked up by outreach,
# goal steps or Autopilot) until a member approves each one, unless the workspace owner turns on "Add found leads automatically"
# (setting lead_search_auto_add, default OFF; Junior's sign-off). Unused suggestions are purged after OPERATOR_SUGGESTED_LEAD_DAYS (90).
AUTO_KEY = "lead_search_auto_add"
SUGGESTED = "suggested"


def auto_add():
    try:
        from . import settings
        return settings.get(AUTO_KEY, False) is True
    except Exception: return False


def set_auto_add(on, by):
    from . import settings
    settings.put(AUTO_KEY, bool(on), by); db.audit(by, "lead_search_auto_add", "leads", "on" if on else "off")


def suggested_days():
    import os
    try: return max(1, int(os.environ.get("OPERATOR_SUGGESTED_LEAD_DAYS") or 90))
    except ValueError: return 90


def purge_suggested(now=None):
    """Delete suggested leads nobody approved within suggested_days(). Returns how many."""
    cut = (now or time.time()) - suggested_days() * 86400
    try:
        n = db.q("SELECT COUNT(*) n FROM leads WHERE status=? AND created<?", (SUGGESTED, cut), one=True)["n"]
        if n: db.x("DELETE FROM leads WHERE status=? AND created<?", (SUGGESTED, cut)); db.audit("system", "suggested_leads_purged", "leads", str(n))
        return n
    except Exception: return 0


def refresh_suggested(now=None):
    """MASTER_ALL JI-04 gap: the scheduled worker's refresh of Suggested leads. Expired suggestions are purged; a suggestion whose business
    has since asked not to be contacted moves to do_not_contact (so it is never suggested or approved again). The check fails CLOSED: if it
    errors, the lead stays suggested (never moved into Leads). No search, no credits, nothing queued or sent."""
    out = {"purged": purge_suggested(now), "do_not_contact": 0, "kept": 0}
    unchecked = 0
    for r in db.q("SELECT id, answers FROM leads WHERE status=?", (SUGGESTED,)):
        try: p = (json.loads(r["answers"] or "{}") or {}).get("prospect") or {}
        except (TypeError, ValueError): p = {}
        probe = {"url": p.get("url"), "handle": p.get("handle"), "platform": p.get("platform"), "email": p.get("email"), "phone": p.get("phone")}
        if _suppressed(probe):
            if probe.get("skipped"): unchecked += 1; continue
            db.x("UPDATE leads SET status='do_not_contact' WHERE id=? AND status=?", (r["id"], SUGGESTED))
            db.audit("system", "suggested_lead_refused", f"lead:{r['id']}", "on the do-not-contact list (scheduled refresh)")
            out["do_not_contact"] += 1
        else:
            out["kept"] += 1
    if unchecked: out["unchecked"] = unchecked
    return out


def outreach_leads():
    """The leads outreach may work: never a suggested, opted-out or erased one."""
    return db.q("SELECT * FROM leads WHERE COALESCE(status,'') NOT IN (?, 'do_not_contact', 'unsubscribed')", (SUGGESTED,))


def suggested_rows():
    purge_suggested()
    out = []
    for r in db.q("SELECT id, name, answers, created FROM leads WHERE status=? ORDER BY id DESC LIMIT 200", (SUGGESTED,)):
        try: v = lead_row_view(json.loads(r["answers"] or "{}"))
        except Exception: v = {}
        p = ((json.loads(r["answers"] or "{}") or {}).get("prospect") or {}) if r["answers"] else {}
        out.append({"id": r["id"], "name": r["name"], "url": p.get("url"), **v})
    return out


def approve(lead_id, by):
    """Move one suggested lead into Leads ('new'). The do-not-contact / erasure check runs again first, fail-closed."""
    row = db.q("SELECT id, status, answers FROM leads WHERE id=?", (lead_id,), one=True)
    if not row: return {"status": None, "message": "That lead isn't here any more."}
    if row["status"] != SUGGESTED: return {"status": row["status"], "message": "That lead is already in your Leads."}
    a = json.loads(row["answers"] or "{}") or {}; p = dict(a.get("prospect") or {})
    probe = {"url": p.get("url"), "handle": p.get("handle"), "platform": p.get("platform")}
    if _suppressed(probe):
        if probe.get("skipped"):
            return {"status": SUGGESTED, "error": "unchecked", "message": "I couldn't check the do-not-contact list just now, so it stays suggested. Try again in a minute."}
        db.x("UPDATE leads SET status='do_not_contact' WHERE id=?", (lead_id,))
        db.audit(by, "suggested_lead_refused", f"lead:{lead_id}", "on the do-not-contact list")
        return {"status": "do_not_contact", "message": "That business asked not to be contacted, so it wasn't added."}
    p.update({"approved_by": str(by)[:80], "approved_at": time.time(), "basis": p.get("basis") or BASIS})
    a["prospect"] = p
    db.x("UPDATE leads SET status='new', answers=? WHERE id=?", (json.dumps(a), lead_id))
    db.audit(by, "suggested_lead_approved", f"lead:{lead_id}", f"source {p.get('source_url') or ''}"[:200])
    return {"status": "new", "message": "Added to your Leads. Nobody has been contacted."}


def dismiss(lead_id, by):
    n = db.q("SELECT COUNT(*) n FROM leads WHERE id=? AND status=?", (lead_id, SUGGESTED), one=True)["n"]
    if n: db.x("DELETE FROM leads WHERE id=? AND status=?", (lead_id, SUGGESTED)); db.audit(by, "suggested_lead_removed", f"lead:{lead_id}", "")
    return {"removed": bool(n), "message": "Removed." if n else "That suggestion isn't here any more."}


def _save_lead(r, source=None, demo=False, extra=None, message=None, before_insert=None):
    """One prospect into this workspace's Leads (deduplicated by source; default the profile URL). Returns (lead_id, new?).
    CORRECTIONS_d108d5db NEW-06: the ONE insert path for found prospects (lead search and goal runs alike), so the do-not-contact / erasure
    check (fail-closed), and the source / found_at / lawful-basis record always apply. `before_insert` runs right before a new row
    (goals.effect_guard)."""
    url = str(r.get("url") or "")[:300]
    if _suppressed(r): return None, False   # next-da246 F-18: suppression / erasure checked BEFORE any insert
    src = (source or f"Lead search: {url}")[:300]
    ex = db.q("SELECT id FROM leads WHERE source=?", (src,), one=True)
    if ex: return ex["id"], False
    if before_insert: before_insert()
    ev = sorted({f.get("source_url") for f in r.get("facts") or [] if f.get("source_url")} | ({url} if url else set()))
    answers = {"prospect": {"platform": r.get("platform"), "handle": r.get("handle"), "url": url, "followers": r.get("followers"), "offer": r.get("offer"),
                            "fit": r.get("fit"), "reasons": r.get("reasons"), "evidence_urls": ev, "source_limitation": r.get("source_limitation"),
                            "found_via": r.get("found_via"), "label": LABEL, "contacted": False,
                            # F-18: where and when it was found, and the lawful basis it is held under (UK GDPR Art. 6(1)(f))
                            "source_url": url, "found_at": time.time(), "basis": BASIS, "lia_note": LIA_NOTE}}
    answers.update({k: v for k, v in (extra or {}).items() if k != "prospect"})
    name = str(r.get("name") or r.get("handle") or url)[:120]
    fit = r.get("fit") if isinstance(r.get("fit"), (int, float)) else None
    msg = message if message is not None else f"Found by lead search ({r.get('platform') or 'web'}): {r.get('reasons') or ''}"
    status = "new" if auto_add() else SUGGESTED   # JI-04: suggested until a member approves it (unless the owner turned auto-add on)
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
               (name, "", src, str(msg)[:500], json.dumps(answers), fit, "prospect", status, time.time(), int(bool(demo))))
    return lid, True


def brand_of(r):
    """'Jane Doe | Online Fitness Coach' -> 'Jane Doe' (the name the prospect goes by, never the requested niche)."""
    b = re.split(r"\s+[-|•·:–]\s+|\s*\|\s*|\s*\(@", str(r.get("name") or "").strip())[0].strip()[:60]
    return b or (r.get("handle") and f"@{r['handle']}") or "your business"


def opener_text(r, prof, member_text=""):
    """P0-5: the house opener (outreach_loop._member_opener) for one found prospect, through the P0-2 prospect guard. '' when the profile
    doesn't say what they sell / who for yet, or nothing is left after the guard."""
    from . import outreach_loop as OL
    if not prof: return ""
    v = OL.member_voice(prof)
    if v["missing"]: return ""
    op = OL._member_opener(brand_of(r), "", prof)
    body, _gaps = OL.prospect_text(op["body"], prof, member_text)
    return body


OPT_OUT = "If this isn't for you, reply 'no' and I won't message again."   # no '?': the house opener rule (test_fixall_lead_search._bad)
# CORRECTIONS_d108d5db NEW-07: also "Please stop messaging me", "Not interested, thanks", "unsubscribe please"; never "Sounds interesting".
_NO_REPLY = re.compile(r"^\s*(?:please\s+)?(?:no|nope|no thanks?|no thank you|stop(?:\s+(?:messaging|contacting|emailing|texting|dm'?ing)\s+me)?|"
                       r"unsubscribe(?:\s+me)?|opt\s+me\s+out|not\s+interested|remove\s+me(?:\s+from\s+(?:your|this|the)\s+list)?|"
                       r"don'?t\s+(?:message|contact|email|text|dm)\s+me)(?:[\s,.!]+(?:please|thanks?|thank\s+you|again|anymore|any\s+more))*[\s,.!]*$", re.I)


def is_opt_out(text):
    return bool(_NO_REPLY.match(str(text or "")))


def with_opt_out(body):
    body = str(body or "").rstrip()
    return body if OPT_OUT in body else f"{body}\n\n{OPT_OUT}"


def _sender_kind(who):
    s = str(who or "").strip()
    if re.search(r"[^\s<>@]+@[^\s<>@]+\.[A-Za-z]{2,}", s): return "email"
    if re.fullmatch(r"\+?[\d\s().-]{7,}", s) and len(re.sub(r"\D", "", s)) >= 7: return "phone"
    return "profile"


def on_reply(profile, text, by="prospect"):
    """MASTER_f630 LB-12: a prospect answering the opener with 'no' / 'stop' is suppressed (salted hash) and is never re-added by a later
    search: the lead is marked do_not_contact and its pending queue items are rejected. `profile` is the reply's sender: a profile URL /
    @handle (DM), an email address or a phone number (CORRECTIONS_d108d5db NEW-07). Returns True when the reply was an opt-out."""
    if not is_opt_out(text): return False
    from . import erasure
    kind = _sender_kind(profile); who = str(profile or "").strip()
    if kind == "email":
        m = re.search(r"[^\s<>@]+@[^\s<>@]+\.[A-Za-z]{2,}", who); who = m.group(0) if m else who
    erasure._init(); erasure._suppress(kind, who, f"opt-out reply ({by})")
    try:
        for row in db.q("SELECT id, email, answers FROM leads WHERE status!='do_not_contact'") or []:
            a = json.loads(row["answers"] or "{}") if row["answers"] else {}
            p = (a.get("prospect") or {}) if isinstance(a, dict) else {}
            hit = False
            if kind == "profile":
                cands = [p.get("url"), a.get("url") if isinstance(a, dict) else None]
                if p.get("handle") and p.get("platform"): cands.append(f"{str(p['platform']).lower()}.com/{str(p['handle']).lstrip('@')}")
                hit = any(c and erasure.is_profile_erased(c) for c in cands)
            elif row["email"] or (isinstance(a, dict) and (a.get("email") or a.get("phone"))):
                hit = erasure.is_erased(" ".join(str(x) for x in (row["email"], a.get("email"), a.get("phone")) if x))
            if hit:
                db.x("UPDATE leads SET status='do_not_contact' WHERE id=?", (row["id"],))
                db.x("UPDATE queue SET status='rejected' WHERE status IN ('pending','blocked_guardrail') AND json_extract(meta,'$.lead_id')=?", (row["id"],))
        db.x("UPDATE queue SET status='rejected' WHERE status IN ('pending','blocked_guardrail') AND (recipient=? OR recipient=?)",
             (who, "@" + who.lstrip("@") if kind == "profile" else who))
        db.audit(by, "prospect_opt_out", f"{kind} reply", "suppressed; lead marked do not contact; pending drafts rejected")
    except Exception: traceback.print_exc()
    return True


def _norm_phone(x): return re.sub(r"\D", "", str(x or ""))


def _same(kind, a, b):
    if not a or not b: return False
    if kind == "phone": return len(_norm_phone(a)) >= 7 and _norm_phone(a)[-9:] == _norm_phone(b)[-9:]
    return str(a).strip().lower().lstrip("@") == str(b).strip().lower().lstrip("@")


def _workspace_person(kind, who):
    """MASTER_ALL NEW-08: the sender is one of the workspace's own people (owner, member, team user, student, or a linked channel id).
    Their "No" / "stop" is talking to the coach bot, never an opt-out."""
    w = str(who or "").strip().lower()
    checks = [("SELECT 1 FROM users WHERE lower(username)=? LIMIT 1", (w,)),
              ("SELECT 1 FROM channel_links WHERE lower(external_id)=? AND linked IS NOT NULL LIMIT 1", (w,)),
              ("SELECT 1 FROM students WHERE lower(email)=? LIMIT 1", (w,)),
              ("SELECT 1 FROM team_invites WHERE lower(email)=? LIMIT 1", (w,))]
    for sql, args in checks:
        try:
            if db.q(sql, args, one=True): return True
        except Exception: pass
    if kind == "phone":
        try:
            for r in db.q("SELECT external_id FROM channel_links WHERE linked IS NOT NULL AND external_id IS NOT NULL"):
                if _same("phone", r["external_id"], who): return True
        except Exception: pass
    return False


def _prospect(kind, who):
    """NEW-08: the sender is a lead / prospect of this workspace (a leads row, or someone we queued outreach to)."""
    w = str(who or "").strip()
    try:
        for row in db.q("SELECT email, answers FROM leads") or []:
            a = json.loads(row["answers"] or "{}") if row["answers"] else {}
            a = a if isinstance(a, dict) else {}
            p = a.get("prospect") or {}
            if kind == "profile":
                cands = [p.get("url"), a.get("url")]
                if p.get("handle") and p.get("platform"): cands.append(f"{str(p['platform']).lower()}.com/{str(p['handle']).lstrip('@')}")
                if p.get("handle"): cands.append(p["handle"])
                key = re.sub(r"^https?://(www\.)?", "", w.lower()).rstrip("/")
                if any(c and re.sub(r"^https?://(www\.)?", "", str(c).lower()).rstrip("/") in (key, key.lstrip("@")) for c in cands): return True
            elif any(_same(kind, c, w) for c in (row["email"], a.get("email"), a.get("phone"), p.get("email"), p.get("phone"))):
                return True
        for r in db.q("SELECT recipient, meta FROM queue WHERE recipient IS NOT NULL") or []:
            try: m = json.loads(r["meta"] or "{}") or {}
            except ValueError: m = {}
            if (m.get("prospect_facing") or m.get("outreach") or m.get("lead_id")) and _same(kind if kind != "profile" else "email", r["recipient"], w):
                return True
    except Exception:
        traceback.print_exc()
        return True   # can't tell: honouring a stop is the safe side (the workspace's own people were excluded above)
    return False


def on_inbound_reply(channel, sender, text, by=None):
    """CORRECTIONS_d108d5db NEW-07: the one hook every inbound transport calls with a message that may be a prospect's answer.
    MASTER_ALL NEW-08: only a lead / prospect's reply can opt out; the workspace's own people (owner, members, team, students, linked
    channel ids) talking to the coach bot never are, and a stranger with no lead row has nothing to opt out of.
    Never raises; True when it was an opt-out."""
    try:
        t = re.sub(r"^/ask\s+", "", str(text or "").strip())
        s = str(sender or "").strip()
        ch = str(channel or "").lower()
        if not (t and s) or not is_opt_out(t): return False
        if _workspace_person(_sender_kind(s), s): return False
        if s and _sender_kind(s) == "profile" and "/" not in s and ch in ("instagram", "tiktok", "facebook", "linkedin", "youtube", "x", "twitter", "threads"):
            s = f"{ch}.com/{s.lstrip('@')}"   # a DM sender handle -> the same profile key a found lead is stored under
        if not _prospect(_sender_kind(s), s): return False
        return on_reply(s, t, by=by or f"{channel} reply")
    except Exception:
        traceback.print_exc(); return False


def lead_row_view(answers):
    """MASTER_f630 LB-12: what a Leads row shows for a found prospect: 'Found on Instagram' + when + the first reason it fits."""
    p = (answers or {}).get("prospect") or {}
    if not p: return {}
    plat = str(p.get("platform") or "web")
    nice = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "web": "the web", "website": "the web", "linkedin": "LinkedIn"}.get(plat.lower(), plat.title())
    rs = p.get("reasons") or []
    why = (rs[0] if isinstance(rs, list) and rs else str(rs or "")).strip()
    return {"found_on": f"Found on {nice}", "found_at": p.get("found_at"), "why": why[:140] or None}


def _opener(lid, r, prof, member_text=""):
    """One opener draft (built-in template from the member's profile, no AI, no credits) into the approval queue. None when the profile
    doesn't say what they sell / who for yet, or the guard left nothing to send."""
    from . import outreach_loop as OL
    body = opener_text(r, prof, member_text)
    if not body: return None
    body = with_opt_out(body)   # MASTER_f630 LB-12 (F-18): every DM / email opener carries the opt-out line
    brand = brand_of(r)
    to = (r.get("handle") and f"@{r['handle']}") or r.get("url") or brand
    return db.enqueue(None, "outreach", "opener", "dm (approval needed)", to, f"First message to {brand}"[:160], body,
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
    try:   # P0-5: ask for more than n so the off-niche / weak rows can be filtered out and still leave n
        rows = pf.find(icp, plats, limit=min(20, max(n * 2, n + 4)), enrich_pages=False, search=search_fn or search)
    except Exception as e:
        return {"connected": True, "rows": [], "saved": [], "openers": [], "message": f"Lead search didn't answer just now ({type(e).__name__}). Nothing was added.",
                "label": LABEL, "provider": p, "icp": icp}
    rows, notes = qualify(rows, icp, n)
    for r in rows: r["label"] = LABEL
    saved, openers, held, unchecked = [], [], 0, 0
    auto = auto_add()
    if save: purge_suggested()
    if save and rows:
        prof = None
        try:
            from . import member_context as _mc; prof = _mc.profile((user or {}).get("username") if isinstance(user, dict) else (user or _member_owner() or "-"))
        except Exception: prof = None
        try:
            from . import outreach_loop as _OL; mt = _OL.member_words(prof, None, text)   # P0-2: the member's own words, e.g. their "$20k/mo"
        except Exception: mt = text or ""
        for r in rows:
            lid, new = _save_lead(r)
            if lid is None:   # F-18: suppressed / erased: never inserted, never drafted
                if r.get("skipped"): unchecked += 1
                continue
            saved.append({"lead_id": lid, "name": r.get("name"), "url": r.get("url"), "new": new})
            if new and auto:   # JI-04: a suggested lead gets no opener until it is approved
                try:
                    q = _opener(lid, r, prof, mt)
                    if q: openers.append(q)
                    elif _profile_ready(prof): held += 1   # the guard left nothing to send: not queued (said below)
                except Exception: pass
        try: db.audit((user or {}).get("username", "lead_search") if isinstance(user, dict) else "lead_search", "lead_search",
                      "leads", f"{len(rows)} found, {sum(1 for s in saved if s['new'])} new, {len(openers)} opener drafts; nothing sent")
        except Exception: pass
    new = sum(1 for s in saved if s["new"])
    msg = (f"Found {len(rows)} public profile{'s' if len(rows) != 1 else ''}" + ((f"; {new} new saved to your Leads" if auto else f"; {new} new in Suggested leads on your Leads page, waiting for you to approve each one") if save else "") +
           (f", with {len(openers)} opener draft{'s' if len(openers) != 1 else ''} in your approval queue" if openers else "") +
           ". Nobody has been contacted." if rows else "The search found no public profiles that fit. Nothing was added.")
    if save and rows and not openers and new and not held and auto:
        msg += " Add what you sell and who it's for to your Business profile and I'll draft openers for them."
    if held:
        msg += (f" I didn't queue {held} opener{'s' if held != 1 else ''}: once I took out what I can't back up from your profile, nothing was "
                "left worth sending. Add what you sell and who it's for in your own words and I'll draft them.")
    if unchecked: msg += f" {unchecked} {'were' if unchecked != 1 else 'was'} not added: I couldn't check the do-not-contact list just now."
    if notes: msg += " " + " ".join(notes)
    return {"connected": True, "rows": rows, "saved": saved, "openers": openers, "message": msg, "label": LABEL, "provider": p, "icp": icp, "notes": notes}


def _profile_ready(prof):
    try:
        from . import outreach_loop as OL
        return bool(prof) and not OL.member_voice(prof)["missing"]
    except Exception:
        return False
