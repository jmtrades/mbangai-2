"""A2/A3 (CLAUDE_MASTER_FINAL, 20 Nov): ONE output choke point for member- and prospect-visible text.

guard(text, profile, member_text) runs, in order:
  1. story_guard.scrub_stories   - invented first-person / client stories -> one marked slot
  2. claim_check.check           - invented results, backstory, guarantees, scarcity, prices, value stacks, "say something like
                                   '<person, age, result>'" -> the WHOLE claim sentence (and its follow-ons) becomes one slot
  3. hygiene                     - no dangling "[" fragments, no unbalanced brackets, no doubled/adjacent duplicate slots, no raw
                                   profile line glued into prose, no "Add: rewrite:" leftovers

It is called on every answer path (coach AI, rules-only, saved replays, fallbacks, builders, reviews, outreach) through
guard_answer(out) / guard(text). Nothing here calls a model. Returns (text, slots, removed) where removed counts claims taken out."""
import re

from . import claim_check as _cc, guard_events

OUTCOME = "what your offer helps them do, in your own words"
_DANGLING = re.compile(r"\[[^\]\n]*$")
_SLOT = re.compile(r"_\(add ([^)]*)\)_")
_ADJ = re.compile(r"(_\(add [^)]*\)_)([\s.;,]*)(_\(add [^)]*\)_)")
_SENT = re.compile(r"(?<=[.!?])\s+")


def _key(slot_text):
    w = re.sub(r"\b(?:your|the|a|an|real|actual|own|one|true|or|remove|it|leave|this|part|out|here|add|permissioned|in|words|their)\b", " ", slot_text.lower())
    return " ".join(sorted(set(re.findall(r"[a-z]{3,}", w))))


def _same(a, b):
    ka, kb = set(_key(a).split()), set(_key(b).split())
    return bool(ka and kb) and (ka <= kb or kb <= ka)


def _dedupe_slots(line):
    """'The real deadline is _(add real deadline)_. _(add your real deadline, or remove it)_' -> one slot, the fuller wording."""
    for _ in range(4):
        m = None
        for m_ in _ADJ.finditer(line):
            if _same(m_.group(1)[6:-2], m_.group(3)[6:-2]): m = m_; break
        if not m: break
        keep = m.group(1) if len(m.group(1)) >= len(m.group(3)) else m.group(3)
        line = line[:m.start()] + keep + line[m.end():]
    # a sentence whose only content is a slot restated around another copy of the same slot
    parts, out = _SENT.split(line), []
    for p in parts:
        slots = _SLOT.findall(p)
        if out and slots and len(slots) == 1:
            prev = _SLOT.findall(out[-1])
            bare = _SLOT.sub("", p).strip(" .;:,-")
            if prev and _same(prev[-1], slots[0]) and len(bare.split()) <= 6:
                if len(slots[0]) > len(prev[-1]): out[-1] = out[-1].replace(f"_(add {prev[-1]})_", f"_(add {slots[0]})_")
                continue
        out.append(p)
    return " ".join(out)


def _profile_strings(profile):
    out = []
    for v in (profile or {}).values():
        if isinstance(v, str) and len(v.strip()) >= 20 and not re.search(r"://|^www\.|@|^\S+\.\w{2,}/", v.strip()):   # a link is meant to stand alone
            out.append(v.strip())
    return out


def hygiene(text, profile=None):
    """-> (text, fixes). Fixes broken output the model or an earlier pass left behind. Never ships a dangling bracket."""
    if not text: return text, 0
    fixes, out, fence = 0, [], False
    profs = _profile_strings(profile)
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if fence or not line.strip(): out.append(line); continue
        if re.fullmatch(r"\s*(?:\w+\s*=\s*\[|\d+(?:,\s*\d+)*\])\s*", line):
            out.append(line)
            continue
        orig = line
        line = re.sub(r"\[(\d{1,3}\s*[-–]\s*\d{1,3}s)(?![\w\]])", r"[\1]", line)
        line = re.sub(r"(?:\bAdd:\s*)?\brewrite:\s*[^.\n|]*\.?", "", line, flags=re.I)   # "Add: rewrite: no guarantee" leftovers
        # a raw profile value glued into prose ("…(online fitness coaching), UK He switched…")
        for pv in profs:
            i = line.find(pv)
            if i >= 0:
                after = line[i + len(pv):i + len(pv) + 3]
                before = line[:i].rstrip()
                glued_after = bool(re.match(r"\s+[A-Z]", after))
                alone = not before or before.endswith((".", "!", "?", ":", "-", "*", "#"))
                if glued_after or (alone and not line[i + len(pv):].strip(" .")):
                    line = (line[:i] + line[i + len(pv):]).replace("  ", " ")
        # an unbalanced "[" (a truncated placeholder: "…lets busy UK dads [") -> the whole sentence becomes one slot
        if "[" in line:
            sents = _SENT.split(line)
            for j, s in enumerate(sents):
                opens, closes = s.count("["), s.count("]")
                if opens > closes or _DANGLING.search(s):
                    sents[j] = _cc.slot(OUTCOME)
            line = " ".join(sents)
        if line.count("]") > line.count("["): line = re.sub(r"(?<!\[)\](?!\()", "", line, count=line.count("]") - line.count("["))
        line = _dedupe_slots(line)
        line = re.sub(r"\s{2,}", " ", line).rstrip() if line.strip() else ""
        if line != orig: fixes += 1
        if line.strip(): out.append(line)
    return "\n".join(out), fixes


import contextvars
PROFILE = contextvars.ContextVar("output_guard_profile", default=None)   # the current member's profile, set by the answer path


def use_profile(username):
    """Set the current member's profile for guard() calls in this context (returns the token for PROFILE.reset)."""
    try:
        from . import fallback as _fb
        return PROFILE.set(_fb.member_profile(username or "") or {})
    except Exception:
        return PROFILE.set({})


_DOMAIN = re.compile(r"(?<![\w@.-])(?:https?://)?(?:[\w-]+\.)+(?:com|co\.uk|io|net|org|ai)\b(?::\d+)?(?:/[^\s)\]]*)?", re.I)


def grounded_domains(text, evidence):
    from urllib.parse import urlsplit
    from . import config, webapp_chat
    origins = None
    def replace(m):
        nonlocal origins
        if "/s/" in m[0] or "/api/assistant/" in m[0]:
            link = urlsplit(m[0])
            if (link.path.startswith("/s/") or re.fullmatch(r"/api/assistant/(?:sites|vslfunnel|webinar)/[\w/-]+/(?:zip|download\.zip)", link.path)) and link.scheme in ("https", "http"):
                if origins is None:
                    origins = {(u.scheme, u.netloc.lower().removeprefix("www.")) for u in map(urlsplit, (
                        "https://mbangai.com", getattr(config, "PUBLIC_BASE_URL", "") or "", webapp_chat._base()))}
                if (link.scheme, link.netloc.lower().removeprefix("www.")) in origins:
                    return m[0]
        host = re.sub(r"^https?://(?:www\.)?|^www\.", "", m[0], flags=re.I).split("/")[0]
        if re.search(r"(?<![\w-])" + re.escape(host) + r"(?![\w.-]?\w)", evidence, re.I):
            return m[0]
        return "your website"
    return _DOMAIN.sub(replace, text)


def guard(text, profile=None, member_text="", *, fragment=False):
    """-> (text, slots, removed). The one pass every member/prospect-visible text goes through. With no profile known (None and none
    set for this context) prices are left alone (we can't tell the member's own from an invented one); every other claim is checked."""
    if not text or not isinstance(text, str): return text, [], 0
    t = text
    if profile is None: profile = PROFILE.get()
    try:
        from . import story_guard as _sg
        member_text = member_text or _sg.MEMBER_TEXT.get() or ""
        t = _sg.scrub_stories(t, member_text or None)
    except Exception:
        guard_events.crashed("story_guard")
    if _DOMAIN.search(t):
        from . import turn_evidence
        sources = getattr(turn_evidence.CURRENT.get(), "sources", ())
        t = grounded_domains(t, "\n".join([str(profile or {}), member_text or "", *sources]))
    t, slots = _cc.check(t, profile or {}, member_text or "", money=profile is not None)
    removed = len(_SLOT.findall(t)) - len(_SLOT.findall(text))
    try:   # item 6: "consistently gets them 20lbs lighter" is a result nobody gave us, taken out whole; each DM on its own line
        from . import copy_proof as _cp, copy_repair as _cpr
        t = _cp.drop(t, member_text or "", profile)
        from . import case_proof as _csp
        t = _csp.drop(t, member_text or "")   # item 15: results in number words, and a saved client used as proof for someone else
        if not fragment: t = _cpr.dm_lines(t)
    except Exception:
        guard_events.crashed("copy_proof")
    t, _ = hygiene(t, profile)
    try:   # t980u: a rate the member never gave ("at 25% close", "assuming a 25% close rate") is an example to replace, never stated as theirs
        from . import coach_followup as _cfu
        t = _cfu.label_assumptions(t, (member_text or "") + " " + _cfu.profile_rates(profile))
    except Exception:
        guard_events.crashed("label_assumptions")
    added = [s for s in _SLOT.findall(t) if f"_(add {s})_" not in text]
    slots = list(dict.fromkeys(slots + added))
    removed = max(removed, len(set(added)))
    try:
        from . import story_guard as _sg
        story_slots = [x for x in (_sg.PLACEHOLDER, _sg.CLIENT_PLACEHOLDER) if x in t and x not in text]
    except Exception:
        story_slots = []
    removed = max(0, removed) + len(story_slots)
    try:   # A15: never show empty headings / "Label:" items or dangling fragments. fix-all P0-4: no cut-short notice here: this pass also
        from . import completeness as _cm   # runs on streamed segments and previews, so completeness is decided once on the saved deliverable
        t = _cm.hygiene(t)
        if not fragment:
            t, _ = _cm.tidy(t)
        t = _cm.repair(t)   # C-19: renumber a list a removal left with a gap; close "to and" joints
    except Exception:
        guard_events.crashed("completeness")
    try:   # C-10 / N-1: never a claim about which AI model runs the assistant, never a model comparison
        from . import identity_q as _iq
        t = _iq.strip_model_claims(t)
    except Exception:
        guard_events.crashed("identity")
    return t, list(dict.fromkeys(slots + [s.strip("[]") for s in story_slots])), removed


_PROOF_FIELDS = (("testimonials", ("proof", "testimonials", "case_studies"), "testimonials or client results"),
                 ("origin", ("story", "origin_story", "about"), "origin story"),
                 ("guarantee", ("guarantee", "guarantee_terms", "refund_policy"), "guarantee or refund terms"),
                 ("deadline", ("deadline", "close_date", "cart_close", "cohort_close", "spots"), "deadline, cart close or limited spots"),
                 ("bonuses", ("bonuses", "bonus"), "bonuses"))


def empty_proof(profile):
    """The proof fields this member has NOT got on file (labels), in a fixed order."""
    p = profile or {}
    return [lab for _k, keys, lab in _PROOF_FIELDS if not any(str(p.get(k) or "").strip() for k in keys)]


def proof_facts(profile):
    """A3.1: the fact block for webinar / VSL / funnel / ad / outreach prompts. Lists exactly the empty proof fields, so the model
    writes one marked [slot: ...] instead of inventing them."""
    miss = empty_proof(profile)
    if not miss: return ""
    return ("\nFACTS ON FILE: this member has NO " + ", NO ".join(miss) + " on file. For each of these write ONE line on its own, exactly "
            "'[slot: <what they should add>]', and nothing around it: no invented person, age, place, result, before/after, backstory, "
            "guarantee, deadline, scarcity, bonus or value. Never write 'say something like' followed by an example person or result.\n")


ANSWER_KEYS = ("answer", "text", "reply", "draft", "rewrite", "body", "markdown", "content")


def guard_answer(out, profile=None, member_text=""):
    """Run guard() over a run/answer dict's member-visible text fields in place. Returns the dict."""
    if not isinstance(out, dict): return out
    total = 0
    for k in ANSWER_KEYS:
        v = out.get(k)
        if isinstance(v, str) and v.strip():
            nv, slots, removed = guard(v, profile, member_text)
            if nv != v:
                out[k] = nv; total += removed
                if slots: out["claims_flagged"] = list(dict.fromkeys(list(out.get("claims_flagged") or []) + slots))
    if total: out["claims_removed"] = int(out.get("claims_removed") or 0) + total
    return out
