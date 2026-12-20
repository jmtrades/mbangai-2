"""Application copy for a new funnel. Use only public offer fields, never internal research notes."""

import re

from .verifier import LEAK, WRAPPER, INTERNAL, boundary


def _public(value, length):
    if not isinstance(value, str):
        return ""
    text = re.sub(r"(?i)^DEMO\b[ :–—-]*", "", " ".join(value.split())).strip(". ")
    if not text or any(rx.search(text) for rx in (LEAK, WRAPPER, INTERNAL)):
        return ""
    if re.search(r"\[[^\]]+\]|https?://|@|\d+%|[$£€]|\b(?:guarantee[ds]?|double your)\b", text, re.I):
        return ""
    return boundary(text, length)


# Choose the information needed for the next conversation. Never collect health records,
# personal financial data, credentials or the identities of another company's customers.
_FOCUS = (
    (r"fitness|strength|personal train(?:ing|ers?)|workouts?|weightlifting|running coach",
     "Plan a week you can repeat",
     ("Which days usually have room for a session?", "What equipment or space can you use?",
      "What makes it hard to keep a regular training time?")),
    (r"property|real estate|realty|realtors?|landlords?",
     "Prepare for your next property decision",
     ("Are you researching, arranging visits or comparing options?", "Which details matter most when you assess a property?",
      "What would rule a place out before a second visit?")),
    (r"lead gen(?:eration)?|outbound|prospecting|account selection|appointment setting|b2b sales",
     "Choose the right accounts to approach",
     ("What kind of company is a strong match for your offer?", "Which event tells you a team might be ready to buy?",
      "Where do promising conversations tend to slow down?")),
    (r"trading|paper traders?|forex|stock markets?",
     "Bring a practice decision to review",
     ("What would you like to practise in a simulation?", "Which rule guides your entry or exit?",
      "How do you record what you knew at the time?")),
    (r"skin ?care|beauty|cosmetics?",
     "Start with your everyday routine",
     ("Which step would you most like to simplify?", "What textures or product formats do you prefer?",
      "How much time do you want to spend getting ready?")),
    (r"bookkeep(?:ing|ers?)|account(?:ants?|ing)|payroll|tax preparation",
     "Walk through a month of paperwork",
     ("What kind of records do you manage?", "How do receipts and statements arrive today?",
      "Which task takes longest before the books are ready to close?")),
    (r"yoga|pilates|mindfulness|meditation|mobility",
     "Make space for a regular practice",
     ("What draws you to this practice?", "Would you prefer a group, individual guidance or time on your own?",
      "When is it easiest to set aside a few quiet minutes?")),
    (r"business coaching|consultanc(?:y|ies)|leadership|management|founders?|executive coaching",
     "Choose a decision to work through",
     ("Which part of your business needs attention first?", "Who takes responsibility for that work today?",
      "What could the team handle without waiting for your input?")),
)


def application(niche, offer, audience, goal, mechanism):
    name, who = _public(offer, 64), _public(audience, 72)
    if name.lower() in ("the programme", "your offer", "your business"):
        name = ""
    target, method = _public(goal, 95), _public(mechanism, 65)
    field = _public(niche, 95)
    # Prioritise the seller's actual niche over incidental references in the offer or audience.
    for subject in (field, name, who):
        for pattern, focus, questions in _FOCUS:
            if re.search(rf"\b(?:{pattern})\b", subject, re.I):
                return {
                    "apply_head": focus,
                    "apply_sub": (f"{name} · " if name else "") + (
                        f"Tell us what would help you {target}." if target else
                        "A short example will help us prepare for your call."
                    ),
                    "questions": [*questions, (
                        f"What would you like to understand about {method}?" if method else
                        f"What would you like to ask about {name}?" if name else
                        "What would make the conversation useful?"
                    )],
                }
    return {
        "apply_head": f"Apply for {name}" if name else "Request a conversation",
        "apply_sub": (f"Tell us what you’ve tried so far to {target}." if target else
                      "Share a short example so we can prepare for your call."),
        "questions": [
            f"What would you like to take away from {name}?" if name else "What would you like to change?",
            "Which part would you like to work on first?",
            f"How would you use {method} in your situation?" if method else "What have you already tried?",
            "How will you know the change is working?",
        ],
    }
