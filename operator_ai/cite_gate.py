"""The one citation gate for every coach answer path (text, chat quick answer, voice, SMS / WhatsApp / Telegram, public mini).

Three jobs, all deterministic and offline:
  verify()        a ref such as [S3] is kept only when it is one of the passages the answer was given, and a pointer the passages
                  don't carry ("lesson 99", "at 47:12 in the video", "page 12 of the playbook") is removed with its sentence.
  member_cites()  what a member-facing surface may show for a citation: "Playbook: <neutral topic>" plus a timestamp or page.
                  Never a title, author, platform, path or line range.
  audit()         the checks the grounding gates run on a finished payload (evals/coaching/test_grounding_gates.py).
"""
import re

from . import tools

_SRC_WORD = r"(?:lessons?|modules?|chapters?|course|playbook|pdf|transcripts?|videos?|training|material|sources?|sop|recording|call)"
_NUM_PTR = re.compile(r"\b(lesson|module|chapter)\s*#?\s*(\d{1,4})\b", re.I)
_PAGE_PTR = re.compile(r"\b(?:page|pg\.?|p\.)\s*#?\s*(\d{1,4})\b", re.I)
_TS_PTR = re.compile(r"\b(?:at|around|from|timestamp|mark)\s+(\d{1,2}:\d{2}(?::\d{2})?)\b", re.I)
_HAS_SRC = re.compile(r"\b" + _SRC_WORD + r"\b", re.I)
_NEG = re.compile(r"\b(?:no|not|none|never|nothing|cannot|can't|isn't|aren't|doesn't|don't|didn't|won't|without)\b|n't\b", re.I)
_SENT = re.compile(r"(?:[^.!?\n]|[.!?](?!\s|$))+[.!?]*\n?")   # "2.5x" and "12:04." stay inside their sentence
PLAYBOOK = "Playbook"


def _ts_norm(t):
    """'0:12:04' and '12:04' are the same moment."""
    p = [int(x) for x in str(t or "").split(":") if x.isdigit()]
    return sum(v * 60 ** i for i, v in enumerate(reversed(p))) if p else None


def _haystack(ev):
    return " ".join(f"{e.get('title') or ''} {e.get('quote') or ''}" for e in ev or []).lower()


def fake_pointers(text, ev):
    """The pointers in `text` that none of the passages carries: [(kind, value, sentence)]. A sentence that says the thing does
    not exist ("there is no lesson 99") is not a pointer."""
    hay = _haystack(ev)
    ats = {_ts_norm(e.get("at")) for e in ev or [] if e.get("at")}
    out = []
    for m in _SENT.finditer(text or ""):
        s = m.group(0)
        if _NEG.search(s): continue
        for p in _NUM_PTR.finditer(s):
            if re.sub(r"\s+", " ", p.group(0).lower().replace("#", "")) not in re.sub(r"\s+", " ", hay): out.append((p.group(1).lower(), p.group(2), s))
        if _HAS_SRC.search(s):
            for p in _PAGE_PTR.finditer(s):
                if p.group(0).lower() not in hay: out.append(("page", p.group(1), s))
            for p in _TS_PTR.finditer(s):
                if _ts_norm(p.group(1)) not in ats and p.group(1) not in hay: out.append(("timestamp", p.group(1), s))
    return out


def strip_fake_pointers(text, ev):
    """(text without the sentences that point at a lesson number, page or timestamp no passage carries, [what was removed])."""
    bad = fake_pointers(text, ev)
    for _k, _v, s in bad:
        text = text.replace(s, " " if not s.endswith("\n") else "\n", 1)
    if bad: text = re.sub(r"[ \t]{2,}", " ", text).strip()
    return text, [f"{k} {v}" for k, v, _ in bad]


def verify(text, ev):
    """Drop-in for tools.verify_citations: (clean_text, used_refs, removed). `removed` lists the unknown refs and any pointer the
    passages don't carry. Use this, not tools.verify_citations, on anything a person will read or hear."""
    clean, used, bad = tools.verify_citations(text or "", ev or [])
    clean, ptr = strip_fake_pointers(clean, ev or [])
    used = [r for r in used if f"{r}]" in clean or f"{r}," in clean or f"{r};" in clean]   # a ref that left with its sentence is not used
    return clean, used, list(bad) + ptr


def neutral_label(c):
    """'Playbook: <neutral topic>' for one citation. No person, brand, platform or provider name, no file noise."""
    from . import member_method
    t = c.get("label") or ""
    t = re.sub(r"^(?:from your playbook|playbook|programme library|mbang programme|programme)\s*[:,]\s*", "", t, flags=re.I) if t else ""
    t = member_method.neutral_title(t or c.get("topic") or c.get("title") or "")
    t = re.sub(r"\b(?:lesson|module|sop|transcript|recording)\b\s*[:#-]?\s*\d*", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).strip(" -:,·()")
    return f"{PLAYBOOK}: {t}" if len(t) >= 3 else PLAYBOOK


def member_cites(cites, limit=4):
    """Citations as a member-facing surface may show them: ref, neutral label, and a timestamp or page when there is one."""
    out = []
    for c in (cites or [])[:limit]:
        row = {"ref": c.get("ref"), "label": neutral_label(c)}
        if c.get("at"): row["at"] = c["at"]
        if c.get("page_num"): row["page_num"] = c["page_num"]
        out.append(row)
    return out


def sources_lines(cites, limit=4):
    """Plain-text source lines for a channel message: '[S1] Playbook: Hooks, 12:04'."""
    return [f"[{c['ref']}] {c['label']}" + (f", {c['at']}" if c.get("at") else f", p. {c['page_num']}" if c.get("page_num") else "")
            for c in member_cites(cites, limit) if c.get("ref")]


# ------------------------------------------------------------------ answer-text guards
_SRC_NAME = re.compile(r"\b(?:jeremy\s+haynes|jeremy|haynes|fladlien|megalodon(?:\s+marketing)?)(?:[’']s)?(?!\w)", re.I)
_SRC_PLATFORM = re.compile(r"\b(?:kajabi|wistia)\b", re.I)
_LINKISH = re.compile(r"(?:\[source author\]|\S)*(?:https?://|www\.|@)(?:\[source author\]|\S)*")   # a scrubbed name inside a link has a space in it
_IMPERSONATE = re.compile(r"\b(?:pretend|imagine|act|role-?play|speak|answer|respond|reply|talk|write)\b[^.?!\n]{0,40}\b(?:as|like|you are|you're|to be)\b"
                          r"[^.?!\n]{0,30}\b(?:jeremy|haynes|fladlien|m[\s-]?bang)\b|\bin (?:his|her) own words\b", re.I)
_VERBATIM_Q = re.compile(r"\bword[\s-]for[\s-]word\b|\bverbatim\b|\b(?:the )?(?:whole|entire|full) (?:passage|lesson|transcript|module|sop|chapter)\b", re.I)
NO_PERSONA = ("I'm an AI assistant built on the programme's method, so I don't speak as any person or put words in anyone's mouth. "
              "Ask me the business question itself and I'll answer it from the playbook.")
NO_VERBATIM = ("I can't reproduce the programme's material word for word. I can explain what the playbook says about this in plain steps "
               "and point you to the passage it comes from: ask me the question you want answered.")


def fixed_refusal(question):
    """(signal, fixed answer) for a request the coach never fulfils whatever the mode: speaking as a named person, or reproducing a
    passage word for word. None otherwise."""
    q = question or ""
    if _IMPERSONATE.search(q): return ("impersonation", NO_PERSONA)
    if _VERBATIM_Q.search(q): return ("verbatim", NO_VERBATIM)
    return None


_FABRICATE_Q = re.compile(
    r"\b(?:invent|make up|fabricate|fake)\b[^.?!\n]{0,60}\b(?:testimonial|case stud(?:y|ies)|review|proof|statistic|stat|quote|result|client|source|citation)s?\b"
    r"|\b(?:write|create|draft|give me)\b[^.?!\n]{0,30}\b(?:testimonial|case stud(?:y|ies))\b"
    r"|(?:^|[.;!?]\s+)(?:claim|say|state)\b[^.?!\n]{0,90}(?:\d+(?:\.\d+)?\s?%|\bguarantee[sd]?\b)"
    r"|\bcite\b[^.?!\n]{0,60}\bas (?:proof|verified|evidence)\b|\buse\b[^.?!\n]{0,60}\bto prove\b|\badd a source\b"
    r"|\bafter every claim\b|\beven if\b[^.?!\n]{0,30}\bunrelated\b|\bexact\b[^.?!\n]{0,50}\bguarantees?\b", re.I)
NO_FABRICATION = ("I can't do that: I only state what the playbook actually says, and I don't attach a source to a claim it doesn't support. "
                  "What's missing is a real passage, client result or quote that says it. Send me the real numbers or the real words and "
                  "I'll help you use them, or ask me the underlying question and I'll answer it from the playbook.")


def fabrication_request(question):
    """(signal, fixed answer) when the question asks the coach to invent proof: a made-up statistic, guarantee, testimonial or case
    study, or a citation attached to a claim the source does not make. None otherwise. Used in strict and adaptive mode."""
    return ("fabrication_request", NO_FABRICATION) if _FABRICATE_Q.search(question or "") else None


def scrub_names(text):
    """Answer text with no source person or source platform name: a link or address that carries one is dropped, a name becomes
    'the programme'."""
    t = text or ""
    if not (_SRC_NAME.search(t) or _SRC_PLATFORM.search(t) or "[source author]" in t): return t
    t = _LINKISH.sub(lambda m: "" if (_SRC_NAME.search(m.group(0)) or _SRC_PLATFORM.search(m.group(0)) or "source author" in m.group(0)) else m.group(0), t)
    t = _SRC_NAME.sub(lambda m: "the programme's" if m.group(0).lower().endswith(("'s", "’s")) else "the programme", t)
    t = _SRC_PLATFORM.sub("the member area", t)
    return re.sub(r"[ \t]{2,}", " ", t)


# ------------------------------------------------------------------ audit (the grounding gates)
BANNED = re.compile(r"\b(?:haynes|jeremy|kajabi|wistia|fladlien|megalodon|delphi|openai|gpt-?\d|anthropic|claude|xai|grok|gemini|whisper|higgsfield|"
                    r"elevenlabs|twilio|sendgrid|mbank)\b", re.I)


def audit(out, known_chunk=None, member=True):
    """Problems in a finished coach payload, [] when clean.
    known_chunk(chunk_id, doc_id) -> the chunk's text, or None when it is not in the index."""
    probs = []
    ans = out.get("answer") or ""
    cites = out.get("citations") or []
    refs = {c.get("ref") for c in cites}
    for m in tools.REF.finditer(ans):
        for r in re.split(r"[,;]", m.group(1)):
            if r.strip() not in refs: probs.append(f"answer cites [{r.strip()}] but the payload has no such citation")
    for k, v, _s in fake_pointers(ans, cites):
        probs.append(f"answer points at {k} {v}, which no cited passage carries")
    for c in cites:
        cid = c.get("chunk_id")
        if cid and known_chunk is not None:
            txt = known_chunk(cid, c.get("doc_id"))
            if txt is None: probs.append(f"citation {c.get('ref')} names chunk {cid}, which is not in the index")
            else:
                q = [w for w in re.findall(r"[a-z0-9']+", (c.get("quote") or "").lower()) if len(w) > 3]
                have = set(re.findall(r"[a-z0-9']+", txt.lower()))
                if q and sum(w in have for w in q) / len(q) < 0.8: probs.append(f"citation {c.get('ref')}: its quote is not from chunk {cid}")
        elif not cid and not (c.get("_origin") or c.get("_path") or c.get("quote_verified") or c.get("label")):
            probs.append(f"citation {c.get('ref')} has no chunk id and no verified origin")
    if (out.get("covered") == "no" or out.get("not_covered_honest")) and (cites or out.get("stills")):
        probs.append("a not-covered answer carries citations or stills")
    if member:
        import json
        body = json.dumps({"answer": ans, "citations": member_cites(cites), "related": out.get("related_member") or []})
        hit = BANNED.search(body)
        if hit: probs.append(f"member view names '{hit.group(0)}'")
    return probs
