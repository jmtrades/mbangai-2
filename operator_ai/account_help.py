"""QA batch 1 (8 Dec): account questions got business coaching ("how do i cancel" -> webinar show-rate advice).

The four that have one fixed, true answer in the app are answered here from the app's own wording (Refunds and Credits page, Billing,
the sign-in page, Settings > Privacy & data). Free, no model, nothing changes. Anything else about the account goes on to the normal
pipeline. "cancel that" / "cancel all my jobs" are stop commands and are never read as a membership question. answer(text) -> str | None."""
import re

_NOT_ACCOUNT = re.compile(r"\b(?:booking|appointment|call|meeting|webinar|event|post|schedule[ds]?|campaign|ad|ads|order|client'?s?|customer'?s?|lead'?s?|their|his|her|"
                          r"policy|script|email\s+(?:sequence|template)|objection|page|copy)\b", re.I)
_CANCEL = re.compile(r"\b(?:cancel|unsubscribe|stop|end|quit|leave)\b[^.?!\n]{0,30}\b(?:subscription|membership|account|billing|mbang)\b|"
                     r"\b(?:cancel|stop|end)\s+(?:my\s+|the\s+)?plan\b|"
                     r"^\W*(?:(?:hey|hi|ok|so|pls|please)\W+)?(?:how\s+(?:do|can)\s+i|can\s+i|where\s+do\s+i|i\s+(?:want|need|would\s+like)\s+to)\s+(?:cancel|unsubscribe)(?:\s+(?:pls|please))?\W*$", re.I)
_REFUND = re.compile(r"\b(?:refund\w*|money\s+back|charged\s+(?:me\s+)?twice|double\s+charged)\b", re.I)
_PASSWORD = re.compile(r"\b(?:(?:reset|change|forgot|forgotten|lost|recover)\b[^.?!\n]{0,20}\bpassword|password\b[^.?!\n]{0,20}\b(?:reset|change|forgot|forgotten|lost|recover|not\s+working|doesn'?t\s+work)|"
                       r"can'?t\s+(?:log|sign)\s*in|locked\s+out|2fa|two[\s-]factor)\b", re.I)
_DATA = re.compile(r"\b(?:export|download|get\s+a\s+copy\s+of)\b[^.?!\n]{0,25}\b(?:my|all\s+my|our)\s+(?:data|information|account)\b|\bdelete\s+(?:my|our)\s+(?:account|workspace|data)\b", re.I)
_ASKING = re.compile(r"\?|^\W*(?:how|where|can|could|what|i\s+(?:want|need|would\s+like)|help|please|pls)\b|\b(?:how\s+do\s+i|i\s+want\s+to|i\s+need\s+to|can\s+i)\b", re.I)
STUCK = ' If that does not work, press the "I\'m stuck" button and support will sort it out with you.'


def answer(text):
    from . import intent_gate
    if intent_gate.inline(text): return None
    t = (text or "").strip()
    if not t or len(t) > 220 or "\n" in t or "[Attached " in t: return None
    short = len(t.split()) <= 6
    if not (_ASKING.search(t) or short): return None
    if _CANCEL.search(t) and not _NOT_ACCOUNT.search(t):
        return ("To cancel, open Billing and choose Manage billing. It takes effect at the end of the period you have already paid for: you keep your plan "
                "and credits until then, and you are not charged again. I can't cancel it from chat." + STUCK)
    if _REFUND.search(t) and not _NOT_ACCOUNT.search(t):
        try:
            from . import billing_ops
            days = int(billing_ops.REFUND_DAYS)
        except Exception: days = None
        win = f" An unused credit pack can be refunded in full within {days} days of purchase." if days else ""
        return ("I can't issue a refund from chat. Credits that have been used can't be refunded." + win + " The full rules are on the [Refunds and Credits](/refunds) page. "
                'To ask for a refund, press the "I\'m stuck" button and give the payment date and amount; support answers there.')
    if _PASSWORD.search(t) and not _NOT_ACCOUNT.search(t):
        return ('On the sign-in page choose "Forgot password?" and reset it with the code that is emailed to you. Two-factor sign-in is switched on and off under Security. '
                "I can't see or change your password from chat." + STUCK)
    if _DATA.search(t):
        return ("Open Settings, then Privacy & data. Download my data gives you a copy of everything in your workspace; a deletion request is made in the same place "
                "and is confirmed before anything is removed. I can't export or delete it from chat." + STUCK)
    return None
