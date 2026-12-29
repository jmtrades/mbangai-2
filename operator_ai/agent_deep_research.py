"""deep-research chat wiring (t877u-t880u): the web is built in, like Grok's.

- Any chat: when an answer depends on something current, named or outside the training (news, prices, a person, a brand, a site, a
  handle, "who/what is", reviews, competitors, market numbers), the turn goes to the research tool on its own (needs_web); no mode, no
  button. The research tool asks the model's own live web first (grok_web: it decides how many searches to run and which pages to open)
  and falls back to the search engine + headless reader with a follow-up hop (research.run). Sources show inline as [n] with the list.
- "research @handle / brand.com before my call", "deep dive on <brand>": the deep_research job (deep_research.run): cost shown first,
  one "yes" to start, charged once as the deep_research action, progress streamed as steps, cited brief through the course lens.
Read-only and public-only throughout; nothing is posted, sent or logged into."""
from __future__ import annotations
import re

from . import deep_research as DR

DEEP_VERB = re.compile(r"\b(?:research|deep[\s-]?dive|dig\s+into|look\s+into|investigate|background\s+(?:check\s+)?on|find\s+(?:out\s+)?everything\s+(?:about|on)|"
                       r"full\s+(?:breakdown|audit|report)\s+(?:of|on)|analy[sz]e|audit|break\s*down|scope\s+out|check\s+out|prep\s+(?:me\s+)?for\s+(?:my\s+)?(?:call|meeting))\b", re.I)
DEEP_CUE = re.compile(r"\b(?:client|prospect|brand|company|business|competitor|before\s+(?:my|the|our)\s+(?:call|meeting)|sales\s+call|discovery\s+call|deep|intensive|full)\b", re.I)
NOT_DEEP = re.compile(r"\b(?:my\s+(?:own\s+)?(?:offer|funnel|ads?|webinar|vsl|script|copy)|this\s+(?:call|transcript|recording))\b", re.I)


def wants_deep(text):
    t = EMAIL_RX.sub(" ", (text or "")).strip()
    if not t or len(t) > 1500 or "[Attached " in t: return False
    if not DEEP_VERB.search(t) or NOT_DEEP.search(t): return False
    if re.search(r"\b(?:quick|brief|conversion audit|conversion review|single page)\b",t,re.I): return False
    if DR.has_target(t):
        return bool(re.search(r"\b(?:research|investigate|look into|deep[ -]?dive|before (?:my|the) (?:call|meeting)|full (?:report|audit|breakdown))\b",t,re.I))
    name = DR.quoted_name(t) or DR.named_business(t)
    return bool(DEEP_CUE.search(t) and DR.specific_business(name))


# ---------------------------------------------------------------- automatic web in any chat
RECENT = re.compile(r"\b(?:latest|newest|recent(?:ly)?|current(?:ly)?|right\s+now|today|tonight|yesterday|this\s+(?:week|month|year)|last\s+(?:week|month|night)|"
                    r"news|(?:news|today'?s|latest|top)\s+headlines|breaking|update[sd]?\s+on|price\s+of|how\s+much\s+(?:is|does|are)|stock|share\s+price|exchange\s+rate|weather|forecast|score|"
                    r"who\s+won|release\s+date|launched|announced|20(?:2[5-9]|3\d))\b", re.I)
LOOKUP = re.compile(r"^\s*(?:please\s+|can\s+you\s+|could\s+you\s+)?(?:search|google|look\s+up|find\s+(?:me\s+)?(?:info|information|details|articles|sources|stats|statistics|data)|"
                    r"browse|check\s+(?:the\s+)?(?:web|internet|online))\b|\b(?:search\s+(?:the\s+)?(?:web|internet|online)|on\s+the\s+(?:web|internet)|online\s+for|with\s+sources)\b", re.I)
WORLD_Q = re.compile(r"^\s*(?:who|what|when|where|which|how\s+(?:many|much|big|old))\s+(?:is|are|was|were|did|does|do|has|have)\b", re.I)
MARKET = re.compile(r"\b(?:market\s+size|statistics|stats\s+on|industry\s+(?:trends|data|report)|trends?\s+in|reviews?\s+(?:of|for)|competitors?\s+(?:of|for|to)|"
                    r"alternatives\s+to|compare\s+\w+\s+(?:vs|versus|and|with)|\bvs\.?\b|versus)\b", re.I)
OWN = re.compile(r"\b(?:my|our)\s+(?:offer|funnel|ads?|webinar|vsl|script|copy|emails?|leads?|clients?|business|course|programme|students?|launch|content|pipeline|numbers)\b|"
                 r"\b(?:write|draft|build|make|create|rewrite|edit|schreib\w*|erstelle\w*|escribe\w*|crea(?:r|me|nos)?|écris\w*|crée\w*|skriv\w*|rédige\w*|anzeigen|titulares|rubriker|titres)\b", re.I)
URLISH = re.compile(r"https?://")


EMAIL_RX = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
ACT_RX = re.compile(r"^\s*(?:please\s+)?(?:send|email|e-mail|text|dm|message|reply|post|publish|launch|schedule|book|draft|write|create|make|build|set\s+up|add|update|delete|remove|cancel|follow\s+up|remind)\b", re.I)


# live-fixes-2 (#7): a person's name in an ordinary question ("What did Tom say about price?", "When is Sarah's call?", "What should I
# tell Mark Davies yesterday's quote was?") is the member's own contact, not a web topic. Those names are never web-searched unless the
# member asked for research on that person ("who is Sarah Jones", "look up Tom Hill", "research Mark Davies before my call").
_NOT_PERSON = re.compile(r"^(?:I|I'm|I've|I'd|I'll|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|January|February|March|April|May|June|July|"
                         r"August|September|October|November|December|Today|Tomorrow|Yesterday|Instagram|Facebook|Meta|Google|Youtube|YouTube|Tiktok|TikTok|"
                         r"Linkedin|LinkedIn|Twitter|Reddit|Amazon|Apple|Microsoft|Netflix|Tesla|Shopify|Stripe|Zoom|Slack|Notion|Canva|Excel|Word|"
                         r"Christmas|Easter|Black|Friday|Cyber|Q[1-4]|UK|US|USA|EU|AI|CEO|CRM|SEO|VSL|SMS|ROI|ROAS|CPL|CPM|CTR|Dubai|London|Manchester|"
                         r"England|Britain|America|Europe|Australia|Canada|Ireland|Scotland|Wales)$")
_ORG_TAIL = re.compile(r"^(?:League|Cup|City|York|Kingdom|States|Street|Inc|Ltd|Group|Media|Labs|Bank|University|College|Park|Island|Islands|Times|News|Post|Journal|Agency|Studio|Studios|Capital|Partners|Ventures|Holdings|Digital|Marketing|Fitness|Coaching|Academy|Club|Store|Shop)$")
_PERSON_AFTER = re.compile(r"^\s+(?:said|says|say|asked|asks|ask|wants?|wanted|replied|thinks?|thought|needs?|booked|called|emailed|texted|messaged|mentioned|told|is\s+(?:a\s+)?(?:good|bad|great|lead|prospect|client)|a\s+good\s+fit)\b", re.I)
_PERSON_BEFORE = re.compile(r"\b(?:tell|ask|call|email|text|message|dm|reply\s+to|(?:call|meeting|chat|session)\s+with|lead|prospect|client)\s+$", re.I)
_CAP = re.compile(r"\b[A-Z][a-z]+(?:'s)?(?:\s+[A-Z][a-z]+(?:'s)?){0,2}\b")
PERSON_RESEARCH = re.compile(r"\b(?:who\s+is|who's|who\s+was|tell\s+me\s+(?:all\s+)?about|what\s+do\s+you\s+know\s+about|look\s+up|google|search\s+(?:for|up)?|"
                             r"research|background\s+(?:check\s+)?on|dig\s+into|deep[\s-]?dive|find\s+(?:out\s+)?(?:about|everything|info|information))\b", re.I)

def person_names(text):
    """Title-case 1-3 word spans that read like a person's name (not the first word of the sentence on its own, not a brand,
    day, month, place or acronym). Camel-case brands (OpenAI, HubSpot) and words with digits never count."""
    t = text or ""; out = []
    for m in _CAP.finditer(t):
        words = [w[:-2] if w.endswith("'s") else w for w in m.group(0).split()]
        if any(_NOT_PERSON.match(w) for w in words): continue
        start = m.start() == len(t) - len(t.lstrip()) or bool(re.search(r"[.!?]\s*$", t[:m.start()]))
        if start and len(words) == 1: continue   # "What", "Should" ... a sentence opener on its own
        if start: words = words[1:]
        if not words: continue
        if len(words) >= 2 and _ORG_TAIL.match(words[-1]): continue   # "Premier League", "New York", "Acme Media"
        if len(words) == 1:   # one capitalised word is a person only in a person's context: "Tom's", "Tom said", "ask Tom", "call with Sarah"
            after, before = t[m.end():m.end() + 24], t[max(0, m.start() - 16):m.start()]
            if not (m.group(0).endswith("'s") or _PERSON_AFTER.match(after) or _PERSON_BEFORE.search(before)): continue
        out.append(" ".join(words))
    return out

def asked_person_research(text): return bool(PERSON_RESEARCH.search(text or "") or DEEP_VERB.search(text or ""))

def _person_only_q(t):
    """True when the capitalised words in a question are only person names and the member didn't ask to research that person."""
    if asked_person_research(t): return False
    names = person_names(t)
    if not names: return False
    other = [m.group(0) for m in re.finditer(r"\b[A-Z][\w&'.-]+", t) if m.start() > 0 and not any(m.group(0).rstrip("'s") in n.split() or m.group(0) in n for n in names)
             and not re.search(r"[.!?]\s*$", t[:m.start()])]
    return not [o for o in other if not _NOT_PERSON.match(o.rstrip("'s").rstrip("?.,!"))] and not re.search(r"\b(?:news|headlines|price\s+of|weather|who\s+won|stock|share\s+price)\b", t, re.I)


# t946u (Junior: "when they ask a question they should be automatically using the web if needed"): facts about a NAMED business or place
# that change over time are looked up on the live web without the member asking for a search.
LIVE_FACT = re.compile(r"\b(?:opening\s+(?:hours|times)|open(?:s|ing)?\s+(?:on|at|until|till|today|tomorrow)|what\s+time\s+does|clos(?:e|es|ing)\s+(?:on|at|time|today)|"
                       r"pricing|prices?|plans?|cost(?:s)?|fees?|phone\s+number|contact\s+details|address|reviews|ratings?|in\s+stock|availability|"
                       r"release\s+date|tickets?|delivery\s+times?|returns?\s+policy|refund\s+policy|free\s+trial)\b", re.I)


_NOT_NAME = {"i", "uk", "us", "eu", "mbang", "week", "module", "lesson", "programme", "program", "course", "day", "phase", "step", "monday", "tuesday",
             "wednesday", "thursday", "friday", "saturday", "sunday", "sundays", "saturdays", "january", "february", "march", "april", "may", "june", "july",
             "august", "september", "october", "november", "december", "ai"}


# 15 Dec round: "What is a CRM" ran live web research (and its credit quote) because "CRM" starts with a capital. A trade abbreviation is
# a term the coach explains, not a named business or person.
_TERMS = {"crm", "vsl", "seo", "sem", "roas", "roi", "kpi", "okr", "cta", "dm", "usp", "cpl", "cpa", "cpc", "cpm", "ctr", "cvr", "cac", "ltv", "clv", "aov", "arpu", "mrr", "arr",
          "sop", "ppc", "sms", "b2b", "b2c", "d2c", "dtc", "ugc", "icp", "nps", "utm", "faq", "dfy", "dwy", "diy", "saas", "va", "pr", "sdr", "bdr", "mql", "sql", "oto",
          "epc", "sla", "vip", "qa", "q&a", "p&l", "api", "url", "pdf", "tofu", "mofu", "bofu", "ig", "fb", "yt", "pov", "roi's", "b-roll", "csv", "html", "gdpr", "tos",
          "t&cs", "mvp", "poc", "rfp", "nda", "sow", "ooo", "eod", "asap", "fyi", "tbh", "idk", "ai", "llm", "dms", "kpis", "ctas", "vsls", "sops", "utms", "faqs", "crms"}


def _term(w):
    return re.sub(r"[^a-z0-9&-]+", "", re.sub(r"'s$", "", str(w or "").lower())) in _TERMS


def _named(t):
    """A capitalised name after the first word (Calendly, British Museum, Tesco Express): the question is about a real business or place."""
    words = (t or "").split()
    return any(not w.isupper() and re.match(r"^[A-Z][a-zA-Z&'.-]{1,}", w) and w.rstrip("?.,!'s").lower() not in _NOT_NAME for w in words[1:])


BUILD_ASK = re.compile(r"^\s*(?:(?:hey|ok|okay|so)[,\s]+)?(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:create|make|build|write|draft|design|set\s*up|add|generate|prepare|put\s+together)\b", re.I)


def private_review(t):
    from . import untrusted
    return bool(re.match(r"(?i)^\s*(?:please\s+)?review\s+(?:this|my|the|our)\b",t or "")
                or untrusted.had_directives(t or "") or re.search(r"(?i)\bclient note:\s*\[",t or ""))


def live_fact(t):
    if private_review(t): return False
    """A changing fact (hours, prices, plans...) about a named business or place, with nothing personal in it."""
    t = t or ""
    if BUILD_ASK.match(t): return False   # t966u: "Create an assistant that answers patient FAQs about parking, prices and cancellations" is a build, not a lookup of a named business
    if re.search(r"\b(?:say|said|tell|told|mention(?:ed)?|ask(?:ed)?|want(?:s|ed)?|e-?mail(?:ed)?|text(?:ed)?|call(?:ed)?|agreed?|offer(?:ed)?|think|thought)\b", t, re.I):
        return False   # "What did Tom say about price?": a contact conversation, never a web search (live-fixes-2 #7)
    return bool(LIVE_FACT.search(t) and _named(t) and not re.search(r"\b(?:my|our|me|i|i'm|we|us|should)\b", t, re.I))


COURSE_Q = re.compile(r"\b(?:course|lessons?|modules?|programme|program|training|curriculum|the method|sops?|playbook|mbang)\b", re.I)


# t984u: questions about this app itself ("how much is the plan", "is autopilot on right now") are never a live-web lookup (the live check
# showed a 120-credit web-research confirmation for them).
APP_SELF = re.compile(r"\b(?:how\s+much|what(?:'s|\s+is|s)|price|cost)\b[^.?!\n]{0,25}\b(?:the|my|your|this)\s+(?:plan|membership|subscription|mbang(?:\s+ai)?|app)\b|\bautopilot\b", re.I)


# QA batch 1: "how much is a top up" and "why is it so slow today" (this app) and "when do I go broad versus interest targeting for a
# barbershop" (a coaching question: "versus" with no named product) each stopped at a 120-credit web-research confirmation.
APP_SELF2 = re.compile(r"\b(?:top[\s-]?ups?|credit\s+packs?|(?:buy|get|add)\s+(?:more\s+)?credits)\b|"
                       r"\bwhy\s+(?:is|are)\s+(?:it|this|the\s+app|you|chat|things?|everything)\s+(?:so\s+|being\s+|running\s+)?(?:slow|laggy|taking\s+so\s+long)\b", re.I)
_VS_ONLY = re.compile(r"\bvs\.?(?=\s|$)|\bversus\b", re.I)
_ON_WEB = re.compile(r"\b(?:web|internet|online|google|news|reviews?|pricing|prices?|alternatives?|competitors?)\b", re.I)


def own_tool(t):
    """True when the message is about the member's OWN connected tool ("search my Notion for…", "find the launch plan in Airtable"):
    that is the tool's own read, never a live-web search (live b03ed11a: "search my Notion for pages about webinar" was quoted 120
    credits as web research). A question ABOUT the product ("Notion pricing", "search the web for Airtable alternatives") stays a web ask."""
    try:
        from . import agent_integrations as _ai
        aid = _ai.named_area(t)
        if not aid or _ON_WEB.search(t or ""): return False
        name = dict(_ai.NAMES)[aid]
        return bool(re.search(rf"\b(?:my|our)\s+(?:[\w-]+\s+){{0,2}}?(?:{name})|\b(?:in|inside|into|from)\s+(?:the\s+)?(?:{name})", t or "", re.I))
    except Exception:
        return False


def needs_web(text):
    if private_review(text): return False
    """True when the answer depends on facts outside the training: the model's built-in web runs on its own."""
    t = EMAIL_RX.sub(" ", (text or "")).strip()
    if not t or len(t) > 1200 or "[Attached " in t or URLISH.search(t): return False
    from .chat_capture import PRIVATE
    if PRIVATE.search(t) or own_tool(t): return False
    if LOOKUP.search(t): return True
    if APP_SELF.search(t) or APP_SELF2.search(t): return False
    if _VS_ONLY.search(t) and not _named(t) and not MARKET.search(_VS_ONLY.sub(" ", t)) and not RECENT.search(t): return False
    if COURSE_Q.search(t): return False  # t980u: "what does the course say about hooks in a VSL?" is answered from the member's own material, never a 120-credit web search
    if live_fact(t): return True   # t946u: opening hours, prices, plans of a named business: live web, automatically
    if _person_only_q(t): return False   # live-fixes-2 (#7): a contact's name is not a web search unless research on them was asked
    if ACT_RX.match(t): return False   # "send an email to sam@example.com…", "publish my funnel…": a task, not a lookup
    if OWN.search(t) and not re.search(r"\b(?:competitors?|market|industry|news|trends?)\b", t, re.I): return False
    personal = re.search(r"\b(?:my|our|me|i|i'm|i've|we|we're|us)\b", t, re.I) and not re.search(r"\b(?:news|headlines|price\s+of|weather|who\s+won)\b", t, re.I)
    if MARKET.search(t): return True
    if personal: return bool(DR.HANDLE_RX.search(t) or DR.DOMAIN_RX.search(t))
    asks = t.rstrip().endswith("?") or re.match(r"^\s*(?:who|what|what's|whats|when|where|which|why|how|is|are|was|were|do|does|did|can|could|has|have|tell\s+me|any)\b", t, re.I)
    if RECENT.search(t) and (asks or re.search(r"\b(?:news|headlines|price\s+of|weather|forecast|exchange\s+rate|who\s+won)\b", t, re.I)): return True
    if DR.HANDLE_RX.search(t) or DR.DOMAIN_RX.search(t): return True
    if WORLD_Q.match(t) and any(not _term(w) for w in re.findall(r"\b[A-Z][a-zA-Z&'.-]{1,}", t.split(None, 2)[-1] if len(t.split()) > 2 else "")): return True
    return False


def fast(text, tid, user):
    from . import question_gate as advice_gate
    if advice_gate.conceptual(text):
        # A bare named-entity lookup is distinct from advice about using it.
        name = re.fullmatch(r"(?i:what is)\s+([A-Z][\w&.-]*(?: [A-Z][\w&.-]*){0,3})[?!.]*", (text or "").strip())
        if not name or not _named(text) or _term(name[1]): return None
    if private_review(text): return None
    t = (text or "").strip()
    if wants_deep(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "deep_research", "target": t}]}, "fast"
    if needs_web(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "research", "query": t}]}, "fast"
    return None


# ---------------------------------------------------------------- research -> workspace memory (t1032u)
# A finished brief is saved as a few short 'deliverable' rows (member_memory caps one row at 300 chars and the prompt memory budget at
# 1,600), keyed research:<slug> (+ :<section>), so later chats, funnels, ads and VSL scripts pull the relevant part back by relevance.
# Kind 'deliverable' on purpose: it reaches prompts as EARLIER CHATS context (research the member asked for), never as a fact about the
# member's own business. Inline citations, lesson markers, links and markdown are stripped; the total stays under MEMORY_TOTAL chars.
MEMORY_LINE = "Saved to your workspace memory \u2014 I'll use this research automatically in your chats, funnels, ads, and VSLs."
MEMORY_TOTAL = 1900
MEMORY_ROW = 295
MEMORY_SOURCE = "deep_research"
MEMORY_SECTIONS = (("", r"snapshot"), ("icp", r"ideal\s+customer|icp|audience"), ("offer", r"what\s+they\s+sell|pricing$|offer"),
                   ("funnel", r"link-in-bio|funnel"), ("hooks", r"hooks|content"), ("gaps", r"monetis|monetiz|gaps"),
                   ("plan", r"scaling|action\s+plan|next\s+steps"))


def research_slug(tgt, lab=""):
    """research:<slug> key part from the researched domain, @handle or name: lower-case a-z0-9 and dashes, max 60."""
    tgt = tgt or {}
    raw = tgt.get("domain") or (tgt["handles"][0][1] if tgt.get("handles") else "") or tgt.get("name") or lab or "brand"
    slug = re.sub(r"[^a-z0-9]+", "-", str(raw).lower()).strip("-")[:60].strip("-")
    return slug or "brand"


def _mem_plain(t):
    t = re.sub(r"https?://\S+", "", str(t or ""))
    t = re.sub(r"\[(?:S?\d+|[A-Z]{1,2}\d+)\]", "", t)              # web [n] and lesson [S#] markers
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)                 # markdown links -> text
    t = re.sub(r"[*_`>#|]+", "", t)
    t = re.sub(r"^\s*[-\u2022]\s*", "", t, flags=re.M)
    t = re.sub(r"\s*\n\s*", "; ", t.strip())
    t = re.sub(r"(?:;\s*){2,}", "; ", t)
    return re.sub(r"\s+", " ", t).strip(" ;")


def _mem_trim(t, n):
    if len(t) <= n: return t
    cut = t[:n - 1].rsplit(" ", 1)[0].rstrip(" ;,.:-")
    return cut + "\u2026"


def research_memory_rows(brief, lab, slug, today=None):
    """[(key, text)] to save: one row per key section of the brief, each <= MEMORY_ROW chars, all together <= MEMORY_TOTAL."""
    import time as _t
    d = today or _t.strftime("%d %b %Y")
    name = re.sub(r"\s+", " ", str(lab or slug))[:60]
    secs = {}
    for m in re.finditer(r"^##\s+(.+?)\s*\n(.*?)(?=^##\s|\Z)", str(brief or ""), re.M | re.S):
        secs[m.group(1).strip()] = m.group(2)
    rows, total, used = [], 0, set()
    for suffix, rx in MEMORY_SECTIONS:
        head = next((h for h in secs if h not in used and re.search(rx, h, re.I)), None)
        if not head: continue
        body = _mem_plain(secs[head])
        if len(body) < 12 or re.match(r"^not public\.?$", body, re.I): continue
        used.add(head)
        label = re.sub(r"\s*\(.*?\)\s*", " ", head).replace("&", "and").strip()
        prefix = f"Research on {name} ({d}) \u2014 {label}: "
        text = _mem_trim(prefix + body, MEMORY_ROW)
        if total + len(text) > MEMORY_TOTAL: break
        rows.append((f"research:{slug}" + (f":{suffix}" if suffix else ""), text)); total += len(text)
    if not rows:   # facts-only brief (AI write-up off) or an unexpected shape: one short summary row
        body = _mem_plain(brief)
        if len(body) >= 12:
            rows.append((f"research:{slug}", _mem_trim(f"Research on {name} ({d}): {body}", MEMORY_ROW)))
    if rows and not rows[0][0].endswith(slug):   # the plain research:<slug> key always exists (the snapshot or the first section)
        rows[0] = (f"research:{slug}", rows[0][1])
    return rows


def save_research_memory(username, tgt, lab, brief, tid=None):
    """Save the brief's summary rows into member_memory (kind 'deliverable', source 'deep_research'). -> rows saved. Never raises."""
    if not username or not brief: return 0
    from . import member_memory as MM
    n = 0
    for key, text in research_memory_rows(brief, lab, research_slug(tgt, lab)):
        try:
            if MM.save(username, "deliverable", text, source=MEMORY_SOURCE, tid=tid, key=key): n += 1
        except Exception:
            continue
    return n


# ---------------------------------------------------------------- the deep research tool
def _agent():
    from . import agent
    return agent


# A re-plan or the planner sometimes hands over a stand-in instead of the business ("the client from prior context", "the business
# mentioned above"). That is never researched: the member's own message is read instead, and if it names nobody the member is asked.
_STANDIN = re.compile(r"\b(?:prior|previous|earlier|above|aforementioned|context|mentioned|conversation|same\s+(?:one|client|business)|unknown|unspecified|n/?a|tbc|placeholder)\b", re.I)

def _real_target(c, turn):
    """The text to research: the call's target when it names something the member typed (or a link/handle), else the member's own message."""
    given = str(c.get("target") or "").strip(); typed = str(getattr(turn, "user_text", "") or "").strip()
    if not given: return typed
    g = DR.parse_target(given)
    if g["domain"] or g["handles"] or g["socials"]: return given
    name = (g.get("name") or "").strip()
    if c.get("confirmed") and not _STANDIN.search(name): return given          # the member's "yes" to a research they were shown
    if name and name.lower() in typed.lower() and not _STANDIN.search(name): return given
    if not name or _STANDIN.search(name) or (typed and name.lower() not in typed.lower()):
        t = DR.parse_target(typed)
        named = DR.quoted_name(typed) or re.search(r"\b[A-Z][\w&'-]{2,}", typed[1:])   # a quoted name or a proper noun: the member named someone
        if (t["domain"] or t["handles"] or t["socials"] or (t["name"] and named)) and not _STANDIN.search(t.get("name") or ""):
            return typed
        return ""
    return given

def _wants_client(text):
    """The member asked for this business to be on their client list (not a competitor or someone to model)."""
    t = str(text or "")
    return bool(re.search(r"\b(?:add|onboard|save)\b[^.?!\n]{0,80}\bclients?\b|\bnew\s+client\b|\bas\s+(?:a|my)\s+(?:new\s+)?client\b|\b(?:my|our)\s+(?:new\s+)?client\b|\bresearch\s+(?:the\s+|my\s+|our\s+)?client\b", t, re.I)
                or (re.search(r"\b(?:add|onboard)\b", t, re.I) and not re.search(r"\bcompetitors?\b", t, re.I)))

def _keep_client(user, tgt, text, brief, srcs, failed=False):
    """Put the business on the member's client list with the dossier (or, when the research stopped, with that said plainly). -> client | None"""
    if not (tgt.get("name") and _wants_client(text)): return None
    from . import client_memory as _CM
    site = None if tgt.get("no_website") else (tgt.get("site") or None)
    cl, _created = _CM.add(user, tgt["name"], site, research=False)
    if not failed and not brief and not srcs: return _CM.mark_research_empty(user, cl["id"])
    if failed: return _CM.mark_research_failed(user, cl["id"], "The research stopped before it finished. Nothing from it was saved as fact.")
    return _CM.attach_dossier(user, cl["id"], brief, [{"title": s.get("title"), "url": s.get("url"), "kind": s.get("kind") or "web"} for s in srcs[:12]])

def t_deep_research(turn, sid, c, user):
    A = _agent()
    text = _real_target(c, turn)
    tgt = DR.parse_target(text)
    lab = DR.label(tgt)
    if not (tgt["domain"] or tgt["handles"] or tgt["socials"] or tgt["name"]):
        turn.question("Who should I research? Give me their website, an @handle or a profile link (or the brand name).", [])
        return {"tool": "deep_research", "needs": "target", "final": True}
    est = DR.estimate()
    if not c.get("confirmed"):
        cost = f"{est['credits']:,} credits" if est.get("credits") else "a few credits"
        say = (f"I'll research {lab} across the open web: their site, offer and pricing, funnel and lead magnets, tech stack, Instagram, TikTok, "
               f"YouTube, X, LinkedIn and Facebook, Meta's ad library, podcasts, press, reviews, Reddit, company records and competitors. Then I'll turn "
               f"it into a brief with its sources, a diagnosis, gaps, angles and call questions. It takes {est['secs']} and costs {cost}. "
               "Public information only: no logins, nothing sent. Only pages that match this business by name or website are used. Start?")
        turn.emit({"t": "offer_build", "calls": [{"tool": "deep_research", "target": text, "confirmed": True}], "say": f"Researching {lab} now.", "ask": say})
        turn.question(say, ["Yes, start the research", "No thanks"])
        return {"tool": "deep_research", "needs": "confirm", "credits": est.get("credits"), "final": True}
    from . import usage, grok_web, browser_service as bs
    live = None
    if grok_web.enabled():
        live = lambda q: grok_web.ask(q, max_tokens=1800)
    def step(label, detail=""):
        turn.step(sid, label=label, status="running", detail=A.safe(str(detail))[:180])
    turn.step(sid, label=f"Deep research: {lab}", status="running", detail="public sources only")
    try:
        with usage.billed(DR.ACTION, detail=f"Deep research: {lab}"[:120]):
            r = bs.run_in_thread(DR.run, text, step, None, None, None, live)
            if A._member_facing(user) and not DR.relevant_sources(r["sources"], r.get("target") or tgt):
                from . import fallback
                fallback.void_charge()
                r = {**r, "sources": []}
    except usage.OutOfCredits:
        turn.step(sid, label="Not enough credits", status="blocked")
        turn.say(f"That research costs {est.get('credits')} credits and you don't have enough left. Top up and ask again; nothing was charged.")
        return {"tool": "deep_research", "blocked": "credits", "final": True}
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("deep research stopped: %s", type(e).__name__)
        turn.step(sid, label="Research stopped", status="blocked", detail="Nothing was charged")
        kept = None
        try: kept = _keep_client(user, tgt, text, "", [], failed=True)
        except Exception: kept = None
        turn.say((f"I've added {kept['name']} to your clients. " if kept else "")
                 + f"The research on {lab} stopped before it finished, so nothing was charged and nothing was saved as fact. "
                 + (f"Say \"research {kept['name']}\" to run it again, or give me their website or a profile link to start from." if kept
                    else "Ask again to rerun it, or give me their website or a profile link to start from."))
        # handled: the member has been told what happened and what to do, so nothing re-plans this paid research with a made-up target
        return {"tool": "deep_research", "error": True, "handled": True, "final": True}
    srcs = DR.relevant_sources(r["sources"], r.get("target") or tgt)   # belt and braces: nothing off-target reaches the member or the client record
    from . import turn_evidence
    turn_evidence.record("deep_research", "ok" if srcs else "empty", srcs)
    from . import whitelabel as WL, agent_web as AW, attribution as AT
    turn.emit({"t": "card", "kind": "web", "query": f"Research: {lab}", "items": [{"title": f"[{s['n']}] " + WL.cited(A.safe(s["title"])[:150]), "url": s["url"], "snippet": WL.cited(A.safe(s.get("snippet") or "")[:200])} for s in srcs[:40]]})
    k = r["counts"]
    if not srcs and A._member_facing(user):
        turn.step(sid, label="No matching public sources", status="done")
        try: kept = _keep_client(user, tgt, text, "", [])
        except Exception:
            import logging
            logging.getLogger(__name__).warning("deep research: empty search status not saved")
            kept = None
        turn.say("No public page matched this business by name or website. Nothing was charged. "
                 + (f"{kept['name']} is on your Clients page. " if kept else "")
                 + "Share a direct website or profile link so I can check the right business.")
        return {"tool": "deep_research", "sources": 0, "final": True}
    turn.step(sid, label=f"Brief ready: {k['sources']} sources, {len(r['profiles'])} social profiles", status="done",
              detail=f"{r['secs']}s · " + ("live web + page reads" if k.get("live") else "search engine + page reads"))
    refs = AW.source_lines(srcs, A.safe)
    les = "\n".join(f"[{e['ref']}] {A.safe(e.get('title') or '')[:100]}" for e in r["lessons"][:8])
    extra = f"\n\nMeta Ad Library (open to see their live ads): {AW.md_link('Meta Ad Library', r['facts'].get('ad_library_link'))}" if r["facts"].get("ad_library_link") else ""
    used = f"\n\nTraining used:\n{les}" if les and not AT.hide_lessons(user) else ""   # t963u: members never see which lessons the brief drew on
    saved = 0
    try:   # t1032u: the brief goes into the member's workspace memory; a memory fault never costs the member the brief they paid for
        uname = (user or {}).get("username") if isinstance(user, dict) else None
        if not uname and isinstance(getattr(turn, "user", None), dict): uname = turn.user.get("username")
        saved = save_research_memory(uname, tgt, lab, WL.cited(A.safe(r["brief"])), getattr(turn, "tid", None))
    except Exception:
        saved = 0
    mem = f"\n\n{MEMORY_LINE}" if saved else ""
    from . import member_face as _mf
    brief_out = _mf.scrub_if_member(WL.cited(A.safe(r["brief"])), user)
    kept = None
    try: kept = _keep_client(user, tgt, text, brief_out, srcs)
    except Exception:
        import logging; logging.getLogger(__name__).warning("deep research: the client record was not saved")
    if kept:
        try: turn.emit({"t": "card", "kind": "clients", "mode": "profile", "client": {k: kept.get(k) for k in ("id", "name", "website", "status", "research_status", "profile", "sources", "history", "updated")}})
        except Exception: pass
    added = f"\n\n{kept['name']} is on your Clients page with this research." if kept else ""
    src_block = f"\n\nSources:\n{refs}" if srcs else "\n\nNo public page matched this business by name or website, so there are no sources to list. Nothing was guessed."
    turn.say(f"{brief_out}{extra}{src_block}" + used + added + mem)
    return {"tool": "deep_research", "target": lab, "sources": len(srcs), "mode": r["mode"], "client": (kept or {}).get("id"), "final": True}


TOOL_DOC = ("- deep_research: a full cited research brief on a client/prospect/brand/competitor (site, offer, pricing, funnel, tech, all socials, ads, "
            "podcasts, press, reviews, Reddit, registry, competitors) through the course lens; cost shown first. args: target\n")


def register():
    A = _agent()
    A.TOOLS["deep_research"] = t_deep_research
    A.LABELS["deep_research"] = "Deep research"
    try: A.NET_TOOLS.add("deep_research")
    except Exception: pass


try: register()
except Exception: pass
