"""Audit of 596beae5, item 25: capability copy must be true, and a patient / customer FAQ assistant must not sound like a sales call.

Capability. The app DOES send: a draft waits in the approval queue and goes out through the connected account when the owner taps
Approve. On 596beae5 a reply said "I can't send emails to your leads" (the model) and a canned line said "I don't send or post
anything". true_capability() rewrites a blanket denial ("I can't / don't / am not able to send | post | email ...") that does not
itself mention the approval step into the true sentence, once per reply. A line that already explains the approval step
(agent.send_from_chat_line, action_claims' honest lines) is left exactly as it is.

Tone. An assistant whose job is answering patients', customers' or clients' questions (FAQ, enquiries, reception, support) is a
SERVICE assistant: it answers plainly and helpfully. On 596beae5 it answered in the programme's sales-call voice ("serious people
who are all-in... You good with that?"). is_service() recognises the job; SERVICE_PROMPT is added to the persona for those turns
(tools.persona) and to the assistant's own instructions when it is made (agent_assistants.parse); service_tone() removes any
sales-call line that still comes back, deterministically."""
import re

TRUE_LINE = ("I can send it once you approve it: I write each message as a draft, it waits in your approval queue, and it goes out through your "
             "connected account when you tap Approve. Nothing goes out without that tap.")

_DENY = (r"(?:\s+(?:really\s+|actually\s+|personally\s+|simply\s+|just\s+)?(?:can(?:'|’)?t|cannot|can\s+not|am\s+not\s+able\s+to|am\s+unable\s+to|don(?:'|’)?t|do\s+not|"
         r"won(?:'|’)?t|will\s+not|never|am\s+not\s+allowed\s+to|have\s+no\s+way\s+to|(?:don(?:'|’)?t|do\s+not)\s+have\s+(?:the\s+)?(?:ability|access)\s+to)"
         r"|(?:'|’)m\s+(?:not\s+able\s+to|unable\s+to|not\s+allowed\s+to))")
_VERB = r"(?:send|post|email|e-mail|message|text|dm|publish|deliver|contact|reach\s+out\s+to)"
_OBJ = (r"(?:anything|any\s+(?:emails?|messages?|texts?|posts?|dms?)|emails?|e-mails?|messages?|texts?|dms?|sms|posts?|out\b|"
        r"(?:it|them|this|that|these)\s+(?:for\s+you|to\s+(?:your|the|any)\b|out\b|on\s+your\s+behalf)|on\s+your\s+behalf|for\s+you\b|"
        r"(?:to\s+)?(?:your|the|any)\s+(?:leads?|clients?|contacts?|list|prospects?|patients?|customers?|subscribers?|audience|followers?))")
DENIAL = re.compile(r"\bI" + _DENY + r"\s+(?:actually\s+|directly\s+|personally\s+|ever\s+)?" + _VERB
                    + r"\b(?:\s+or\s+(?:send|post|publish|email)\w*)?\s+" + _OBJ, re.I)
_APPROVAL = re.compile(r"\bapprov\w+|\btap\b|\bapproval queue\b|\bwithout your\b|\buntil you\b|\bfrom (?:a |this )?chat\b|\bfrom here\b", re.I)
_DIY = re.compile(r"\byou(?:'|’)?ll\s+(?:need|have)\s+to\s+(?:send|post|copy|paste|do)\b|\bsend\s+(?:it|them)\s+yourself\b|\bcopy\s+(?:it|this|them)\s+into\b", re.I)
_SENT = re.compile(r"(?:[^.!?\n]|[.!?](?=[^\s.!?\"”')\]*_]))+(?:[.!?]+[\"”')\]*_]*|$)|[.!?]+")


def true_capability(text):
    """A blanket 'I can't / don't send or post' with no approval step in it becomes the true sentence (once); a 'send it yourself'
    line that only follows from the false denial goes with it."""
    if not isinstance(text, str) or not text or not DENIAL.search(text): return text
    out_lines, said = [], TRUE_LINE in text
    for line in text.split("\n"):
        if not DENIAL.search(line): out_lines.append(line); continue
        parts, fixed_here = [], False
        for m in _SENT.finditer(line):
            s = m.group(0)
            if DENIAL.search(s) and not _APPROVAL.search(s):
                lead = re.match(r"^\s*", s).group(0)
                if not said: parts.append(lead + TRUE_LINE); said = True
                fixed_here = True; continue
            if fixed_here and _DIY.search(s) and not _APPROVAL.search(s): continue
            parts.append(s)
        new = "".join(parts)
        if new.strip(): out_lines.append(new)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()


HOW_IT_SENDS = ("I can't send or post from a chat message: each draft goes out only when you tap Approve on it in your approval queue, "
                "and then it goes out through your connected account.")
_NOTHING_SENT = re.compile(r"\bNothing was sent\.(?=\s|$)")


def explain_nothing_sent(text):
    """'Nothing was sent.' on its own reads as 'this app does not send'. When the reply does not also say how sending works (the
    approval tap, the connected account), that sentence is put straight after it. On 596beae5 + the action-claim guard the canned
    line reached the member as 'Nothing was sent. Nothing is waiting there right now.' with the capability sentence gone."""
    if not isinstance(text, str) or not _NOTHING_SENT.search(text) or _APPROVAL.search(text): return text
    return _NOTHING_SENT.sub(lambda m: m.group(0) + " " + HOW_IT_SENDS, text, count=1)


# ---------------------------------------------------------------- service (patient / customer FAQ) tone
_WHO = r"(?:patients?|customers?|clients?|visitors?|guests?|members?|callers?|enquir\w+|inquir\w+|parents?|students?|tenants?|the\s+public|people\s+who\s+(?:call|ask|email|message))"
_JOB = r"(?:faqs?|frequently\s+asked|questions?|enquir\w+|inquir\w+|queries|support|help\s?desk|reception\w*|front\s+desk|customer\s+service|opening\s+hours|bookings?\s+questions?)"
SERVICE_JOB = re.compile(r"\b" + _WHO + r"\b[^.\n]{0,60}\b" + _JOB + r"\b|\b" + _JOB + r"\b[^.\n]{0,60}\b" + _WHO + r"\b|\bfaq\s+(?:assistant|bot|helper)\b|\b(?:reception|front\s+desk|help\s?desk|customer\s+service|support)\s+(?:assistant|bot|helper|desk)\b", re.I)
SERVICE_PROMPT = ("SERVICE TONE (this overrides every style note above and below): you are answering a patient's or customer's question on behalf of "
                  "the business. Be plain, warm and helpful. Answer the question first, in one to three short sentences, with the facts you have; if you "
                  "don't have a fact, say so and say who to contact. This is not a sales call: do not qualify, challenge or pressure the reader, do not "
                  "talk about commitment, being 'serious' or 'all-in', do not ask 'You good with that?' or any closing question that pushes a decision, "
                  "no slang, no hype, no coaching sign-off. Never give medical advice or promise an outcome.")
SERVICE_INSTRUCTION = ("Tone: plain, warm and helpful, the way a good receptionist answers. Answer the question first with the facts; if a fact isn't known, "
                       "say so and say who to contact. Never a sales-call tone: no qualifying, no pressure, no 'serious people', no 'all-in', no 'You good with that?'.")
_SALES = re.compile(
    r"\bserious\s+(?:people|patients?|clients?|customers?|buyers?|players?|about)\b|\ball[- ]in\b|\byou\s+good\s+with\s+that\b|\bare\s+you\s+(?:in|ready\s+to\s+commit)\b|"
    r"\bin\s+or\s+out\b|\btyre[- ]?kickers?\b|\btire[- ]?kickers?\b|\btime[- ]?wasters?\b|\bbring\s+it\b|\blet(?:'|’)?s\s+go\b|\bno\s+excuses\b|\bplay\s+full\s+out\b|"
    r"\bif\s+you(?:'|’)?re\s+not\s+(?:ready|willing|serious|committed)\b|\b(?:this|it|we)\s+(?:isn(?:'|’)?t|is\s+not|aren(?:'|’)?t|are\s+not)\s+for\s+everyone\b|"
    r"\bwe\s+only\s+(?:work|deal)\s+with\b|\bonly\s+for\s+(?:people|those)\s+who\b|\bwhat(?:'|’)?s\s+(?:really\s+)?(?:stopping|holding)\s+you\b|\bare\s+you\s+committed\b|"
    r"\bhow\s+(?:badly|serious(?:ly)?)\s+do\s+you\s+want\b|\bdo\s+you\s+want\s+(?:it|this)\s+or\s+not\b|\bsound\s+fair\?|\bfair\s+enough\?|\bstop\s+making\s+excuses\b|"
    r"\b(?:listen|look|real\s+talk)[.,!:](?:\s|$)|\bhere(?:'|’)?s\s+the\s+(?:deal|truth|thing)\b", re.I)
SERVICE_FALLBACK = "I don't have that detail to hand. Please contact the team directly and they'll be glad to help."


def is_service(a):
    """a: an assistant dict (agent_assistants) or its job text."""
    if not a: return False
    t = a if isinstance(a, str) else " ".join(str(a.get(k) or "") for k in ("name", "job", "instructions"))
    return bool(SERVICE_JOB.search(t))


def active_service():
    try:
        from . import agent_assistants
        return is_service(agent_assistants.ACTIVE.get())
    except Exception:
        return False


def persona_tone(base):
    """tools.persona(): the service tone block for a turn run by a patient / customer FAQ assistant."""
    return base + "\n\n" + SERVICE_PROMPT if active_service() and SERVICE_PROMPT not in (base or "") else base


def service_tone(text):
    """Drop sales-call lines from a service assistant's answer; the facts around them stay."""
    if not isinstance(text, str) or not text or not _SALES.search(text): return text
    out_lines = []
    for line in text.split("\n"):
        if not _SALES.search(line): out_lines.append(line); continue
        keep = "".join(m.group(0) for m in _SENT.finditer(line) if not _SALES.search(m.group(0)))
        if keep.strip() and not re.fullmatch(r"[\s*_>#\-\d.)]*", keep): out_lines.append(keep.strip() if not line.startswith((" ", "\t", "-", "*")) else keep.rstrip())
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out or SERVICE_FALLBACK
