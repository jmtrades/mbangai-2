"""Growth team (roles-v1): shared helpers for the role agents.

Every role turns a plain request into REAL artifacts: a saved deliverable (markdown, sources), files on disk, practice ad-account
objects, or approval cards. Nothing here sends, posts or spends: outward/money steps go through actions.propose / db.enqueue only.
Member-side (client workspaces) output never names the course authors; owner-side output keeps lesson citations."""
from __future__ import annotations
from .. import member_context   # P9 #13: the one member-context contract
import json, re, time
from .. import db, llm, tenancy

NAMES = re.compile(r"\bM[\s-]?Bang(?:'s)?\b|\bHaynes\b|\bFladlien\b|\bDevin\b", re.I)
# invented social proof / result promises the model likes to add ("47 busy mums", "lose 10kg in 2 weeks")
INVENTED_STAT = re.compile(r"\b\d[\d,]*\+?\s+(?:(?:busy|happy|real|other|local|working|new)\s+)?(?:mums|moms|mothers|dads|parents|clients|students|members|people|women|men|customers|coaches|businesses|owners|families)\b", re.I)
RESULT_CLAIM = re.compile(r"\b(?:lose|drop|shed|make|earn|add|double|triple)\s+(?:up to\s+)?[£$]?\d[\d,.]*\s*(?:kg|kgs|lbs?|pounds|stone|dress sizes?|k|%|x)?\s*(?:in|within)\s+\d+\s*(?:days?|weeks?|months?)\b", re.I)
CLAIMS = re.compile(r"\b(?:guaranteed?|make \$?\d[\d,]*k?\s*(?:/|per|a)\s*(?:month|week|day)|\d+x your (?:income|revenue)|get rich|risk[- ]free income)\b", re.I)
FAKE_PROOF = re.compile(r"[\"\u201c][^\"\u201d]{10,200}[\"\u201d]\s*[-\u2014]\s*[A-Z][a-z]+ [A-Z]\.?", re.M)
DISCLOSURE = "_Drafted by MBang AI from your profile and what you asked for. Review before you use it; nothing has been sent or published._"
MEMBER_DISCLOSURE = "_Drafted by AI from your profile and the built-in growth method. Review before you use it; nothing has been sent or published._"   # fix4: members never see 'course'
PROGRAMME_DISCLOSURE = "_Drafted by MBang AI from your profile and what you asked for. Review before you use it; nothing has been sent or published._"
def disclosure():
    if not member(): return DISCLOSURE
    return PROGRAMME_DISCLOSURE if tenancy.is_programme() else MEMBER_DISCLOSURE
DEMO = "PRACTICE / DEMO DATA"

def member(): return tenancy.is_client()

def profile(username):
    try:
        return member_context.profile(username) or {}
    except Exception: return {}

_OFFER_RX = re.compile(r"\b(?:for|about|promote|selling)\s+(?:my|our|the|a|an)\s+([a-z0-9][\w' -]{2,50}?\b(?:coaching|programme|program|course|offer|membership|agency|service|business|clinic|studio|app|product))\b", re.I)
_AUD_RX = re.compile(r"\b(?:for|to|targeting|aimed at)\s+(?!(?:my|our|get|the|a|an|your)\b)((?:busy |new |working |single |local |small |online |first[- ]time )?[a-z][\w' -]{2,30}?(?:mums|moms|dads|parents|women|men|owners|founders|coaches|closers|setters|sales reps|consultants|teachers|therapists|trainers|dentists|realtors|estate agents|freelancers|marketers|nurses|professionals|executives|students|retirees|agencies|businesses|clinics|trades(?:people|men)?|landlords|investors|creators))\b", re.I)

_STOP = r"(?=\s*(?:[.;\n]|,\s*(?:price|promise|audience|niche|for|to|at|and|which|that|it)\b|\s+(?:for|to|at|aimed|targeting|priced|costing|which|that)\b|$))"
_OFFER_LABEL = re.compile(r"\b(?:my |our |the )?offer(?: name)?\s*(?:is|:|=|-|called)\s*[\"'“‘]?(?:a |an |the |my |our )?([^\"'”’\n.;,]{3,70}?)[\"'”’]?" + _STOP, re.I)
_OFFER_QUOTED = re.compile(r"\b(?:offer|programme|program|course|product|service)\s*[\"“]([^\"”]{3,60})[\"”]|[\"“]([^\"”]{3,60})[\"”]\s*(?:programme|program|course|offer|membership)", re.I)
_OFFER_SELL = re.compile(r"\b(?:i|we)\s+(?:sell|offer|run|launch(?:ed)?|am launching|are launching)\s+(?:a |an |the |my |our )?([a-z0-9][\w' &/-]{2,60}?)" + _STOP, re.I)
_AUD_LABEL = re.compile(r"\b(?:audience|niche|avatar|ideal client|target(?: market)?)\s*(?:is|:|=|-)\s*([^\n.;]{3,60}?)" + r"(?=\s*(?:[.;\n]|,\s*(?:price|promise|offer)\b|$))", re.I)
_PRICE_RX = re.compile(r"(?:price(?:d)?(?: is| at|:)?\s*|costs?\s*|at\s+)?([£$€]\s?\d[\d,]*(?:\.\d{1,2})?(?:k\b)?(?:\s*(?:/|per|a)\s*(?:month|mo|week|year))?)", re.I)   # t936u: '$2k' is $2k, not $2
_PROMISE_RX = re.compile(r"\b(?:promise|outcome|result|goal)\s*(?:is|:|=|-)\s*([^\n.;]{4,90}?)(?=\s*(?:[.;\n]|,\s*(?:price|audience|offer)\b|$))|\bhelps?\s+(?:them|people|clients|[a-z' -]{3,40}?)\s+(?:to\s+)?((?:get|lose|book|sign|land|grow|build|fill|hit|make|win)\b[^\n.;,]{3,70})", re.I)

def from_request(request):
    """Offer / audience / price / promise named in the request itself. perfect-v1: also reads briefs written as
    'offer is X' / 'Offer: X' / 'I sell X' / a quoted name, 'audience: Y', '£497', 'promise: Z'."""
    t = str(request or "")
    o = _OFFER_LABEL.search(t) or _OFFER_QUOTED.search(t) or _OFFER_RX.search(t) or _OFFER_SELL.search(t)
    offer = next((g for g in (o.groups() if o else ()) if g), None)
    offer = re.sub(r"\s+", " ", offer).strip(" -:,'\"") if offer else None
    if offer and len(offer) < 3: offer = None
    al = _AUD_LABEL.search(t); a = None
    if al: a = al.group(1).strip()
    else:
        for m in _AUD_RX.finditer(t):
            if not offer or m.group(1).lower() not in offer.lower(): a = m.group(1).strip(); break
    if not a:
        target = re.search(r"(?i)\b(?:for|targeting|aimed at|to)\s+(?:a |an |the )?((?:[a-z0-9-]+ ){0,4}(?:dentists?|dental clinics?|clinics?|owners?|founders?|coaches?|teams?|studios?|agencies|b2b|b2c))\b", t)
        if target: a = target[1]
    pr = next((m for m in _PRICE_RX.finditer(t)   # a '£30/day' ad budget is not the offer price
               if not re.match(r"\s*(?:/\s*d(?:ay)?|per\s+day|a\s+day|daily)\b", t[m.end():], re.I) and not re.search(r"budget\D{0,12}$", t[:m.start()], re.I)), None); pm = _PROMISE_RX.search(t)
    promise = next((g for g in (pm.groups() if pm else ()) if g), None)
    return {"offer": offer, "audience": a, "price": pr.group(1).replace(" ", "").rstrip(",.") if pr else None, "promise": promise.strip() if promise else None}

_COUNT_RX = re.compile(r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)\s+(?:[\w-]+\s+){0,3}?(hooks?|ads?|emails?|openers?|ideas?|headlines?|angles?|variations?|scripts?|dms?|subject lines?)\b", re.I)
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
def count(request, noun, default, lo=1, hi=30):
    """perfect-v1: how many the member asked for ('10 hooks', 'three ads', 'a 7-email sequence'); default when not stated."""
    t = str(request or "")
    m = re.search(r"\b(\d{1,2})[- ](?:day |part |step )?" + noun + r"s?\b", t, re.I)   # '7-email sequence'
    if m: return max(lo, min(hi, int(m.group(1))))
    for m in _COUNT_RX.finditer(t):
        if m.group(2).lower().rstrip("s").startswith(noun.rstrip("s")[:4]):
            v = m.group(1).lower(); n = int(v) if v.isdigit() else _WORDS.get(v, default)
            return max(lo, min(hi, n))
    return default

DEFAULT_OFFER = "your offer"
DEFAULT_PROMISE = "the outcome you want to work towards"


def industry(request):
    """A named business in the current brief applies to every part of a build."""
    match = re.search(r"(?i)\b(?:for|run|own|operate|we are|i['’]m|niche:|business:)\s+(?:(?:a|an|the|my|our)\s+)?"
                      r"((?!(?:a|an|the|my|our)\b)(?:[\w&-]+\s+){1,4}(?:clinic|practice|agency|studio|firm|salon|gym|shop|restaurant|company|school)s?)\b", request or "")
    if not match: return ""
    # A business can also specify its customers ("a studio for new mums").
    target = from_request(request)["audience"]
    return target if target and target.lower() not in match[1].lower() else match[1]


def explicit_brief(request):
    """A separate product brief is self contained. Never blend two clients' offers."""
    t = str(request or "")
    r = from_request(t)
    r["audience"] = industry(t) or r["audience"]
    if not r["audience"]:
        # A brief may use an industry as an adjective, without an "Audience:" field.
        topic = re.search(r"(?i)\b(?:for|targeting|aimed at)\s+(?:(?:a|an|the|my|our)\s+)?"
                          r"((?:[\w&-]+\s+){0,4}[\w&-]+?)(?=\s+(?:at|priced|selling|who|offering)\b|[.,:;!\n]|$)", t)
        if topic and not re.match(r"(?i)^(?:me|us|it|this|them|my client|the client|client|my business|business|brand)\b",topic[1]):
            r["audience"] = topic[1]
        elif (segment := re.search(r"\bB2[BC]\b", t, re.I)):
            r["audience"] = segment[0]
    if r["offer"] or r["audience"] or (r["price"] and re.search(r"(?i)\b(?:script|copy|ad|offer|review|rewrite)\b", t)):
        return {k:v for k,v in r.items() if v}
    return {}


def facts(username, request=""):
    """Profile facts, with what the member states in THIS request winning (they asked for that offer/audience this time)."""
    p = profile(username); r = from_request(request)
    try:   # fix3/t210u: fall back to the member's Get started answers (current tenant) before generic defaults
        from .. import settings as _st, member_context; b = {} if member_context.FOR_CLIENT.get() else _st.get("business", {}) or {}
        p = {**{k: v for k, v in {"offer": b.get("offer"), "niche": b.get("icp"), "avatar": b.get("icp"), "price": b.get("price"), "outcome": b.get("goal")}.items() if v}, **{k: v for k, v in p.items() if v}}
    except Exception: pass
    try:   # t214 round 4: what the member told us in chat ("I sell X for £349", "my ideal client is Y") is in member memory; use it before generic defaults
        mf = memory_facts(username); p = {**{k: v for k, v in mf.items() if v}, **{k: v for k, v in p.items() if v}}
    except Exception: pass
    from .. import member_context
    sector = industry(member_context.current_message()) or industry(request)
    if sector:
        p = {}
        r["audience"] = sector
    elif member_context.FOR_CLIENT.get() and (brief := explicit_brief(request)):
        p = {}
        r.update(brief)
    niche = r["audience"] or __import__("operator_ai.business_fit", fromlist=["x"]).audience(p, default="business owners")
    return {"offer": str(r["offer"] or p.get("offer") or p.get("offer_name") or DEFAULT_OFFER), "niche": str(niche),
            "avatar": str(r["audience"] or p.get("avatar") or p.get("niche") or "your ideal client"), "price": str(r["price"] or p.get("price") or ""),
            "promise": str(r["promise"] or p.get("promise") or p.get("outcome") or DEFAULT_PROMISE),
            "website": str(p.get("website") or ""), "business": str(p.get("business_name") or p.get("business") or _biz_name())}

_MF_BIZ = re.compile(r"\b(?:my|our) (?:business|company|brand) is (?:called )?(.{3,80}?)(?:\s+(?:in|based in|from) [A-Z][\w ]{2,30})?\s*$", re.I)
_MF_OFFER = re.compile(r"\b(?:I|we) (?:sell|offer|run|coach|provide)\s+(?:an?\s+|the\s+)?(.{8,200}?)(?:\s+for\s+([£$€]\s?\d[\d,.]*k?))?\s*$", re.I)
_MF_ICP = re.compile(r"\b(?:my|our) (?:ideal client|ideal customer|target (?:client|customer|audience|market)|audience|niche) (?:is|are)\s+(.{6,200})$", re.I)
_MF_PRICE = re.compile(r"(?:£|\$|€)\s?\d[\d,.]*k?")

def memory_facts(username):
    """Offer / price / ICP / business name parsed from the member's saved chat facts (member_memory). Newest first, so a correction wins."""
    from .. import member_memory
    from ..client_memory import active_facts
    scoped = active_facts(username)
    if scoped is not None:
        return scoped
    out = {}
    for x in member_memory.list_(username, kinds=["fact"], limit=60):
        t = str(x.get("text") or "").strip().rstrip(".")
        if not out.get("business_name") and (m := _MF_BIZ.search(t)): out["business_name"] = m.group(1).strip()
        if not out.get("offer") and (m := _MF_OFFER.search(t)):
            out["offer"] = m.group(1).strip()
            if m.group(2) and not out.get("price"): out["price"] = m.group(2).replace(" ", "")
        if not out.get("niche") and (m := _MF_ICP.search(t)): out["niche"] = out["avatar"] = m.group(1).strip()
        if not out.get("price") and re.search(r"\b(?:price|charge|costs?|for)\b", t, re.I) and (m := _MF_PRICE.search(t)): out["price"] = m.group(0).replace(" ", "")
    return out

def _biz_name():
    from .. import member_context
    if member_context.FOR_CLIENT.get(): return ""
    try:
        from .. import settings as _st; return str((_st.get("business", {}) or {}).get("name") or "")
    except Exception: return ""

def memory_lines(username, n=6):
    """Per-member memory (agent_memory) when it exists, so ideas and copy use what the member told us before."""
    from ..client_memory import active_facts
    scoped = active_facts(username)
    if scoped is not None:
        return list(scoped.values())[:n]
    try:
        from .. import agent_memory
        for fn in ("recall", "facts", "items", "list_facts"):
            f = getattr(agent_memory, fn, None)
            if f:
                try: xs = f(username)
                except TypeError: continue
                out = [str(x.get("text") if isinstance(x, dict) else x)[:160] for x in (xs or [])][:n]
                if out: return out
    except Exception: pass
    return []

def _usable_passage(text):
    from .. import voice_style
    return not voice_style.profanity(text) and not re.search(
        r"\b(?:yo[, ]+yo|what['’]?s good|how['’]?s it going|just kidding|no homo|bro(?=[,!])|playing with y['’]?all)\b",
        text, re.I)


def ground(request, queries, k=6):
    """Retrieval over the course transcripts + SOPs (read-only index). Returns evidence dicts (ref, title, quote, file, lines)."""
    try:
        from .. import tools
        res = tools.search([request[:300]] + list(queries), k=k, per_doc=2)
        from .. import guardrails
        res, _ = guardrails.screen_results(res)
        res = [r for r in res if getattr(r["chunk"], "quality", "") != "garbled"
               and _usable_passage(r["chunk"].text)]
        return tools.evidence_from(res, query=[request[:300]] + list(queries))
    except Exception: return []

def evidence_md(ev, n=4):
    if not ev: return ""
    if member(): return ""   # members get no source footer: the old "Built on the growth method (...)" line listed lesson titles
    return f"\n\n**Sources (owner view)**\n{len(ev)} references checked."


import contextvars
_ALLOW = contextvars.ContextVar("scrub_allowed_numbers", default=frozenset())


def allowed_numbers(username, request=""):
    """t980u: the numbers the member typed or saved themselves ("20 more members", "150 members") are THEIR numbers, never an invented stat."""
    texts = [str(request or "")]
    try:
        from .. import member_context as _mc
        texts += [str(v) for v in (_mc.profile(username) or {}).values() if isinstance(v, (str, int, float))]
    except Exception: pass
    return frozenset(n.replace(",", "") for t in texts for n in re.findall(r"\d[\d,]*", t))


def scrub_for(username, request, t):
    """scrub(), keeping the member's own numbers."""
    tok = _ALLOW.set(allowed_numbers(username, request))
    try: return scrub(t)
    finally: _ALLOW.reset(tok)


def _stat_sub(m):
    n = re.match(r"\d[\d,]*", m.group(0))
    return m.group(0) if n and n.group(0).replace(",", "") in _ALLOW.get() else "[PROOF: your real number]"


def tainted(t):
    """True when the text carries an income, guarantee or promised-result claim (a generated idea or hook built on one is not used)."""
    t = str(t or ""); return bool(CLAIMS.search(t) or RESULT_CLAIM.search(t))


def scrub(t):
    """v6 P0-4: a claim is rewritten out of its sentence; the reader never sees a "[claim removed: ...]" token or a hole."""
    from .. import claim_clean, source_net
    t = str(t or "")
    if member(): t = NAMES.sub("the team", source_net.no_credit(t, course=False))   # the credit goes as a whole; a name on its own never becomes a source word
    t = claim_clean.drop(claim_clean.strip(t), CLAIMS)
    t = FAKE_PROOF.sub("[testimonial placeholder: use a real, consented quote]", t)
    t = claim_clean.drop(t, RESULT_CLAIM)
    return INVENTED_STAT.sub(_stat_sub, t)

def ai_json(system, prompt, max_tokens=1400):
    """One JSON-mode call; None when AI is off/over budget so callers fall back to the rules template (the stub in staging)."""
    if not (llm.available() or llm._proxied()): return None
    for room in (max_tokens, more_room(max_tokens)):
        try:
            out, _ = llm.chat(system, prompt, json_mode=True, max_tokens=room, temperature=0.4)
            if isinstance(out, str): out = json.loads(out)
            return out if isinstance(out, dict) else None
        except Exception as e:
            # 15 Dec evening, item 5: a long piece (a VSL script, a content plan) ran out of room, so its JSON came back cut off and the
            # member got "That didn't finish". A cut-off answer is asked once more with more room; any other failure is not retried.
            if room != max_tokens or not cut_off(e, room): return None
    return None

ROOM_MAX = 4000
def more_room(max_tokens): return min(ROOM_MAX, int(max_tokens * 1.6) + 1)

def cut_off(e, max_tokens):
    """True when this error is a JSON answer that stopped at the token cap (about 4 characters a token): long, and never closed."""
    raw = getattr(e, "raw", None)
    if not isinstance(raw, str) or max_tokens >= ROOM_MAX: return False
    t = raw.strip()
    return len(t) >= 0.6 * 4 * max(1, int(max_tokens)) and not t.endswith("}")

FALLBACK_NOTE = ("> **Template fallback (AI unavailable).** The AI couldn't write this one just now, so it was assembled from the template material "
                 "with your business details. Press **Customise with AI** (or ask again) to get a version written for you.\n\n")

def method_context(request, ev, n=6):
    """Only paraphrased method guidance reaches the writer, in every workspace."""
    from .. import member_method as MM
    try:
        notes = [s for s in MM.notes(request) if _usable_passage(s)]
        return notes, (MM.PROMPT + MM.fmt(notes)) if notes else ""
    except Exception:
        return [], ""


ART_SYS = ("You are the member's growth operator. Build the requested working asset for THIS business, in plain British English, as markdown "
           "(headings, tables or lists where they help). Make every line specific to the business, audience and offer given; no generic filler, no "
           "placeholders like 'Hook from bank #1' - write the actual hooks, lines, steps or numbers. Apply the method guidance in your own words. "
           "Never invent testimonials, results, income figures, client counts or guarantees; mark where real proof goes as [PROOF: ...] and where an "
           "assumption is used say it is an assumption. Anything that would be sent, posted or would spend money is a draft that waits for approval. "
           "SCOPE: write only about THEIR offer and THEIR buyer. MEMBER MEMORY and profile history (other industries, past jobs, past clients, hobbies) are background: "
           "never turn them into analogies, comparisons or proof (no 'like a dentist does with check-ups') and never mention them at all (other industries, other customer types, past clients); no forced metaphors. Plain, literal language."
           " Never write that the member works with, has helped or has audited other businesses, or that they started where the reader is (no 'gym owners we work with went from X to Y', no 'an audit I did on similar gyms', no 'that's where we started'): leave a [real client result] slot only where proof is truly needed. "
           "Never mention any course, programme author or person by name. Keep every price in the currency the member wrote it in "
           "($2k stays $2,000; never convert it to pounds or another currency). Reply as JSON {\"markdown\": str}.")

def keep_currency(md, request):
    """t936u: the lead wrote '$2k', the script said '£2,000'. When the request names prices in one currency only and that isn't pounds,
    amounts the model wrote in pounds go back to the member's own symbol. A request with no price, or with pounds in it, is left alone."""
    syms = set(re.findall(r"[£$€](?=\s?\d)", str(request or "")))
    if len(syms) != 1 or "£" in syms: return md
    return re.sub(r"£(?=\s?\d)", syms.pop(), md)

def ai_artifact(title, spec, f, request, ev=None, data_md="", max_tokens=1800):
    """fix3/t211: AI-written role artifact grounded in the method + the member's business. Returns markdown or None (caller then uses the
    labelled template fallback)."""
    ns, ctx = method_context(request + " " + title, ev)
    biz = "; ".join(f"{k}={v}" for k, v in (("business", f.get("business")), ("offer", f.get("offer")), ("audience", f.get("niche")),
                                              ("promise", f.get("promise")), ("price", f.get("price")), ("website", f.get("website"))) if v)
    from .. import offer_scope
    mem = memory_lines(f.get("_username") or "") if f.get("_username") else []
    if offer_scope.specific(request):
        mem = [line for line in mem if offer_scope.matches_topic(request, line)]
    out = ai_json(ART_SYS, f"ASSET: {title}. {spec}\nBUSINESS: {biz}\nMEMBER MEMORY: {'; '.join(mem) or '-'}\nREQUEST: {str(request)[:800]}\n"
                           + (f"REAL DATA TO USE AS-IS (don't change these values):\n{data_md[:2500]}\n" if data_md else "") + ctx, max_tokens=max_tokens)
    md = (out or {}).get("markdown")
    if not isinstance(md, str) or len(md.strip()) < 200: return None
    md = keep_currency(md, request)
    if member() and NAMES.search(md): return None
    if ns:
        from .. import member_method as MM
        if MM.copied(md, ns): return None
    try:   # addendum 1 (t985u) item 1: the same backstop as the copywriter: no invented history, no other industry, no internal words
        from .. import gen_guard
        kn = gen_guard.known_text(request, {k: v for k, v in f.items() if not str(k).startswith("_")}, mem, data_md,
                                  profile(f["_username"]) if f.get("_username") else {})
        md = gen_guard.clean(md, kn, campaign=bool(data_md)) or md
    except Exception: pass
    return md.strip()

def save(user, skill, title, request, md, ev=None, meta=None, demo=False):
    from .. import mbang
    from .. import guardrails, claim_check, export_clean, member_facts
    md = export_clean.without_evidence(md, ev)
    # Resolve first-person stories before the generic claim check drops the sentence.
    if skill in member_facts.COPY_SKILLS:
        md = member_facts.first_person(md, user["username"], request)
    md, _ = guardrails.redact_deceptive(md)
    md, _ = claim_check.check(md, profile=profile(user["username"]), member_text=mbang._member_words(request), mode="prospect")
    md = export_clean.dedupe_headings(scrub_for(user["username"], request, md)).rstrip() + "\n\n" + disclosure()
    did = mbang.save(user["username"], skill, title, request, md, ev or [], {"role": skill, **(meta or {})}, None, demo)
    if not did or did < 0: return did
    try: db.audit(user["username"], "role_artifact", f"deliverable:{did}", f"{skill}: {title[:120]}")
    except Exception: pass
    return did

INLINE_MAX = 1800
def _saved_missing(did, body=""):
    """fix-all P0-4: the deliverable's own completeness (meta.missing, computed once when it was saved); None when it was never computed
    (or the saved copy isn't this text)."""
    try:
        from .. import mbang
        d = mbang.deliverable(did) or {}
        first = next((l.strip() for l in str(body or "").split("\n") if l.strip()), "")[:80]
        if first and first not in str(d.get("markdown") or ""): return None
        m = d.get("meta") or {}
        if isinstance(m, str): m = json.loads(m)
        return list(m["missing"] or []) if isinstance(m, dict) and "missing" in m else None
    except Exception: return None

def _trim(body, limit):
    cut, n = [], 0
    for line in body.split("\n"):
        if n + len(line) > limit * 0.7 and cut: break
        cut.append(line); n += len(line) + 1
    return "\n".join(cut).rstrip()

def inline(md, did, label, limit=INLINE_MAX, miss=None):
    """fix4: short deliverables are SHOWN in the chat (hooks, a few lines of copy), with the saved link; long ones show the opening part.
    The saved title line, the provenance footer and the AI disclosure stay on the saved copy only.
    fix-all P0-4: completeness comes from the saved deliverable (meta.missing), never from this preview; a trimmed preview is not a cut
    ("Preview: open the full deliverable for all N parts"), and at most one cut-short notice is shown, naming exactly what is missing."""
    body = str(md or "")
    body = re.sub(r"\A\s*#\s[^\n]*\n+", "", body)                                   # the '# Hook bank: ...' title line
    body = re.sub(r"\n+\*\*(?:Built on|Sources)[^\n]*(?:\n- [^\n]*)*", "", body)      # provenance block
    body = re.sub(r"\n*_Drafted by AI[^\n]*_\s*$", "", body).strip()
    body = re.sub(r"\A\s*_[^\n]*\bbuilt by\b[^\n]*_\s*\n+", "", body)                # the '_Copywriting · built by ..._' byline
    body = re.sub(r"\n+-{3,}\s*\n+_AI-generated[^\n]*_?\s*$", "", body).strip()
    body = re.sub(r"\A>\s*\*\*Template fallback[^\n]*(?:\n>[^\n]*)*\n*", "", body).strip()
    if not did or (isinstance(did, int) and did < 0): return body
    link = f"[Open the saved {label}](#/deliverables?id={did})"
    from .. import completeness as _cm   # A15: no empty sections; a cut-short deliverable says so instead of "the full ... is saved"
    if miss is None: miss = _saved_missing(did, body)
    if miss is None:   # never computed (an older deliverable): computed once here, on the full text, before any trim
        body, miss = _cm.honest(_cm.strip_marks(body))
    else:
        body, _ = _cm.tidy(_cm.hygiene(body))
        if miss: body, _ = _cm.tidy(_cm._SAVED.sub("", body).rstrip())
    body = _cm.strip_marks(body).strip()
    notice = _cm.note(miss) if miss else ""
    if not body: return (notice + "\n\n" + link) if notice else link
    if len(body) <= limit: return body + ("\n\n" + notice if notice else "") + "\n\n" + link
    parts = _cm.part_count(body)
    body = _trim(body, limit)
    if notice: return body + "\n\n" + notice + "\n\n" + link
    if parts >= 2: return body + f"\n\nPreview: open the full deliverable for all {parts} parts. " + link
    return body + f"\n\nThat's the start; the full {label} is saved. " + link

def emit_deliverable(turn, did, user):
    from .. import agent
    try:
        x = agent._dl(did, agent._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x}); return x
    except Exception: return None

def money(text, default=50.0):
    m = re.search(r"[\$£€]\s?(\d[\d,]*(?:\.\d+)?)\s*(k)?|(\d[\d,]*)\s*(?:dollars|pounds|usd|gbp)", text or "", re.I)
    if not m: return default
    v = float((m.group(1) or m.group(3)).replace(",", "")) * (1000 if m.group(2) else 1)
    return v

def table(rows, head):
    return "| " + " | ".join(head) + " |\n|" + "---|" * len(head) + "\n" + "\n".join("| " + " | ".join(str(c) for c in r) + " |" for r in rows)

def now(): return time.strftime("%d %b %Y %H:%M", time.localtime())
