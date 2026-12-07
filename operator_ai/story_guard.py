"""gp7: copy and replies never invent first-person personal stories or testimonials ("My wife and I…", "I went from…").
A story the member actually told us (their message or saved memory) is kept; otherwise the sentence becomes a clearly marked placeholder.
Member-facing text also never names internal tools (ai_image, review_work, run_python …)."""
import contextvars, re

MEMBER_TEXT = contextvars.ContextVar("story_member_text", default="")
PLACEHOLDER = "[your story here: a real moment from your own experience]"
CLIENT_PLACEHOLDER = "[your client's real story: their result, in their words, with their permission]"   # B2: a third-party story
_CLIENTISH = re.compile(r"\b(?:client|customer|student|member|mentee|dad|mum|mom|father|mother|guy|lad|lady|woman|man|bloke|parent|couple)s?\b|\b(?:he|she) (?:joined|came)\b", re.I)
def _has_ph(s): return PLACEHOLDER in (s or "") or CLIENT_PLACEHOLDER in (s or "")
def _slot_for(hit):
    """B2: a client/persona story gets the client slot; a first-person story keeps the 'your story' slot."""
    h = hit or ""
    if re.search(r"\b(?:my|me and my) " + _FAMILY + r"\b", h, re.I): return PLACEHOLDER   # the member's own family story
    return CLIENT_PLACEHOLDER if _CLIENTISH.search(h) else PLACEHOLDER

_FAMILY = r"(?:wife|husband|partner|fianc[ée]e?|girlfriend|boyfriend|kids|son|daughter|family|mum|mom|dad|mother|father|sister|brother|nan|gran|dog)"
STORY = re.compile(
    r"\bmy " + _FAMILY + r" and I\b|\bme and my " + _FAMILY + r"\b"
    r"|\bI went from (?:£|\$|€|\d|zero|nothing|broke|being|barely|struggling|a |an |no |hating|dreading)"
    r"|\bI used to (?:struggle|be (?:broke|stuck|scared|terrified|embarrassed|ashamed|overwhelmed)|hate|dread|spend (?:hours|weekends|every))"
    r"|\bwhen I (?:first )?(?:started|began) (?:out|my|this|in)\b|\bI was (?:once )?(?:broke|stuck|drowning|at rock bottom|struggling|exhausted|embarrassed|ashamed) (?:with|by|about|for|and|until|when)\b"
    r"|\b(?:last|one) (?:year|spring|summer|autumn|winter|christmas|weekend), (?:my|I|we)\b|\b(?:it|this) (?:changed|transformed) my (?:life|garden|business|family|marriage)\b"
    r"|\bI (?:spent|wasted) (?:years|months|\d+ (?:years|months)) (?:trying|struggling|stuck|staring)\b"
    r"|\b(?:true story|here's my story|let me tell you (?:a|my) (?:quick )?story)\b"
    # gp7b: owner-narrative beats the live ad run invented ("I used to stare at my own tiny backyard… Then I learned… That's why I created…")
    r"|\bI used to\b|\bI'd (?:always )?(?:spend|buy|stare|try|waste)\b|\bevery (?:weekend|day|morning|night|summer) I(?:'d| would| used| spent)\b"
    r"|\b(?:then|so|finally|eventually|until|that's when|which is when) I (?:finally )?(?:learned|learnt|figured|discovered|found|created|built|started|realised|realized|cracked|changed|decided)\b"
    r"|\bI (?:finally |eventually )?(?:learned|learnt|figured out|discovered|cracked|realised|realized) (?:how|the|what|that|to)\b"
    r"|\b(?:that's|that is|which is|this is|and that's) (?:exactly |precisely |just )?why I (?:created|built|started|made|designed|launched)\b|\bso I (?:created|built|made|started|launched|designed)\b"
    r"|\bI (?:redesigned|transformed|fixed|turned around|rebuilt) my\b|\bI changed that\b|\bI stared at my\b|\bthe (?:exact )?steps I (?:used|learned|learnt|took)\b"
    r"|\bI (?:wasted|spent|lost) (?:time|money|weekends|years|months|ages|hours|a fortune|so much)\b|\bI had (?:zero|no) (?:confidence|idea|clue|plan|real)\b"
    r"|\bI was (?:guessing|lost|clueless|overwhelmed|struggling|drowning|stuck)\b|\bI know (?:that|this|the) (?:overwhelm|feeling|pain|struggle|frustration)\b"
    r"|\bI (?:created|built|made|designed|developed|found|came up with) (?:a|this|my|the|an) (?:[\w-]+ ){0,2}(?:system|method|framework|process|plan|way|formula|blueprint)\b"
    r"|\beverything I tried\b|\bthat (?:changed|transformed) everything\b|(?:^|[:*]\s*)used to (?:feel|be|stare|hate|spend|dread|think)\b|\bI (?:felt|was) (?:totally|completely|so|really) \w+"
    r"|\bstar(?:ing|ed) at my\b|\bI (?:used to )?feel (?:exactly )?the same\b|\bmy own (?:[\w-]+ ){0,3}(?:garden|back ?yard|backyard|home|house|kitchen|business|journey)\b"
    # gp9: beats the v8 live ad still carried ("That was me a few years back", "My tiny Bristol backyard had me totally stuck", "From clueless in my…")
    r"|\bthat was (?:me|us)\b|\bhad me (?:totally |completely |so |really )?(?:stuck|stumped|lost|overwhelmed|beat|defeated)\b"
    r"|\bmy (?:old|tiny|little|first|small|messy|boring) (?:[\w-]+ ){0,2}(?:garden|back ?yard|backyard|yard|patio|home|house|flat)\b"
    r"|\bfrom [\w-]+ (?:in|with|about) my\b|\bevery (?:weekend|day|summer) wasted\b"
    # polish2: the resolution beat of the same invented story ("Now my backyard finally feels right.")
    r"|\bnow my (?:[\w-]+ ){0,2}(?:garden|back ?yard|backyard|yard|patio|home|house|flat)\b"
    r"|\bmy (?:[\w-]+ ){0,2}(?:garden|back ?yard|backyard|yard|patio) (?:finally|now) (?:feels|looks|works|is)\b"
    # F-024 (sweep 99df95da / 48d893ce): invented THIRD-PARTY client stories and proof ("One dad I worked with…", "I worked with a nurse
    # who…", "a client of mine closed…", "my client Sarah went…", "we've helped hundreds…"). Kept only when the member told it themselves.
    r"|\b(?:one|a|another|this|that) (?:[\w-]+ ){0,3}(?:I|we) (?:have |'ve )?(?:worked|coached|helped|trained|mentored|partnered|consulted) (?:with)?\b"
    r"|\b(?:I|we) (?:recently |once )?(?:worked|coached|helped|trained|mentored) (?:with )?(?:a|an|one|this) (?:[\w-]+ ){0,3}(?:who|that|called|named|whose)\b"
    r"|\b(?:a|one|another) (?:[\w-]+ )?(?:client|student|customer|member|mentee)s? of (?:mine|ours)\b"
    r"|\b(?:my|our) (?:[\w-]+ )?(?:client|student|customer|member|mentee)s? (?:[A-Z][a-z]+ )?(?:went|hit|made|closed|lost|dropped|doubled|tripled|booked|signed|grew|scaled|landed|got|saw)\b"
    r"|\b(?:I|we)(?:'ve| have) (?:already )?helped (?:hundreds|thousands|dozens|over \d+|\d[\d,]*\+?) (?:of )?(?:[\w-]+ ){0,3}(?:to )?\w+"
    # live fix A2 (19 Nov, coach on real AI): "I had a client who dropped two stone…", "dads I've coached usually drop…" and an invented
    # body/result figure by a deadline ("dropped two stone in 12 weeks"). Kept only when the member told it themselves.
    r"|\b(?:I|we) (?:had|have|once had) (?:a|an|one|this) (?:[\w-]+ ){0,3}(?:client|student|customer|member|mentee|guy|lad|dad|mum|woman|man)\b(?: (?:who|that|called|named))?"
    r"|\b(?:clients?|students?|customers?|members?|dads|mums|men|women|people|guys) (?:I|we)(?:'ve| have)? (?:work|worked|coach|coached|train|trained|help|helped) (?:with )?(?:typically |usually |often |all |tend to )?(?:drop|lose|lost|dropped|see|saw|hit|make|made|double|get|got|go|went)\b"
    # B3 (248be6d9 live webinar): "A few years back I was exactly where you are", "One dad told us after week three…",
    # "Office job, two young kids, zero energy by 7pm"
    r"|\bI (?:was|'ve been|have been) (?:exactly |once |just |right )?where you are\b|\b(?:a few|some|several|\d+|two|three|five) years (?:ago|back),? (?:I|me|my)\b"
    r"|\b(?:one|a|another|this) (?:[\w-]+ ){0,2}(?:client|dad|mum|mom|member|student|customer|guy|woman|man|lady|lad|parent)s? (?:told|said to|messaged|emailed|texted|wrote to) (?:us|me)\b"
    r"|\b(?:office|desk|corporate|full-on|full-time|9-to-5) job,? (?:and |with )?(?:two|three|\d) (?:young |little |small )?(?:kids|children)\b"
    # B2 (c0c8e26a live caption): an invented persona told as if it happened ("One busy dad in his 30s came to us exactly like that.",
    # "A mum of two joined our programme…", "Mark, 41, signed up last spring")
    r"|\b(?:one|a|another|this|that|our) (?:[\w-]+ ){0,4}(?:client|dad|father|mum|mom|mother|member|student|customer|guy|woman|man|lady|lad|parent|bloke|couple)s?"
    r"(?: of (?:two|three|\d))?(?: in (?:his|her|their) (?:\d0s|\d0's|twenties|thirties|forties|fifties|sixties|early \w+|late \w+|mid-?\w+))?,?"
    r" (?:came to|joined|signed up (?:with|for|to)|reached out to|found|started with|enrolled (?:in|on|with)|walked into) (?:us|me|our|my)\b"
    r"|\b[A-Z][a-z]+, (?:\d\d|a \w+ \w+),? (?:came to|joined|signed up|reached out|started)\b"
    # live fix A3 (webinar on real AI): an invented first-person life story ("I had two young kids and a full-on office job…")
    r"|\bI (?:had|have|was juggling|was raising) (?:two|three|four|\d|a|an) (?:young |little |small )?(?:kids|children|boys|girls|sons?|daughters?)\b"
    r"|\bI (?:had|was in|worked|was working) (?:a |an )?(?:full-on|full-time|demanding|desk|office|corporate|9-to-5) (?:[\w-]+ )?(?:job|role|career)\b"
    r"|\b(?:two|three|\d) young (?:kids|children)\b[^.!?\n]{0,40}\b(?:office|desk|corporate|full-on|full-time) job\b"
    r"|\b(?:dropp?(?:ed|ing)?|lost|los(?:e|es|ing)|gain(?:ed|s|ing)?|shed)\s+(?:about |over |around |nearly |almost )?(?:\d+(?:\.\d+)?|a|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty)\s+(?:stone|kg|kilos?|lbs?|pounds|inches|dress sizes?|percent body ?fat|% body ?fat)\b[^.!?\n]{0,30}\b(?:in|within|over)\s+(?:just |only )?(?:\d+|one|two|three|four|five|six|eight|ten|twelve)\s+(?:days?|weeks?|months?)\b", re.I)
_BUYER = re.compile(r"^#{1,6} .*\b(?:their words|pains?|desires?|objections?|voice of (?:the )?customer|what they say)\b", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+|(?<=own experience\])\s+")
_ADVICE = re.compile(r"\b(?:avoid|never|don't|do not|instead of|no (?:fake|invented)|made-up|invented|fake|e\.g\.|for example)\b|\blines? like\b", re.I)
_PAST = re.compile(r"\bI (?:tried|built|made|created|found|felt|had|was|got|went|knew|thought|spent|learned|learnt|realised|realized|started|decided|changed|turned|figured|wasted)\b|\bmy (?:family|wife|husband|kids)\b"
                   r"|\b(?:he|she|they) (?:finally |had |'d )?(?:dropped|lost|went|hit|made|closed|doubled|tripled|kept|booked|signed|got|was|were|felt|started|grew|landed|saw|joined|came|found|finished|ended)\b|\b\d+ (?:days|weeks|months|years) later\b"
                   r"|^\W*(?:juggling|balancing|working|running|struggling|stuck|exhausted|tired|drained)\b", re.I)   # B2: the persona's set-up fragment   # F-024: the rest of an invented client's beat
def _hit(x): return STORY.search((x or "").replace("\u2019", "'").replace("\u2018", "'"))

def _told(sent, member):
    """The member told this story themselves: a run of 4+ of the sentence's words appears in their own text."""
    if not member: return False
    w = re.findall(r"[a-z0-9£$']+", sent.lower()); m = " " + " ".join(re.findall(r"[a-z0-9£$']+", member.lower())) + " "
    return any(" " + " ".join(w[i:i + 4]) + " " in m for i in range(max(0, len(w) - 3))) if len(w) >= 4 else False

def _seg(line, member):
    keep, put = [], False
    lead = line[:len(line) - len(line.lstrip())]
    for s in _SENT.split(line.strip()):
        m = _hit(s)
        if m and not _told(s, member) and not _ADVICE.search(s[:m.start()]):
            if not put:
                pre = re.match(r"^(?:[-*>]\s+|\d+\.\s+)?(?:\*\*[^*]{1,40}:\*\*\s*|[A-Z][\w ]{0,30}:\s+)?", s).group(0)   # keep a 'Hook:' / bullet lead-in
                keep.append(pre + _slot_for(m.group(0))); put = True
            continue
        if _has_ph(s): put = True   # already cut once (idempotent across passes)
        elif put and _PAST.search(s.replace("\u2019", "'")) and not _told(s, member): continue   # the rest of the invented beat
        keep.append(s)
    return lead + " ".join(keep) + (" " if line.endswith(" ") else "")

# B2 (19 Nov live): a member with no real proof on file asked for "a client success story I can use in my ads" and got an invented one
# ("Office dad, 38... Three months later he's fitter") or "tell the story of the most similar plumber". The answer is a marked slot.
STORY_ASK = re.compile(r"\b(?:success|client|customer|case|transformation|before[- ]and[- ]after)\s+(?:stor(?:y|ies)|study|studies)\b"
                       r"|\btestimonials?\b|\b(?:write|give|make|draft)\s+(?:me\s+)?(?:a|some)\s+(?:client\s+)?(?:result|win|proof)s?\b", re.I)
STORY_SLOT = "[your story: a real client's result, in their words, with their permission]"


def has_proof(profile, memory_text=""):
    """The member has real proof on file: a proof/testimonial field, or a client stage past 'none', or a told story in memory."""
    p = profile or {}
    if str(p.get("proof") or p.get("testimonials") or p.get("case_studies") or "").strip(): return True
    return bool(re.search(r"\b(?:my|our|a) client\b[^.]{0,80}\b(?:got|lost|dropped|went|said|hit|made|booked)\b", memory_text or "", re.I))


def story_request_answer(question, profile, memory_text=""):
    """None unless the member asks for a success story / testimonial and has no proof on file; then the only honest answer."""
    if not STORY_ASK.search(question or "") or has_proof(profile, memory_text): return None
    return ("You don't have a client result on file yet, so I won't write one: an invented story or testimonial breaks ad platform rules "
            "and your buyers' trust. Here's the slot to fill once you have a real one:\n\n"
            f"**{STORY_SLOT}**\n\n"
            "How to get your first one:\n"
            "- Run your offer for one or two people at a reduced rate in exchange for an honest review.\n"
            "- Before you start, write down where they are now; at the end, ask what changed, in their words, and whether you may use it.\n"
            "- Until then, lead your ads with your method and who it's for, not a result. Don't borrow anyone else's client story.")


def scrub_stories(text, member=None):
    """-> text with invented first-person stories replaced by one placeholder per paragraph. Code blocks and coaching about
    stories ('avoid lines like "My wife and I…"') are left alone."""
    if not text or not (_hit(text) or _has_ph(text)): return text
    member = MEMBER_TEXT.get() if member is None else member
    out, fence, buyer = [], False, False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if line.startswith("#") and not fence: buyer = bool(_BUYER.match(line))   # buyer-voice quotes (ICP pains in their words) are not the owner's story
        if fence or buyer or not (_hit(line) or _has_ph(line)): out.append(line); continue
        if line.lstrip().startswith("|"):   # table row: each cell on its own so the columns survive
            out.append("|".join(_seg(c, member) if (_hit(c) or _has_ph(c)) else c for c in line.split("|"))); continue
        out.append(_seg(line, member))
    return "\n".join(out)

def _names():
    names = set()
    try:
        from . import agent
        names |= {k for k in agent.TOOLS if "_" in k}
    except Exception: pass
    try:
        from .agentpc import tools as T
        names |= {k for k in T.TOOLS if "_" in k}
    except Exception: pass
    return names | {"ai_image", "ai_video", "review_work", "run_python", "write_file", "read_file", "list_files", "publish_app", "web_search", "fetch_url", "quick_answer"}

PLAIN = {"ai_image": "AI image editing", "ai_video": "AI video", "review_work": "the review", "run_python": "code", "write_file": "a file",
         "read_file": "the file", "list_files": "the file list", "publish_app": "publishing", "publish_preview": "a preview", "web_search": "a web search",
         "fetch_url": "the page", "quick_answer": "a quick answer", "voice_note": "a voice note", "queue_for_approval": "your approval queue"}
_RX = None
def scrub_tool_names(text):
    """Internal tool identifiers ('I used ai_image', '`review_work`') read as plain words in member-facing text. Code blocks stay as they are."""
    global _RX
    if not text or "_" not in text or not re.search(r"\s", text.strip()): return text   # a bare identifier (card kind, field value) is data, not prose
    if _RX is None:
        _RX = re.compile(r"`?(?<![\w./-])(" + "|".join(sorted(map(re.escape, _names()), key=len, reverse=True)) + r")(?![\w-]|\.\w)`?(?:\s+(?:tool|skill))?")
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        out.append(line if fence else _RX.sub(lambda m: PLAIN.get(m.group(1), m.group(1).replace("_", " ")), line))
    return "\n".join(out)


_BUILD_NOTE = re.compile(r"\s*\((?:[^()]{0,40}\b)?(?:replac|overwr|swapp)\w*\s+(?:the|a|an|my|our)?\s*(?:old\s+|earlier\s+|previous\s+)?(?:placeholder|stub|dummy|temp(?:orary)?)[^()]{0,40}\)", re.I)
_BUILD_NOTE2 = re.compile(r"\s*\b(?:This |It )?(?:replaced|overwrote|swapped out) (?:the |a |an )?(?:old |earlier |previous )?(?:placeholder|stub|dummy|temporary)(?: file| video| image| clip)?\.", re.I)
_TASK_DONE = re.compile(r"\s*\bTask (?:is )?(?:complete|completed|done|finished)[.!]?\s*$", re.I)
def scrub_build_notes(text):
    """polish1: the member never made a placeholder, so '(replaced the placeholder)' and a robotic 'Task complete.' are build notes,
    not news for them. Removed from member-facing text; code blocks untouched."""
    if not text or not re.search(r"placeholder|stub|dummy|temporar|task\s+(?:is\s+)?(?:complete|done|finished)", text, re.I): return text
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if not fence:
            l2 = _TASK_DONE.sub("", _BUILD_NOTE2.sub("", _BUILD_NOTE.sub("", line)))
            if not line[:1].isspace(): l2 = l2.lstrip()
            line = l2 if l2.strip() or not line.strip() else line
        out.append(line)
    return "\n".join(out)


# polish2: the agent's own line never shows our white-label placeholders ("It uses [course author] method") or step-log notes
# ("Last version (step 27)", "over multiple iterations"). Content placeholders for the member ("[your story here: ...]") are untouched.
_WL_METHOD = re.compile(r"(?:\bthe\s+)?\[(?:course|source) author\](?:'s|’s)?\s+(method|framework|system|approach|money maths|playbook|process|model)\b", re.I)
_WL_ANY = re.compile(r"(?:\bthe\s+)?\[(?:course author|source author|source brand)\](?:'s|’s)?", re.I)
_STEP_NOTE = re.compile(r"\s*\((?:at |from |in |see )?step \d+\)|\s+over (?:multiple|several|many|a few) (?:iterations|passes|rounds)\b", re.I)
_STEP_DONE = re.compile(r"\b(created|saved|built|made|written|recorded|generated|finished|done)\s+(?:in|at|during) step \d+\b(?!\s+of\b)", re.I)
# t980u live: a flash-sale reply carried "Make sure every money figure stays in $ exactly as typed." (the currency rule, echoed back)
_RULE_ECHO = re.compile(r"(?:(?<=[.!?])\s+|^)(?:Make sure|Ensure|Remember)\b[^.!?\n]{0,40}\b(?:money|currency|amounts?|figures?)\b[^.!?\n]{0,60}\b(?:exactly as typed|as typed|the member typed|never convert\w*|no conversion)[^.!?\n]*[.!?]?", re.I)


def scrub_internal_notes(text):
    if text and _RULE_ECHO.search(text): text = _RULE_ECHO.sub("", text)
    if not text or not re.search(r"\[(?:course|source)|\bstep \d|iterations|passes|rounds", text, re.I): return text
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if not fence:
            line = _WL_METHOD.sub(lambda m: "this " + m.group(1), line)
            line = _WL_ANY.sub("the programme", line)
            line = _STEP_NOTE.sub("", line)
            line = _STEP_DONE.sub(r"\1", line)
        out.append(line)
    return "\n".join(out)


# B3: invented value stacks ("Bonus 1 (worth £497)", "over £3000 in real value") are dropped from AI-written copy; the member states
# their real price, never a made-up "worth".
_VALUE = re.compile(r"\s*\(\s*(?:worth|valued at|value|a value of|rrp)\s*:?\s*(?:over\s+)?[£$€]\s?\d[\d,]*(?:\.\d+)?\s*\)"
                    r"|\s*[-–—,:]?\s*\b(?:worth|valued at|a value of)\s+(?:over\s+|more than\s+)?[£$€]\s?\d[\d,]*(?:\.\d+)?\b"
                    r"|[^.!?\n]*\b(?:over|more than|almost|nearly)\s+[£$€]\s?\d[\d,]*(?:\.\d+)?\s+(?:in|of)\s+(?:real\s+|total\s+|combined\s+)?value\b[^.!?\n]*[.!?]?"
                    r"|[^.!?\n]*\btotal\s+value\b\s*:?\s*[£$€]\s?\d[\d,]*[^.!?\n]*[.!?]?", re.I)


def scrub_value_stack(text):
    return re.sub(r"[ \t]{2,}", " ", _VALUE.sub("", text or "")).strip() if text and _VALUE.search(text) else text
