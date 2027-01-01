"""P9 #3 / #36: one honest fallback wrapper. A template / built-in answer (no AI wrote it) costs 0 credits, says so plainly, and carries
ai:false. Every coach, chat, review, builder and agent fallback goes through mark() (or label() for plain text) so the member never pays
for, or mistakes, a template for an AI answer.

void_charge() cancels the credit charge of the one_charge() box the current answer is being counted in (coach answer or chat turn):
the tokens a failed AI attempt used are absorbed by the platform (the $ ledger still records real spend for the owner), the member is
not debited."""
import re
from contextvars import ContextVar

LABEL = "Built-in version (no AI used, no credits)"
MARK = f"_{LABEL}._"
# Texts the product's own templates start with (older wording kept so saved answers are recognised too).
_TEMPLATE = re.compile(r"^\s*(?:\*\*[^*\n]{0,200}\*\*\s*)?_?(?:Built-in version \(no AI used|Built-in method guidance|Quick reply \(the full AI writer"
                       r"|Your workspace docs don't cover this yet|This AI feature isn't switched on)", re.I)
_TEMPLATE_ANY = re.compile(r"standard webinar template \(a fallback\)|AI drafting is off in this workspace|This AI feature isn't switched on", re.I)


def is_template_text(text):
    t = text or ""
    return bool(_TEMPLATE.search(t) or _TEMPLATE_ANY.search(t))


def label(text):
    """The text with the plain built-in label first (once)."""
    t = text or ""
    if LABEL.lower() in t.lower(): return t
    return f"{MARK}\n\n{t}" if t else MARK


def void_charge():
    """Cancel the pending credit charge of the current one_charge() box (nothing is debited when it settles). Returns True if a box was voided."""
    done = False
    try:
        from . import usage
        act = usage._ACTION.get()
        if isinstance(act, dict): act["void"] = True; done = True   # a fixed-price build (usage.billed): released, not charged
        box = usage._ONE.get()
        if box is not None:
            with usage._ONE_LOCK:
                box["void"] = True; box["credits"] = 0
            done = True
    except Exception:
        pass
    return done


def void_reason(why):
    """G18: after void_charge(), say why on the open charge box, so the credits history gets a 0-credit "<what>: no charge (<why>)" row."""
    try:
        from . import usage
        box = usage._ONE.get()
        if box is not None and why:
            with usage._ONE_LOCK: box["void_reason"] = str(why)[:120]
            return True
    except Exception:
        pass
    return False


def mark(out, text_key="answer"):
    """Mark a dict result as a built-in fallback: ai False, visible label on the text, cost_credits 0, pending charge voided."""
    if not isinstance(out, dict): return out
    if isinstance(out.get(text_key), str): out[text_key] = label(out[text_key])
    out.update({"ai": False, "fallback": True, "fallback_label": LABEL, "cost_credits": 0})
    void_charge()
    return out


# ---------------------------------------------------------------- P9 addendum L1/L3: no bracketed placeholders for members
# A member never sees "[your client]", "[pain 1]" or "[your story here]". Known placeholders are filled from the member's own Business
# profile; anything the profile doesn't have becomes a plain, un-bracketed note saying what to add (never an invented value).
# Kept as they are: markdown links [text](url), task boxes [ ] / [x], and short source refs such as [1], [S2], [E14].
_PH = re.compile(r"\[(?!\s?\]|x\])([^\[\]\n]{2,80})\](?!\()")
# PR 61: a ready-to-copy draft (welcome email, webinar invite, cold DM) marks its own gaps on purpose: "Your link: [webinar link]". Set for the
# length of a chat turn that wrote one (Turn.keep_slots). Without it a member got the draft with every such sentence missing.
KEEP_SLOTS = ContextVar("draft_keeps_its_slots", default=False)
_REF = re.compile(r"^(?:[A-Z]{0,3}\d{1,4}|[A-Z]{1,3}-\d{1,4}|\d+(?:[,\-–]\s?\d+)*|DEMO|TEST|AI|PAUSED|ACTIVE)$")

def _prof_value(key, prof):
    v = prof.get(key)
    return str(v).strip() if v not in (None, "") else ""

def _pains(prof):
    raw = _prof_value("pain", prof)
    return [p.strip(" .") for p in re.split(r"(?:,(?!\d{3}(?!\d))|[;\n])|\band\b", raw) if p.strip(" .")] if raw else []

def placeholder_value(inner, prof):
    """The member's own value for one placeholder's inner text, or '' when their profile doesn't have it."""
    t = inner.strip().lower(); prof = prof or {}
    m = re.match(r"pain\s*(\d)", t)
    if m:
        ps = _pains(prof); i = int(m.group(1)) - 1
        return ps[i] if 0 <= i < len(ps) else ""
    table = (("business name", "business_name"), ("brand", "business_name"), ("company", "business_name"), ("your business", "business_name"),
             ("client", "avatar"), ("buyer", "avatar"), ("audience", "avatar"), ("ideal client", "avatar"), ("avatar", "avatar"), ("who it", "avatar"),
             ("niche", "niche"), ("market", "niche"), ("offer", "offer"), ("programme", "offer"), ("program", "offer"), ("product", "offer"),
             ("result", "result"), ("outcome", "result"), ("method", "mechanism"), ("mechanism", "mechanism"), ("pain", "pain"),
             ("timeframe", "timeframe_days"), ("booking link", "links"), ("link", "links"), ("website", "website"))
    for word, key in table:
        if word in t:
            v = _prof_value(key, prof)
            if key == "timeframe_days" and v: v = f"{v} days"
            return v
    return ""

def _note_for(inner):
    if re.match(r"\s*(?:your (?:real|actual|own)|real|a real)\b", inner, re.I): return f"_(add {inner.strip(' :.')[:80]})_"   # B3: the build's own slot wording
    t = re.sub(r"^(?:insert|add|your|e\.g\.)\s+", "", inner.strip(), flags=re.I).strip(" :.")
    if re.search(r"story|anecdote|experience", t, re.I): return "_(add one true moment from your own experience here; nothing is invented for you)_"
    if re.search(r"proof|testimonial|result|number|claim", t, re.I): return "_(add a real, permissioned result here, or leave this part out)_"
    return f"_(add {t[:60].lower()})_"

# B5 (c0c8e26a): stage directions in a script ("[pause 2s, look straight at camera]", "[start with warm, relatable tone, slight smile]")
# are not inputs the member owes us; they stay as italic directions and never reach "Needs your input". A bare "[placeholders]" /
# "[TBD]" token is model noise, not a question: it is dropped.
STAGE = re.compile(r"^\s*(?:\d{1,2}:\d{2}(?::\d{2})?\s*[-–—:]\s*)?(?:(?:start|open|end|close|finish)\s+(?:with|on)\b|pause\b|beat\b|look\b|lean\b|smile\b|slight\b|nod\b|laugh\b|gesture\b|point\b|"
                   r"hold\b|slow(?:ly)?\b|speed up\b|cut to\b|b-?roll\b|music\b|sfx\b|on[- ]screen\b|show (?:slide|the slide|screen)\b|next slide\b|click\b|"
                   r"(?:warm|calm|upbeat|serious|energetic|friendly|relaxed|conversational|excited|soft|firm)\b[^\]]{0,40}\btone\b|tone:|camera\b|to camera\b|"
                   r"(?:sit|stand|walk|turn)\b|breathe\b|eye contact\b|"
                   # A4 (20 Nov live): pace / tone / delivery directions ("start vulnerable, slower pace", "normal energy", "lean in")
                   r"(?:start|open|begin|go|get|stay|be|sound)\s+(?:vulnerable|soft(?:er)?|slow(?:er)?|quiet(?:er)?|calm(?:er)?|warm(?:er)?|honest|open|real|intimate|"
                   r"personal|serious|confident|excited|upbeat|high[- ]energy|low[- ]key|conversational)\b|(?:slower|faster|normal|steady|easy|relaxed) (?:pace|energy|tempo|voice)\b|"
                   r"(?:pace|energy|tempo|delivery|voice):|(?:normal|high|low|calm|big) energy\b|vulnerable\b|(?:lower|raise) (?:your )?voice\b|beat,|emphasi[sz]e\b|"
                   r"(?:smile|grin)s?\b|lean (?:in|forward|back)\b)", re.I)
_NOISE = re.compile(r"^\s*(?:placeholders?|tbd|tbc|todo|to do|xxx+|insert here|fill(?: me)? in|fill this in|blank|\.\.\.|…)\s*$", re.I)


# v5 P0-7: where a line of the positioning check came from (positioning._tag). It labels a value that is there; it is not a gap to fill.
_SOURCE_TAGS = {"your profile", "you said", "public, unverified", "the method", "worked out from your facts"}

def fill_placeholders(text, prof=None, place=True):
    """Replace every bracketed placeholder: the member's own value when the profile has it, else a plain 'add …' note.
    P0-2 (fix-all 81b79317): the note never stays inside a sentence. place=True hands the result to claim_check.place_slots, which
    drops the sentence (chat / prospect) or puts the slot on its own line (build, see claim_check.mode). place=False for one-line
    fields such as a title, where the caller decides."""
    if not text or "[" not in text: return _place(text) if place and text and "_(add " in text else text
    if place and KEEP_SLOTS.get(): return _PH.sub(lambda m: "" if _NOISE.match(m.group(1)) else m.group(0), text)
    # P0-2: a greeting merge field is not a gap to fill ("Hi [name]," shipped as "Hi Add: name,"): the greeting just loses the name
    text = re.sub(r"\b(Hi|Hey|Hello|Dear|Thanks|Thank you)\s+\[(?:first[ _]?name|name|their name|client name|lead name|prospect name)\]", r"\1", text, flags=re.I)
    if "[" not in text: return _place(text) if place and "_(add " in text else text
    asked_for_proof = False
    def rep(m):
        nonlocal asked_for_proof
        inner = m.group(1)
        if _REF.match(inner.strip()) or re.fullmatch(r"\d{1,3}\s*[-–]\s*\d{1,3}s", inner.strip()): return m.group(0)
        if inner.lower().startswith("http"): return m.group(0)
        if inner.strip() in _SOURCE_TAGS and re.match(r"\s*[-*] [^:\n]{2,90}: \S", text[text.rfind("\n", 0, m.start()) + 1:m.start()]): return m.group(0)
        if re.fullmatch("placeholders?", inner.strip(), re.I) and re.search(
                r"(?i)\b(?:fill|replace|edit|update|remove|complete|each|every|the|a|all|these|those|any|your)\s+$", text[:m.start()]):
            return inner.strip().lower()
        if _NOISE.match(inner): return ""
        if STAGE.match(inner): return f"_{inner.strip()}_"
        v = placeholder_value(inner, prof or {})
        note = v or _note_for(inner)
        if not v and "permissioned result" in note:
            if asked_for_proof: return ""
            asked_for_proof = True
        return note
    out = re.sub(r"(?<=\S) {2,}", " ", _PH.sub(rep, text))
    return _place(out) if place and "_(add " in out else out


def _place(text):
    try:
        from . import claim_check as _cc
        return _cc.place_slots(text)[0]
    except Exception:
        return text

_ADD_NOTE = re.compile(r"_\(add ([^)]{2,120})\)_")
_ADD_PLAIN = re.compile(r"\b(?:Add|add) (?:the|your) (date and time|date|time|booking link|link|price)\b")


def needs_input(text):
    """Live fix A7: what a finished build still needs from the member (the 'add ...' notes fill_placeholders left, and 'Add the
    date and time' style gaps), as short plain items. A build with any of these is not 'done': the member is asked for them."""
    t = text or ""
    out = [re.sub(r"\s*;.*$", "", m.group(1)).strip() for m in _ADD_NOTE.finditer(t)] + [m.group(1) for m in _ADD_PLAIN.finditer(t)]
    seen, res = set(), []
    for x in out:
        x = re.sub(r"^\s*\d+:\d{2}(?::\d{2})?\s*[-–—]\s*", "", x)
        if re.search(r"(?i)\b(?:smile|look at the camera|face camera|high energy|stand tall)\b", x): continue
        if STAGE.match(x) or _NOISE.match(x): continue   # B5: directions and noise are not inputs
        if all(STAGE.match(p.strip()) for p in re.split(r"[,;]", x) if p.strip()): continue   # A4: "start vulnerable, slower pace"
        b = re.fullmatch(r"\s*(?:your\s+)?bonus\s*#?\s*(\d)\s*", x, re.I)   # A4: a bare "bonus 1" says what is needed
        if b: x = f"your bonus {b.group(1)}: what it is and its real value, or remove it"
        k = " ".join(re.sub(r"\b(?:your|the|a|an|real|actual|own|or remove it|or leave this part out)\b|[^a-z0-9 ]", " ", x.lower()).split())
        if k not in seen: seen.add(k); res.append(x)
    return res[:6]


def has_placeholder(text):
    return any(not _REF.match(m.group(1).strip()) for m in _PH.finditer(text or ""))

def member_profile(username):
    """The member's Business profile data ({} if none). Never raises."""
    try:
        from . import member_context as _mc
        return _mc.profile(username)   # P9 #13
    except Exception:
        return {}

def is_fallback(out, text_key="answer"):
    if isinstance(out, dict) and out.get("replayed"): return False   # a replay is the earlier real AI answer (labelled 'Replayed'), not a template
    return isinstance(out, dict) and (out.get("fallback") is True or out.get("ai") is False or out.get("mode") == "rules"
                                      or is_template_text(out.get(text_key) if isinstance(out.get(text_key), str) else ""))
