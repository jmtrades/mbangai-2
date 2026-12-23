"""Review rubrics. Each criterion is a rule taken from the course SOPs; `docs` = files the evidence is retrieved from first,
`q` = retrieval query. Evidence is always retrieved live, so the critique cites the actual passage, not this summary."""
AI_WORDS = ["unlock", "unleash", "game-changer", "game changer", "revolutionize", "revolutionise", "elevate", "delve", "seamless", "embark",
            "supercharge", "skyrocket", "cutting-edge", "transformative", "in today's fast-paced", "harness", "journey", "tapestry", "realm"]
RUBRICS = {
 "ad": {"label": "Ad copy / ad script", "criteria": [
   {"key": "hook", "label": "Hook calls out the in-market buyer in the first line / 3-5 seconds", "w": 20,
    "docs": ["sop:direct_response_ad_creation", "pdf:Direct_Response_Ad_Creation_Framework_SOP"], "q": "hook first 3 seconds call out in-market buyer"},
   {"key": "avatar", "label": "Names the avatar's real problem, amplifier and desired outcome", "w": 15,
    "docs": ["sop:messaging_mastery"], "q": "avatar problems amplifier desired outcome circumstances"},
   {"key": "structure", "label": "Hook → Body → CTA structure, body builds belief", "w": 15,
    "docs": ["sop:direct_response_ad_creation", "pdf:Direct_Response_Ad_Creation_Framework_SOP_-_Expanded_Version"], "q": "hook body call to action structure ad script"},
   {"key": "cta", "label": "One clear call to action", "w": 15, "docs": ["sop:direct_response_ad_creation", "sop:copywriting_secrets"], "q": "one clear call to action single CTA"},
   {"key": "specificity", "label": "Specific and believable; any proof is real and checkable", "w": 15,
    "docs": ["sop:boron_letters", "sop:tested_advertising_methods", "sop:ad_diversification"], "q": "specifics beat generalities specific numbers proof"},
   {"key": "language", "label": "Sounds human; avoids AI-sounding words", "w": 10, "docs": ["sop:ai_prompting_ad_scripts"], "q": "banned words AI sounding script guidelines"},
   {"key": "awareness", "label": "Matches the market's awareness/sophistication level", "w": 10, "docs": ["sop:breakthrough_advertising", "sop:usp_creation"], "q": "awareness level market sophistication headline"}]},
 "vsl": {"label": "VSL script", "criteria": [
   {"key": "hook", "label": "Hook: big problem/outcome stated immediately", "w": 15, "docs": ["sop:mastering_vsls"], "q": "VSL hook opening"},
   {"key": "credibility", "label": "Credibility established early (true, specific)", "w": 10, "docs": ["sop:mastering_vsls"], "q": "VSL credibility authority"},
   {"key": "mechanism", "label": "Opportunity / unique mechanism is clear", "w": 15, "docs": ["sop:mastering_vsls", "sop:usp_creation"], "q": "unique mechanism opportunity"},
   {"key": "offer", "label": "Offer is clearly explained (what they get, how it works)", "w": 15, "docs": ["sop:mastering_vsls"], "q": "VSL offer presentation"},
   {"key": "objections", "label": "Handles the main objections", "w": 15, "docs": ["sop:mastering_vsls", "sop:messaging_mastery"], "q": "objections handling VSL"},
   {"key": "qualify", "label": "Says who it's for and who it's NOT for", "w": 10, "docs": ["sop:mastering_vsls"], "q": "who it is for who it is not for"},
   {"key": "cta", "label": "Single clear CTA (high-ticket: book a call)", "w": 10, "docs": ["sop:mastering_vsls", "sop:mastering_webinars"], "q": "call to action book a call VSL"},
   {"key": "proof", "label": "Proof/testimonials are real; no fabricated results", "w": 10, "docs": ["sop:mastering_vsls", "sop:confirmation_page"], "q": "testimonials social proof real"}]},
 "funnel_page": {"label": "Funnel page (registration / opt-in / application / confirmation)", "criteria": [
   {"key": "headline", "label": "Headline states who it's for, the outcome and (for events) when", "w": 20, "docs": ["sop:mastering_webinars", "sop:usp_creation"], "q": "registration page headline problem outcome"},
   {"key": "proof", "label": "Authority and real social proof high on the page", "w": 15, "docs": ["sop:mastering_webinars", "sop:confirmation_page"], "q": "registration page authority social proof"},
   {"key": "friction", "label": "Low friction: simple form, mobile-friendly, one action", "w": 20, "docs": ["sop:mastering_webinars", "sop:messaging_mastery"], "q": "simple form opt-in rate friction"},
   {"key": "form", "label": "Application questions qualify on ability to invest, easy first question", "w": 15, "docs": ["sop:messaging_mastery", "sop:show_rate_sales_guide"], "q": "application form questions qualify friction"},
   {"key": "duediligence", "label": "Answers due-diligence questions (risk, legitimacy, what happens next)", "w": 15, "docs": ["sop:confirmation_page"], "q": "confirmation page due diligence questions video"},
   {"key": "cta", "label": "Single, specific CTA", "w": 15, "docs": ["sop:copywriting_secrets", "sop:direct_response_ad_creation"], "q": "single clear call to action"}]},
 "dm_script": {"label": "DM / setter script", "criteria": [
   {"key": "opener", "label": "Structured value-first opener (no random rapport, no blunt pitch)", "w": 25, "docs": ["sop:show_rate_sales_guide"], "q": "opener rapport value first micro yes"},
   {"key": "personal", "label": "Personalised to the prospect (references their page/situation)", "w": 15, "docs": ["sop:cold_video_pitch", "sop:cuban_link"], "q": "personalised reference their page mutual"},
   {"key": "earn", "label": "Earns the call with value before asking", "w": 20, "docs": ["sop:show_rate_sales_guide"], "q": "earn the call value follow up speed to lead"},
   {"key": "ask", "label": "One clear, low-friction ask", "w": 15, "docs": ["sop:show_rate_sales_guide", "sop:copywriting_secrets"], "q": "clear ask book call"},
   {"key": "followup", "label": "Has a non-needy follow-up plan", "w": 15, "docs": ["sop:show_rate_sales_guide", "sop:emergency_revenue"], "q": "following up follow-up selfish chasers"},
   {"key": "honesty", "label": "No fabricated results, fake scarcity or pressure", "w": 10, "docs": ["sop:cuban_link", "sop:cold_video_pitch"], "q": "ethical proof honest"}]},
 "loom_transcript": {"label": "Loom / cold video pitch transcript", "criteria": [
   {"key": "open", "label": "Opens on the prospect's own page/website/ads", "w": 20, "docs": ["sop:cold_video_pitch"], "q": "open on their page website ads library"},
   {"key": "strategy", "label": "Pitches ONE specific strategy, explained simply", "w": 20, "docs": ["sop:cold_video_pitch"], "q": "pitch one strategy simple diagram"},
   {"key": "visual", "label": "Shows a simple visual of the strategy, not just talk", "w": 15, "docs": ["sop:cold_video_pitch"], "q": "strategy document diagram show"},
   {"key": "length", "label": "Length roughly 5-15 minutes, tight", "w": 10, "docs": ["sop:cold_video_pitch"], "q": "length minutes loom"},
   {"key": "cta", "label": "Clear CTA to book a call", "w": 20, "docs": ["sop:cold_video_pitch"], "q": "call to action book call"},
   {"key": "honesty", "label": "No unearned result claims", "w": 15, "docs": ["sop:cold_video_pitch", "sop:cuban_link"], "q": "client results claim ethical"}]},
 "sales_call": {"label": "Sales call transcript", "criteria": [
   {"key": "discovery", "label": "Discovery: current situation, goal, gap, real problem", "w": 20, "docs": [], "q": "sales call discovery questions current situation goal"},
   {"key": "money", "label": "Uses money maths (reverse-engineered financial model) with the prospect", "w": 20, "docs": [], "q": "financial model reverse engineer goal sales calls leads ad spend"},
   {"key": "objections", "label": "Handles objections without pressure", "w": 20, "docs": [], "q": "objection handling closer"},
   {"key": "control", "label": "Leads the call; frame and next steps clear", "w": 20, "docs": [], "q": "control the call frame next steps close"},
   {"key": "honesty", "label": "No false urgency, guarantees or invented proof", "w": 20, "docs": [], "q": "fat cat closer real sales person honest"}]},
}

from .loom_opener import RUBRIC as _LOOM_OPENER   # v5 P1-3: a first-touch Loom is not a full pitch
RUBRICS["loom_opener"] = _LOOM_OPENER

# t985u: emails had no rubric, so an email was scored as an ad (hook in "the first 3 seconds", market sophistication...).
RUBRICS["email"] = {"label": "Email (sales / follow-up / nurture)", "criteria": [
   {"key": "subject", "label": "Subject line: short, specific, earns the open without a trick", "w": 20, "docs": [], "q": "email subject line open rate curiosity specific"},
   {"key": "hook", "label": "First line is about the reader and gives a reason to keep reading", "w": 20, "docs": [], "q": "email opening line first sentence reader"},
   {"key": "structure", "label": "One idea, short paragraphs, easy to read on a phone", "w": 15, "docs": [], "q": "email one idea short paragraphs follow-up sequence"},
   {"key": "cta", "label": "One clear call to action", "w": 20, "docs": [], "q": "one clear call to action email reply book"},
   {"key": "language", "label": "Sounds like one person writing to one person; no AI-sounding words", "w": 10, "docs": [], "q": "banned words AI sounding conversational copy"},
   {"key": "honesty", "label": "No invented results, fake urgency or pressure", "w": 15, "docs": [], "q": "honest proof real results no fake scarcity"}]}

# v6 P1-4: a sales call script was scored as an ad.
RUBRICS["sales_script"] = {"label": "Sales call script", "criteria": [
   {"key": "open", "label": "Opens by setting what the call is for and who is leading it", "w": 15, "docs": [], "q": "sales call opening frame agenda"},
   {"key": "discovery", "label": "Asks about their situation, goal and what's in the way, one question at a time", "w": 25, "docs": [], "q": "sales call discovery questions current situation goal"},
   {"key": "cost", "label": "Gets them to say what staying the same costs", "w": 15, "docs": [], "q": "cost of inaction sales call questions"},
   {"key": "offer", "label": "Links the offer to what they just said", "w": 15, "docs": [], "q": "present the offer on a sales call"},
   {"key": "ask", "label": "Asks for the decision plainly, then handles the objection calmly", "w": 15, "docs": [], "q": "close the call ask objection handling"},
   {"key": "honesty", "label": "No pressure, false urgency or invented results", "w": 15, "docs": [], "q": "honest sales no false urgency"}]}

_TURN = __import__("re").compile(r"(?m)^\s*(?:\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s*)?([A-Za-z][\w .'-]{0,24}):\s+\S")
_EMAIL = __import__("re").compile(r"(?im)^\s*(subject|subject line|preview text|preheader)\s*:")

def is_call(text):
    """A two-sided conversation: 6+ labelled turns from 2+ speakers, with questions in it. Any length (a 10-minute call is ~1,500 words)."""
    who = [w.strip().lower() for w in _TURN.findall(text or "") if w.strip().lower() not in ("subject", "subject line", "preview text", "preheader", "ps", "p.s", "cta", "headline", "hook", "note")]
    return len(who) >= 6 and len(set(who)) >= 2 and max(who.count(w) for w in set(who)) >= 3 and (text or "").count("?") >= 2

def detect(text):
    t = text.lower()
    if is_call(text): return "sales_call"   # t985u: before the page / ad checks ("application", "your website" are said on calls too)
    if _EMAIL.search(text[:600]): return "email"
    if any(w in t for w in ["register", "sign up", "opt in", "opt-in", "application", "apply now", "save my seat"]) and len(t) < 6000: return "funnel_page"
    if "loom" in t or "i'm on your website" in t or "your website" in t or "ads library" in t: return "loom_transcript"
    if t.count("?") >= 3 and len(t) > 3000: return "sales_call"
    if len(t.split()) > 600: return "vsl"
    if len(t.split()) < 120 and ("hey" in t[:20] or "hi " in t[:10]): return "dm_script"
    return "ad"
