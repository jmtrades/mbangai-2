"""B3 (CLAUDE_NEXT_c0c8e26a): structural claim checker for scripts (webinar, VSL). The earlier scrubs matched the exact lines one run
produced; the model just rephrased. This checks the SHAPE of a claim instead, on paraphrases too:

  - any £/$/€ amount that is not in the member's profile or their own words (invented bonus values, "worth £497", value-stack totals)
  - a first-person backstory sentence ("Let me tell you how I got here.", "It left me burnt out", "My own low point as a busy dad")
  - client results / testimonials / crowd claims ("One dad hit his strongest lifts…", "Most dads say…", "Most wives push…")
  - guarantees and refunds ("I will refund every penny") unless the profile has guarantee terms
  - deadlines and scarcity ("close at midnight on Sunday", "only 5 spots") unless the profile has a real deadline
  - leftover editing fragments ("Add: rewrite: no guarantee")

Each flagged span becomes a marked slot in the `_(add …)_` form that fallback.needs_input lists under "Needs your input", e.g.
_(add your real origin story)_. Nothing here calls a model. check() returns (text, slots) where slots are the distinct slot texts."""
import contextlib, contextvars, re

ORIGIN = "your real origin story"
RESULT = "a real, permissioned client result, or leave this part out"
VALUE = "the real value of this bonus, or remove it"
TOTAL = "the real total value, or remove it"
FIGURE = "the real figure"
GUARANTEE = "your actual guarantee terms, or remove it"
DEADLINE = "your real deadline, or remove it"


def slot(s): return f"_(add {s})_"


_SENT = re.compile(r"(?<=[.!?])\s+(?=[\"'“(\[A-Z0-9£$€*_])")
_LEAD = re.compile(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?(?:\*\*[^*]{1,60}\*\*:?\s*|[A-Z][\w /&'-]{0,40}:\s+)?")
_MONEY = re.compile(r"(?:[£$€]\s?\d[\d,]*(?:\.\d+)?(?:\s*[kKmM])?\b|\b\d[\d,]*(?:\.\d+)?\s?(?:pounds|quid|dollars|euros)\b)")
_VALUE_CTX = re.compile(r"\b(?:standalone|stand-alone|real[- ]world|retail|rrp|normally|usually|regular(?:ly)?|on its own|alone)\b"
                        r"|\b(?:worth|valued?|value of|value)\b", re.I)
_TOTAL = re.compile(r"\b(?:total|combined|overall|all[- ]in|everything)\b[^.!?\n]{0,40}\bvalue\b|\bvalue\b[^.!?\n]{0,30}\b(?:well )?(?:above|over|beyond|more than)\b"
                    r"|\b(?:worth|value of) (?:well )?over\b|\bthat's (?:a |over |nearly |almost )?[£$€]\s?\d[\d,]*\s+(?:of )?value\b", re.I)
_DISCLAIM = re.compile(r"\b(?:no|not a|isn't a|never a|can't|cannot|don't|won't|we don't|I don't|without (?:a|any))\s+(?:\w+\s+){0,2}(?:guarantee|promise|refund)", re.I)
_GUAR = re.compile(r"\b(?:refund(?:s|ed)?|money[- ]back|guarantee[ds]?|risk[- ]free|no[- ]risk|zero[- ]risk|every (?:single )?penny|full refund|back in your pocket)\b", re.I)
_DAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_DEAD = re.compile(r"\bmidnight\b|\bdoors? (?:close|shut|closing)\b|\b(?:clos(?:e|es|ing)|ends?|ending|expires?|expiring|shuts?) (?:at|on|by|this|tonight|tomorrow|"
                   + _DAY + r"|in \d+|soon|after)\b|\b(?:only|just) (?:\d+|a few|a handful of|two|three|four|five|ten) (?:spots?|places?|seats?|slots?|spaces?)\b"
                   r"|\b(?:limited|few) (?:spots?|places?|seats?|slots?|spaces?)\b|\blast chance\b|\bprice (?:goes|is going) up\b|\b(?:offer|bonus(?:es)?|discount) (?:ends|expires|disappears?|goes away)\b"
                   r"|\b(?:today|tonight) only\b|\bbefore (?:it'?s|they'?re) gone\b|\b(?:spots?|places?|seats?) (?:are )?(?:filling|going) fast\b", re.I)
_WHO = r"(?:runners?|patients?|athletes?|clients?|clinics?|practices?|agenc(?:y|ies)|business(?:es)?|brands?|founders?|gyms?|physios?|dentists?|coach(?:es)?|consultants?|dads?|fathers?|mums?|moms?|mothers?|members?|students?|customers?|people|wives|husbands|partners|men|women|guys|lads|ladies|coaches|owners?|parents|folks)"
_RES = re.compile(r"\b(?:most|many|lots of|plenty of|nearly all|almost all|all (?:of )?(?:my|our|the)|so many|loads of|\d+\s?%\s?of(?: (?:my|our))?|nine out of ten|9 out of 10)\s+(?:[\w-]+\s+){0,2}"
                  + _WHO + r"\s+(?:\w+\s+)?(?:say|said|tell|told|find|found|report|agree|actually|end up|ended up|see|saw|get|got|love|loved|push|pushed|swear|notice|noticed|feel|felt|lose|lost|drop|dropped|double|hit|make|made|come|came|call|pays?)\b"
                  r"|\b(?:one|a|another|this|that|the|our|my) (?:[\w-]+ ){0,3}(?:client|dad|father|mum|mom|mother|member|student|customer|guy|woman|man|lad|lady|bloke|parent)s? "
                  r"(?:of (?:mine|ours) )?(?:who |that )?(?:finally |recently |just )?(?:hit|hits|finish(?:es|ed)?|got|gets|lost|loses|dropped|drops|went|goes|made|makes|closed|doubled|ended|ends|walked away|came out|comes out|saw|sees|now|told|said|messaged|emailed|texted|wrote|is now|was able)\b"
                  r"|\bpays? for itself\b|\b(?:clients?|members?|dads|students) (?:typically|usually|often|regularly|always|consistently) (?:lose|drop|see|hit|get|double|make|add)\b", re.I)
_BACK = re.compile(r"\bhow I got (?:here|started|into this)\b|\bmy (?:own )?(?:story|journey|low point|lowest point|rock bottom|turning point|wake-up call|breaking point|struggle|backstory|origin)\b"
                   r"|\b(?:it|this|that|which) left me\b|\bI'?ve been (?:there|where you are|in your shoes)\b|\bI was (?:once )?(?:you|just like you|in your shoes)\b"
                   r"|\b(?:years|months) ago,? I\b|\bback then,? I\b|\bI (?:was|had|felt|got|hit|went|lost|tried|spent|worked|used to|ended up|found myself|realised|realized|"
                   r"decided|started|struggled|ballooned|gained|missed|wasted|knew|thought|remember|grew up|became|turned|quit|gave up|woke up|looked in)\b", re.I)
_ADVICE = re.compile(r"\b(?:avoid|never|don't|do not|instead of|no (?:fake|invented)|made-up|invented|fake|e\.g\.|for example|tell (?:them|the audience)|share (?:your|a))\b", re.I)
_JUNK = re.compile(r"(?:\bAdd:\s*)?\brewrite:\s*[^.\n|]*\.?|\bAdd:\s*(?=\s*(?:$|\n|\|))", re.I)
# A2/A3 (20 Nov live, 74f11483): shapes the first checker missed. Third-person vignettes with no trigger word ("A dad from Manchester
# joined us…", "He switched to our 20-minute system and dropped two stone…", "A 38-year-old dad from London followed this shortcut…"),
# a specific person/age/result inside "say something like" / "for example" ("This busy dad, 38, dropped 9kg…"), first-person backstory
# beats ("I'd smash myself in the gym…", "Once I saw that, everything changed", "I built the system around…"), guarantee remnants
# ("we also remove the risk", "No questions, no hassle", "you only pay if it works") and bare scarcity ("There are only a few").
_PERSON = r"(?:dad|father|mum|mom|mother|client|member|student|customer|guy|man|woman|lad|lady|bloke|parent|couple|coach|owner)"
_QTY = (r"(?:\d+(?:\.\d+)?\s?(?:kg|kgs|kilos?|lbs?|stone|pounds|inches|cm|%|percent)\b|(?:half a|one|two|three|four|five|six|seven|eight|nine|ten|a)\s+"
        r"(?:stone|kilos?|pounds|dress sizes?|inches|sizes?)\b)")
_STORY3 = re.compile(
    r"\b(?:a|one|another|this|that|our)\s+(?:[\w-]+\s+){0,3}" + _PERSON + r"s?,?\s+(?:from|in|out of)\s+(?-i:[A-Z][a-z]+)"
    r"|\b\d{2}[- ]years?[- ]old\b|\b" + _PERSON + r",\s*\d{2}\s*,"
    r"|\b(?:a|one|another|this|that)\s+(?:[\w-]+\s+){0,3}" + _PERSON + r"s?\s+(?:just like you\s+)?(?:who\s+)?(?:joined|signed up|came to|started|followed|switched|tried|"
    r"decided|took|went from|got the result|got results|got fit|got lean|transformed|recomposed)\b"
    r"|\b(?:he|she)\s+(?:then\s+|finally\s+|just\s+|quickly\s+)?(?:switched|joined|followed|dropped|lost|gained|recomposed|went from|signed up|finished|"
    r"doubled|transformed|is now|now has|became|got (?:fit|lean|leaner|stronger|in shape|his|her))\b"
    r"|\b(?:average of|lose[sd]?|losing|dropped|lost|shed|shredded|gained|added|put on|recomposed)\b[^.!?\n]{0,30}?" + _QTY +
    r"|\b(?:went|grew|jumped|dropped|fell|scaled) from\s*[$£€]?\d[\d.,]*[%kKmM]?\s+to\s*[$£€]?\d[\d.,]*[%kKmM]"
    r"|\b(?:shredded|dropped|lost|lose[sd]?|shed)\s+\d+(?:\.\d+)?%"
    r"|\b(?:our|my|a) (?:clients?|members?|students?)\b[^.!?\n]{0,45}\b(?:earned|made|generated|closed|added|netted|grew to)\s+[$£€]\d"
    r"|\brecomposed (?:his|her|their) body\b|\bfollowed (?:this|the|our|my) (?:shortcut|system|method|plan|programme|program)\b"
    r"|\b(?:stronger|fitter),\s*leaner\b", re.I)
_BACK2 = re.compile(r"\bI'd (?:smash|spend|train|try|go|hit|push|beat|quit|start|eat|skip|sit|stay|work|wake|feel)\b|\bonce I (?:saw|realised|realized|figured|understood|learned|learnt|discovered|found)\b"
                    r"|\beverything changed\b|\bI (?:built|designed|developed|created|tested|refined|cracked) (?:the|this|my|a|it|our)\b", re.I)
_GUAR2 = re.compile(r"\bremove (?:the|all|any) risk\b|\b(?:take|takes|taking) (?:on )?(?:all )?(?:of )?the risk\b|\b(?:you )?only pay (?:if|when)\b"
                    r"|\bno questions(?:,)?\s*(?:asked|no hassle)\b|\bnothing to lose\b|\bno hassle\b", re.I)
_DEAD2 = re.compile(r"\b(?:there are|there's|we have|I have|we've got|I've got|I only have|we only have) only (?:a )?(?:few|handful)\b"
                    r"|\bonly (?:a )?(?:few|handful)(?: (?:left|remaining|available))?\s*[.!…]*\s*$", re.I)
_EXAMPLE = re.compile(r"\b(?:say|write|post|use|try|put)\s+(?:something\s+)?like\b|\bsomething like\b|\bfor example\b|\be\.g\.|\bsuch as\b|\bfor instance\b", re.I)
# a follow-on sentence that only makes sense after the claim it follows ("No questions, no hassle.", "He switched…", "That means you only pay…")
_LOWER_START = r"|(?-i:^\W*[a-z])"   # a fragment that starts mid-sentence
_FOLLOW = {"story": re.compile(r"\b(?:he|she|his|her|him)\b" + _LOWER_START, re.I),
           "origin": re.compile(r"\bI (?:was|had|felt|got|went|tried|spent|built|tested|refined|quit|used|thought|knew|kept|lost|gained|missed)\b"
                                r"|\bI'd\b|\bmy (?:wife|kids|family|boys|girls|son|daughter)\b" + _LOWER_START, re.I),
           "guarantee": re.compile(r"\b(?:risk|hassle|questions|pay|works?|money|refund|guarantee|promise|back)\b" + _LOWER_START, re.I),
           "deadline": re.compile(r"\b(?:spots?|places?|left|fast|gone|deadline|closes?|doors?|hurry|seats?|few)\b" + _LOWER_START, re.I)}
_HEAD_BACK = re.compile(r"\bmy (?:own )?(?:story|journey|low point|lowest point|rock bottom|turning point|wake-up call|breaking point|backstory)\b|\bhow I got here\b", re.I)


def _norm(x): return (x or "").replace("’", "'").replace("‘", "'")


# The app's own arithmetic on the member's figures ("5.25 x $5,000 = $26,250"), set for the turn that shows it. The result is a figure
# nobody typed, so the price check took it for an invented one and dropped the line (PR 61, B2).
WORKED = contextvars.ContextVar("claim_check_worked", default="")
def worked_out(text):
    """Call before showing a calculation done here (never a model's text): its figures and wording pass the claim check this turn."""
    WORKED.set((WORKED.get() + "\n" + (text or "")).strip())


def _allowed_numbers(profile, member_text):
    vals = []
    for v in (profile or {}).values():
        if isinstance(v, (int, float)): vals.append(str(v))
        elif isinstance(v, str): vals.append(v)
        elif isinstance(v, (list, tuple)): vals.extend(str(x) for x in v)
    vals.append(member_text or "")
    out = set()
    for t in vals:
        for m in re.findall(r"\d[\d,]*(?:\.\d+)?(?:\s*[kK]\b)?", str(t)):
            d = m.replace(",", "").strip()
            if d.lower().endswith("k"):
                try: d = str(int(float(d[:-1]) * 1000))
                except ValueError: pass
            out.add(d.split(".")[0] if d.endswith(".0") or d.endswith(".00") else d)
    return out


def _amount(m):
    d = re.sub(r"[^\d.kKmM]", "", m.group(0)).replace(",", "")
    try:
        mult = 1000 if d[-1:] in "kK" else 1000000 if d[-1:] in "mM" else 1
        n = float(d.rstrip("kKmM")) * mult
        return str(int(n)) if n == int(n) else str(n)
    except (ValueError, IndexError):
        return d


def _told(sent, told):
    if not told: return False
    w = re.findall(r"[a-z0-9£$']+", sent.lower()); m = " " + " ".join(re.findall(r"[a-z0-9£$']+", told.lower())) + " "
    return len(w) >= 4 and any(" " + " ".join(w[i:i + 4]) + " " in m for i in range(len(w) - 3))


def _has(profile, *keys):
    p = profile or {}
    return any(str(p.get(k) or "").strip() for k in keys)


def _has_slot(s): return "_(add " in (s or "")


_SLOT_RE = re.compile(r"_\(add [^)]*\)_")


# C1: "the mistake most people make is talking first" is a common habit, not a client's result, and was deleted from every reply. Only with no figure in the sentence.
_HABIT = re.compile(r"\b(?:mistakes?|errors?|assumptions?|traps?|excuses?|questions?)\s+(?:that\s+)?(?:most|many|so many|lots of)\s+(?:[\w-]+\s+)?" + _WHO + r"\s+(?:actually\s+)?make\b"
                    r"|\b(?:most|many)\s+(?:[\w-]+\s+)?" + _WHO + r"\s+make\s+(?:(?:this|it|that|things)\s+(?:harder|too\s+\w+|more\s+(?:complicated|difficult))|(?:the\s+same|this|that|one)\s+(?:\w+\s+)?mistakes?)\b", re.I)


def _own_offer(n, a, b):
    from . import copy_proof
    return copy_proof.own_offer(n, a, b)


_UNIT = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)"
from .guardrails import PROJECTION, contact_copy, CLIENT_VOLUME, LIFT, ROI_PROMISE, measured_performance, RESULT_DEADLINE

_WORD_RESULT = re.compile(
    LIFT.pattern + "|" +
    rf"\b(?:{_UNIT}[ -]+){{1,6}}(?:k|grand|thousand|million|pounds?|quid|dollars?|euros?)\b|"
    rf"\bclient (?:{_UNIT}|\d+) (?:went from|grew|scaled|jumped|hit|now hits)\b|"
    r"\b(?:double[ds]?|triple[ds]?|quadrupled|\d+(?:\.\d+)?\s*(?:"
    r"(?:%|per\s*cent)\s+more|[x×]|(?:[x×]|times)\s+(?:more|as\s+(?:many|much))))\s+"
    r"(?:(?:their|my|our|his|her|your|qualified|booked|monthly|annual)\s+){0,3}"
    r"(?:(?:[\w-]+ ){0,3}revenue|sales|bookings|calls|profits?|leads|roas|returns?|income)\b", re.I)


NO_GUARANTEE = re.compile(
    r"\b(?:zero|no|without|omit|avoid|exclude|don['’]t|do not)\s+"
    r"(?:(?:make|making|offer|offering|include|including|mention|give|fake|false|unrealistic|empty|money.back|any|a)\s+)*guarantees?\b", re.I)
_UNSUPPORTED_RESULT = re.compile(
    PROJECTION.pattern + "|" + CLIENT_VOLUME.pattern + "|" +
    r"\b(?:one|a|another)\s+(?:[\w-]+ ){0,3}" + _WHO + r"\s+(?:that |who )?we work(?:ed)? with\b|"
    r"\b" + _WHO + r"\s+(?:that )?we (?:work(?:ed)? with|help(?:ed)?|support(?:ed)?)\b[^.!?\n]{0,140}\b(?:added|grew|generated|gained|increased|doubled|saw|achieved|improved)\b|"
    r"\b(?:most|many|typical(?:ly)?)\s+(?:clients|customers|businesses|people)\b[^.!?\n]{0,90}\b(?:week|day|month)s?\s*\d+|"
    r"\b\d+(?:\.\d+)?(?:\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?)?\s*"
    r"(?:(?:%|percent)\s+(?:capacity|(?:fewer|less|more|lower|higher)\b)|"
    r"(?:additional|more|extra|new)\s+(?:(?:new|qualified|paying|high.quality)\s+)*(?:patients|referrals|appointments|leads|bookings|customers|clients)\b)", re.I)


_DENIED = re.compile(r"\b(?:no (?:record|evidence|proof) of|cannot verify|can't confirm)\s+(?:an? |the )?$", re.I)


def _claim(n, ctx):
    """The slot a claim sentence becomes, or None. n has its existing slots removed."""
    for unsupported in _UNSUPPORTED_RESULT.finditer(n):
        if PROJECTION.match(unsupported[0]) and measured_performance(unsupported[0], n, ctx["told"]): continue
        prefix = n[:unsupported.start()]
        # A gap to target ("you still need N more clients") is not a promised result.
        target = re.search(r"\b(?:needs?|require[sd]?|aim(?:ing)? for|target(?:ing)?|short of)\s+(?:another |at least )?$", prefix, re.I)
        supplied = _norm(unsupported[0]).casefold() in _norm(ctx["told"]).casefold()
        if not (target or _DENIED.search(prefix) or _ADVICE.search(prefix) or supplied):
            return RESULT
    if ROI_PROMISE.search(n) and not _ADVICE.search(n[:ROI_PROMISE.search(n).start()]):
        return GUARANTEE
    if RESULT_DEADLINE.search(n) and not _ADVICE.search(n) and not _told(n, ctx["told"]):
        return RESULT
    # Topic overlap alone (four shared words) cannot establish an outcome.
    if _WORD_RESULT.search(n):
        supplied = _norm(ctx["told"]).casefold()
        if n.strip(" .!?:").casefold() in supplied: return None
        # A denial quotes a metric without asserting it. Scope the exemption
        # to that match so a later, unsupported result is still blocked.
        for result in _WORD_RESULT.finditer(n):
            if measured_performance(result[0], n, ctx["told"]): continue
            if _DENIED.search(n[:result.start()]):
                continue
            if not re.match(r"(?i)^\s*(?:avoid|never|do not|don't)\s+(?:claim|promise|say|write|invent)\b",n):
                return RESULT
    if _told(n, ctx["told"]): return None
    if re.search(r"\b(?:only (?:a few|\d+) (?:spots|seats|places) left|closing tonight)\b", n, re.I) and not ctx["deadline"]:
        return DEADLINE
    if not re.search(r"[\d$£€%]", n): n = _HABIT.sub(" ", n)
    ex = _EXAMPLE.search(n)
    if ex and _STORY3.search(n[ex.start():]): return RESULT   # "Say something like: 'This busy dad, 38, dropped 9kg…'" is a testimonial
    for rx, lab in ((_BACK, ORIGIN), (_BACK2, ORIGIN), (_RES, RESULT), (_STORY3, RESULT)):
        m = rx.search(n)
        if m and not _ADVICE.search(n[:m.start()]) and not (lab == RESULT and _own_offer(n, m.start(), m.end())): return lab
    # Billing tickets and numeric field labels aren't promises to buyers.
    guarantees = re.sub(r'(?i)"refunds?"\s*:|\brefund requests?\b', "", n)
    guarantees = re.sub(r"(?i)\b(?:doesn['’]t|does not|don['’]t|do not)\s+(?:include|mention|offer|cover)\s+(?:a\s+)?refunds?\b", "", guarantees)
    if (_GUAR.search(guarantees) or _GUAR2.search(guarantees)) and not ctx["guarantee"] and not _DISCLAIM.search(n) and not n.rstrip().endswith("?"): return GUARANTEE
    scarcity = re.sub(r"""(?i)\b(?:drop|remove|delete|cut|avoid) (?:the )?['"‘“]limited spots!?['"’”]?""", "", n)
    scarcity = re.sub(r"(?i)\bend on the (?:product|checkout|landing) page\b", "", scarcity)
    if (_DEAD.search(scarcity) or _DEAD2.search(scarcity)) and not ctx["deadline"]: return DEADLINE
    return None


def _sentence(s, ctx, found):
    """-> replacement for one sentence (the sentence itself when clean). A sentence that is a claim is replaced WHOLE by one slot,
    also when it already carries a slot ("_(add …)_ here is a dad just like you who got the result.")."""
    n = _norm(s)
    if not n.strip(): return s
    bare = _SLOT_RE.sub(" ", n)
    if _has_slot(n) and not bare.strip(" .,;:!?-_*"): return s
    lab = _claim(bare, ctx)
    if lab:
        found.append(lab); return slot(lab)
    if not _told(bare, ctx["told"]):   # v5 P1-7: a head-count nobody gave us ("200+ overwhelmed dads", "trusted by 1,000 owners")
        from . import copy_repair as _cr
        fixed, whole = _cr.counts(s, ctx["numbers"])
        if whole: found.append(RESULT); return slot(RESULT)
        if fixed != s: s, n = fixed, _norm(fixed)
    if _has_slot(n) and not _MONEY.search(n): return s
    if _TOTAL.search(n) and _MONEY.search(n) or _TOTAL.search(n) and re.search(r"\bvalue\b", n, re.I) and re.search(r"\b(?:total|above|over)\b", n, re.I):
        found.append(TOTAL); return slot(TOTAL)
    if not ctx.get("money", True): return s   # A2: profile unknown on this path -> don't slot out prices we can't check
    if re.match(r"(?i)^[*#\s-]*(?:proposed|recommended|suggested|test)\s+(?:offer )?(?:price|pricing|fee)\b", n) and not re.search(r"(?i)\b(?:income|return|earn|revenue|profit|value|worth)\b", n):
        return s
    ok = ctx["numbers"]
    def money(m):
        if _amount(m) in ok: return m.group(0)
        pre = n[max(0, m.start() - 40):m.start()]
        paren = pre.rstrip().endswith("(") and n[m.end():m.end() + 2].lstrip().startswith(")")
        lab = VALUE if paren or _VALUE_CTX.search(pre) or _VALUE_CTX.search(n[m.end():m.end() + 25]) else FIGURE
        found.append(lab); g = m.group(0); return slot(lab) + g[len(g.rstrip()):]   # keep the space after the amount
    out = _MONEY.sub(money, n)
    if out != n:   # drop the value wording left in front of the slot ("Standalone value _(add …)_" -> "_(add …)_")
        out = re.sub(r"\(?\b(?:standalone|stand-alone|real[- ]world|retail)?\s*(?:value|worth|valued at)\s*:?\s*(?=_\(add )", "", out, flags=re.I)
        out = re.sub(r"\(\s*(_\(add [^)]*\)_)\s*\)", r"\1", out)
        return out
    return s


def check(text, profile=None, member_text="", money=True, mode=None):
    """-> (text, slots). Headings keep their '#'; a heading that is a backstory ("My own low point as a busy dad") becomes
    'Your story'. Table rows are checked cell by cell. Lines inside ``` fences are left alone.
    P0-2 (fix-all 81b79317): a slot never sits inside a sentence. See place_slots(): chat/advice drops the sentence, a build puts one
    slot on its own line, prospect-facing text never carries a slot."""
    if not text: return text, []
    p = profile or {}
    if money and "=" in text:
        from .fee_math import verified
        derived = verified(text, "\n".join([member_text or "", WORKED.get(), *map(str, p.values())]))
        if derived:
            worked_out(derived)
    member_text = ((member_text or "") + "\n" + WORKED.get()).strip()
    told = " ".join(str(p.get(k) or "") for k in ("proof", "testimonials", "case_studies", "story", "origin_story", "about")) + " " + (member_text or "")
    ctx = {"told": told.strip(), "numbers": _allowed_numbers(p, member_text),
           "guarantee": _has(p, "guarantee", "guarantee_terms", "refund_policy"),
           "deadline": _has(p, "deadline", "close_date", "cart_close", "scarcity", "cohort_close", "spots"), "money": money}
    found, out, fence = [], [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if fence or not line.strip(): out.append(line); continue
        def junk(m):
            if re.search(r"guarantee|refund", m.group(0), re.I) and not ctx["guarantee"]: found.append(GUARANTEE); return slot(GUARANTEE)
            return ""
        line = _JUNK.sub(junk, line).rstrip()
        if not line.strip() or re.fullmatch(r"\s*(?:[-*]\s*)?(?:Q:|A:)?\s*", line): continue
        if line.lstrip().startswith("#"):
            h = re.match(r"^(\s*#+\s*)(.*)$", line)
            if h and _WORD_RESULT.search(h.group(2)) and _claim(_norm(h.group(2)), ctx) == RESULT:
                found.append(RESULT)
                out.append(slot(RESULT))
                continue
            if h and _HEAD_BACK.search(_norm(h.group(2))) and not _told(h.group(2), ctx["told"]):
                found.append(ORIGIN); out.append(h.group(1) + "Your story " + slot(ORIGIN)); continue
            if h and not _told(h.group(2), ctx["told"]):   # v5 P1-7: a hook written as a heading carries no invented head-count either
                from . import copy_repair as _cr
                line = h.group(1) + _cr.counts(h.group(2), ctx["numbers"])[0]
            out.append(line); continue
        if line.lstrip().startswith("|"):
            out.append("|".join(_line(c, ctx, found) if c.strip() and not re.fullmatch(r"\s*:?-{2,}:?\s*", c) else c for c in line.split("|"))); continue
        out.append(_line(line, ctx, found))
    res, gaps = place_slots("\n".join(out), mode)
    if NO_GUARANTEE.search(member_text):
        res = res.replace(slot(GUARANTEE), "").strip()
        found = [x for x in found if x != GUARANTEE]
        gaps = [x for x in gaps if x != GUARANTEE]
    res = _balance_bold(res)
    return res, list(dict.fromkeys(found + gaps))


def _balance_bold(text):
    """t980u live: dropping a figure from "Here it is: **$500 Media Buying Plan**" left "Media Buying Plan**". A line with an odd count of ** loses them."""
    fence, out = False, []
    for line in (text or "").split("\n"):
        if line.strip().startswith("```"): fence = not fence
        out.append(line.replace("**", "") if (not fence and line.count("**") % 2) else line)
    return "\n".join(out)


_WEB_CITED = re.compile(r"\[\[?\d{1,2}\]\]?(?:\(https?://[^)\s]+\))?")
_PERSONAL = re.compile(r"\b(?:I|I'm|I've|me|my|we|we're|we've|our|us|you|you're|you'll|your|yours)\b", re.I)


def _line(line, ctx, found):
    lead = _LEAD.match(line).group(0); body = line[len(lead):]
    if _HEAD_BACK.search(_norm(lead)) and not _told(lead, ctx["told"]):   # "**My own low point:** …"
        found.append(ORIGIN); return re.sub(r"\S.*$", "", lead) + slot(ORIGIN)
    mark = re.match(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?", lead).group(0); label = lead[len(mark):]
    parts, last, follow = [], None, None
    # Treat a quoted hook as one unit so its closing question cannot be orphaned.
    quoted = re.fullmatch(r"""["“‘'][^\n]*["”’']\s*""", body.strip())
    for i, s in enumerate([body] if quoted else _SENT.split(body)):
        if i == 0 and label and not _has_slot(s) and not _STRUCT.match(label):   # "Total value: over £3,000." -> the label is part of the claim
            r = _sentence(label + s, ctx, found)
            if r == label + s and re.search(r"(?i)\b(?:proposed|recommended|suggested|test) (?:offer )?(?:price|pricing|fee)\b", label):
                parts.append(s)
                last = s
                continue
            if r != label + s:
                parts.append(r); last = r; lead = mark; follow = _FOLLOW_OF.get(r); continue
        n0 = len(found)
        if _WEB_CITED.search(s) and not _PERSONAL.search(s):   # live-fixes-2: a third-party fact with its web citation ([3] / [[3]](url)) is sourced, not invented
            parts.append(s); last = s; follow = None; continue
        r = _sentence(s, ctx, found)
        if r == s and follow and follow.search(_norm(s)) and not _told(_norm(s), ctx["told"]):
            continue   # A3: the rest of the removed claim ("No questions, no hassle.", "He switched…") goes with it
        if r == last and r.startswith("_(add "): continue   # collapse a run of the same slot
        parts.append(r); last = r
        follow = _FOLLOW_OF.get(r) if len(found) > n0 else (follow if r.startswith("_(add ") else None)
    return lead + " ".join(parts)


_FOLLOW_OF = {slot(ORIGIN): _FOLLOW["origin"], slot(RESULT): _FOLLOW["story"], slot(GUARANTEE): _FOLLOW["guarantee"], slot(DEADLINE): _FOLLOW["deadline"]}



# ---------------------------------------------------------------- P0-2 (CLAUDE_FIX_ALL_81b79317): sentence level, never inline
# Live 81b79317 showed "the math works for Add: a real, permissioned result here…", "fitness coaches doing Add: the real figure/mo",
# "Add: name", "Add: one true moment" mid-sentence. A gap is now handled per SENTENCE:
#   chat    (advice, chat, coach answers, reviews; the default): the sentence that holds an unbacked claim is dropped;
#   build   (scripts, decks, story sequences, pages): the sentence is replaced by ONE slot on its own line (the slot is the whole line);
#   prospect(openers, booking, outreach, follow-ups, client updates): no slot ever; the sentence is dropped. Empty -> not queued.
# The gaps (slot texts) are returned so the caller lists them once in "Needs your input".
MODE = contextvars.ContextVar("claim_check_mode", default=None)
MODES = ("chat", "build", "prospect")


@contextlib.contextmanager
def mode(m):
    """with claim_check.mode("build"): ... -> every check()/place_slots() in this context uses that mode."""
    tok = MODE.set(m if m in MODES else None)
    try: yield
    finally: MODE.reset(tok)


def current_mode(m=None):
    m = m or MODE.get()
    return m if m in MODES else "chat"


ANY_SLOT = re.compile(r"_\(add [^)\n]{1,160}\)_|\[your story here[^\]\n]{0,160}\]|\[your client's real story[^\]\n]{0,160}\]")
# the old chip text, if it ever reached plain text ("Add: name", "Add: one true moment", "Add: the real figure", "Add: a real, …")
_ADD_CHIP = re.compile(r"\bAdd:\s+(?:a real\b|an? (?:real|true)\b|your\b|the real\b|one true\b|name\b|real\b|their\b|the date\b|the link\b)", re.I)
_TOKRX = re.compile(r"\x00(\d+)\x01")
_SPLIT = re.compile(r"(?<=[.!?])[\"'”’)]*\s+|(?<=\x01)[ \t]+(?=[\"'“(\[A-Z0-9£$€*_\x00])")
_MARK = re.compile(r"^(\s*(?:[-*>]\s+|\d+[.)]\s+)?)")


def slot_text(sl):
    """'_(add X)_' / '[your story here: X]' -> 'X' (what the member should add)."""
    if sl.startswith("_(add "): return sl[6:-2].strip()
    return re.sub(r"^\[|\]$", "", sl).strip()


def _gap_of(sl):
    return re.sub(r"\s*;.*$", "", slot_text(sl)).strip()


def is_slot_line(line):
    """True when the stripped line (list/quote marker aside) is exactly one slot."""
    b = _MARK.sub("", line or "", count=1).strip()
    return bool(b) and bool(ANY_SLOT.fullmatch(b))


def _label_only(t):
    """'**Proof:**' / 'Result:' left after a slot is removed: a label with nothing after it. A structural label ('Story 3:', 'Slide 2:',
    'Day 5:') is not dropped: it says which part the slot belongs to."""
    return bool(re.fullmatch(r"\s*(?:\*\*[^*]{1,60}\*\*:?|[A-Z][\w /&'-]{0,40}:)\s*", t or "")) and not _STRUCT.match(t or "")


_STRUCT = re.compile(r"^\s*(?:\*\*)?(?:story|part|slide|day|email|step|post|week|section|video|reel|message|module|lesson|hook|scene)\s*#?\d+\b[^:]{0,40}:(?:\*\*)?\s*$", re.I)
_LABEL_HEAD = re.compile(r"^\s*(?:\*\*[^*]{1,60}\*\*:?\s+|[A-Z][\w /&'#-]{0,40}:\s+)")


def place_slots(text, mode=None):
    """-> (text, gaps). Moves every slot out of running prose. A sentence that carries a slot (or the old 'Add:' chip text) is dropped
    (chat / prospect) or replaced by the slot on its own line (build). Headings: 'Your story _(add …)_' -> heading + slot line (build) or
    the slot dropped. Table cells lose the claim sentence; in a build the slot goes on its own line after the table."""
    if not text or not isinstance(text, str): return text, []
    m = current_mode(mode)
    if "_(add " not in text and "[your story here" not in text and "[your client's real story" not in text and not _ADD_CHIP.search(text):
        return text, []
    gaps, out, fence, pending = [], [], False, []

    def flush():
        if pending:
            for x in pending: _emit(out, x)
            pending.clear()

    for line in text.split("\n"):
        st = line.strip()
        if st.startswith("```"): flush(); fence = not fence; out.append(line); continue
        if fence or not st: flush(); out.append(line); continue
        if st.startswith("|"):
            cells = line.split("|")
            for i, c in enumerate(cells):
                if ANY_SLOT.search(c) or _ADD_CHIP.search(c):
                    kept, sl = _sentences(c, gaps)
                    if m == "build": pending.extend(sl)
                    cells[i] = (" " + kept + " ") if kept else " – "
            out.append("|".join(cells)); continue
        flush()
        if st.startswith("#"):
            h = re.match(r"^(\s*#+\s*)(.*)$", line)
            sls = ANY_SLOT.findall(h.group(2))
            if not sls: out.append(line); continue
            gaps.extend(_gap_of(x) for x in sls)
            head = ANY_SLOT.sub("", h.group(2)).strip(" :-–")
            if head and (m == "build" or head.lower() != "your story"): out.append(h.group(1) + head)
            if m == "build":
                for x in sls: _emit(out, x)
            continue
        if is_slot_line(line):
            gaps.append(_gap_of(ANY_SLOT.search(line).group(0)))
            if m == "build": _emit(out, line.rstrip())
            continue
        if not (ANY_SLOT.search(line) or _ADD_CHIP.search(line)): out.append(line); continue
        lead = _MARK.match(line).group(1); body = line[len(lead):]
        segs = _ordered(body, gaps)   # [("p", prose) | ("s", slot)]
        if m != "build":   # nothing goes on a line of its own: the prose around a dropped sentence stays one paragraph
            prose = " ".join(v for k, v in segs if k == "p" and not _label_only(v)).strip()
            if prose: out.append(lead + prose)
            continue
        first = True
        for kind, val in segs:
            if kind == "s":
                if m == "build":
                    _emit(out, val)
                continue
            if _label_only(val) and any(k == "s" for k, _ in segs): continue
            out.append((lead if first else "") + val); first = False
    flush()
    res = "\n".join(out)
    res = re.sub(r"\n{3,}", "\n\n", res).strip("\n") if res.strip() else ""
    return res, list(dict.fromkeys(g for g in gaps if g))


_KEY_STOP = re.compile(r"\b(?:your|the|a|an|real|actual|own|one|true|or|remove|it|leave|this|part|out|here|add|permissioned|in|words|their)\b")


def _slot_key(line):
    m = ANY_SLOT.search(line or "")
    return set(re.findall(r"[a-z]{3,}", _KEY_STOP.sub(" ", slot_text(m.group(0)).lower()))) if m else set()


def _emit(out, line):
    """Append a slot line; the same gap twice in a row ('real deadline' then 'your real deadline, or remove it') stays once (fuller wording)."""
    if out and is_slot_line(out[-1]) and is_slot_line(line):
        a, b = _slot_key(out[-1]), _slot_key(line)
        if a and b and (a <= b or b <= a):
            if len(line.strip()) > len(out[-1].strip()): out[-1] = line
            return
    out.append(line)


def _protect(s):
    found = []
    def rep(mm): found.append(mm.group(0)); return f"\x00{len(found) - 1}\x01"
    return ANY_SLOT.sub(rep, s), found


def _ordered(body, gaps):
    """Split one line's prose into sentences; each sentence holding a slot (or 'Add:' text) becomes ('s', slot), the rest are joined."""
    t, found = _protect(body)
    segs, buf = [], []
    quoted = re.fullmatch(r"""["“‘'][^\n]*["”’']\s*""", t.strip())
    for sent in [t] if quoted else _SPLIT.split(t):
        if not sent.strip(): continue
        lab = _LABEL_HEAD.match(sent) if _TOKRX.search(sent) else None
        if lab and not _TOKRX.search(lab.group(0)):   # "Story 1: _(add …)_" -> the label stays prose, the slot goes on its own
            if _STRUCT.match(lab.group(0)):
                buf.append(lab.group(0).strip())
            sent = sent[lab.end():]
            if not sent.strip(): continue
        ids = [int(x) for x in _TOKRX.findall(sent)]
        if ids or _ADD_CHIP.search(sent):
            if buf: segs.append(("p", " ".join(buf))); buf = []
            if not ids: gaps.append(re.sub(r"[.…\s]+$", "", re.split(r"\bAdd:\s+", sent, maxsplit=1, flags=re.I)[-1]).strip()[:80]); continue
            for i in dict.fromkeys(ids):
                gaps.append(_gap_of(found[i]))
                if not segs or segs[-1] != ("s", found[i]): segs.append(("s", found[i]))
            continue
        buf.append(sent.strip())
    if buf: segs.append(("p", " ".join(buf)))
    return [(k, _TOKRX.sub(lambda mm: found[int(mm.group(1))], v) if k == "p" else v) for k, v in segs]


def _sentences(cell, gaps):
    """A table cell: (prose without the slot sentences, [slots])."""
    segs = _ordered(cell.strip(), gaps)
    return " ".join(v for k, v in segs if k == "p").strip(), [v for k, v in segs if k == "s"]


def for_prospect(text, profile=None, member_text=""):
    """Prospect-facing text (openers, booking, outreach, follow-ups, client updates): the claim check in prospect mode, then any slot or
    'Add:' text that is still there is removed with its sentence. -> (text, gaps). text is '' when nothing is left to send."""
    if not text: return "", []
    t, gaps = check(text, profile or {}, member_text or "", money=True, mode="prospect")
    t, g2 = place_slots(t, "prospect")
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    return t, list(dict.fromkeys(gaps + g2))

def generated(value, facts="", profile=None):
    """Check generated prose before it reaches any draft, page or approval."""
    from . import member_face, story_guard
    if isinstance(value, dict):
        return {k: generated(v, facts, profile) for k, v in value.items()}
    if isinstance(value, list):
        return [generated(v, facts, profile) for v in value]
    if not isinstance(value, str) or not value.strip() or value.startswith(("https://", "http://")):
        return value
    told = str(facts or "")
    safe, _ = check(value, profile=profile, member_text=told, mode="chat")
    return member_face.assistant_text(story_guard.scrub_stories(safe, told))


_AD_PROOF = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%\s+(?:click|of (?:your )?(?:leads|visitors|clicks)|conversion|open rate|book|convert)|[x×]\s*(?:roas|roi|return))|"
    r"\b(?:cpl|cpc|ctr|cost per (?:lead|click))\b|"
    r"\b(?:generated?|brought|delivered?|got)\b[^.!?\n]{0,50}\b(?:leads?|clicks?)\b|"
    r"[£€$]\s*[\d.,]+\s*(?:(?:per|a|each|/)\s*)?(?:clicks?|leads?|each)\b", re.I)
_INTRO_NAME = re.compile(r"(?im)(?:^|(?<=,)|(?<=—))\s*(?:hi|hey|hello)?[ ,!]*"
                         r"(?:i['’]m|it['’]s|this is|my name is)\s+((?-i:[A-Z][a-z]+))(?=[,.!]| (?:here|from|with|at|and)\b|$)(,?[ \t]+here in[ \t]+)?")


def _hook_subject(raw, profile):
    # Prefer the audience named in this brief over an older saved niche.
    for start in (r"targeting|aimed at", r"for"):
        m = re.search(rf"(?i)\b(?:{start})\s+(.+?)(?=[,.?!;\n]| (?:on a|with|to fix|using|and write)\b|$)", raw)
        if m and len(m[1]) < 80 and not re.search(r"[\d£€$%]|\b(?:CTR|CPL|ROAS|my ads?|our ads?)\b", m[1], re.I):
            return m[1]
    for key in ("audience", "buyer", "niche", "offer"):
        value = str((profile or {}).get(key) or "").strip()
        if value and len(value) < 90 and not _AD_PROOF.search(value) and not re.search(r"[%£$€\n]", value):
            return value
    return ""


def _repair_hook(line, subject, index):
    prefix = re.match(r"^\s*(?:\d+[.)]\s*)?", line)[0]
    body = line[len(prefix):].strip(' "“”')
    parts = re.split(r"(?<=[.!?])\s+|\s+[—–-]\s+", body)
    kept = [p for p in parts if not _AD_PROOF.search(p) and not _UNSUPPORTED_RESULT.search(p)
            and len(p.split()) >= 3 and not re.search(r"(?i)\b(?:only|at|for)$", p)]
    if kept:
        return prefix + " ".join(kept)
    # Preserve a direct call-out even when its entire claim has to go.
    lead = re.match(r"^([^,:\n]{3,60})[:,]\s+", body)
    if lead and not re.search(r"[\d%£€$]", lead[1]) and not _AD_PROOF.search(lead[1]):
        subject = lead[1]
    questions = ("What would make the first step easier?", "Which option fits your situation?",
                 "What should you check before you decide?", "What happens after you get started?")
    return prefix + (subject + " — " if subject else "") + questions[index % len(questions)]


def public_copy(reply, raw, history, *, hooks=False, profile=None):
    """Keep diagnostic evidence out of prospect-facing proof, before sentence redaction."""
    evidence = [raw, history]
    reply = contact_copy(reply, str([raw, profile or {}, [x for x in history if isinstance(x, (list, tuple)) and x and x[0] == "user"]]))
    if not hooks:
        def intro(m):
            if re.search(r"\b" + re.escape(m[1]) + r"\b", raw, re.I):
                return m[0]
            if m[2]:
                return "Hi, reaching out from "
            return "Hi" if re.search(r"(?i)\b(?:hi|hey|hello)\b", m[0]) else ("Hello" if not m.start() else "")
        reply = _INTRO_NAME.sub(intro, reply)
        reply = re.sub(r"(?m)^(Hi|Hello),[ \t]+(?=(?:The|This|Here|We|Just|Can|Do|Would|My|I )\b)", r"\1. ", reply)
        reply = re.sub(r"(?im)^(hi|hello)\s+(?=(?:from|at|with)\b)", r"\1, reaching out ", reply)
        reply = re.sub(r"(?im)^[ \t*#]*(?:(?:cold|outreach|loom|video|call) +)*script\s*[\[(][^\n]*\d+\s*(?:s|seconds?|mins?|minutes?|words?)\b[^\n]*$", "", reply).strip()
        reply = re.sub(r"(?im)^[^\n]*timed (?:for |to )?exactly \d+ ?(?:s|seconds)\b[^\n]*$", "", reply)
        return generated(reply, evidence)
    subject = _hook_subject(raw, profile)
    out = []
    for line in reply.splitlines():
        if _AD_PROOF.search(line) or _UNSUPPORTED_RESULT.search(line):
            line = _repair_hook(line, subject, len(out))
        out.append(line)
    return generated("\n".join(out), evidence)
