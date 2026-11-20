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
import re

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
_MONEY = re.compile(r"(?:[£$€]\s?\d[\d,]*(?:\.\d+)?\s*(?:k|K|m|M)?\b|\b\d[\d,]*(?:\.\d+)?\s?(?:pounds|quid|dollars|euros)\b)")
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
_WHO = r"(?:clients?|dads?|fathers?|mums?|moms?|mothers?|members?|students?|customers?|people|wives|husbands|partners|men|women|guys|lads|ladies|coaches|owners|parents|folks)"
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
    r"|\b\d{2}[- ]year[- ]old\b|\b" + _PERSON + r",\s*\d{2}\s*,"
    r"|\b(?:a|one|another|this|that)\s+(?:[\w-]+\s+){0,3}" + _PERSON + r"s?\s+(?:just like you\s+)?(?:who\s+)?(?:joined|signed up|came to|started|followed|switched|tried|"
    r"decided|took|went from|got the result|got results|got fit|got lean|transformed|recomposed)\b"
    r"|\b(?:he|she)\s+(?:then\s+|finally\s+|just\s+|quickly\s+)?(?:switched|joined|followed|dropped|lost|gained|recomposed|went from|signed up|finished|"
    r"doubled|transformed|is now|now has|became|got (?:fit|lean|leaner|stronger|in shape|his|her))\b"
    r"|\b(?:dropp?ed|lost|shed|gained|added|put on|recomposed)\b[^.!?\n]{0,30}?" + _QTY +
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


def _allowed_numbers(profile, member_text):
    vals = []
    for v in (profile or {}).values():
        if isinstance(v, (int, float)): vals.append(str(v))
        elif isinstance(v, str): vals.append(v)
        elif isinstance(v, (list, tuple)): vals.extend(str(x) for x in v)
    vals.append(member_text or "")
    out = set()
    for t in vals:
        for m in re.findall(r"\d[\d,]*(?:\.\d+)?\s*[kK]?", str(t)):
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


def _claim(n, ctx):
    """The slot a claim sentence becomes, or None. n has its existing slots removed."""
    if _told(n, ctx["told"]): return None
    ex = _EXAMPLE.search(n)
    if ex and _STORY3.search(n[ex.start():]): return RESULT   # "Say something like: 'This busy dad, 38, dropped 9kg…'" is a testimonial
    for rx, lab in ((_BACK, ORIGIN), (_BACK2, ORIGIN), (_RES, RESULT), (_STORY3, RESULT)):
        m = rx.search(n)
        if m and not _ADVICE.search(n[:m.start()]): return lab
    if (_GUAR.search(n) or _GUAR2.search(n)) and not ctx["guarantee"] and not _DISCLAIM.search(n) and not n.rstrip().endswith("?"): return GUARANTEE
    if (_DEAD.search(n) or _DEAD2.search(n)) and not ctx["deadline"]: return DEADLINE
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
    if _has_slot(n) and not _MONEY.search(n): return s
    if _TOTAL.search(n) and _MONEY.search(n) or _TOTAL.search(n) and re.search(r"\bvalue\b", n, re.I) and re.search(r"\b(?:total|above|over)\b", n, re.I):
        found.append(TOTAL); return slot(TOTAL)
    if not ctx.get("money", True): return s   # A2: profile unknown on this path -> don't slot out prices we can't check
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


def check(text, profile=None, member_text="", money=True):
    """-> (text, slots). Headings keep their '#'; a heading that is a backstory ("My own low point as a busy dad") becomes
    'Your story'. Table rows are checked cell by cell. Lines inside ``` fences are left alone."""
    if not text: return text, []
    p = profile or {}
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
            if h and _HEAD_BACK.search(_norm(h.group(2))) and not _told(h.group(2), ctx["told"]):
                found.append(ORIGIN); out.append(h.group(1) + "Your story " + slot(ORIGIN)); continue
            out.append(line); continue
        if line.lstrip().startswith("|"):
            out.append("|".join(_line(c, ctx, found) if c.strip() and not re.fullmatch(r"\s*:?-{2,}:?\s*", c) else c for c in line.split("|"))); continue
        out.append(_line(line, ctx, found))
    return "\n".join(out), list(dict.fromkeys(found))


def _line(line, ctx, found):
    lead = _LEAD.match(line).group(0); body = line[len(lead):]
    if _HEAD_BACK.search(_norm(lead)) and not _told(lead, ctx["told"]):   # "**My own low point:** …"
        found.append(ORIGIN); return re.sub(r"\S.*$", "", lead) + slot(ORIGIN)
    mark = re.match(r"^\s*(?:[-*>]\s+|\d+[.)]\s+)?", lead).group(0); label = lead[len(mark):]
    parts, last, follow = [], None, None
    for i, s in enumerate(_SENT.split(body)):
        if i == 0 and label and not _has_slot(s):   # "Total value: over £3,000." -> the label is part of the claim
            r = _sentence(label + s, ctx, found)
            if r != label + s:
                parts.append(r); last = r; lead = mark; follow = _FOLLOW_OF.get(r); continue
        n0 = len(found)
        r = _sentence(s, ctx, found)
        if r == s and follow and follow.search(_norm(s)) and not _told(_norm(s), ctx["told"]):
            continue   # A3: the rest of the removed claim ("No questions, no hassle.", "He switched…") goes with it
        if r == last and r.startswith("_(add "): continue   # collapse a run of the same slot
        parts.append(r); last = r
        follow = _FOLLOW_OF.get(r) if len(found) > n0 else (follow if r.startswith("_(add ") else None)
    return lead + " ".join(parts)


_FOLLOW_OF = {slot(ORIGIN): _FOLLOW["origin"], slot(RESULT): _FOLLOW["story"], slot(GUARANTEE): _FOLLOW["guarantee"], slot(DEADLINE): _FOLLOW["deadline"]}
