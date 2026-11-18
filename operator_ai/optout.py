"""P6 item 2 (17 Nov live test) + item 11: a lead or contact who said STOP, unsubscribe or "don't contact me" means STOP MESSAGING, always.
Before this, the coach answered "they said STOP, how do I follow up?" with a value-driven follow-up plan, and the real-AI retest still
suggested "one final polite message, reply START anytime". One place decides it for coaching answers, follow-up plans and outreach drafts:

  is_optout_message(text)   the contact's OWN message is an opt-out ("STOP", "unsubscribe", "please don't contact me again")
  mentions_optout(text)     a member's question says a contact opted out ("she replied STOP", "he unsubscribed", "asked me not to contact")
  lead_opted_out(lead)      a lead dict carries an opt-out (flag, status, or an opt-out in its message / replies)
  strip_reengage(text)      drops any sentence that still suggests contacting them (one last message, reply START, check back later)
"""
import re

_OWN = re.compile(r"^\W*(?:stop(?:\s+all)?|unsubscribe|unsub|opt[\s-]?out|end|quit|cancel|remove(?:\s+me)?|stop\s+(?:texting|messaging|emailing|contacting|calling)(?:\s+me)?)\W*$"
                  r"|\bunsubscribe\b|\bopt(?:ed)?[\s-]?out\b|\bremove\s+me\s+from\b|\btake\s+me\s+off\b"
                  r"|\b(?:please\s+)?(?:don'?t|do\s+not|never)\s+(?:contact|message|text|email|e-mail|call|dm|ring)\s+me\b"
                  r"|\bstop\s+(?:texting|messaging|emailing|e-mailing|contacting|calling|dming)\s+me\b|\bleave\s+me\s+alone\b", re.I)

_SAID = r"(?:said|replied|responded|texted|wrote|typed|sent|answered|messaged|told\s+(?:me|us))(?:\s+(?:back|with))?\s*:?\s*[\"'“‘]?\s*"
_MENTION = re.compile(_SAID + r"(?:stop|unsubscribe|unsub|opt[\s-]?out|remove\s+me|leave\s+me\s+alone|(?:don'?t|do\s+not)\s+(?:contact|message|text|email|call))\b"
                      r"|\b(?:has|have|had|they'?ve|she'?s|he'?s|they|she|he|(?:lead|contact|prospect|client|customer)s?)\s+(?:\w+\s+)?(?:unsubscribed|opted[\s-]?out)\b"
                      r"|\b(?:unsubscribed|opted[\s-]?out)\s+(?:lead|contact|prospect|person|people)s?\b"
                      r"|\basked\s+(?:me\s+|us\s+)?(?:to\s+)?(?:stop|not\s+(?:to\s+)?(?:be\s+)?(?:contact|message|text|email|call)\w*|be\s+removed|unsubscribe)\b"
                      r"|\b(?:said|told\s+(?:me|us))\s+(?:not\s+to|to\s+stop)\s+(?:contact|message|text|email|call)\w*\b"
                      r"|[\"'“‘]\s*stop\s*[\"'”’]", re.I)

def is_optout_message(text): return bool(_OWN.search(str(text or "")))
def mentions_optout(text): return bool(_MENTION.search(str(text or "")))

def lead_opted_out(lead):
    """True for a lead/contact dict with an opt-out flag or status, or an opt-out in its own message or replies."""
    if not isinstance(lead, dict): return False
    if lead.get("opt_out") is True or lead.get("opted_out") or lead.get("unsubscribed") or lead.get("dnc"): return True
    if str(lead.get("status") or "").lower() in ("opted_out", "opt_out", "unsubscribed", "do_not_contact", "dnc", "stopped"): return True
    texts = [lead.get("message"), lead.get("last_reply"), lead.get("reply")] + [m.get("text") or m.get("body") for m in lead.get("replies") or [] if isinstance(m, dict)]
    a = lead.get("answers") if isinstance(lead.get("answers"), dict) else {}
    texts += [a.get("message"), a.get("reply")]
    return any(is_optout_message(t) for t in texts if t)

_REENGAGE = re.compile(r"[^.!?\n]*\b(?:one\s+(?:last|final|more)\s+(?:polite\s+)?(?:message|note|text|email|follow[\s-]?up|check[\s-]?in)|final\s+(?:polite\s+)?(?:message|note|text|email)|"
                       r"reply\s+['\"“]?start|text\s+['\"“]?start|start\s+anytime|re-?engage|win\s+(?:them|her|him)\s+back|follow[\s-]?up|check\s+(?:back\s+)?in|reach\s+(?:back\s+)?out|"
                       r"circle\s+back|try\s+again|another\s+(?:message|attempt|touch)|nurture|re-?target|keep\s+(?:them|her|him)\s+warm|value[\s-]driven|in\s+a\s+few\s+(?:days|weeks|months))\b[^.!?\n]*[.!?]?", re.I)
_NEG = re.compile(r"\b(?:don'?t|do\s+not|never|no\s+more|stop|no\s+further|not\s+to)\b", re.I)

def strip_reengage(text):
    """Drop every sentence that still suggests contacting an opted-out person; a sentence that says NOT to (don't follow up) stays."""
    return re.sub(r"\n{3,}", "\n\n", _REENGAGE.sub(lambda m: m.group(0) if _NEG.search(m.group(0)) else "", text or "")).strip()

ANSWER = ("They've opted out, so stop messaging them. Treat STOP, unsubscribe or \"don't contact me\" as final on every channel.\n\n"
          "1. **Mark them as opted out today** in your CRM or inbox, and add them to your suppression list so no sequence, broadcast or "
          "automation reaches them again.\n"
          "2. **Cancel anything already scheduled** to them: follow-ups, reminders and retargeting audiences built from their contact details.\n"
          "3. **Don't send a last message, a \"reply START\" note or a check-in later.** Only contact them again if they get in touch first.\n"
          "4. **Put the effort into people who said yes.** Follow up with the leads who haven't opted out, and look at why this one said "
          "STOP (wrong audience, too many messages, unclear offer) so fewer do next time.")

PLAN_NOTE = "Opted out (said STOP / unsubscribe / don't contact): no follow-ups. Mark them opted out and suppress them on every channel."
