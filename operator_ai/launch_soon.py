"""launch-push (3 Dec 2026): a chat ask for a capability that is "Coming soon" (member_features.COMING_SOON) gets ONE plain, honest
answer, before any planner can improvise one: nothing is opened, dialled, sent or run, nothing is charged, and the member is offered
what does work today. Requests only (imperatives and "can you ..."), never questions about how to do it themselves ("should I call
my leads?" is coaching and goes through)."""
import re

_ASK = r"^\s*(?:(?:hey|ok|okay|right|so)[,\s]+)?(?:please\s+)?(?:(?:can|could|will|would)\s+you\s+(?:please\s+)?|i\s+(?:want|need)\s+you\s+to\s+|go\s+(?:and\s+)?|now\s+)?"

CALL = re.compile(_ASK + r"(?:call|ring|phone|dial)\s+(?:me\s+(?:back|now|later|tomorrow|today|on|at)\b|my\s+|the\s+|this\s+|these\s+|those\s+|them\b|him\b|her\b|every|each|all\b|\+?\d)", re.I)
VOICE = re.compile(r"\b(?:(?:start|have|do|jump on|hop on)\s+(?:a\s+)?(?:voice|video)\s+call\b|talk\s+to\s+(?:me|you)\s+out\s+loud|"
                   r"(?:set ?up|give me|get me)\s+(?:an?\s+)?(?:ai\s+)?phone\s+(?:line|number|receptionist))", re.I)
SEND_TEXT = re.compile(_ASK + r"send\s+(?:an?\s+|\d+\s+|some\s+)?(?:sms|texts?|text messages?|whatsapps?|whatsapp messages?)\s+(?:out\s+)?to\s+(?:my|the|these|those|all|every|each|them|him|her|\+?\d)|"
                       + _ASK + r"(?:send|text|sms|whatsapp|message)\s+(?:an?\s+)?(?:sms|texts?|whatsapp|text messages?)?\s*(?:to\s+)?(?:my|the|these|those|all|every|each|them)\b"
                       r"[^.?!\n]{0,60}\b(?:sms|texts?|text messages?|whatsapp|by text|via text)\b|" + _ASK + r"(?:text|sms|whatsapp)\s+(?:my|the|these|those|all|every|each|them)\b", re.I)
_SITE = r"(?:website|web ?site|site|portal|web page|webpage|page|account|dashboard|https?://\S+|[\w-]+\.(?:com|co\.uk|io|net|org|ai|app)\b)"
_DO = r"(?:fill\s+(?:in|out)|submit|book\s+(?:me|us|a\s+(?:table|slot|appointment|room|flight|session|meeting))|buy|order|purchase|check ?out|apply|sign\s+(?:me|us)\s+up|register|pay|log\s*in|sign\s+in)"
BROWSER = re.compile(
    _ASK + r"(?:go\s+(?:on|to|into)|open|visit|get\s+on|log\s*(?:in|on)(?:\s*to)?|sign\s+in(?:\s*to)?)\s+[^.?!\n]{0,60}?\b" + _SITE + r"[^.?!\n]{0,80}?\b" + _DO + r"\b"
    r"|" + _ASK + r"(?:fill\s+(?:in|out)|submit|complete)\s+(?:the|this|that|my|a|an)\s+[^.?!\n]{0,40}?\b(?:form|application|checkout|sign[- ]?up)\b[^.?!\n]{0,40}?\b(?:on|at|for me)\b"
    r"|" + _ASK + r"(?:log|sign)\s*(?:in|on)\s*(?:to|into)?\s+(?:my|their|his|her|our|the)\s+[^.?!\n]{0,40}?\b(?:account|dashboard|portal|admin|store|shop)\b"
    , re.I)

COMPUTER = re.compile(r"\b(?:use|control|drive|take over)\s+(?:my|a|the|your)\s+(?:computer|browser|pc|laptop)\b", re.I)

ANSWERS = {
    "browser.actions": ("Doing things on websites for you (filling in forms, booking, buying or posting) is **Coming soon**. It runs in your own "
                        "private browser, which isn't switched on yet, so nothing was opened, typed or sent. Right now I can open any public page "
                        "and read it, take screenshots of it, research it, and write exactly what to type or post so you can paste it in yourself. "
                        "Want me to do that?"),
    # t990u (Junior: the "Voice and video calls" coming-soon row needs to be working): members CAN have a video or voice-only call
    # with the AI avatar (/video-call). Only calls OUT to leads are not connected yet. The key stays so these asks are still answered
    # here, before any planner, and nothing is dialled.
    "voice.calls": ("You can have a video call or a voice-only call with my AI avatar now: open **Voice and video calls** in the menu "
                    "(mbangai.com/video-call). It's an AI avatar, clearly labelled as an AI, not a real person, and it's one short call a day. "
                    "Calling your leads by phone isn't connected yet: the AI setter calls through your own CRM (HighLevel) from your number there, once Auto-dial is set up in Settings, so nothing was dialled. "
                    "I can write the call script, the voicemail and the follow-up message right now, ready for you to use. Want those?"),
    "send.sms_whatsapp": ("Sending texts or WhatsApp messages for you is **Coming soon**, so nothing was sent. I can write the messages now, "
                          "short and ready to paste, or draft them as emails that wait for your approval. Which would you like?"),
}


def _computer_on(user):
    try:
        from .agentpc import chat as _pc
        return bool(user) and bool(_pc.enabled_for(user))
    except Exception: return False


def which(text, user=None):
    """-> the Coming soon capability key a request asks for, or None. Booking, the booking-request page and social publishing are NOT here:
    they have real approval-gated flows (exec booking, live-fixes-2 #10, the publisher)."""
    t = (text or "").strip()
    if not t or len(t) > 600 or "[Attached " in t: return None
    if re.match(r"\s*(?:how|what|why|when|should|do|does|is|are|who|which)\b", t, re.I): return None   # a question about doing it themselves
    if BROWSER.search(t): return "browser.actions"
    if COMPUTER.search(t) and not _computer_on(user): return "browser.actions"   # the member computer route takes it where it runs
    if CALL.search(t) or VOICE.search(t): return "voice.calls"
    if SEND_TEXT.search(t): return "send.sms_whatsapp"
    return None


def route(text, user=None):
    from . import member_features as MF
    k = which(text, user)
    if not k or not MF.coming_soon(k): return None
    if k == "voice.calls" and not _avatar_ok(): return {"action": "reply", "reply": NO_AVATAR_CALLS}
    return {"action": "reply", "reply": ANSWERS[k]}


# t990u: capability QUESTIONS about having a video or voice call with the AI avatar ("can I video call MBang", "can I voice call you").
# Answered from the product's own facts before the coach / quick answer, which used to say "No, you can't". Questions about calling leads
# are left alone (they are coaching, or launch_soon.which above catches the requests).
AVATAR_Q = re.compile(r"\b(?:video|voice)[- ]?(?:calls?|chat)\b|\btalk\s+to\s+(?:mbang|you)\s+on\s+(?:video|voice)\b|\b(?:video|voice)\s+call\s+with\s+mbang\b", re.I)
_LEADS = re.compile(r"\b(?:leads?|prospects?|clients?|customers?|contacts?)\b", re.I)
AVATAR_ANSWER = ("Yes. Open **Voice and video calls** in the menu (mbangai.com/video-call) and choose **Video call** or **Voice-only call**. "
                 "You're talking to an AI avatar, and the page says so: it's an AI, not a real person. It's one short call a day, "
                 "up to a few minutes. Calling your leads by phone isn't connected yet.")


NO_AVATAR_CALLS = ("Calling your leads by phone isn't connected yet: the AI setter calls through your own CRM (HighLevel) from your number there, once Auto-dial is set up in Settings, so nothing was dialled. "
                    "I can write the call script, the voicemail and the follow-up message right now, ready for you to use. Want those?")


def _avatar_ok():
    """The avatar call page is for programme members and the owner workspace only (avatar_call._eligible); other workspaces never hear of it."""
    try:
        from . import tenancy
        t = tenancy.current()
        return (not t) or (tenancy.is_programme() and t.get("id") != "sample-studio")
    except Exception: return False


def avatar_question(text):
    """-> a reply plan for a question about video/voice calls with the AI avatar, else None."""
    t = (text or "").strip()
    if not t or len(t) > 300 or "[Attached " in t or _LEADS.search(t) or not _avatar_ok(): return None
    if not AVATAR_Q.search(t): return None
    if re.match(r"\s*(?:how|why)\b", t, re.I) and not re.search(r"\bcan\s+(?:i|we)\b", t, re.I): return None
    if re.search(r"\b(?:review|transcript|recording|write|script)\b", t, re.I): return None
    return {"action": "reply", "reply": AVATAR_ANSWER}
