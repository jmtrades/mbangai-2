"""w5 chat wiring: browse / research / prospects / hiring as agent tools, on the guarded browser service.

Tools (agent.TOOLS): browse (upgraded), research (upgraded: cited summary), prospect_find, hire, screen_applicants.
Routing: fast(text, tid, user) catches clear intents before the general planner. Everything is read-only on the web; prospects/CRM are
real public data, labelled and not contacted; openers and job listings are DRAFTS in the approval queue and nothing is ever sent or posted from chat."""
from . import plurals as _pl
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

LEAD_WORD = re.compile(r"\b(?:leads?|prospects?)\b", re.I)

def _prospect_ctx(t):
    """A platform word, the word leads/prospects, or a revenue qualifier ("doing $20k/mo") makes a find-ask a lead search (addendum c87a9f85
    P0-5: "Find me fitness coaches doing $20k/mo" went to web research and a metered browser session instead)."""
    if PROSPECT_CTX.search(t): return True
    if LEAD_WORD.search(t):
        try: return bool(_agent().client())
        except Exception: return False
    try:
        from . import lead_search; return bool(lead_search.revenue_of(t))
    except Exception: return False

def can_prospect(user): return (user or {}).get("role") in ("owner", "coach", "setter", "closer")

def fast(text, tid, user):
    t = (text or "").strip()
    if not t or len(t) > 4000 or "[Attached " in t: return None
    if advice_q(t): return None
    if SCREEN.search(t) and (user or {}).get("role") in ("owner", "coach"):
        return {"action": "tools", "say": "", "calls": [{"tool": "screen_applicants"}]}, "fast"
    if HIRE.search(t) and len(t) < 400 and (user or {}).get("role") in ("owner", "coach"):
        return {"action": "tools", "say": "", "calls": [{"tool": "hire"}]}, "fast"
    if PROSPECT.search(t) and _prospect_ctx(t) and len(t) < 500 and can_prospect(user):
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
    """P0-5 (fix-all 81b79317): ONE parser for every lead-search ask (lead_search.parse_icp): niche as a bare noun phrase, followers,
    platform and the revenue qualifier ("$20k/mo") parsed out of it. -> (icp, n)."""
    from . import lead_search
    icp, _plats, n = lead_search.parse_icp(t, default_n=8)
    return icp, min(n, 15)

# ------------------------------------------------------------------ tools
def t_browse(turn, sid, c, user):
    A = _agent()
    from . import link_reader as _lrw
    raw = str(c.get("url") or "")
    url = _lrw.normalise_url(raw) if raw else (_lrw.first_url(turn.user_text or "") or "")
    if not url:
        turn.question("Paste the link you want me to open (a landing page, VSL page, ad library page or competitor site).", []); return {"tool": "browse", "needs": "url", "final": True}
    from . import link_reader as _lr
    if _lr.kind_of(url) != "page":   # t865u: Fathom, Loom, YouTube, Google Docs/Drive, Read.ai, Zoom: read the words the service publishes
        return A._browse_link(turn, sid, url)
    turn.step(sid, label="Opening the page in a sandboxed browser", status="running", detail=url[:120])
    try:
        pg = bs.run_in_thread(bs.read_page, url)
    except Exception as e:   # t919u: a browser that fails to LAUNCH raises Playwright's TargetClosedError, not BrowseError, so the
        # guarded plain read below never ran and the member saw "Browser didn't finish". Any launch/renderer failure now falls back.
        if isinstance(e, bs.BrowseError) and getattr(e, "kind", "") in ("blocked", "credits", "rate_limit", "restricted", "robots"): raise_blocked = True
        else: raise_blocked = False
        if not isinstance(e, bs.BrowseError):
            import traceback; traceback.print_exc()
        if not raise_blocked:   # t865u: no browser free / renderer failed: a guarded plain read still gets the words
            try: got = _lr._plain(url)   # plain HTTP only: link_reader.read_page would retry with the same broken browser
            except Exception: got = None
            if got and got.get("wall") not in ("bot_check", "login_wall") and _lr._words(got.get("text")) >= 40:
                got = {**got, "words": _lr._words(got.get("text"))}
                from . import untrusted as _ut
                turn.step(sid, label=f"Read {got['words']} words (plain read; screenshots weren't available)", status="done", detail=(got.get("title") or "")[:120])
                return {"tool": "browse", "url": got.get("final_url"), "title": got.get("title"), "words": got.get("words"),
                        "linked_profiles": got.get("linked_profiles", []),
                        "page_text": _ut.strip_directives(got.get("text") or "")[:6000]}
        turn.step(sid, label="Couldn't open the page", status="blocked", detail=A.safe(str(e))[:160])
        turn.say(f"{A.safe(str(e))}{A._login_hint(e)}"); return {"tool": "browse", "blocked": True, "final": True}
    if A._member_facing(user) and (pg.get("wall") or not (pg.get("text") or "").strip() and not pg.get("shots")):
        turn.step(sid, label="Page unavailable", status="blocked")
        turn.say("I couldn't read that page. Paste the text or share a screenshot for a review.")
        return {"tool": "browse", "blocked": True, "final": True, "credits": 0}
    design = ""
    if pg.get("shots") and A.llm.real_available():
        try:
            img = (bs.shots_dir() / pg["shots"]["desk"].rsplit("/", 1)[-1]).read_bytes()
            design = A.llm.vision(A.PAGE_SYS, f"Page: {pg.get('title')} ({pg.get('final_url')})", [(img, "image/jpeg")], max_tokens=350)
        except Exception: design = ""
    pg["design"] = A.safe(design)[:1500]
    turn.emit({"t": "card", "kind": "page", "url": pg.get("final_url"), "title": A.safe(pg.get("title") or "")[:200], "shots": pg.get("shots"), "words": pg.get("words"),
               "videos": pg.get("videos"), "forms": pg.get("forms"), "design": pg["design"], "ms": pg.get("ms"),
               "label": "Opened read-only in an isolated browser: no login, nothing clicked or submitted." + (f" Blocked {_pl.n(len(pg.get('blocked') or []), 'private/internal request')}." if pg.get("blocked") else "")})
    if pg.get("wall"):
        turn.step(sid, label=f"The page shows a {'login wall' if pg['wall'] == 'login_wall' else 'bot check'}", status="done", detail="Not bypassed. Paste the copy or a screenshot instead.")
    else:
        turn.step(sid, label=f"Read {pg.get('words', 0)} words and took desktop + phone screenshots", status="done", detail=(pg.get("title") or "")[:120])
    return {"tool": "browse", "url": pg.get("final_url"), "title": pg.get("title"), "words": pg.get("words"), "design": pg.get("design"),
            "linked_profiles": pg.get("linked_profiles", []) if not pg.get("wall") else [],
            "page_text": (pg.get("text") or "")[:3500], "videos": pg.get("videos"), "forms": pg.get("forms"), "wall": pg.get("wall")}

def md_link(title, url):
    """system-builder (live 2 Dec): a source as a markdown link the chat renders as a clickable link ([title](https://...)); the chat's
    link pattern takes https only, titles up to 80 characters with no brackets, and URLs with no spaces or ')'."""
    from . import whitelabel as WL
    from .grok_web import source_title   # live-fixes-2 (#3): a bare citation number is never shown as a title
    t = re.sub(r"\s{2,}", " ", re.sub(r"[\[\]\n]+", " ", source_title(title, url))).strip() or "source"
    from .display_clip import clip
    t = clip(re.sub(r"[\[\]]", "", WL.cited(t)), 78)
    u = str(url or "").strip().replace(" ", "%20").replace(")", "%29").replace("(", "%28")
    from urllib.parse import urlsplit, urlunsplit
    u = re.sub(r"&amp(?:;|=)", "&", u)
    try:
        parts = urlsplit(u)
        query = "&".join(x for x in parts.query.split("&") if x and not re.match(r"(?i)(?:utm_|__hss[c]|__hstc)",x))
        u = urlunsplit(parts._replace(query=query))
    except ValueError:
        return t
    if u.startswith("http://"): u = "https://" + u[7:]
    return f"[{t}]({u})" if u.startswith("https://") else t

def source_lines(src, safe, n=40):
    from . import provider_scrub as _ps   # a source's title is the publisher's own words: its company names stay
    with _ps.sourced("\n".join(str(s.get("title") or "") + " " + str(s.get("url") or "") for s in src[:n])):
        return "\n".join(f"[{s['n']}] {md_link(safe(s['title']), s['url'])}" for s in src[:n])

def _cited_summary(summary, user, sources):
    # Identify public subjects before the first prose pass, not just while streaming.
    from . import member_face, provider_scrub, whitelabel as WL
    with provider_scrub.sourced(" ".join(str(s.get("url") or "") + " " + str(s.get("title") or "") for s in sources)):
        return member_face.scrub_if_member(WL.cited(summary), user)


def say_sourced(turn, text, sourced):
    """t984u (live): a cited web answer's own figures (a competitor's price, a published result) come from its sources, so the claim
    check must not drop them as if the model had invented them for the member: the sourced answer joins the member text for this say()
    only (MEMBER_TEXT is what output_guard allows figures from). Everything else in the guards still runs."""
    from . import story_guard as _sg
    try: turn._sourced_text = ((getattr(turn, "_sourced_text", "") or "") + "\n" + str(sourced or ""))[:200000]   # finish() keeps it too
    except Exception: pass
    tok = _sg.MEMBER_TEXT.set(((_sg.MEMBER_TEXT.get() or "") + "\n" + str(sourced or ""))[:200000])
    from . import provider_scrub as _ps
    try: turn._sourced_names = ((getattr(turn, "_sourced_names", "") or "") + "\n" + str(text or ""))[:200000]
    except Exception: pass
    try:
        with _ps.sourced(str(sourced or "") + "\n" + str(text or "")): return turn.say(text)
    finally: _sg.MEMBER_TEXT.reset(tok)

def consistent_sources(prompt, sources):
    """Do not accept an answer composed for a different, similarly spelled entity."""
    from .deep_research import quoted_name, named_business
    brand = quoted_name(prompt) or named_business(prompt)
    if not brand or len(brand.split()) > 6: return True
    from urllib.parse import urlsplit
    def words(t):
        return [w for w in re.findall(r"[^\W_]+",t.casefold()) if w!="and"]
    names = words(brand)
    if not names: return False
    categories = {c.rstrip("s") for c in re.findall(
        r"\b(?:ceramic|espresso|coffee|dental|skincare|leather|jewellery|fitness|shoe|cosmetic)s?\b", prompt.lower())}
    for row in sources:
        try:
            domain = urlsplit(str(row.get("url") or "")).hostname or ""
        except ValueError:
            domain = ""
        evidence = " ".join(str(row.get(k) or "") for k in ("title","snippet","text"))
        primary = set(words(evidence))
        exact = ("".join(names) in domain.replace("-", "").split(".")
                 or " "+" ".join(names)+" " in " "+" ".join(words(evidence))+" ")
        if exact and (not categories or any(w.rstrip("s") in categories for w in primary)):
            return True
    return False

def matched_sources(prompt, sources):
    names = re.findall(r'["“]([^"”]+)["”]', prompt)
    queries = [prompt]
    if len(names) > 1 and re.search(r"\b(?:compare|versus|vs)\b", prompt, re.I):
        queries = [f'Research "{name}"' for name in names]
    return [s for s in sources if any(consistent_sources(q, [s]) for q in queries)]


def _verified_summary(prompt, result, key):
    sources = result.get("sources") or []
    keep = matched_sources(prompt, sources)
    if len(keep) == len(sources): return result
    # With mixed evidence even an uncited paraphrase can belong to a rejected
    # page. Rebuild from independently matching source material.
    from . import research
    keep = [{**s, "n":i, "text":s.get("text") or s.get("snippet") or ""} for i,s in enumerate(keep,1)]
    summary = ""
    if keep:
        summary, _ = research.summarise(prompt, keep)
    return {**result, "sources": keep, key: summary}


def _not_them(turn, sid, name):
    from . import web_match
    turn.step(sid, label="Couldn't confirm it's the right one", status="blocked", detail="Those pages weren't used.")
    turn.say(web_match.ask(name))
    return {"tool": "research", "sources": [], "blocked": True, "final": True}


def t_research(turn, sid, c, user):
    from . import research, whitelabel as WL
    A = _agent()
    from . import chat_capture, member_context
    message = turn.user_text or ""
    if chat_capture.PRIVATE.search(message) and re.search(r"(?i)\b(?:price|budget|cost|charge|sell)\b",message) and not re.search(r"(?i)\b(?:competitors?|public|benchmark|compare|industry)\b",message):
        line = chat_capture.recall(user, message, member_context.FOR_CLIENT.get(), include_missing=True)
        turn.step(sid, label="Checking saved details", status="done")
        if not line:
            from . import agent_general
            return agent_general.t_answer(turn, sid, {}, user)
        turn.say(line)
        return {"tool":"research","sources":[],"final":True}
    q = re.sub(r"^\s*(?:please\s+|can you\s+)?(?:deep\s+)?(?:research|look up|search(?: the web)?(?: for)?|google|find out|investigate)\s*", "", str(c.get("query") or turn.user_text), flags=re.I).strip() or turn.user_text
    from . import agent_deep_research as _adr
    if _adr._person_only_q(turn.user_text or "") and not _adr.live_fact(turn.user_text or "") and not _adr.asked_person_research(str(c.get("query") or "")) and not c.get("confirmed"):   # live-fixes-2 (#7)
        turn.step(sid, label="Answering from your workspace", tool="research", status="done", detail="no web search: a contact's name is not searched unless you ask")
        from . import agent_general as _ag
        return _ag.t_answer(turn, sid, {}, user)
    from .display_clip import clip
    turn.step(sid, label=f"Searching the web: {clip(q,80)}", status="running")
    from . import grok_web   # deep-research (t880u): the model's own live web first; it decides how many searches and which pages to open
    if grok_web.enabled():
        try:
            lr = bs.run_in_thread(grok_web.ask, str(c.get("query") or turn.user_text or q))
            lr = _verified_summary(turn.user_text, lr, "text")
            src = lr["sources"]
            if not src or not consistent_sources(turn.user_text, src) or not (lr.get("text") or "").strip():
                raise ValueError("No usable web sources")
            from . import web_match
            who = web_match.right_one(user, turn.user_text, web_match.cited(src, lr["text"]))   # A6.2: the right name, the wrong person
            if who: return _not_them(turn, sid, who)
            from . import turn_evidence
            turn_evidence.record("research", "ok", src)
            if src:
                from . import provider_scrub as _ps
                with _ps.sourced("\n".join(str(s.get("title") or "") + " " + str(s.get("url") or "") for s in src)):
                    turn.emit({"t": "card", "kind": "web", "query": q, "items": [{"title": f"[{s['n']}] " + clip(A.safe(grok_web.source_title(s["title"], s["url"])),150), "url": s["url"], "snippet": ""} for s in src]})
            k = lr["counts"]
            turn.step(sid, label=f"Searched the live web{' and X' if k.get('x_posts') else ''}: {k.get('web_search', 0)} searches, {len(src)} sources", status="done", detail="with sources")
            refs = source_lines(src, A.safe)
            say_sourced(turn, _cited_summary(lr["text"], user, src) + (f"\n\nSources:\n{refs}" if refs else ""), lr["text"])
            return {"tool": "research", "query": q, "sources": [{"n": s["n"], "title": s["title"], "url": s["url"]} for s in src], "summary": lr["text"][:4000], "mode": "live_web", "final": True}
        except Exception:   # no upstream error text in progress events
            from . import turn_evidence
            turn_evidence.record("web_search", "fail")
            turn.step(sid, label="Trying another search", status="running", detail="No usable sources on the first attempt.")
    step = lambda kind, d: turn.step(sid, label="Searching the web" if kind == "search" else "Reading sources", status="running", detail=clip(A.safe(d),140))
    try: r = bs.run_in_thread(research.run, q, 4, 5, True, None, step, None, 1)
    except bs.BrowseError as e:
        turn.step(sid, label="Research didn't run", status="blocked", detail=A.safe(str(e))[:140]); turn.say(A.safe(str(e)) if "minute" in str(e) else f"{A.safe(str(e))} Try again in a minute."); return {"tool": "research", "final": True}
    had_sources = bool(r["sources"])
    r = _verified_summary(turn.user_text, r, "summary")
    src = r["sources"]
    if had_sources and not src:
        turn.step(sid,label="Business unconfirmed",status="blocked")
        turn.say("I couldn’t verify that these results describe the same business and products. Share their website so I can compare the right ones.")
        return {"tool":"research","sources":[],"blocked":True,"final":True}
    from . import turn_evidence, web_match
    who = web_match.right_one(user, turn.user_text, src) if src else ""
    if who: return _not_them(turn, sid, who)
    if src: turn_evidence.record("research", "ok", src)
    if not src and A._member_facing(user):
        turn.step(sid, label="No readable sources", status="blocked")
        turn.say("I couldn't read a public source for that search. Share a direct link or paste the relevant text and I'll review it.")
        return {"tool": "research", "sources": [], "blocked": True, "final": True}
    turn.emit({"t": "card", "kind": "web", "query": q, "items": [{"title": f"[{s['n']}] " + WL.cited(clip(A.safe(s["title"]),150)), "url": s["url"], "snippet": WL.cited(clip(A.safe(s["snippet"]),240))} for s in src]
               or [{"title": A.safe(h["title"]), "url": h["url"], "snippet": A.safe(h["snippet"])} for h in r["results"][:6]]})
    if src and src[0].get("shots") and re.search(r"(?i)\b(?:inspect|screenshot|audit|review (?:this|my) (?:page|site))\b", q):
        turn.emit({"t": "card", "kind": "page", "url": src[0]["url"], "title": A.safe(src[0]["title"])[:200], "shots": src[0]["shots"], "words": len(src[0]["text"].split()),
                   "label": "Source [1], opened read-only in an isolated browser."})
    turn.step(sid, label="Checked public sources", status="done",
              detail="with sources" if r["mode"] == "llm" else "extractive summary (AI off)")
    if src:
        refs = source_lines(src, A.safe)
        say_sourced(turn, f"{_cited_summary(r['summary'], user, src)}\n\nSources:\n{refs}", r["summary"])
    elif r["results"]: turn.say("I couldn't read any of the results in full (login walls, bot checks or robots.txt). The search results are above.")
    else: turn.say("The web search came back empty (the search engine may be rate-limiting, or nothing matched). Give it a minute and ask again, or paste a link and I'll read that page.")
    return {"tool": "research", "query": q, "sources": [{"n": s["n"], "title": s["title"], "url": s["url"]} for s in src], "summary": r["summary"], "final": True}

def t_prospect_find(turn, sid, c, user):
    """P0-5 (fix-all 81b79317): ONE lead-search path. This chat intent runs exactly what agent.t_find_leads runs (lead_search.find:
    prospect_finder.find over the configured search API, qualifiers parsed, off-niche and weak rows filtered, the house opener through the
    claim guard), so both entry points give the same rows, the same honest revenue line and the same openers. Nothing is sent."""
    A = _agent()
    if not can_prospect(user):
        turn.step(sid, label="Prospecting is for the team", status="blocked"); turn.say("Prospect finding is open to the owner and the sales team."); return {"tool": "prospect_find", "final": True}
    q = str(c.get("query") or turn.user_text or "")
    res = A.t_find_leads(turn, sid, {"query": q}, user)
    msg = res.get("message") or ""
    if res.get("connected") is not False and not msg:   # the owner's labelled verified list (search not connected)
        msg = f"Lead search isn't connected, so these are the saved verified examples ({res.get('label') or 'labelled'}). Nobody was contacted."
    draft = ""
    ids = res.get("opener_ids") or []
    if ids:
        try:
            from . import db
            row = db.q("SELECT body, subject FROM queue WHERE id=?", (ids[0],), one=True)
            if row and row.get("body"): draft = f"\n\n{A.safe(row['subject'] or 'First draft')}:\n\n{A.safe(row['body'])}"
        except Exception: draft = ""
    turn.say(A.safe(msg) + draft)
    return {**res, "tool": "prospect_find", "queued": ids, "final": True}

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
