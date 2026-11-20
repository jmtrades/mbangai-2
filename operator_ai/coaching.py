"""Student coaching mode (SPEC_MBANG_v2.md milestone M5 part 1). Zero AI.

A student pastes a DM, follow-up, cold video pitch script, profile bio, content caption/script or a reminder sequence. We return
LINE-LEVEL fixes: the quoted line, what's wrong, the fix, and the programme material behind it (Kajabi lessons with timestamps,
the Kajabi/MGO SOPs, the signed Show Rate and Cold Video Pitch SOPs). It extends what exists rather than duplicating it:
  - the whole-asset score comes from critique.score() (same rubrics, same guardrails); this module adds the per-line layer and
    critique.score() returns it as `line_fixes`;
  - the Work Reviewer (agents/reviewer.py) attaches the same line fixes to its DM-script and Loom reviews.
Guardrails per line: prospect outreach (DM, follow-up, cold pitch) gets the outreach rule (no price/fee words, only the
"$50k-$100k a month" figure); the student's own assets (profile bio, content, reminders to their own registrants) get the
client-asset rules (price allowed). Claims, guarantees, income claims and banned names block everywhere.
AI rewrite slots are off (token budget 0): fixes are rule-based instructions plus short example lines, not rewrites of the
student's whole message."""
import re, threading
from . import guardrails
_EXCL = threading.local()   # passages screened out of the current review (they describe a deceptive tactic)
from .rubrics import AI_WORDS

def K(file, quote, title): return {"file": file, "line": 0, "quote": quote, "title": title}
KJ = "refs/mbang_kajabi/"
VDF = K(KJ + "videos/sales_07_the-value-driven-follow-up/breakdown.md", "Selfish follow-up is everywhere and nobody responds to it.", "Kajabi lesson: The Value Driven Follow up")
VDF_LIB = K(KJ + "videos/sales_07_the-value-driven-follow-up/breakdown.md", "You need a huge library", "Kajabi lesson: The Value Driven Follow up")
VQ = K(KJ + "videos/sales_09_value-added-questions-vs-selfish-questions/breakdown.md", "The reframe: explain why first.", "Kajabi lesson: Value Added Questions vs Selfish Questions")
SELFIE = K(KJ + "videos/sales_06_selfie-follow-up-video-texts-get-an-iphone/breakdown.md", "automated reminders are easy to ignore", "Kajabi lesson: Selfie Follow up Video Texts")
SELFIE_LEN = K(KJ + "videos/sales_06_selfie-follow-up-video-texts-get-an-iphone/breakdown.md", "Length 10-30 s, filmed on the phone, selfie framing, personal", "Kajabi lesson: Selfie Follow up Video Texts")
SELL_STEP = K(KJ + "videos/live_04_content-pieces-that-aid-the-sales-process/breakdown.md", "no reason to watch means they won't", "Kajabi live training: Content Pieces That Aid The Sales Process")
GRP_A = "Kajabi weekly group call: B2B acquisition, sales follow-up, content systems"
CONVO = K(KJ + "transcript_A.md", "you start a conversation with everyone", GRP_A)
SUBS = K(KJ + "transcript_A.md", "you want to have the subtitles because not everyone will have their sound on", GRP_A)
ANCHOR = K(KJ + "transcript_A.md", "So you have negative anchor and the unique mechanism", GRP_A)
FIRSTTIME = K(KJ + "transcript_A.md", "What does he need to believe about me?", GRP_A)
COMMENT = K(KJ + "transcript_A.md", "You want to have it on screen at the end", GRP_A)
CAPTION = K(KJ + "transcript_A.md", "So it's a compressed version of what you're saying in the video", GRP_A)
FREEBIE = K(KJ + "transcript_A.md", "In the description, you ideally have a freebie", GRP_A)
GRP_B = "Kajabi live training: How to build & blow up a personal brand optimized for conversions"
ATTRACT = K(KJ + "transcript_B.md", "With personal brands, you attract who you are.", GRP_B)
EVERYONE = K(KJ + "transcript_B.md", "I just feel like she speaks to everyone.", GRP_B)
TALKTO = K(KJ + "transcript_B.md", "Want to join my webinar, subscribe now and sign up", GRP_B)
SR = "Show Rate & Connection Rate guide (signed SOP, Kajabi Resources)"
SELFISH = K("sops/show_rate_sales_guide.txt", "Selfish follow up when you haven’t gotten any response can also include examples like:", SR)
EARN = K("sops/show_rate_sales_guide.txt", "Always go by the golden rule of earning the call with value first", SR)
MICRO = K("sops/show_rate_sales_guide.txt", "One last micro commitment. Then you send the booking link.", SR)
CVP = "Perfect Cold Video Pitch (signed SOP, Kajabi Resources)"
CVP_OPEN = K("sops/cold_video_pitch.txt", "I'm reaching out to you with this video to bring value you can use", CVP)
CVP_ONE = K("sops/cold_video_pitch.txt", "I like to pitch people on a strategy", CVP)
CVP_CPR = K("sops/cold_video_pitch.txt", "CPR - Clear Process to Revenue", CVP)
CVP_CTA = K("sops/cold_video_pitch.txt", "hop on a zoom call together this week", CVP)
PROFILE = K("sops/cuban_link.txt", "Social profile optimized (header, bio, proof, clear CTA).", "Cuban Link Method SOP (Kajabi Resources)")
USP_BIO = K("sops/usp_creation.txt", "Instagram Bio", "USP Creation SOP (Kajabi Resources)")
INTENT = K("sops/social_media_content.txt", "should never be created just to have something to post", "Social Media Content SOP (Kajabi Resources)")
HOUSE = {"file": None, "line": 0, "quote": None, "title": "house rule (ours, not from the programme material)"}
GUARD = {"file": None, "line": 0, "quote": None, "title": "copy guardrail (house rule, applies to every queued draft)"}

KINDS = {"dm": "DM / first message", "follow_up": "Follow-up message", "cold_video_pitch": "Cold video pitch script",
         "profile_bio": "Profile bio", "content": "Content caption / short-form script", "show_up": "Reminder / show-up messages"}
CRITIQUE_KIND = {"dm": "dm_opener", "follow_up": "follow_up", "cold_video_pitch": "cold_video_pitch", "profile_bio": "profile_bio",
                 "content": "content_post", "show_up": "show_up_sequence"}
OUTREACH = {"dm", "follow_up", "cold_video_pitch"}

SELFISH_RX = re.compile(r"following up(?: on my last message)?|jump on a (?:quick )?call|\b\d+\s?min(?:ute)?s? free\b|haven'?t heard (?:back )?from you|"
                        r"are you still interested|just checking in|did you see my (?:last )?message|did you (?:get a chance to )?watch the video|bumping (?:this|my)", re.I)
CALL_ASK = re.compile(r"\b(?:hop|jump|get) on a (?:quick )?(?:call|zoom)|book a (?:call|time|slot)|\bcalendly\b|cal\.com", re.I)
LINK = re.compile(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|io|co|me|ly)\b/?", re.I)
FLATTER = re.compile(r"\b(?:love|loving|loved) your (?:content|page|posts?|videos?|account)\b|\bhuge fan\b|\bi was impressed by\b|\bhope (?:you're|you are|all is) (?:well|good|doing well)\b|\bhope this finds you\b", re.I)
ME_FIRST = re.compile(r"\bmy name is\b|\bi'?m [a-z]+ (?:from|and i)\b|\bwe are an?\b|\bi run an?\b|\bi own an?\b|\bour agency\b", re.I)
VAGUE_BIO = re.compile(r"^(?:[\w ]{2,25}\s?[|•·/]\s?){2,}[\w ]{2,25}$|\b(?:entrepreneur|mentor|visionary|dreamer|hustler|ceo)\b(?![^.\n]*\bhelp)", re.I)
QUOTE_BIO = re.compile(r"\b(?:living my best life|dream big|grind|hustle|blessed|good vibes|no excuses|stay humble)\b", re.I)
HELP_BIO = re.compile(r"\b(?:i|we) help\b|\bhelping\b|\bfor (?:busy|coaches|founders|[a-z]+ (?:owners|coaches))", re.I)
CTA_BIO = re.compile(r"\b(?:dm me|comment|link (?:below|in bio)|tap (?:below|the link)|free (?:guide|training|workshop|checklist)|apply|book)\b|👇|⬇", re.I)
PROOF_BIO = re.compile(r"\b(?:clients?|students?|featured|years|coached|helped|built|case stud)\w*", re.I)
SUB_ASK = re.compile(r"\b(?:subscribe|sign up now|like and subscribe|smash (?:the|that) like)\b", re.I)
KEYWORD = re.compile(r"\bcomment\s+['\"“]?[A-Z0-9]{2,}['\"”]?|\bcomment (?:the word|below)\b", re.I)
GENERIC_REMIND = re.compile(r"\b(?:this is a (?:friendly )?reminder|reminder:|your appointment (?:is|with)|do not reply|automated message)\b", re.I)
AIW = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in AI_WORDS) + r")\b", re.I)
PLACEHOLDER = re.compile(r"\[[A-Za-z][A-Za-z _/-]{1,30}\]|\{\{?\s*\w+\s*\}?\}|\((?:business|owner|first|prospect)\s*name\)|<(?:name|brand)>", re.I)
HASHTAG = re.compile(r"(?:#\w+\s*){6,}")

# per-line rules: (id, kinds, regex/func(line, i, n) -> match text or None, issue, fix, cite)
def _rx(rx): return lambda l, i, n: (m.group(0) if (m := rx.search(l)) else None)
LINE_RULES = [
 ("selfish", {"dm", "follow_up", "show_up"}, _rx(SELFISH_RX), "Selfish follow-up: it asks for their attention and gives nothing back, so people don't respond.",
  "Replace it with something they'd value: a short video on their exact problem, a relevant update, a case study, or an intro to a client. Example: \"Made you a 2-minute breakdown of the drop-off on your registration page.\"", [SELFISH, VDF]),
 ("call_first", {"dm"}, _rx(CALL_ASK), "Asks for a call before earning it with value.",
  "Lead with one specific, useful observation about their business; ask permission before any call ask.", [EARN]),
 ("link_first", {"dm"}, lambda l, i, n: (m.group(0) if (m := LINK.search(l)) else None), "A link in the first message: send the booking link only after a yes.",
  "Remove the link. Get a micro-yes first (\"Want me to send it over?\"), then send it.", [MICRO]),
 ("flattery", {"dm", "follow_up"}, _rx(FLATTER), "Generic warm-up. It reads like a template and says nothing about their business.",
  "Open on their business instead: one real thing you noticed and the issue it points to. Example: \"Saw your webinar ads are pointing to a 4-field form.\"", [CONVO]),
 ("me_first", {"dm", "cold_video_pitch"}, lambda l, i, n: (m.group(0) if i == 0 and (m := ME_FIRST.search(l)) else None), "Opens on you, not on them.",
  "Make line 1 about their business or result; your name can come later.", [CONVO, CVP_OPEN]),
 ("questions", {"dm", "follow_up"}, lambda l, i, n: l.strip() if l.count("?") >= 2 else None, "Several questions in one line; they'll answer none.",
  "Keep one low-friction question per message.", [MICRO]),
 ("cvp_open", {"cold_video_pitch"}, lambda l, i, n: l.strip()[:80] if i == 0 and not re.search(r"\byour\b|\byou\b", l, re.I) else None, "The pitch doesn't open on their business.",
  "Open with their business name and the value you'll bring them in this video.", [CVP_OPEN]),
 ("cvp_many", {"cold_video_pitch"}, lambda l, i, n: (m.group(0) if (m := re.search(r"\b(?:another|second|also a|a few) strateg(?:y|ies)\b", l, re.I)) else None), "More than one strategy.",
  "Pitch ONE named strategy and explain it simply; save the others for the call.", [CVP_ONE]),
 ("bio_vague", {"profile_bio"}, lambda l, i, n: (l.strip() if (VAGUE_BIO.search(l) and not HELP_BIO.search(l)) else None), "Title stack: it says what you are, not who you help or what result they get.",
  "Say who you help and the outcome, in one line. Example: \"I help busy coaches fill webinars with booked calls.\"", [USP_BIO, PROFILE]),
 ("bio_quote", {"profile_bio", "content"}, _rx(QUOTE_BIO), "Generic motivational line: it speaks to everyone, so it attracts no one in particular.",
  "Swap it for a line your exact buyer recognises (their problem, their world).", [ATTRACT, EVERYONE]),
 ("content_subscribe", {"content", "show_up"}, _rx(SUB_ASK), "Talks TO them (\"subscribe/sign up\") instead of WITH them.",
  "Ask like a person: a comment keyword for a free resource, or a personal invite.", [TALKTO, COMMENT]),
 ("content_hashtags", {"content"}, _rx(HASHTAG), "Hashtag block: no job in the sale.", "Cut to 0-3 relevant tags; spend the space on the comment keyword.", [INTENT]),
 ("hook_long", {"content"}, lambda l, i, n: l.strip()[:80] if i == 0 and len(l.split()) > 14 else None, "Line 1 (the on-screen title/hook) is too long to read at a glance.",
  "Cut line 1 to 14 words or fewer: a negative anchor plus your mechanism. Example: \"Your webinar isn't the problem. Your show-up sequence is.\"", [ANCHOR]),
 ("robot_reminder", {"show_up"}, _rx(GENERIC_REMIND), "Reads like an automated 'restaurant reminder': easy to ignore.",
  "Make it personal (their name, one line about why to show up), and add a 10-30 s selfie video note from the host or setter.", [SELFIE, SELFIE_LEN]),
 ("ai_words", set(KINDS), _rx(AIW), "AI-sounding word.", "Use the plain word you'd say out loud.", [HOUSE]),
 ("placeholder", set(KINDS), _rx(PLACEHOLDER), "Unfilled placeholder.", "Fill it with the real detail before sending or posting.", [HOUSE]),
]

# whole-asset gaps, pinned to the line where the fix goes: (id, kinds, missing-test(text) -> bool, where, issue, fix, cite)
GAPS = [
 ("fu_value", {"follow_up"}, lambda t: not re.search(r"\b(video|breakdown|example|case study|update|noticed|made (?:this|you)|resource|pdf|checklist|idea|intro|podcast)\b", t, re.I), "end",
  "No value in the follow-up: nothing new for them.", "Add one asset from your library that matches where they are: a video on their bottleneck, a case study, a product update, or a client intro.", [VDF_LIB, VDF]),
 ("fu_selfie", {"follow_up", "show_up"}, lambda t: not re.search(r"video", t, re.I), "end",
  "Text only. A selfie video note is much harder to ignore.", "Add a 10-30 s selfie video note: their name, one specific line, and why it matters to them.", [SELFIE, SELFIE_LEN]),
 ("cvp_cpr", {"cold_video_pitch"}, lambda t: not re.search(r"revenue|make (?:more )?money|sales|leads|booked calls", t, re.I), "end",
  "No clear process to revenue: they won't see how this makes them money.", "Walk through step by step how the strategy turns into leads, calls and revenue.", [CVP_CPR]),
 ("cvp_cta", {"cold_video_pitch"}, lambda t: not re.search(r"\bcall\b|\bzoom\b|\bchat\b", t, re.I), "end",
  "No call to action.", "Close with one clear ask for a short call this week.", [CVP_CTA]),
 ("bio_help", {"profile_bio"}, lambda t: not HELP_BIO.search(t), 1, "Doesn't say who you help or what result they get.",
  "Line 1: \"I help [who] get [result] without [pain].\"", [USP_BIO]),
 ("bio_proof", {"profile_bio"}, lambda t: not PROOF_BIO.search(t), 2, "No proof line.", "Add one real, checkable proof point (years doing it, clients served, a real result with permission).", [PROFILE]),
 ("bio_cta", {"profile_bio"}, lambda t: not CTA_BIO.search(t), "end", "No clear call to action.", "End with one action: a free resource behind a comment keyword or link.", [PROFILE, FREEBIE]),
 ("content_keyword", {"content"}, lambda t: not KEYWORD.search(t), "end", "No comment keyword / giveaway at the end.",
  "End with \"Comment WORD and I'll send you [free resource]\", on screen and in the caption.", [COMMENT, FREEBIE]),
 ("content_subs", {"content"}, lambda t: len(t.split()) > 25 and not re.search(r"subtitle|caption", t, re.I) and re.search(r"\b(?:video|reel|script|on screen)\b", t, re.I), "end",
  "Script doesn't plan burned-in subtitles.", "Add burned-in subtitles: most people watch muted.", [SUBS]),
 ("show_reply", {"show_up"}, lambda t: not re.search(r"\breply\b|confirm", t, re.I), "end", "No ask to confirm.", "Ask them to reply (e.g. \"reply READY\") so you know who's coming.", [EARN]),
]

def detect(text):
    t = text.lower(); lines = [l for l in text.splitlines() if l.strip()]
    if re.search(r"comment\s+[a-z0-9]{2,}|#\w+|reel|on[- ]screen|caption|hook:", t): return "content"
    if re.search(r"(?:^|\n)\s*(?:i|we) help\b|\|", t) and len(t) < 260: return "profile_bio"
    if re.search(r"reminder|starts in|see you (?:tomorrow|tonight)|your call (?:is|tomorrow)", t): return "show_up"
    if re.search(r"\b(?:in )?this video\b", t) and re.search(r"strateg", t): return "cold_video_pitch"
    if re.search(r"\bfollow(?:ing)?[- ]up\b|last message|still interested|checking in|did you see my|haven'?t heard", t): return "follow_up"
    return "dm"

def _cites(cs):
    from .critique import resolve
    out = []
    for c in cs:
        if not c.get("file"): out.append(c); continue
        r = resolve(c)
        if not r: continue
        t = guardrails.teaches_tactic(f"{r.get('title', '')}\n{r.get('quote', '')}")
        if t:   # never cite a passage that teaches a deceptive tactic as the reason for a fix
            ex = getattr(_EXCL, "items", None)
            if ex is not None and r["file"] not in {e["file"] for e in ex}:
                ex.append({"title": r.get("title"), "file": r["file"], "lines": r.get("line"), "tactic": t, "note": guardrails.EXCLUDED_NOTE.format(t=t)})
            continue
        from .diagnostic import _src
        line = _src(r["file"]).read_text(errors="ignore").splitlines()[r["line"] - 1]
        ts = re.search(r"\[(\d{1,2}:\d{2}(?::\d{2})?)", line)
        out.append({**r, **({"at": ts.group(1)} if ts else {})})
    return out

DECEPTION_FIX = {
    guardrails.T_CHAT: "Remove it. Ask real attendees real questions (\"type yes if...\", \"where are you watching from?\").",
    guardrails.T_NAMES: "Read out real bookings only: first names with consent, or \"three people just booked\".",
    guardrails.T_INCOME: "Remove the figure, or replace it with a real, verifiable result you have permission to share.",
    guardrails.T_GUAR: "Remove it. If you offer a guarantee, make it real, conditional and written down.",
    guardrails.T_SCARCE: "Remove the pressure line. Use a real deadline or real capacity only, and say why it exists.",
    guardrails.T_PROOF: "Use real, permissioned testimonials and case studies only, or leave this out.",
}

def line_fixes(text, kind):
    """[{line, quote, issue, fix, rule, cites[], blocking}] ordered by line. Guardrail hits are per line too."""
    lines = text.splitlines(); out = []
    outreach = kind in OUTREACH
    nonempty = [i for i, l in enumerate(lines) if l.strip()]
    first = nonempty[0] if nonempty else 0
    for i, l in enumerate(lines):
        if not l.strip(): continue
        rel = nonempty.index(i)
        for rid, kinds, test, issue, fix, cs in LINE_RULES:
            if kind not in kinds: continue
            m = test(l, rel, len(nonempty))
            if m: out.append({"line": i + 1, "quote": l.strip()[:200], "match": str(m)[:80], "rule": rid, "issue": issue, "fix": fix, "cites": _cites(cs), "blocking": False})
        g = guardrails.check(l, prospect=outreach, client_asset=not outreach)
        for f in g["flags"]:
            if f["group"] == "review":   # truthful deadlines/capacity are allowed with a basis: a person checks, nothing blocks
                out.append({"line": i + 1, "quote": l.strip()[:200], "match": f["match"], "rule": "guardrail:review", "blocking": False,
                            "issue": "Deadline or limited capacity with no stated reason.", "fix": "Keep it only if it's real, and say why (e.g. \"closes Friday because the cohort starts Monday\"). A person checks it before approval.", "cites": [GUARD]})
                continue
            mm = (f.get("match") or "").lower()
            dup = None if f["group"] == "deception" else min((x for x in out if x["line"] == i + 1 and x["match"] and mm and (mm in x["match"].lower() or x["match"].lower() in mm)), key=lambda x: abs(len(x["match"]) - len(mm)), default=None)
            if dup:  # same words already explained by a coaching rule: mark it blocking instead of listing it twice
                dup["blocking"] = True; dup["issue"] += " The copy guardrail also blocks this wording."; dup["cites"] = dup["cites"] + [GUARD]; continue
            out.append({"line": i + 1, "quote": l.strip()[:200], "match": f["match"], "rule": "guardrail:" + f["group"], "blocking": True,
                        "issue": f"Blocked by the copy guardrail: {f['rule']}" + (" (prospect outreach: no prices, fees or income figures)" if outreach and f["group"] in ("money", "pricing") else ""),
                        "fix": DECEPTION_FIX.get(f["rule"], "Remove it; the assistant never writes this, even where source material teaches it.") if f["group"] == "deception" else "Remove it or rewrite it without the claim." if f["group"] != "pricing" else "Take the price/fee out of outreach; talk about it on the call.", "cites": [GUARD]})
    t = text
    for gid, kinds, missing, where, issue, fix, cs in GAPS:
        if kind in kinds and missing(t):
            ln = (nonempty[-1] if where == "end" else nonempty[min(where, len(nonempty)) - 1]) + 1 if nonempty else 1
            out.append({"line": ln, "quote": lines[ln - 1].strip()[:200] if lines else "", "match": "", "rule": gid, "issue": issue, "fix": fix, "cites": _cites(cs), "blocking": False, "gap": True})
    return sorted(out, key=lambda x: (x["line"], not x["blocking"]))

def review(text, kind="auto", max_rewrites=2, token_budget=0):
    """Whole-asset score + line fixes via critique.run (same rubric, same guardrails, same capped/inactive rewrite slot)."""
    from . import critique
    kind = detect(text) if kind in (None, "", "auto") else str(kind).lower()
    ck = CRITIQUE_KIND.get(kind) or critique.ALIASES.get(kind) or (kind if kind in critique.RUBRICS else None)
    if ck is None: kind, ck = "dm", "dm_opener"   # unknown words only; 'vsl', 'funnel', 'webinar'... keep their own rubric (P6 item 5)
    _EXCL.items = []
    sc = critique.run(text, ck, rewriter=None, max_rewrites=max_rewrites, token_budget=token_budget)  # no rewriter: zero AI
    fixes = sc["line_fixes"] or []
    rules, score_, blocked = list(sc["rules"]), sc["score"], sc.get("blocked")
    bl = [f for f in fixes if f.get("blocking")]
    if bl and not blocked:   # A16: a line-level block fails the whole draft too (score capped, headline, checklist row)
        rs = critique.blocked_reasons(bl); score_ = min(score_, critique.BLOCK_CAP); rules.append(critique.blocked_rule(rs)); blocked = "Blocked: " + "; ".join(rs)
    elif blocked:
        score_ = min(score_, critique.BLOCK_CAP)
    return {"kind": kind, "label": KINDS.get(kind) or sc["label"], "critique_kind": sc["kind"], "blocked": blocked, "formula": sc.get("formula"),
            "guardrail_mode": "prospect outreach (no prices, fees or income figures)" if kind in OUTREACH else "your own asset (price allowed; claims, deceptive tactics and names still blocked)",
            "score": score_, "pass_bar": sc["pass_bar"], "status": "blocked" if blocked else sc["status"],
            "passed": sc["passed"] and not bl and not blocked, "rules": rules, "blocking": sc["blocking"], "line_fixes": fixes,
            "lines_flagged": len({f["line"] for f in fixes if not f.get("gap")}), "rewrites": sc["rewrites"],
            "rewrite": {"status": "off", "reason": "Rule-based check: this checker doesn't use AI, so fixes are rule-based instructions"},
            "excluded": list(_EXCL.items)}

DEMOS = {
 "dm": "Hey! Hope you're well. My name is Sam and I run a marketing agency.\nLove your content! Want to jump on a quick call this week? https://calendly.com/demo-sam\nWe guarantee 30 booked calls in 30 days.",
 "follow_up": "Hi Jess, just following up on my last message.\nAre you still interested? Did you see my message?\nI have 15 min free tomorrow if you want to chat.",
 "cold_video_pitch": "Hi, I'm Sam from Growth Lab and we are a full-service agency.\nIn this video I'll show you our Fly Trap strategy, and another strategy for your email list.\nLet me know what you think.",
 "profile_bio": "Entrepreneur | Mentor | Visionary\nLiving my best life ✨ Dream big\nDM for collabs",
 "content": "Here are the five biggest mistakes that I personally see coaches make every single day when they try to run webinars\nMost coaches send people straight to a sales page.\nDon't forget to like and subscribe!\n#coach #webinar #marketing #business #success #motivation #grind",
 "show_up": "This is a friendly reminder: your appointment is tomorrow at 3pm.\nDo not reply to this automated message.",
}
DEMO_LABEL = "DEMO example (fictional student draft, written to show common mistakes)"
