"""w5 chat wiring: browse / research / prospects / hiring as agent tools, on the guarded browser service.

Tools (agent.TOOLS): browse (upgraded), research (upgraded: cited summary), prospect_find, hire, screen_applicants.
Routing: fast(text, tid, user) catches clear intents before the general planner. Everything is read-only on the web; prospects/CRM are
real public data, labelled and not contacted; openers and job listings are DRAFTS in the approval queue and nothing is ever sent or posted from chat."""
import re
from . import browser_service as bs

PLAT = {"instagram": r"instagram|\big\b|insta", "tiktok": r"tik\s?tok", "youtube": r"youtube|\byt\b", "x": r"\bx\b(?:\.com)?|twitter",
        "facebook": r"facebook|\bfb\b", "website": r"websites?|\bsites?\b|\bweb\b|google"}
PROSPECT = re.compile(r"\b(?:find|get|search(?:\s+for)?|look\s+for|pull|source|scrape|prospect(?:\s+for)?)\b[^.?!\n]{0,60}?\b(?:prospects?|leads?|coach(?:es)?|creators?|influencers?)\b", re.I)
PROSPECT_CTX = re.compile(r"instagram|\big\b|insta|tik\s?tok|youtube|twitter|\bx\b|facebook|\bfb\b|public|icp|score|websites?|online", re.I)
HIRE = re.compile(r"\b(?:hire|hiring|recruit(?:ing)?|job\s+(?:description|post(?:ing)?|ad|listing)|\bjd\b)\b", re.I)
SCREEN = re.compile(r"\b(?:screen|score|rank|review)\b[^.?!\n]{0,30}\b(?:applicants?|candidates?|applications?)\b", re.I)
DEEP = re.compile(r"^\s*(?:please\s+|can you\s+)?(?:research|look\s+up|find\s+out|investigate|deep\s+research)\b|\b(?:with|and)\s+(?:sources|citations)\b|\bresearch\s+and\s+summari[sz]e\b", re.I)

def _agent():
    from . import agent
    return agent

# Advice questions ("What should I post on Instagram to get leads?", "How do I recruit sales people?") are coaching asks, not tool runs.
ADVICE_Q = re.compile(r"^\s*(?:so\s+|ok(?:ay)?\s+|hey\s+)?(?:how|what|why|which|when|where|should|is|are|do|does|would|could|any\s+(?:tips|advice|ideas))\b", re.I)
DO_IT = re.compile(r"\b(?:find|pull|source|scrape|get|search\s+for|look\s+for)\s+(?:me|us)\b|^\s*(?:please\s+)?(?:can|could|would)\s+you\s+(?:please\s+)?(?:find|pull|source|scrape|get|search|look|write|draft|make|create|screen|rank|score)\b", re.I)
def advice_q(t): return bool(ADVICE_Q.search(t or "")) and not DO_IT.search(t or "")

def can_prospect(user): return (user or {}).get("role") in ("owner", "coach", "setter", "closer")

def fast(text, tid, user):
    t = (text or "").strip()
    if not t or len(t) > 4000 or "[Attached " in t: return None
    if advice_q(t): return None
    if SCREEN.search(t) and (user or {}).get("role") in ("owner", "coach"):
        return {"action": "tools", "say": "", "calls": [{"tool": "screen_applicants"}]}, "fast"
    if HIRE.search(t) and len(t) < 400 and (user or {}).get("role") in ("owner", "coach"):
        return {"action": "tools", "say": "", "calls": [{"tool": "hire"}]}, "fast"
    if PROSPECT.search(t) and PROSPECT_CTX.search(t) and len(t) < 500 and can_prospect(user):
        return {"action": "tools", "say": "", "calls": [{"tool": "prospect_find"}]}, "fast"
    return None

# ------------------------------------------------------------------ parsing helpers
def platforms_in(t):
    out = [p for p, rx in PLAT.items() if re.search(rx, t, re.I)]
    return out or ["instagram", "tiktok", "youtube", "website"]

def _num(s):
    s = s.lower().replace(",", ""); m = 1000 if s.endswith("k") else 1_000_000 if s.endswith("m") else 1
    return int(float(s.rstrip("km")) * m)

def icp_from(t):
    lo = hi = None
    m = re.search(r"(\d[\d,.]*[km]?)\s*(?:-|to|–)\s*(\d[\d,.]*[km]?)\s*(?:followers|subs|subscribers)", t, re.I)
    if m: lo, hi = _num(m.group(1)), _num(m.group(2))
    else:
        m = re.search(r"(?:over|more than|at least|min(?:imum)?|>)\s*(\d[\d,.]*[km]?)\s*(?:followers|subs)", t, re.I); lo = _num(m.group(1)) if m else None
        m = re.search(r"(?:under|less than|below|max(?:imum)?|<)\s*(\d[\d,.]*[km]?)\s*(?:followers|subs)", t, re.I); hi = _num(m.group(1)) if m else None
    n = re.search(r"\b(\d{1,2})\s+(?:prospects|leads|coaches|creators|people)", t, re.I) or re.search(r"\b(?:find|get|pull|source)\s+(?:me\s+)?(\d{1,2})\b", t, re.I)
    niche = re.sub(r"^\s*(?:please\s+|can you\s+)?(?:find|get|search(?:\s+for)?|look\s+for|pull|source|scrape|prospect(?:\s+for)?)\s+(?:me\s+)?(?:some\s+|a\s+few\s+)?(?:\d{1,2}\s+)?", "", t, flags=re.I)
    niche = re.sub(r"\b(?:prospects?|leads?)\b\s*(?:who are|that are|like)?", "", niche, flags=re.I)
    niche = re.split(r"\s+(?:on|from|across|via|using|with|that|who have|matching|and score|,)\s+|[.?!\n]", niche, maxsplit=1, flags=re.I)[0]
    niche = re.sub(r"\s+", " ", niche).strip(" ,") or "online coaches"
    aud = re.search(r"\b(?:who\s+(?:coach(?:es)?|help(?:s)?|work\s+with|serve(?:s)?|train(?:s)?)|for|helping|serving)\s+((?:[a-z][\w'-]*\s?){1,4}?)(?=\s+(?:on|from|with|who|and|in|at)\b|[.?!,\n]|$)", t, re.I)   # "...who coach busy dads"
    kw = [aud.group(1).strip()] if aud and not re.search(r"\b(?:instagram|tiktok|youtube|facebook|twitter|me|my|us|our)\b", aud.group(1), re.I) else []
    return {"niche": niche[:80], "keywords": kw, "min_followers": lo, "max_followers": hi}, min(int(n.group(1)), 15) if n else 8

# ------------------------------------------------------------------ tools
def t_browse(turn, sid, c, user):
    A = _agent()
    m = A.URL.search(turn.user_text or "")
    url = str(c.get("url") or (m.group(0) if m else ""))
    if not url:
        turn.question("Paste the link you want me to open (a landing page, VSL page, ad library page or competitor site).", []); return {"tool": "browse", "needs": "url", "final": True}
    turn.step(sid, label="Opening the page in a sandboxed browser", status="running", detail=url[:120])
    try:
        pg = bs.run_in_thread(bs.read_page, url)
    except bs.BrowseError as e:
        turn.step(sid, label="Couldn't open the page", status="blocked", detail=A.safe(str(e))[:160])
        turn.say(f"{A.safe(str(e))} If it's behind a login, paste the copy or drop a screenshot here instead."); return {"tool": "browse", "blocked": True, "final": True}
    design = ""
    if pg.get("shots") and A.llm.real_available():
        try:
            img = (bs.shots_dir() / pg["shots"]["desk"].rsplit("/", 1)[-1]).read_bytes()
            design = A.llm.vision(A.PAGE_SYS, f"Page: {pg.get('title')} ({pg.get('final_url')})", [(img, "image/jpeg")], max_tokens=350)
        except Exception: design = ""
    pg["design"] = A.safe(design)[:1500]
    turn.emit({"t": "card", "kind": "page", "url": pg.get("final_url"), "title": A.safe(pg.get("title") or "")[:200], "shots": pg.get("shots"), "words": pg.get("words"),
               "videos": pg.get("videos"), "forms": pg.get("forms"), "design": pg["design"], "ms": pg.get("ms"),
               "label": "Opened read-only in an isolated browser: no login, nothing clicked or submitted." + (f" Blocked {len(pg.get('blocked') or [])} private/internal request(s)." if pg.get("blocked") else "")})
    if pg.get("wall"):
        turn.step(sid, label=f"The page shows a {'login wall' if pg['wall'] == 'login_wall' else 'bot check'}", status="done", detail="Not bypassed. Paste the copy or a screenshot instead.")
    else:
        turn.step(sid, label=f"Read {pg.get('words', 0)} words and took desktop + phone screenshots", status="done", detail=(pg.get("title") or "")[:120])
    return {"tool": "browse", "url": pg.get("final_url"), "title": pg.get("title"), "words": pg.get("words"), "design": pg.get("design"),
            "page_text": (pg.get("text") or "")[:3500], "videos": pg.get("videos"), "forms": pg.get("forms"), "wall": pg.get("wall")}

def t_research(turn, sid, c, user):
    from . import research
    A = _agent()
    q = re.sub(r"^\s*(?:please\s+|can you\s+)?(?:deep\s+)?(?:research|look up|search(?: the web)?(?: for)?|google|find out|investigate)\s*", "", str(c.get("query") or turn.user_text), flags=re.I).strip() or turn.user_text
    turn.step(sid, label=f"Researching: {q[:80]}", status="running")
    step = lambda kind, d: turn.step(sid, label="Searching the web" if kind == "search" else "Reading sources", status="running", detail=A.safe(d)[:140])
    try: r = bs.run_in_thread(research.run, q, 4, 5, True, None, step)
    except bs.BrowseError as e:
        turn.step(sid, label="Research didn't run", status="blocked", detail=A.safe(str(e))[:140]); turn.say(A.safe(str(e)) if "minute" in str(e) else f"{A.safe(str(e))} Try again in a minute."); return {"tool": "research", "final": True}
    src = r["sources"]
    turn.emit({"t": "card", "kind": "web", "query": q, "items": [{"title": f"[{s['n']}] " + A.safe(s["title"])[:150], "url": s["url"], "snippet": A.safe(s["snippet"])[:240]} for s in src]
               or [{"title": A.safe(h["title"]), "url": h["url"], "snippet": A.safe(h["snippet"])} for h in r["results"][:6]]})
    if src and src[0].get("shots"):
        turn.emit({"t": "card", "kind": "page", "url": src[0]["url"], "title": A.safe(src[0]["title"])[:200], "shots": src[0]["shots"], "words": len(src[0]["text"].split()),
                   "label": "Source [1], opened read-only in an isolated browser."})
    turn.step(sid, label=f"{len(r['results'])} results, {len(src)} read in full" + (f", {len(r['skipped'])} skipped (walls/robots/blocked)" if r["skipped"] else ""), status="done",
              detail="cited summary" if r["mode"] == "llm" else "extractive summary (AI off)")
    if src:
        refs = "\n".join(f"[{s['n']}] {A.safe(s['title'])[:100]} — {s['url']}" for s in src)
        turn.say(f"{A.safe(r['summary'])}\n\nSources:\n{refs}")
    elif r["results"]: turn.say("I couldn't read any of the results in full (login walls, bot checks or robots.txt). The search results are above.")
    else: turn.say("The web search came back empty (the search engine may be rate-limiting, or nothing matched). Give it a minute and ask again, or paste a link and I'll read that page.")
    return {"tool": "research", "query": q, "sources": [{"n": s["n"], "title": s["title"], "url": s["url"]} for s in src], "summary": r["summary"], "final": True}

def t_prospect_find(turn, sid, c, user):
    from . import prospect_finder as pf
    A = _agent()
    if not can_prospect(user):
        turn.step(sid, label="Prospecting is for the team", status="blocked"); turn.say("Prospect finding is open to the owner and the sales team."); return {"tool": "prospect_find", "final": True}
    icp, n = icp_from(turn.user_text)
    if c.get("niche"): icp["niche"] = str(c["niche"])[:80]
    plats = c.get("platforms") or platforms_in(turn.user_text)
    rng = f", {icp['min_followers'] or 0:,}-{icp['max_followers']:,} followers" if icp.get("max_followers") else (f", {icp['min_followers']:,}+ followers" if icp.get("min_followers") else "")
    turn.step(sid, label=f"Finding '{icp['niche']}' on {', '.join(plats)}{rng}", status="running", detail="Public pages only; login walls and bot checks are not bypassed")
    step = lambda kind, d: turn.step(sid, label="Searching public profiles" if kind == "search" else "Checking public pages", status="running", detail=A.safe(d)[:140])
    rows = bs.run_in_thread(pf.find, icp, plats, n, True, None, step)
    if not rows:
        turn.step(sid, label="No matching public profiles found", status="done"); turn.say("I didn't find public profiles matching that. Try a broader niche or another platform."); return {"tool": "prospect_find", "count": 0, "final": True}
    turn.step(sid, label=f"Saving {len(rows)} to the CRM and drafting openers", status="running")
    saved = pf.save(rows, user, pitch=str(c.get("pitch") or ""))
    turn.emit({"t": "card", "kind": "leads", "label": pf.LABEL, "generated": "live public search",
               "items": [{"name": A.safe(r["name"]), "handle": r.get("handle"), "url": r["url"], "niche": A.safe(_pub_line(r))[:140], "platform": r["platform"], "fit": r["fit"]} for r in saved]})
    q = [r["queue_id"] for r in saved if r.get("queue_id")]
    turn.step(sid, label=f"{len(saved)} prospects scored and saved; {len(q)} opener drafts waiting in Approvals", status="done", detail=pf.LABEL)
    top = saved[0]
    turn.say(f"Found {len(saved)} public prospects for '{icp['niche']}' and ranked them by fit. Each one is a real public profile, now in the CRM, and each has a personalised opener "
             f"draft in Approvals. Nothing was sent, and nobody was contacted.\n\nTop match: {A.safe(top['name'])} ({top['platform']}, fit {top['fit']}): {A.safe(top['reasons'])[:220]}.\n\n"
             f"Draft for them:\n\n{A.safe(pf.draft_opener(top, str(c.get('pitch') or '')))}")
    return {"tool": "prospect_find", "count": len(saved), "queued": q, "label": pf.LABEL, "final": True}

def _role_from(t):
    end = r"(?=\s+(?:for|to|who|in|at|on|from|and)\b|\s*[,.!?;:]|\s*$)"   # punctuation straight after the role ends it too ("an appointment setter.")
    art = r"(?:(?:a|an|some|two|three|\d+)\s+)?"
    m = re.search(r"\b(?:hire|hiring|recruit(?:ing)?)\s+" + art + r"([a-z][a-z /&-]{1,40}?)" + end, t, re.I) \
        or re.search(r"\b(?:job\s+(?:description|post(?:ing)?|ad|listing)|jd)\s+(?:for\s+)?" + art + r"([a-z][a-z /&-]{1,40}?)" + end, t, re.I) \
        or re.search(r"\b(?:need|find(?:\s+me)?|looking\s+for)\s+" + art + r"(?!to\b)([a-z][a-z /&-]{1,40}?)" + end, t, re.I)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""

def t_hire(turn, sid, c, user):
    from . import hiring, settings
    A = _agent()
    role = str(c.get("role") or _role_from(turn.user_text))
    if not role:
        turn.question("Which role are you hiring for? (e.g. appointment setter, video editor, VA, closer)", ["Appointment setter", "Short-form video editor", "Virtual assistant", "Sales closer"])
        return {"tool": "hire", "needs": "role", "final": True}
    turn.step(sid, label=f"Writing the job description and rubric for {role}", status="running")
    jd = hiring.draft_jd(role, company=str(c.get("company") or "[your business]"))
    board = "OnlineJobs.ph" if jd["family"] == "va" else "Upwork"
    qid = hiring.queue_listing(jd, board)
    try: settings.put("w5_last_rubric", {"role": jd["title"], "rubric": jd["rubric"]})
    except Exception: pass
    turn.emit({"t": "card", "kind": "ex_table", "title": f"Scoring rubric · {jd['title']}", "tag": "DRAFT · job-related criteria only",
               "cols": [["criterion", "Criterion"], ["weight", "Weight"], ["signals", "What counts as evidence"]],
               "rows": [{"criterion": r["criterion"], "weight": r["weight"], "signals": ", ".join(r["signals"][:5])} for r in jd["rubric"]],
               "note": f"Listing drafted for {board} and waiting in Approvals (#{qid}). Nothing is posted until you post it."})
    turn.step(sid, label="Looking for public freelancer profiles", status="running", detail="search snippets only; nobody is contacted")
    try: cands = bs.run_in_thread(hiring.find_candidates, jd, 6)
    except Exception: cands = []
    if cands:
        turn.emit({"t": "card", "kind": "leads", "noun": "public candidate profiles", "label": hiring.LABEL, "items": [{"name": A.safe(x["name"]), "url": x["url"], "niche": A.safe(x["why"])[:90], "platform": x["source"], "fit": x["fit"]} for x in cands]})
    turn.step(sid, label=f"Job description ready, listing queued for approval, {len(cands)} public profiles found", status="done")
    turn.say(f"{A.safe(jd['text'])}\n\nThe listing is a draft in Approvals; I haven't posted it anywhere. "
             f"{'I also found ' + str(len(cands)) + ' public freelancer profiles to look at (not contacted). ' if cands else ''}"
             "When applications come in, paste them here and say \"screen these applicants\". I'll score each one against the rubric with evidence notes.")
    return {"tool": "hire", "role": jd["title"], "queue_id": qid, "candidates": len(cands), "final": True}

def _pub_line(r):
    """Fit reasons plus what the public page showed (counts, link-in-bio), read without login."""
    bits = [(r.get("reasons") or "")[:80]]
    pc = r.get("public_counts") or {}
    bits += [f"{v:,} {k}" for k, v in list(pc.items())[:2]]
    if r.get("links"): bits.append("link: " + re.sub(r"^https?://(www\.)?", "", r["links"][0])[:40])
    return " · ".join(b for b in bits if b)

def t_screen(turn, sid, c, user):
    from . import hiring, settings
    A = _agent()
    t = turn.user_text or ""
    body = re.split(r"\b(?:applicants?|candidates?|applications?)\b\s*[:\-]?\s*", t, maxsplit=1, flags=re.I)
    data = body[1] if len(body) > 1 and len(body[1]) > 20 else ""
    if not data:
        turn.question("Paste the applications here: a CSV with a name column, or one 'Name: their application' block per person.", []); return {"tool": "screen_applicants", "needs": "applicants", "final": True}
    role = _role_from(t)
    last = settings.get("w5_last_rubric", None) or {}
    rubric = hiring.draft_jd(role)["rubric"] if role else last.get("rubric") or hiring.draft_jd("team member")["rubric"]
    label = role or last.get("role") or "this role"
    turn.step(sid, label=f"Scoring applicants against the {label} rubric", status="running")
    res = hiring.screen(data, rubric)
    turn.emit({"t": "card", "kind": "ex_table", "title": f"Applicant screen · {label}", "tag": "FIRST PASS · you decide",
               "cols": [["name", "Applicant"], ["score", "Score"], ["summary", "Notes"]] + [[f"c{i}", r["criterion"]] for i, r in enumerate(rubric)],
               "rows": [{"name": A.safe(x["name"]), "score": x["score"], "summary": A.safe(x["summary"]), **{f"c{i}": f"{cr['score']}/5" for i, cr in enumerate(x["criteria"])}} for x in res],
               "note": ("AI read each application, and every AI score is backed by a word-for-word quote (checked). " if any(x.get("method") == "ai_evidence" for x in res) else "Keyword match on the rubric (AI pass off). ")
                       + "Scores come only from what each person sent. Nobody is auto-rejected, and gaps are questions for the interview."})
    turn.step(sid, label=f"{len(res)} applicants scored", status="done")
    lines = [f"{i+1}. {A.safe(x['name'])}: {x['score']}/100. {A.safe(x['summary'])}" for i, x in enumerate(res)]
    turn.say("First-pass ranking (you make the call):\n" + "\n".join(lines))
    return {"tool": "screen_applicants", "count": len(res), "final": True}

TOOL_DOC = ("- prospect_find: find coaches/creators matching an ICP on public IG/TikTok/YouTube/X/Facebook/websites, score fit, save DEMO CRM rows, "
            "queue opener drafts for approval (never sent)\n- hire: job description + rubric for a role, listing queued as a draft, public freelancer profiles\n"
            "- screen_applicants: score pasted applications against the role rubric with evidence\n")

def register():
    A = _agent()
    A.TOOLS.update({"browse": t_browse, "research": t_research, "prospect_find": t_prospect_find, "hire": t_hire, "screen_applicants": t_screen})
    A.LABELS.update({"prospect_find": "Prospects", "hire": "Hiring", "screen_applicants": "Screening"})

try: register()
except Exception: pass   # agent mid-import; agent._register_plus calls register()
