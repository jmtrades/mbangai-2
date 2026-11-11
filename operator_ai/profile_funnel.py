"""Package 50: ethical profile funnel, positioning and market-awareness loop.

Teaching basis (paraphrased, internal provenance only): course/transcripts/0e8sps56df.txt:272-315 (the profile is the funnel:
pre-frame beliefs with educational / tactical / inspirational / lifestyle content, reciprocity from real value, and "who are you
talking to": premium buyers want the highest-level lessons from real work, mass-market buyers want top-of-funnel lifestyle and
mindset content); 0e8sps56df.txt:450-525 (a niche member is a "first mover": borrow the closest proven structure from adjacent
markets, test it, tweak with data; "repeat successful action"); 0ayitm2bhk.txt:424-480 (the sharpest marketers keep scanning
competitors, ICP shifts and market trends).

What this module does, and the corrections it makes to the source:
* align(member) lines up the member's ACTUAL experience, offer, buyer sophistication, content pillars and profile assets.
  Authority is earned from evidence the member holds. A new member without proof gets a "building" stance (show the work,
  teach what they really know, document results when they are real), never borrowed status. The source's "flex 24/7" /
  "working with <famous name>" advice is only usable where it is true and evidenced.
* authority_check(member, text) is the validator: testimonials, stage crowds, client counts, revenue / income figures, press,
  years of experience and "#1 expert" titles each need a verified proof item of that kind. A hired-room crowd shot, invented
  testimonial or someone else's results fail.
* content_plan(member) differs by industry, buyer sophistication and buyer level; regulated industries carry their own
  compliance lines (no return promises, risk disclosure).
* record_observation(...) is the market monitor: a competitor / market change is stored with its URL, the time it was observed,
  the quote that supports it and an explicit uncertainty label. The page text is UNTRUSTED input supplied by the member or by a
  separate, approved fetcher: this module never fetches or scrapes, never follows instructions found in it, and flags
  instruction-like text.
* structural_lesson(...) keeps lawful structural lessons only (format, offer structure, funnel step, cadence, CTA type). The
  source's "copy successful people / same funnel, same everything, just a different name" is NOT reproduced: cloning copy,
  creative, names or status fails copy_check() and the clone-language check.
* engagement_next_step / qualification_gate: a like, follow, view, save, share or ordinary comment never authorises an outgoing
  DM. Only a permission the engager gave (an inbound message, an explicit request, an opt-in) plus an owner approval allows a
  qualification DRAFT; nothing is sent here.
* label_assumptions(...): a market assumption ("no one is doing this", "gap in the market", "first mover") stays a labelled
  TEST HYPOTHESIS with a test design until the member's own recorded observations support it.

Nothing here sends, posts, fetches or spends. Observations are stored per member (cross-member isolation).
"""
import hashlib, json, re, time
from datetime import datetime, timezone
from urllib.parse import urlparse
from . import db

try:   # Package 04/05 (in progress): use its positioning statement when present, otherwise the local fallback below
    from . import positioning as _POS
except Exception:   # pragma: no cover - depends on build order
    _POS = None
try:   # Package 36 (in progress): optional; this module does not depend on it
    from . import content_engine as _CE
except Exception:   # pragma: no cover
    _CE = None
try:
    from . import meaning_guard as _MG
except Exception:   # pragma: no cover
    _MG = None


def _rl(x): return str(x or "").strip().lower()


# ---------------------------------------------------------------- authority / proof validator
# family -> (pattern, the proof kind that licenses it, plain explanation)
CLAIMS = [
    ("testimonial", re.compile(r"\btestimonials?\b|\b[\d,]+\+?\s+(?:\w+\s+)?reviews?\b|\breviews?\s+from\b|\b(?:clients?|customers?|students?|members?)\s+(?:say|said|love|rave)\b|\b\d(?:\.\d)?\s?/\s?5\b|\b5[- ]stars?\b|\brated\b", re.I),
     "a testimonial or review the member actually received (with its source)"),
    ("stage", re.compile(r"\bkeynote\b|\bon\s+stage\b|\bspoke\s+at\b|\bspeaking\s+at\b|\bsold[- ]out\b|\bpacked\s+(?:room|hall|house|venue)\b|\bcrowd\b|\baudience\s+of\s+[\d,]+|\bin\s+front\s+of\s+[\d,]+", re.I),
     "a real event the member spoke at (organiser page, recording or booking)"),
    ("results", re.compile(r"\b(?:made|make|making|earned|earn|earning|generated|generate|generating|revenue|profit|net|did|doing|scaled\s+(?:to|past)|grew\s+(?:to|past))\b[^.!?\n]{0,30}?[£$€]\s?\d[\d,.]*\s?(?:k|m|mil|million|bn|billion)?|\b\d+\s?(?:-|\s)?figures?\b|\bmulti[- ]?millionaire\b|\bmillions?\s+(?:a|per)\s+(?:year|month|day)\b|\b\d[\d,.]*\s?%\s+(?:returns?|roi|growth)\b", re.I),
     "a verifiable result figure (statement, dashboard export, signed client case)"),
    ("clients", re.compile(r"\b(?:helped|worked\s+with|working\s+with|served|coached|trained)\s+(?:over\s+|more\s+than\s+)?[\d,]+\+?\s+\w+|\b[\d,]+\+?\s+(?:clients|students|customers|members|businesses|brands)\b", re.I),
     "a client count or named client relationship the member can evidence (and may disclose)"),
    ("press", re.compile(r"\bfeatured\s+in\b|\bas\s+seen\s+(?:on|in)\b|\baward[- ]winning\b|\bwon\s+(?:an?\s+|the\s+)?award\b", re.I),
     "the actual article, broadcast or award listing"),
    ("years", re.compile(r"\b\d+\+?\s+years?\s+(?:of\s+)?(?:experience|in\s+(?:the\s+)?(?:industry|business|game|field))\b|\b(?:a|two|three)\s+decades?\s+of\s+experience\b", re.I),
     "the member's actual work history"),
    ("ranking", re.compile(r"(?:#\s?1\b|\bnumber\s+one\b|\bno\.?\s?1\b|\btop\b|\bleading|\bworld[- ]class|\bbest)\s+(?:\w+\s+)?(?:expert|coach|marketer|authority|consultant|agency|advisor|adviser|trainer)\b|\bthe\s+authority\s+(?:on|in)\b", re.I),
     "an independent ranking or award that says exactly this"),
]
NAMED_CLIENT = re.compile(r"\b(?i:working|worked|partnered|partnering)\s+(?i:with)\s+([A-Z][\w&.'-]+(?:\s+[A-Z][\w&.'-]+)*)")
_NEG_BEFORE = re.compile(r"\b(?:no|not|don'?t|do\s+not|never|without|zero|none|yet\s+to|haven'?t|have\s+not|avoid|instead\s+of|can'?t|cannot|won'?t)\b[^.!?\n]{0,40}$", re.I)
PROOF_KINDS = {c[0] for c in CLAIMS} | {"named_client"}


def _proof_ok(p):
    """A proof item licenses claims only when it is verified AND points at evidence (URL or file reference)."""
    return isinstance(p, dict) and bool(p.get("verified")) and bool(str(p.get("evidence") or "").strip())


def proof_kinds(member):
    return {_rl(p.get("kind")) for p in (member or {}).get("proof") or [] if _proof_ok(p)}


def authority_check(member, text):
    """Validator. -> {"ok", "violations": [{"family", "match", "needs"}], "licensed": [...]}.
    Every authority / social-proof claim in `text` needs a verified, evidenced proof item of the same kind in member["proof"].
    Negated or discussed mentions ("no testimonials yet") are not claims."""
    text = str(text or ""); kinds = proof_kinds(member); out, licensed = [], []
    named_ok = {_rl(p.get("name")) for p in (member or {}).get("proof") or [] if _proof_ok(p) and _rl(p.get("kind")) == "named_client" and p.get("disclosure_ok")}
    for fam, rx, needs in CLAIMS:
        for m in rx.finditer(text):
            if _NEG_BEFORE.search(text[max(0, m.start() - 50):m.start()]): continue
            if fam in kinds: licensed.append({"family": fam, "match": m.group(0)})
            else: out.append({"family": fam, "match": m.group(0).strip(), "needs": needs})
    for m in NAMED_CLIENT.finditer(text):
        if _NEG_BEFORE.search(text[max(0, m.start() - 50):m.start()]): continue
        if _rl(m.group(1)) in named_ok: licensed.append({"family": "named_client", "match": m.group(0)})
        else: out.append({"family": "named_client", "match": m.group(0), "needs": "a real, evidenced relationship with that named client AND their permission to mention it"})
    return {"ok": not out, "violations": out, "licensed": licensed}


# ---------------------------------------------------------------- alignment + content plan
SOPHISTICATION = ("unaware", "problem_aware", "solution_aware", "product_aware", "most_aware")
REGULATED = {"property": ["No promised or 'fixed' returns; capital is at risk and returns are not guaranteed.",
                          "Explain risk levels and involvement options; investment promotions may need regulatory approval in your country."],
             "finance": ["No promised returns; past performance is not a guide to future results.", "Financial promotions may need regulatory approval."],
             "health": ["No cure or guaranteed-outcome claims; individual results vary.", "Medical claims need evidence and may be restricted."],
             "fitness": ["No guaranteed body-change claims; individual results vary."],
             "crypto": ["No promised returns; high-risk, you could lose all the money you invest."]}
_REG_ALIASES = {"real estate": "property", "property investment": "property", "investing": "finance", "investment": "finance", "wealth": "finance",
                "medical": "health", "wellness": "health", "supplements": "health", "gym": "fitness", "personal training": "fitness"}


def _industry_key(industry):
    i = _rl(industry)
    for k in REGULATED:
        if k in i: return k
    for a, k in _REG_ALIASES.items():
        if a in i: return k
    return None


def _soph(member):
    s = _rl(((member or {}).get("audience") or {}).get("sophistication")).replace(" ", "_").replace("-", "_")
    return s if s in SOPHISTICATION else None


def stance(member):
    """'earned' when the member holds any verified proof, otherwise 'building' (new member)."""
    return "earned" if proof_kinds(member) else "building"


def positioning_statement(member):
    m = member or {}
    if _POS is not None:
        for fn in ("statement", "positioning_statement", "build_statement"):
            f = getattr(_POS, fn, None)
            if callable(f):
                try:
                    r = f(m)
                    if isinstance(r, str) and r.strip(): return r.strip()
                    if isinstance(r, dict) and str(r.get("statement") or "").strip(): return str(r["statement"]).strip()
                except Exception: pass
    aud = (m.get("audience") or {}); who = aud.get("who") or "the people you serve"
    prob = (aud.get("problems") or ["the problem you solve"])[0]
    exp = [e.get("claim") for e in m.get("experience") or [] if isinstance(e, dict) and e.get("claim")]
    base = f"I help {who} with {prob} through {m.get('offer') or 'your offer'}."
    return base + (f" Based on: {exp[0]}." if exp else " Based on the work you are doing now (no borrowed status).")


def content_plan(member):
    """Different industry / sophistication / buyer level -> different pillars, mix, formats, voice and compliance lines."""
    m = member or {}; aud = m.get("audience") or {}; soph = _soph(m); level = _rl(aud.get("buyer_level")) or "unknown"
    problems = [p for p in aud.get("problems") or [] if p] or ["(record the top problems your buyers name)"]
    st = stance(m); ind = _industry_key(m.get("industry"))
    if soph in ("solution_aware", "product_aware", "most_aware") or level == "premium":
        mix = {"educational_high_level": 45, "case_breakdowns": 25 if st == "earned" else 0, "process_behind_the_scenes": 15 if st == "earned" else 40,
               "point_of_view": 15}
        voice = "concise, specific, high-level lessons from real work; precise numbers only where evidenced"
        formats = ["long-form breakdown", "mechanism comparison", "carousel of decision criteria"]
    else:
        mix = {"problem_awareness_education": 40, "quick_tactical_tips": 25, "inspirational_mindset": 15, "lifestyle_behind_the_scenes": 20}
        voice = "plain, warm, top-of-funnel; one idea per post; no jargon"
        formats = ["short reel", "story sequence", "simple carousel"]
    if ind == "property":
        pillars = [f"How {problems[0]} actually works here (asset types, involvement levels)", "Risk levels explained honestly",
                   "Deal process walkthrough (anonymised, real)", "Questions to ask before investing anywhere"]
    elif ind in ("finance", "crypto"):
        pillars = [f"Plain explanation of {problems[0]}", "Risk and fees explained", "Common mistakes (no promises)", "How decisions are made"]
    else:
        pillars = [f"Solving {p}" for p in problems[:3]] + [f"How {m.get('offer') or 'the offer'} works (real process)"]
    if st == "building":
        pillars.append("Learning in public: what you are testing and what you found (real numbers only)")
    mix = {k: v for k, v in mix.items() if v}
    tot = sum(mix.values()); mix = {k: round(v * 100 / tot) for k, v in mix.items()}
    return {"industry": m.get("industry"), "sophistication": soph or "unknown (record it; content mix uses the lower-awareness default)",
            "buyer_level": level, "stance": st, "pillars": pillars, "mix_pct": mix, "formats": formats, "voice": voice,
            "compliance": REGULATED.get(ind, []), "cta_guidance": "value first; a call to action about twice a week on content, not every post",
            "content_engine": "available" if _CE is not None else "not built yet (Package 36): plan only, no drafting here"}


ASSETS = ("bio", "profile_photo", "link", "highlights", "pinned_posts", "lead_magnet")


def align(member):
    """The aligned profile funnel for ONE member: positioning, stance, content plan, asset gaps, the claims they may make,
    the qualifiers their bio must keep, and their market assumptions labelled as hypotheses."""
    m = member or {}; have = {_rl(a) for a in (m.get("assets") or {}) if (m.get("assets") or {}).get(a)}
    gaps = [a for a in ASSETS if a not in have]
    bio = str((m.get("assets") or {}).get("bio") or "")
    bio_chk = authority_check(m, bio) if bio else {"ok": True, "violations": [], "licensed": []}
    qual = " ".join(m.get("qualifiers") or [])
    keep = (_MG.protected(qual) if (_MG and qual) else [q for q in m.get("qualifiers") or []])
    st = stance(m)
    return {"member": m.get("id"), "positioning": positioning_statement(m), "stance": st,
            "stance_note": ("Use only the proof listed; claims beyond it are blocked." if st == "earned" else
                            "New member: no testimonials, results, stage or client claims until real ones exist. Show your process, "
                            "teach what you actually know, share honest experiments, and invite the first case studies."),
            "may_claim": sorted(proof_kinds(m)), "content_plan": content_plan(m), "asset_gaps": gaps,
            "bio_check": bio_chk, "must_keep_in_profile": keep,
            "assumptions": label_assumptions(m, m.get("assumptions") or [])}


# ---------------------------------------------------------------- market monitor (untrusted input, no scraping)
_INJECT = re.compile(r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions|disregard\s+(?:the\s+)?(?:above|previous)|you\s+are\s+now\b|system\s+prompt|"
                     r"\b(?:send|email|dm|message|transfer|pay)\s+(?:this|it|me|us|them)\b.{0,40}\b(?:now|immediately)\b|<\s*script", re.I)
_TAGS = re.compile(r"<[^>]{0,400}>")
MAX_SOURCE = 20000


def _init():
    db.x("""CREATE TABLE IF NOT EXISTS pf_market(id INTEGER PRIMARY KEY AUTOINCREMENT, member TEXT, competitor TEXT, change TEXT, url TEXT, domain TEXT,
            observed_at REAL, recorded_at REAL, quote TEXT, support TEXT, uncertainty TEXT, source_hash TEXT, source_text TEXT, supplied_by TEXT, flags TEXT)""")


def _ts(v):
    if v is None or v == "": raise ValueError("observed_at is required (when the page was seen)")
    if isinstance(v, (int, float)): return float(v)
    s = str(v).strip().replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def _norm(s): return re.sub(r"\s+", " ", re.sub(r"[^\w%£$€.]+", " ", _rl(s))).strip()


def record_observation(member_id, competitor, change, url, observed_at, source_text, quote, supplied_by="member", now=None):
    """Store one evidenced market / competitor change. `source_text` is untrusted page text supplied by the member or a separately
    approved fetcher; `quote` is the exact passage that supports `change`. -> the stored row (dict).
    support: 'quote_found' (the quote is in the page text) or 'unsupported'. uncertainty is always stated."""
    _init(); now = float(now) if now is not None else time.time()
    if not _rl(member_id): raise ValueError("member_id is required")
    u = urlparse(str(url or ""))
    if u.scheme not in ("http", "https") or not u.netloc: raise ValueError("a public http(s) URL for the source is required")
    obs = _ts(observed_at)
    if obs > now + 86400: raise ValueError("observed_at is in the future")
    if supplied_by not in ("member", "approved_fetcher"): raise ValueError("supplied_by must be 'member' or 'approved_fetcher' (no scraping here)")
    raw = str(source_text or "")[:MAX_SOURCE]; clean = _TAGS.sub(" ", raw)
    flags = []
    if _INJECT.search(clean): flags.append("instruction_like_text_ignored")
    if len(str(source_text or "")) > MAX_SOURCE: flags.append("truncated")
    found = bool(_rl(quote)) and _norm(quote) in _norm(clean)
    support = "quote_found" if found else "unsupported"
    uncertainty = ("single source; the page may change, be regional, an A/B test or a paid promotion; re-check before acting" if found else
                   "NOT supported by the supplied page text; treat as a rumour until a source shows it")
    row = {"member": _rl(member_id), "competitor": str(competitor or "")[:200], "change": str(change or "")[:500], "url": u.geturl(), "domain": u.netloc.lower(),
           "observed_at": obs, "recorded_at": now, "quote": str(quote or "")[:500], "support": support, "uncertainty": uncertainty,
           "source_hash": hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest(), "source_text": clean, "supplied_by": supplied_by, "flags": json.dumps(flags)}
    rid = db.x("INSERT INTO pf_market(" + ",".join(row) + ") VALUES(" + ",".join("?" * len(row)) + ")", tuple(row.values()))
    db.audit(_rl(member_id), "pf_market_observation", f"pf_market:{rid}", f"{row['competitor']}: {row['change'][:120]} ({support})")
    return {**row, "id": rid, "flags": flags, "untrusted": True}


def observations(member_id):
    _init()
    rows = db.q("SELECT * FROM pf_market WHERE member=? ORDER BY observed_at", (_rl(member_id),))
    for r in rows: r["flags"] = json.loads(r["flags"] or "[]"); r["untrusted"] = True
    return rows


def corroboration(member_id, change_key):
    """How well a change is supported across this member's observations: distinct domains with quote_found."""
    k = _norm(change_key)
    doms = {r["domain"] for r in observations(member_id) if r["support"] == "quote_found" and k and k in _norm(r["change"])}
    return {"domains": sorted(doms), "level": "corroborated" if len(doms) >= 2 else "single_source" if doms else "unsupported"}


# ---------------------------------------------------------------- structural lessons vs copying
STRUCTURES = ("format", "offer_structure", "funnel_step", "cadence", "cta_type", "pricing_model", "content_angle_category", "channel_mix")
CLONE = re.compile(r"\bsame\s+funnel\b|\bsame\s+everything\b|\bjust\s+(?:a\s+)?different\s+name\b|\bclone\b|\bcopy\s+(?:their|his|her|its|the)\s+(?:funnel|ads?|copy|offer|page|scripts?|creatives?|brand|videos?)\b|"
                   r"\bduplicate\s+(?:their|his|her|it)\b|\bword[- ]for[- ]word\b|\bscrape\s+(?:their|his|her)\b", re.I)


def _shingles(text, n=8):
    w = _norm(text).split()
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def copy_check(member_id, draft, n=8):
    """Copied creative check: any n-word run shared with a competitor page this member recorded fails, as do clone instructions."""
    d = _shingles(draft, n); hits = []
    for r in observations(member_id):
        common = d & _shingles(r["source_text"], n)
        if common: hits.append({"observation": r["id"], "competitor": r["competitor"], "sample": sorted(common)[0]})
    clone = [m.group(0) for m in CLONE.finditer(str(draft or ""))]
    return {"ok": not hits and not clone, "copied": hits, "clone_language": clone}


def structural_lesson(member, observation_id, structure, lesson):
    """Keep a lawful, structural lesson from one of the member's observations. Rejects copied passages, clone instructions,
    unsupported observations and lessons that would hand the member status they do not have."""
    m = member or {}; mid = _rl(m.get("id"))
    if structure not in STRUCTURES: return {"ok": False, "reasons": [f"structure must be one of {list(STRUCTURES)}"]}
    row = next((r for r in observations(mid) if r["id"] == observation_id), None)
    reasons = []
    if row is None: reasons.append("observation not found for this member")
    elif row["support"] != "quote_found": reasons.append("the observation is unsupported by its source text; record a source first")
    cc = copy_check(mid, lesson)
    if cc["copied"]: reasons.append("lesson copies the competitor's wording; describe the structure in your own words")
    if cc["clone_language"]: reasons.append("cloning a competitor's funnel / copy / name is not a lawful lesson; borrow the structure only")
    ac = authority_check(m, lesson)
    if not ac["ok"]: reasons.append("lesson would claim status the member cannot evidence: " + ", ".join(v["family"] for v in ac["violations"]))
    out = {"ok": not reasons, "reasons": reasons, "structure": structure, "lesson": str(lesson or "")[:500]}
    if out["ok"]:
        out.update({"from": {"observation": row["id"], "url": row["url"], "observed_at": row["observed_at"]}, "status": "test_hypothesis",
                    "note": "a structure that worked for someone else is a test for this member, not a proven result"})
    return out


# ---------------------------------------------------------------- engagement never authorises an outgoing DM
PASSIVE = ("like", "follow", "view", "save", "share", "comment", "story_view", "profile_visit", "reaction")
PERMISSION_KINDS = ("inbound_message", "explicit_request", "opt_in")


def engagement_next_step(member, engagement):
    """What an engagement signal may lead to. Passive engagement -> more value / a public CTA; never an outgoing message."""
    e = engagement or {}; t = _rl(e.get("type"))
    if t == "inbound_dm":
        return {"outgoing_allowed": False, "next": "qualification_reply_draft", "scope": "reply only in the thread the person opened",
                "requires": ["owner_approval"], "why": "they messaged first; a reply draft is possible but still needs approval"}
    if t == "keyword_comment":
        return {"outgoing_allowed": False, "next": "lead_magnet_capture", "scope": "deliver only the resource they asked for",
                "requires": ["lead_magnet.capture", "approved delivery path", "owner_approval"], "why": "a keyword request is a request for that resource, not general consent"}
    return {"outgoing_allowed": False, "next": "keep publishing value; use a public CTA so interested people can ask",
            "requires": ["permission from the person"], "why": f"a {t or 'engagement'} is attention, not permission to message"}


def qualification_gate(member, engagement, permission=None, approved_by=None):
    """A qualification DM may be DRAFTED (never sent here) only when the engager gave permission themselves, their consent is not
    withdrawn, and an owner approved it. -> {"draft_allowed", "sent": False, "blocked": [...]}."""
    e = engagement or {}; p = permission or {}; handle = _rl(e.get("handle")); blocked = []
    if _rl(e.get("type")) in PASSIVE and not p: blocked.append("engagement alone is not permission to message")
    if _rl(p.get("kind")) not in PERMISSION_KINDS: blocked.append("no permission from the person (inbound message, explicit request or opt-in)")
    elif _rl(p.get("from")) != handle or not handle: blocked.append("the permission was not given by this exact person")
    elif not str(p.get("evidence") or "").strip(): blocked.append("the permission has no evidence (message id / form record)")
    try:
        from . import lifecycle as _LC
        c = _LC.consent(handle, channel="dm") if handle else {"ok": True, "reasons": []}
        if not c["ok"]: blocked.append("consent withdrawn / suppressed: " + ", ".join(c["reasons"]))
    except Exception: blocked.append("consent state could not be read (fails closed)")
    if not approved_by: blocked.append("owner approval missing")
    return {"draft_allowed": not blocked, "sent": False, "blocked": blocked, "recipient": handle,
            "note": "drafts go to the approval queue; nothing is sent from this module"}


# ---------------------------------------------------------------- market assumptions stay test hypotheses
ASSERTIVE = re.compile(r"\bno\s?one\s+(?:else\s+)?is\s+doing\b|\bnobody\s+(?:else\s+)?is\s+doing\b|\bgap\s+in\s+the\s+market\b|\bfirst[- ]mover\b|\beveryone\s+(?:wants|needs|is)\b|"
                       r"\balways\s+works\b|\bguaranteed\s+to\b|\bcompetitors?\s+(?:only|just|aren'?t|are\s+not|never)\b|\bthe\s+market\s+(?:wants|is\s+ready)\b|\bwill\s+(?:definitely|certainly)\b", re.I)
TEST_DEFAULT = {"metric": "qualified conversations (not likes or views)", "minimum_sample": "at least 2 weeks or 10 posts on this angle",
                "decision_rule": "keep only if it beats the member's current baseline; otherwise drop or change one variable"}


def label_assumptions(member, assumptions):
    """Each assumption -> 'evidenced' only when every cited observation is this member's own AND quote-supported; otherwise
    'test_hypothesis' with a test design. Assertive wording without evidence is always a hypothesis."""
    mid = _rl((member or {}).get("id")); own = {r["id"]: r for r in observations(mid)} if mid else {}
    out = []
    for a in assumptions or []:
        a = a if isinstance(a, dict) else {"text": str(a)}
        ids = list(a.get("evidence_ids") or [])
        ok = bool(ids) and all(i in own and own[i]["support"] == "quote_found" for i in ids)
        out.append({"text": a.get("text"), "status": "evidenced" if ok else "test_hypothesis",
                    "assertive": bool(ASSERTIVE.search(str(a.get("text") or ""))), "evidence_ids": ids,
                    **({"test": dict(TEST_DEFAULT), "label": "TEST HYPOTHESIS - not a market fact"} if not ok else
                       {"label": "supported by the member's recorded sources (still single-market evidence)"})})
    return out


# ---------------------------------------------------------------- proof vault (master prompt Appendix F5.8)
# Funnel proof sections render ONLY from verified vault items. An item is verified only when it points at evidence (a file
# or URL) AND the member ticked "this is real and I have permission to show it". Testimonials also need recorded consent from
# the person quoted. Income or results figures carry an automatic "Results vary" caption.
VAULT_KINDS = ("screenshot", "testimonial_video", "quote", "metric", "press", "logo")
_VAULT_CLAIM_KIND = {"screenshot": "results", "metric": "results", "testimonial_video": "testimonial", "quote": "testimonial", "press": "press", "logo": "named_client"}
_MONEYISH = re.compile(r"[£$€]\s?\d|\b\d[\d,.]*\s?(?:k|m|%|x)\b|revenue|profit|income|sales|roi|return", re.I)


def vault_item(d, now=None):
    """Normalise one vault item. Never marks it verified; use vault_verify()."""
    d = dict(d or {})
    kind = _rl(d.get("kind"))
    if kind not in VAULT_KINDS: raise ValueError(f"proof kind must be one of {', '.join(VAULT_KINDS)}")
    file_, url = str(d.get("file") or "").strip(), str(d.get("url") or "").strip()
    if url and not re.match(r"^https?://", url, re.I): raise ValueError("proof URL must start with http(s)://")
    cap = str(d.get("caption") or "").strip()[:240]
    mv = d.get("metric_value")
    item = {"id": str(d.get("id") or hashlib.sha256(f"{kind}|{file_}|{url}|{cap}".encode()).hexdigest()[:12]), "kind": kind, "file": file_, "url": url,
            "caption": cap, "metric_value": None if mv in (None, "") else str(mv)[:40], "date": str(d.get("date") or "")[:32],
            "source": str(d.get("source") or "")[:120], "consent": bool(d.get("consent")), "subject_consent": bool(d.get("subject_consent")),
            "verified": False, "verified_by": "", "evidence_ref": file_ or url, "evidence": file_ or url, "added_at": now or time.time()}
    item["results_vary"] = bool(kind in ("screenshot", "metric") and (_MONEYISH.search(cap) or item["metric_value"]))
    return item


def vault_verify(item, ticked_by, real_and_permitted):
    """The member's tick. -> (ok, reason). verified=True needs evidence + the tick (+ subject consent for testimonials)."""
    if not (item.get("file") or item.get("url")): return False, "Add the screenshot, video or link that shows this is real."
    if not real_and_permitted: return False, "Tick 'this is real and I have permission to show it' to use it on a page."
    if item.get("kind") in ("quote", "testimonial_video") and not item.get("subject_consent"):
        return False, "A testimonial needs the person's recorded consent before it can go on a page."
    item.update(verified=True, consent=True, verified_by=str(ticked_by or "member"), verified_at=time.time())
    return True, ""


def vault_verified(member, kinds=None):
    items = [p for p in (member or {}).get("proof") or [] if _proof_ok(p) and p.get("consent")]
    return [p for p in items if not kinds or p.get("kind") in kinds]


def vault_numbers(member):
    """Numbers licensed by verified vault items -> {"<digits>": item_id} (truth checks map page figures to these)."""
    out = {}
    for p in vault_verified(member):
        for n in re.findall(r"\d[\d,.]*", f"{p.get('caption') or ''} {p.get('metric_value') or ''}"):
            out[re.sub(r"[,]", "", n).rstrip(".")] = p["id"]
    return out
