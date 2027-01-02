"""attribution-v1: ONE member-facing citation shape and ONE brand ("MBang AI"), with full provenance kept internal.

Members (client tenants, and student-role users of the owner workspace) never see a file, path, doc id, corpus slug, licence field,
outside author's name, or the course platform's name. Every citation they get is rebuilt here from scratch (whitelist, not
blacklist) into:  {"ref", "label", "title" (= label), "group", "kind", "at", "preview", "quote" (= preview)}.

HONESTY RULE (owner order, attribution-v1):
  - MBang's own material (his recorded lessons/calls, his signed SOPs, methods he has confirmed as his) is labelled
    "MBang programme, <lesson/module>, <timestamp>".
  - Material by the ads library's author (the high-ticket ads library, his public corpora, and the SOPs/lessons he presented) is
    labelled "Programme library: High-ticket ads playbook" and never as MBang's teaching. Other outside material (book digests,
    other authors' corpora, SOPs with no confirmed author) is "Programme library: reference notes". Unknown origin defaults to a
    library label, never to "MBang programme".
  - Previews are MBang AI's own words (the answer sentence that carries the [S#] marker) and are capped at PREVIEW_WORDS words, so
    no excerpt can carry more than 15 words of outside wording.
The true sources (path, corpus, author, licence, basis) stay in the knowledge store and in the tenant's attribution_log table;
the owner reads them at /api/owner/attribution (owner-only, not on the client allowlist)."""
import json, re, time
from functools import lru_cache
from pathlib import Path

BRAND = "MBang AI"
PROGRAMME = "MBang programme"
LIB_ADS = "Programme library: High-ticket ads playbook"
LIB_REF = "Programme library: reference notes"
OWN_DOCS = "Your documents"
HOUSE = "MBang AI house rules"
GROUP_NOTE = {
    PROGRAMME: "MBang programme lessons, calls and SOPs.",
    LIB_ADS: "Ads and funnel playbook material kept in the programme library. It is library material, not a programme lesson; MBang AI explains it in its own words.",
    LIB_REF: "Reference notes kept in the programme library (books and outside material). Library material, not a programme lesson; explained in MBang AI's own words.",
    OWN_DOCS: "Documents you added to your workspace.",
    HOUSE: "MBang AI's built-in writing and safety rules.",
}
PREVIEW_WORDS = 15
ORIGINS = {"programme": PROGRAMME, "library_ads": LIB_ADS, "library_ref": LIB_REF, "own": OWN_DOCS, "house": HOUSE}
GROUP_ORIGIN = {**{v: k for k, v in ORIGINS.items()}, "Programme": "programme"}

def _branded():
    """Programme members (and the owner) speak as MBang AI; buyer/white-label tenants never name MBang (tenancy.is_programme)."""
    try:
        from . import tenancy
        return tenancy.is_programme() or not tenancy.is_client()
    except Exception: return False

def _owner_view():
    """F-020 (Junior, 15 Nov): a member's citation never says the advice came from MBang's (or anyone's) module: in every member
    workspace, programme members included, MBang's material is labelled as the programme's own lessons ("Programme, <lesson>, <time>").
    Only the owner workspace keeps the "MBang programme" label. The persona ("MBang AI") is unchanged (_branded)."""
    try:
        from . import tenancy
        return not tenancy.is_client()
    except Exception: return False

def group_name(origin):
    g = ORIGINS.get(origin, LIB_REF)
    return g if (origin != "programme" or _owner_view()) else "Programme"

def group_note(origin):
    n = GROUP_NOTE.get(ORIGINS.get(origin, LIB_REF), "")
    return n if _owner_view() else n.replace("MBang programme", "Programme")   # addendum s.1: the product name "MBang AI" stays for buyers too

# ---------------- classification (internal) ----------------
def _corpora():
    try:
        from . import kb_sources
        return kb_sources.CORPORA, kb_sources.CORPORA[kb_sources.LIBRARY]["author"]
    except Exception:
        return {}, None

def corpus_origin(cid):
    """Corpus id -> origin key. The library author's corpora are the ads playbook; the owner's are the programme; anything else is reference."""
    cor, lib_author = _corpora()
    meta = cor.get(cid)
    if not meta: return None
    a = (meta.get("author") or "")
    if lib_author and a == lib_author: return "library_ads"
    if re.search(r"m\s?-?\s?bang", a, re.I) or meta.get("licence_status") == "owner": return "programme"
    return "library_ref"

_PRESENTED = re.compile(r"\bpresent(?:ed|er)\s*(?:by)?\s*:?\s*\**\s*([^\n*]{2,60})", re.I)
_NOT_OWNER = re.compile(r"\bnot\s+m\s?-?\s?bang\b", re.I)
_OWNER_NAME = re.compile(r"m\s?-?\s?bang|ambang", re.I)

@lru_cache(maxsize=4096)
def _head(path):
    try:
        with open(path, "r", errors="ignore") as f: return f.read(900)
    except Exception: return ""

def _lib_author_in(text):
    _, a = _corpora()
    if not a: return False
    low = text.lower()
    return a.lower() in low or a.split()[-1].lower() in low

@lru_cache(maxsize=4096)
def sop_origin(stem, head=""):
    """SOP file -> origin. Byline first ('Presented by ...'), then the signed list / confirmed methods (provenance.py), else reference."""
    from . import provenance
    m = _PRESENTED.search(head or "")
    if m:
        who = m.group(1)
        if _OWNER_NAME.search(who): return "programme"
        return "library_ads" if _lib_author_in(who) else "library_ref"
    if stem in provenance.SIGNED: return "programme"
    named = provenance.methods_in(stem.replace("_", " "))
    if any(provenance.METHODS[k][2] == provenance.UNCONFIRMED for k in named): return "library_ads"
    if named and all(provenance.METHODS[k][2] == provenance.CONFIRMED for k in named): return "programme"
    if re.match(r"\s*\ufeff?\s*\S.{0,80}\bmade\s+for\b", head or "", re.I | re.S): return "library_ads"   # the ads library's SOP template
    return "library_ref"

def _roots():
    try:
        from . import config, kb_sources
        return str(config.SOPS_DIR), str(config.TRANSCRIPTS_DIR), str(config.COURSE_DIR), str(kb_sources.read_root())
    except Exception:
        return ("/nonexistent",) * 4

def origin_of(path="", doc_id="", title="", method="", kind=""):
    """Origin key for one piece of evidence: programme | library_ads | library_ref | own | house."""
    path = str(path or ""); doc_id = str(doc_id or ""); title = str(title or ""); method = str(method or "")
    if re.search(r"house rule|guardrail", title, re.I) and not path: return "house"
    sops, tx, course, kb = _roots()
    if doc_id and ":" in doc_id:
        co = corpus_origin(doc_id.split(":", 1)[0])
        if co == "programme" and path and _NOT_OWNER.search(_head(path)):
            return "library_ads" if _lib_author_in(_head(path)) else "library_ref"
        if co: return co
    p = path
    for root in (kb,):
        if p.startswith(root + "/"):
            cid = p[len(root) + 1:].split("/", 1)[0]
            co = corpus_origin(cid)
            if co == "programme" and _NOT_OWNER.search(_head(p)): return "library_ads" if _lib_author_in(_head(p)) else "library_ref"
            if co: return co
    m = re.search(r"(?:^|/)sops/([\w.-]+?)\.(?:txt|md)$", p)
    if m or (p.startswith(sops) and p):
        stem = (m.group(1) if m else Path(p).stem).lower()
        full = p if p.startswith("/") else str(Path(sops) / f"{stem}.txt")
        return sop_origin(stem, _head(full))
    if p.startswith(tx) or "/transcripts/" in p or p.startswith(("course/", course + "/")): return "programme"
    if re.search(r"(?:^|/)(?:refs/(?:mbang|programme)_kajabi|kajabi)/", p):
        h = ""
        for base in (Path(_roots()[3]).parent.parent, Path(__file__).resolve().parent.parent):
            q = base / p
            if q.exists(): h = _head(str(q)); break
        if _NOT_OWNER.search(h): return "library_ads" if _lib_author_in(h) else "library_ref"
        return "library_ads" if _unconfirmed_named(title) else "programme"
    if re.search(r"\bkajabi\b|\bsigned\b|\bprogramme (?:lesson|rulebook)\b|\bcourse lesson\b", title, re.I) and not _unconfirmed_named(title): return "programme"
    if re.match(r"\s*(?:\[course author\]|(?:m\s?-?\s?bang|ambang)(?:'s|’s)?)\s+programme\b", title, re.I) and not _unconfirmed_named(title): return "programme"   # chat cards arrive pre-scrubbed: the name net only ever turns MBang into [course author]
    try:
        from . import kb_sources
        lib_label = kb_sources.CORPORA[kb_sources.LIBRARY].get("method_label") or ""
    except Exception: lib_label = ""
    if method and lib_label and method == lib_label: return "library_ads"
    try:
        from . import tenancy
        if p.startswith(str(tenancy.root()) + "/"): return "own"   # the member's own uploads live under their workspace dir
    except Exception: pass
    return "library_ads" if _unconfirmed_named(title) else "library_ref"

def _unconfirmed_named(text):
    from . import provenance
    return any(provenance.METHODS[k][2] == provenance.UNCONFIRMED for k in provenance.methods_in(text or ""))

# ---------------- member-facing shape ----------------
_TOPICS = [(r"thunder|creative test|ad test|testing", "creative testing"), (r"hammer|retarget|warm", "warm-lead retargeting"),
           (r"scal", "scaling ad spend"), (r"diversif|hook", "ad hooks and creative variety"), (r"webinar", "webinars"),
           (r"vsl|video sales", "video sales letters"), (r"challenge", "challenge funnels"), (r"book funnel|\bbook\b", "book funnels"),
           (r"email", "email follow-up"), (r"confirmation", "confirmation pages"), (r"venus|fly ?trap|funnel", "funnels"),
           (r"if this then that|rules", "ad management rules"), (r"emergency|revenue", "quick cash campaigns"), (r"messag", "messaging"),
           (r"forester|social|content|organic", "content"), (r"offer|usp|unique selling", "offers and positioning"),
           (r"copy|advertis|headline|letters|cashvert|language", "copywriting"), (r"show rate|no.?show|call", "sales calls"),
           (r"ads?\b|meta|facebook", "paid ads")]

def topic(*texts):
    t = " ".join(str(x or "") for x in texts).lower().replace("_", " ")
    for rx, name in _TOPICS:
        if re.search(rx, t): return name
    return "ads and funnels"

_TS_TAIL = re.compile(r"\s*[·•|,-]\s*(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?\s*$")
# P9 #4: one place for acronym casing in member-visible titles ("Mastering Vsls" -> "Mastering VSLs", "Cpm" -> "CPM").
_ACRO = {"vsl": "VSL", "cpm": "CPM", "ctr": "CTR", "cpl": "CPL", "cpa": "CPA", "roas": "ROAS", "sop": "SOP", "kpi": "KPI", "icp": "ICP",
         "dm": "DM", "cta": "CTA", "cpc": "CPC", "ugc": "UGC", "crm": "CRM", "b2b": "B2B", "b2c": "B2C", "seo": "SEO", "ai": "AI"}
_ACRO_RX = re.compile(r"\b(" + "|".join(sorted(_ACRO, key=len, reverse=True)) + r")(s?)\b", re.I)
def fix_acronyms(t):
    """Upper-case known marketing acronyms (plural keeps a lower-case s: VSLs, DMs, SOPs, KPIs). 'ai' only as a standalone word."""
    return _ACRO_RX.sub(lambda m: _ACRO[m.group(1).lower()] + ("s" if m.group(2) else ""), str(t or ""))

def clean_title(t):
    """'Kajabi lesson: The Value Driven Follow up · at 0:00' -> 'Lesson: The Value Driven Follow up'. No platform names, refs or ids."""
    t = str(t or "")
    t = re.sub(r"\(\s*signed(?: SOP)?(?:,\s*[^)]*)?\)", "(SOP)", t, flags=re.I)
    t = re.sub(r"^\s*(?:(?:m\s?-?\s?bang|ambang|\[course author\])(?:'s|’s)?\s+)?programme\s*[,:·|-]\s*", "", t, flags=re.I)
    t = re.sub(r",\s*\d{1,2}:\d{2}(?::\d{2})?\s*$", "", t)   # timestamp is shown once, from at
    t = re.sub(r"\bkajabi\s+", "", t, flags=re.I); t = re.sub(r"\bkajabi\b", "programme", t, flags=re.I)
    t = re.sub(r"\s*·\s*reference\s+\d+\b", "", t, flags=re.I)
    t = _TS_TAIL.sub("", t)
    # P8 #6: only real paths go ("course/transcripts/x", "kb/kajabi/y", "notes/vsl.md"); a title's own "Ads/Funnels" or "DM/Email" stays
    t = re.sub(r"\b(?:[\w-]+/){2,}[\w.-]*|\b(?:course|kb|sops|data|transcripts|views|kajabi|uploads|library)/[\w./-]+|\b[\w-]+/[\w-]*\.\w{2,4}\b", "", t)
    t = re.sub(r"\.(?:txt|md)\b", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -·|:,")
    t = fix_acronyms(t)   # P9 #4
    return (t[:1].upper() + t[1:])[:90] if t else "Programme lesson"

def _words(s, n=PREVIEW_WORDS):
    w = re.sub(r"\s+", " ", str(s or "")).strip().split(" ")
    w = [x for x in w if x]
    return " ".join(w[:n]) + ("…" if len(w) > n else "") if w else ""

_REF = re.compile(r"\[(?:[ESX]\d+(?:\]\[|,\s*)?)+\]")
def preview_from_answer(answer, ref):
    """The answer's own sentence that carries [ref]: MBang AI's words, capped at PREVIEW_WORDS."""
    if not answer or not ref: return ""
    parts = [x for x in re.split(r"(?<=[.!?])\s+|\n+", str(answer)) if x.strip()]
    for i, line in enumerate(parts):
        if re.fullmatch(r"\s*(?:\[[ESX]\d+\]\s*)+", line) and i: line = parts[i - 1] + " " + line   # marker on its own after the sentence
        if re.search(r"\[(?:[ESX]\d+(?:\]\[|,\s*))*" + re.escape(ref) + r"(?:\]|,|\]\[)", line):
            s = _REF.sub("", line); s = re.sub(r"\*\*|__|^\s*(?:[-*]|\d+\.)\s+", "", s); s = re.sub(r"\s+([.,;:!?])(?!\w)", r"\1", s).strip()
            if len(s.split()) >= 3: return _words(s)
    return ""

def _qnorm(s):
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>]+|…", " ", str(s or ""))).strip().lower()

def quote_in_source(q, src):
    """Fix 13 Nov (coach P1): a citation quote must be a verbatim excerpt of its source passage (whitespace/markdown aside)."""
    qn = _qnorm(q).strip(" .,;:")
    return bool(qn) and len(qn.split()) >= 3 and qn in _qnorm(src)

def source_quote(src, answer="", ref=None, n=None):
    """A verbatim span (<= n words) of the SOURCE passage: the source sentence sharing the most words with the answer's sentence
    for this ref (or the whole answer). Never a span of the generated answer."""
    n = n or PREVIEW_WORDS
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", str(src or "")) if len(x.split()) >= 4]
    if not sents: return _words(src, n) if len(str(src or "").split()) >= 3 else ""
    target = (preview_from_answer(answer, ref) if ref else "") or answer or ""
    tw = set(re.findall(r"[a-z]{4,}", target.lower()))
    best = max(sents, key=lambda s: len(tw & set(re.findall(r"[a-z]{4,}", s.lower())))) if tw else sents[0]
    return _words(best, n)

_STILL = re.compile(r"/api/coach/still/[A-Za-z0-9_-]{60,140}")
def _still_ok(v):
    """visual 16 Nov: a library still on the sources card is only ever our own sealed URL (no path, id, slug or hash in clear)."""
    if not (isinstance(v, str) and bool(_STILL.fullmatch(v))): return False
    from . import visual_knowledge as _vk
    return _vk.member_stills_on()   # MASTER_ALL NEW-14: no member still while the NJ-13 licence switch is off

def member_cite(c, answer="", origin=None, source_text=None):
    """One evidence/citation dict (any internal shape) -> the member-safe whitelist shape. Fix 13 Nov: `quote`/`preview` are a verbatim
    excerpt of the cited passage (source_text, else the evidence row's own passage), checked with quote_in_source; a cite whose quote
    can't be found in its source keeps its label but carries no quote. Library material is described, never quoted."""
    c = c if isinstance(c, dict) else {}
    if c.get("group") in GROUP_ORIGIN and "label" in c and not any(k in c for k in ("file", "path", "doc_id", "chunk_id")):
        return {k: c.get(k) for k in ("ref", "label", "title", "group", "note", "kind", "at", "preview", "quote", "quote_verified", "still") if k in c and (k != "still" or _still_ok(c.get(k)))}   # already member-safe
    o = origin or c.get("_origin") or origin_of(c.get("_path") or c.get("path") or c.get("file") or "", c.get("doc_id") or c.get("chunk_id") or "",
                                               c.get("title") or "", c.get("method") or "", c.get("kind") or "")
    group = group_name(o)
    ref = c.get("ref")
    at = c.get("at") if o in ("programme", "own") else None
    if o == "programme" and not at:
        _m = re.search(r",\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*$", str(c.get("title") or ""))
        at = _m.group(1) if _m else None
    raw_kind = str(c.get("kind") or "").lower()
    _pp = str(c.get("_path") or c.get("path") or c.get("file") or "")
    kind = "SOP" if raw_kind == "sop" or "sop" in str(c.get("title") or "").lower() or "/sops/" in "/" + _pp or "(signed)" in str(c.get("title") or "") else "rule" if o == "house" else "lesson" if o == "programme" else "doc" if o == "own" else "reference"
    if o == "programme":
        label = ", ".join(x for x in (group, clean_title(c.get("title")), at) if x)
    elif o == "own":
        label = f"{OWN_DOCS}, {clean_title(c.get('title'))}"
    elif o == "house":
        label = HOUSE
    else:
        label = f"{group} ({topic(c.get('title'), c.get('_path') or c.get('path') or c.get('file'))})"
    src = source_text if source_text is not None else str(c.get("quote") or c.get("text") or "")
    pv = source_quote(src, answer, ref) if src and o in ("programme", "own") else ""
    q = pv if pv and quote_in_source(pv, src) else None
    if not q: pv = ""
    # fix prompt v2 (coach P1): no made-up preview ("Library notes on X, explained in our own words") where there is no verbatim excerpt
    out = {"ref": ref, "label": label, "title": label, "group": group, "note": group_note(o), "kind": kind, "preview": pv or None, "quote": q,
           "quote_verified": bool(q)}
    if at: out["at"] = at
    if _still_ok(c.get("still")): out["still"] = c["still"]   # P8 #2: the sealed programme still survives the member mapping
    if c.get("line") is not None and o == "house": out.pop("line", None)
    return {k: v for k, v in out.items() if v is not None}

def member_items(items, answer=""):
    return [member_cite(x, answer) for x in (items or []) if isinstance(x, dict)]

def internal_row(c, origin=None):
    """Full provenance for the owner view: never sent to a member."""
    c = c if isinstance(c, dict) else {}
    path = c.get("_path") or c.get("path") or c.get("file") or ""
    o = origin or c.get("_origin") or origin_of(path, c.get("doc_id") or c.get("chunk_id") or "", c.get("title") or "", c.get("method") or "", c.get("kind") or "")
    cor, _ = _corpora(); cid = (str(c.get("doc_id") or c.get("chunk_id") or "").split(":", 1)[0]) or None
    return {"ref": c.get("ref"), "origin": o, "member_group": ORIGINS.get(o, LIB_REF), "true_title": c.get("title"), "path": path,
            "doc_id": c.get("doc_id") or c.get("chunk_id"), "lines": c.get("lines") or c.get("line"), "at": c.get("at"),
            "corpus": cid, "author": (cor.get(cid) or {}).get("author") if cid else None, "licence": c.get("licence") or (cor.get(cid) or {}).get("licence_status") if cid else c.get("licence"),
            "provenance": c.get("provenance"), "quote": (c.get("quote") or "")[:400]}

# ---------------- JSON safety net (client responses) ----------------
_CITE_KEYS = ("file", "path", "doc_id", "chunk_id", "_path", "_origin", "lines", "licence", "provenance", "method")
_DROP_KEYS = {"_path", "_origin", "_lines", "method_internal"}   # outside citation dicts only these internal keys go (citations are rebuilt whole)

def _is_cite(d):
    return isinstance(d, dict) and ("quote" in d or "ref" in d or "_origin" in d) and ("title" in d or "quote" in d) and (any(k in d for k in _CITE_KEYS) or ("ref" in d and "kind" in d))

def drop_source_paths(o):
    """Remove server paths from every citation in a JSON value. The doc_id stays: it is what /api/source takes. Evidence keeps its path
    inside the process because origin_of classifies by it, so this runs where evidence leaves for a client."""
    if isinstance(o, dict):
        return {k: drop_source_paths(v) for k, v in o.items() if not (k in ("path", "_path") and _is_cite(o))}
    if isinstance(o, list): return [drop_source_paths(v) for v in o]
    return o

def member_json(o, answer=""):
    """Walk a JSON value: every citation-like dict is rebuilt into the member shape; stray internal keys are dropped; string values pass
    through text_net. `answer` lets a sibling citation list take previews from the answer next to it."""
    if isinstance(o, dict):
        if _is_cite(o) and not ("label" in o and o.get("group") in GROUP_ORIGIN): return member_cite(o, answer)
        if "source" in o and isinstance(o["source"], dict) and (o["source"].get("file") or o["source"].get("title")):
            o = {**o, "source": member_cite(o["source"], answer)}
        ans = o.get("answer") if isinstance(o.get("answer"), str) else (o.get("text") if isinstance(o.get("text"), str) else answer)
        return {k: member_json(v, ans) for k, v in o.items() if k not in _DROP_KEYS}
    if isinstance(o, list): return [member_json(v, answer) for v in o]
    if isinstance(o, str): return text_net(o)
    return o

def _server_roots():
    """Where this install keeps code and data, each in the spellings a response can hold: forward slashes, native, and JSON-escaped."""
    from . import config
    roots = {str(getattr(config, n)) for n in ("ROOT", "DATA_DIR", "KNOWLEDGE_STORE", "STORE_VIEW", "SOPS_DIR", "TRANSCRIPTS_DIR", "COURSE_DIR", "KB_DIR") if getattr(config, n, None)}
    forms = set()
    for r in roots:
        r = r.rstrip("\\/")
        if len(r) > 3: forms |= {r, r.replace("\\", "/"), r.replace("\\", "\\\\")}
    return sorted(forms, key=len, reverse=True)

# Free text: platform name, slugs, paths and outside names never reach a member (names are also handled by app._NAME_NET).
def _ban_rx():
    _, a = _corpora()
    parts = [r"\bkajabi\b", r"\bmykajabi\b", r"\bads_library\b", r"\bads_packs\b", r"\bcourse_library\b", r"\bmethod_internal\b", r"(?<![\w.:/-])/workspace/[\w./-]*",
             r"\brefs/[\w./-]+", r"\b(?:kb|course|sops)/[\w./-]+\.(?:txt|md|json)\b"]
    # First, so the whole path goes and not just its tail; the install may be anywhere. Fix 13 Nov: a root counts only as a WHOLE
    # leading path segment ("/app/x.py" yes; "/s/abc/apply" and "slack.com/apps" no). Short roots like /app and /data were eating URLs.
    parts = [r"(?<![\w.:/\\-])" + re.escape(r) + r"(?![\w.-])[\w.\\/-]*" for r in _server_roots()] + parts
    if a:
        first, last = a.split()[0], a.split()[-1]
        parts += [re.escape(f"{first}-{last}").lower(), re.escape(f"{first}{last}").lower(), rf"\b{re.escape(first)}\s+{re.escape(last)}\b", rf"\b{re.escape(last)}\b", rf"\b{re.escape(first)}\b"]
    return re.compile("|".join(parts), re.I)
_BAN = None
def ban_rx():
    global _BAN
    key = tuple(_server_roots())
    if _BAN is None or _BAN[0] != key: _BAN = (key, _ban_rx())   # the folders are part of the pattern
    return _BAN[1]

_HIGH_TICKET_LABEL = re.compile(r"High-ticket ads method(?:\s*·\s*reference\s*\d+)?", re.I)
def text_net(s):
    if not isinstance(s, str) or not s: return s
    s = _HIGH_TICKET_LABEL.sub(LIB_ADS, s)
    s = re.sub(r"\bKajabi lesson:\s*", "Lesson: ", s); s = re.sub(r"\(\s*signed SOP,\s*Kajabi Resources\s*\)", "(SOP)", s, flags=re.I)
    s = re.sub(r"\bKajabi (weekly group call|live training|live|resources?)\b", lambda m: m.group(1), s, flags=re.I)
    try:   # audit 596 item 12: whole phrases first ("section on Kajabi" -> "section on your course platform"), so the swaps below leave no nonsense
        from . import brand_copy as _bc
        s = _bc.net(s)
    except Exception: _bc = None
    rx = ban_rx()
    def rep(m):
        t = m.group(0)
        if "/" in t or "\\" in t:   # master prompt I-9: never "programme material"; library files read as the library, other paths as a file
            return "your programme library" if re.search(r"knowledge|sops?/|library|transcripts?|views/", t, re.I) else "a server file"
        if re.match(r"kajabi|mykajabi", t, re.I): return "programme"
        if re.match(r"ads_library|ads_packs|course_library|method_internal", t, re.I): return "programme library"
        return "the programme library"
    s = rx.sub(rep, s)
    return _bc.net(s) if _bc else s   # ...and what a swap below still broke ("section on programme") is put right, phrase for phrase

def member_text(raw):
    """A JSON response body for a member: structural pass, then the text pass. Non-JSON falls back to the text pass."""
    try: o = json.loads(raw)
    except Exception: return text_net(raw)
    return json.dumps(member_json(o), default=str, ensure_ascii=False)

def leaks(s):
    """Banned member-facing strings found in s (tests + the owner verification view)."""
    return sorted({m.group(0).lower() for m in ban_rx().finditer(s or "")} | ({"high-ticket ads method"} if re.search(r"high-ticket ads method", s or "", re.I) else set()))

# ---------------- internal provenance log (tenant db) ----------------
def record(scope, key, items, answer=""):
    """Keep the true sources next to the member-safe ones, in this workspace's own db. Owner-only reads."""
    try:
        from . import db
        db.x("CREATE TABLE IF NOT EXISTS attribution_log(id INTEGER PRIMARY KEY, at REAL, scope TEXT, ref_key TEXT, member TEXT, internal TEXT)")
        db.x("INSERT INTO attribution_log(at, scope, ref_key, member, internal) VALUES(?,?,?,?,?)",
             (time.time(), scope[:40], str(key)[:80], json.dumps(member_items(items, answer), default=str), json.dumps([internal_row(x) for x in items or [] if isinstance(x, dict)], default=str)))
    except Exception:
        pass

def sources_table():
    """Owner view: how every SOP and corpus is labelled for members, and why."""
    from . import config, provenance
    rows = []
    for f in sorted(Path(config.SOPS_DIR).glob("*.txt")):
        stem = f.stem.lower(); o = sop_origin(stem, _head(str(f)))
        m = _PRESENTED.search(_head(str(f)))
        rows.append({"kind": "SOP", "id": stem, "origin": o, "member_label": ORIGINS[o], "byline": (m.group(1).strip() if m else None),
                     "basis": "byline" if m else "signed list" if stem in provenance.SIGNED else "named method" if provenance.methods_in(stem.replace('_', ' ')) else "template" if o == "library_ads" else "no confirmed author (default: library)"})
    cor, _ = _corpora()
    for cid, meta in sorted(cor.items()):
        o = corpus_origin(cid)
        rows.append({"kind": "corpus", "id": cid, "origin": o, "member_label": ORIGINS.get(o, LIB_REF), "author": meta.get("author"), "licence": meta.get("licence_status"), "basis": "corpus author"})
    return rows

_HINTS = ('"file"', '"path"', '"doc_id"', '"chunk_id"', '"_origin"', '"_path"', '"quote"', '"source"', "kajabi", "workspace/", "refs/", "ads_library", "ads_packs",
          "course_library", "high-ticket ads method", "method_internal", "licence")
def needs_pass(raw):
    """Fast path: most member responses carry no citation and none of the hints."""
    low = (raw or "").lower()
    if any(h in low for h in _HINTS) or any(r.lower() in low for r in _server_roots()): return True
    _, a = _corpora()
    return bool(a) and any(p.lower() in low for p in a.split())

# ---------------- live-fixes-4: members are never told which lesson advice comes from ----------------
# Junior, 3 Dec: "They shouldn't be told what lesson advice comes from." Answers stay grounded in the training (retrieval, the method
# layer and claim verification all still run); what a MEMBER receives carries no lesson/module titles, no [S#] markers, no sources
# chip or card, no "From your playbook" / "Related lessons" / "Where this comes from" lines. The true sources still go to this
# workspace's attribution_log (record()) and the owner's saved runs, read owner-only at /api/owner/attribution. The one exception is
# the live web: a web answer keeps its titles and links (card kind "web", inline links), which this module never touches.
_PROVENANCE_LINE = re.compile(r"(?im)^[ \t]*[_*]{0,2}(?:from your (?:playbook|programme|program)|related lessons|where this comes from|sources? used|training used|lessons? used|SOPs? used)\b[^\n]*(?:\n(?![ \t]*\n)[^\n]*)*")
_REF_MARK = re.compile(r"[ \t]*(?:\[(?:[SE]\d+)(?:\s*(?:[,;]|and|&)\s*[SE]\d+)*\]|_?\((?:see\s+|refs?:?\s+|evidence:?\s+)?(?:[SE]\d+)(?:\s*(?:[,;]|and|&)\s*[SE]\d+)*\)_?)", re.I)
def no_ref_marks(t):
    """QA audit 8 Dec: the evidence markers ([E1][E2], [S3]) mean nothing on a card that shows no numbered list beside them: taken out, nothing else changes."""
    if not isinstance(t, str) or ("[" not in t and "(" not in t): return t
    o = _REF_MARK.sub("", t)
    return o if o == t else re.sub(r"[ \t]+([.,;:!?])(?!\w)", r"\1", o).strip()
_REF_ONLY = re.compile(r"^\W*(?:(?:see|refs?|evidence|with|from|per)\W+)?(?:[SE]\d+\W*(?:and\W+)?)+$", re.I)   # a "why" that is nothing but refs: "E1, E2", "with E1 and E2"
_EMPTY_SOURCES = re.compile(r"(?im)^[ \t]*(?:\*\*|_)?sources?:?(?:\*\*|_)?:?[ \t]*$\n?")
_LESSON_HINT = re.compile(r"\[(?:[SE]\d+)|from your (?:playbook|programme|program)\b|related lessons|where this comes from|sources? used|training used|lessons? used|SOPs? used", re.I)
_TITLE_RX = None
_TITLE_PRE = r"(?:,?\s*(?:from|per|in|via|using|see)\s+(?:the\s+)?)?"

def catalogue_titles(keys=("title", "name", "source")):
    """Every title the method catalogue gives a lesson, SOP or source, without its "(SOP)" tail. Used only to take those names out of text."""
    got = set()
    try:
        from pathlib import Path as _P
        import json as _json
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in keys and isinstance(v, str): got.add(re.sub(r"\s*\(SOP\)\s*$|\s+Sop\s*$", "", v).strip())
                    else: walk(v)
            elif isinstance(o, list):
                for x in o: walk(x)
        walk(_json.loads((_P(__file__).parent / "method_data" / "mbang_method.json").read_text(encoding="utf-8")))
    except Exception: return set()
    return got


def _title_rx():
    """Distinctive lesson/SOP titles (from the method catalog) so a body mention like 'from Direct Response Ad Creation Framework SOP' is taken out."""
    global _TITLE_RX
    if _TITLE_RX is not None: return _TITLE_RX
    titles = set()
    try:
        from pathlib import Path as _P
        import json as _json
        d = _json.loads((_P(__file__).parent / "method_data" / "mbang_method.json").read_text(encoding="utf-8"))
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in ("title", "name", "neutral") and isinstance(v, str): titles.add(v)
                    else: walk(v)
            elif isinstance(o, list):
                for i in o: walk(i)
        walk(d)
    except Exception: titles = set()
    keep = []
    for raw in titles:
        s = re.sub(r"\s*\(SOP\)\s*$", "", raw, flags=re.I).strip()
        s = re.sub(r"\s+SOP\s*$", "", s, flags=re.I).strip()
        s = re.sub(r"\s+", " ", s)
        if len(s) < 16: continue
        low = s.lower()
        if not (len(s) >= 28 or "sop" in low or "framework" in low or "mastery" in low): continue
        if low in {"client acquisition", "bottleneck analysis", "ai best practices"}: continue
        keep.append(s)
        if "sop" not in low: keep.append(s + " SOP")
    keep = sorted({k for k in keep if k}, key=len, reverse=True)
    if not keep:
        _TITLE_RX = False
        return None
    _TITLE_RX = re.compile(_TITLE_PRE + "(?:" + "|".join(re.escape(x) for x in keep) + r")(?:\s*\(SOP\))?", re.I)
    return _TITLE_RX
_CITE_LISTS = ("citations", "method_cites", "cites", "sources_used", "related_lessons")
_TEXT_KEYS = ("text", "answer", "body", "markdown", "reply", "say", "summary", "message", "content")
_USER_ROLES = ("user", "student", "caller", "member")

def hide_lessons(user=None):
    """True when what is built for this request reaches a member: any member workspace, or a student-role user of the owner workspace."""
    try:
        from . import tenancy
        if tenancy.is_client(): return True
    except Exception: return True
    return bool(isinstance(user, dict) and user.get("role") == "student")

_CITE_SENT = re.compile(r"\b(?:lesson|module|video|episode|class)\s*(?:#|no\.?\s*)?\d+\b|\b(?:in|from|on) (?:the|this|that|one of the) (?:lesson|module|course|programme|program|training|video)\b"
                        r"|\b(?:lesson|module|video|course|playbook) (?:called|titled|named)\b|(?:\"\"|“”|''\s)|\b[A-Z][\w &]+ Mastery\b", re.I)


def _drop_cite_sentences(o):
    """t980u: a sentence that points at a lesson/module/video by number, title or empty quotes (a title that was removed) is dropped whole."""
    if not _CITE_SENT.search(o): return o, False
    out, ch = [], False
    for line in o.split("\n"):
        parts = re.split(r"(?<=[.!?])\s+", line)
        keep = [x for x in parts if not _CITE_SENT.search(x)]
        if len(keep) != len(parts): ch = True
        out.append(" ".join(keep))
    return "\n".join(out), ch


def no_lessons_text(t):
    """A reply with every lesson pointer taken out: [S#] markers, the provenance lines (including 'Training used'), named SOP/lesson titles, and a bare 'Sources:' left behind. Nothing else changes."""
    if not isinstance(t, str) or not t: return t
    _keep = "I'm MBang AI, an AI assistant for your business."   # the sanctioned identity line (voice_style.PROGRAMME_DISCLOSURE) is not a lesson pointer
    if _keep in t:
        _ph = "\u2063IDLINE\u2063"
        out = no_lessons_text(t.replace(_keep, _ph))
        return out.replace(_ph, _keep) if isinstance(out, str) else t
    o, changed = t, False
    o, _c = _drop_cite_sentences(o); changed = changed or _c
    if _LESSON_HINT.search(o):
        o = _PROVENANCE_LINE.sub("", o)
        from .clean_text import without_refs
        o = _REF_MARK.sub("", without_refs(o))
        o = _EMPTY_SOURCES.sub("", o)
        changed = True
    rx = _title_rx()
    if rx and rx.search(o):
        o = rx.sub("", o); changed = True
    if not changed: return t
    o = re.sub(r"[ \t]+([.,;:!?])(?!\w)", r"\1", o)
    o = re.sub(r"\n{3,}", "\n\n", o)
    from .meaning_guard import tidy_numbering   # t936u: no '3.' left behind where a pointer-only item was
    o = tidy_numbering(o)
    return o.strip()

def _lesson_cite(d):
    """A citation that points at the programme's lessons / SOPs / library, in any shape (internal or the member shape). The member's own
    documents and the house rules are not lessons and stay."""
    if not isinstance(d, dict): return False
    if d.get("group") in GROUP_ORIGIN and "label" in d: return d.get("group") not in (OWN_DOCS, HOUSE)
    if d.get("method") == "MBang's programme": return True
    if not _is_cite(d): return False
    o = d.get("_origin") or origin_of(d.get("_path") or d.get("path") or d.get("file") or "", d.get("doc_id") or d.get("chunk_id") or "",
                                      d.get("title") or "", d.get("method") or "", d.get("kind") or "")
    return o in ("programme", "library_ads", "library_ref")

_DROP = object()

def _walk_lessons(o, role=""):
    if isinstance(o, dict):
        if o.get("t") == "card" and o.get("kind") == "sources": return _DROP
        if _lesson_cite(o): return _DROP
        r = o.get("role") if isinstance(o.get("role"), str) else role
        out = {}
        for k, v in o.items():
            if k in _CITE_LISTS and isinstance(v, list):
                out[k] = [x for x in (_walk_lessons(i, r) for i in v) if x is not _DROP and not (isinstance(x, dict) and _lesson_cite(x))]
            elif k in _TEXT_KEYS and isinstance(v, str):
                out[k] = v if str(r).lower() in _USER_ROLES else no_lessons_text(v)
            else:
                w = _walk_lessons(v, r)
                if w is not _DROP: out[k] = w
        return out
    if isinstance(o, list): return [x for x in (_walk_lessons(i, role) for i in o) if x is not _DROP]
    return o

def no_lessons_obj(o):
    """A JSON value for a member: citation dicts, citation lists and 'sources' cards removed, markers and provenance lines out of the
    assistant's text fields. A member's own words (role user/student/caller) and web sources ({title,url,snippet}) are never touched."""
    r = _walk_lessons(o)
    return {} if r is _DROP else r

def no_lessons_event(ev):
    """One chat stream event for a member -> the event, or None when it exists only to show lessons (the sources card)."""
    r = _walk_lessons(ev)
    return None if r is _DROP else r

_RAW_HINT = re.compile(r'"(?:citations|method_cites|cites|sources_used|related_lessons)"|"kind":\s*"sources"|\[(?:[SE]\d+)|from your (?:playbook|programme|program)\b|related lessons|where this comes from|training used|lessons? used|SOPs? used|"group":\s*"(?:Programme|MBang programme|Programme library)', re.I)

def no_lessons_json_text(raw):
    """Middleware pass over a member's JSON body (cheap hint test first). Non-JSON is returned as is."""
    if not isinstance(raw, str) or not _RAW_HINT.search(raw): return raw
    try: o = json.loads(raw)
    except Exception: return raw
    return json.dumps(no_lessons_obj(o), default=str, ensure_ascii=False)
