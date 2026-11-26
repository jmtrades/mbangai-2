"""A14 / A18 (CLAUDE_MASTER_FINAL, 20 Nov): deterministic, zero-model routes for member chat and the coach.

- STOP / unsubscribe / "stop messaging me" typed by the member: the chat stops, nothing is charged, no conversational reply
  (one status line, STOPPED). Never "one final message".
- Off-topic questions (trivia, weather, maths homework, recipes, travel...): a short polite redirect, 0 credits, no citations and never
  a "Your move today" step. Classified BEFORE any model call, so nothing is spent.
"""
import re

STOPPED = "Stopped."
REDIRECT = ("That's outside what I can help with here. I'm here for your coaching business: ask me about your offer, ads, funnels, "
            "sales calls or your next client.")

_TRIVIA = re.compile(
    r"\b(?:capital (?:city )?of|population of|who (?:won|invented|wrote|painted|discovered)|when (?:was|did) (?!my|our|i\b)|how (?:far|tall|old|deep|big) is (?!my|our)|"
    r"weather|temperature (?:in|today)|recipes?|how (?:do|to) (?:i )?(?:cook|bake)|poems?|haikus?|limericks?|jokes?|riddles?|song lyrics|"
    r"trip to|holiday (?:in|to)|itinerary|things to do in|where to eat|football|premier league|world cup|lottery|horoscope|"
    r"square root|what(?:'s| is) \d[\d.,]*\s*[x*/+-]\s*\d|solve (?:for )?x|homework|translate (?!my|our|this (?:ad|page|email|script|post)))", re.I)
_BIZ = re.compile(r"\b(?:business|offer|clients?|customers?|leads?|funnel|ads?|advert|marketing|sales?|selling|webinar|vsl|price|pricing|coaching|programme|"
                  r"course|niche|audience|followers|content|post|instagram|tiktok|facebook|youtube|linkedin|email|dm|outreach|call|closing|objection|"
                  r"revenue|profit|money|cash|brand|launch|website|landing page|copy|hook|headline|testimonial|offer|cpl|cpa|roas|ctr|cpm|bookings?|"
                  r"my (?:team|staff|students?|members?|programme|work|job))\b", re.I)


def is_trivia(text):
    """The trivia / personal-question match alone (weather, a diagnosis, the lottery), whatever business words surround it."""
    t = (text or "").strip()
    return bool(t) and len(t) <= 600 and "[Attached " not in t and bool(_TRIVIA.search(t))


def is_off_topic(text):
    t = (text or "").strip()
    if not t or len(t) > 600 or "[Attached " in t: return False
    return bool(_TRIVIA.search(t)) and not _BIZ.search(t)
