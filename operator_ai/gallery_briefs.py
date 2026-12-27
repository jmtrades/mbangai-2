"""Fictional offers used by the owner gallery. No testimonials, earnings or external destinations."""


def brief(
    key, name, niche, audience, offer, tone, headline, result, mechanism, outline
):
    return dict(
        username=f"demo-{key}",
        business_name=f"DEMO {name}",
        niche=niche,
        audience=audience,
        avatar=audience,
        offer=offer,
        tone=tone,
        headline=headline,
        result=result,
        mechanism=mechanism,
        outline=outline,
    )


PROFILES = (
    brief(
        "fitness",
        "Shift Strength",
        "fitness coaching",
        "shift workers",
        "Off Duty Strength",
        "direct and energetic",
        "Your shifts change. Your strength plan can move with them.",
        "fit strength sessions around a rotating rota",
        "a movable training week",
        (
            "Mark recovery days after nights before you pick a workout.",
            "Pair a squat and a push for the days you only have a short break.",
            "Keep a shorter session in reserve for late finishes.",
        ),
    ),
    brief(
        "agency",
        "Shortlist Studio",
        "B2B lead generation",
        "small agency teams",
        "Account Selection Workshop",
        "precise and analytical",
        "Which accounts belong on your sales shortlist?",
        "spot a real buying signal before starting outreach",
        "a buying committee map",
        (
            "Separate a staffing change from an active buying project.",
            "Find the person who owns the problem inside the account.",
            "Write an opening question tied to a recent business decision.",
        ),
    ),
    brief(
        "property",
        "Portico House",
        "luxury property mentorship",
        "luxury property advisers",
        "The Private Viewing",
        "quiet editorial luxury",
        "A private viewing begins before you open the door",
        "plan a property tour around the buyer’s priorities",
        "a room-by-room viewing brief",
        (
            "Translate a client’s priorities into a route through the property.",
            "Decide which architectural details deserve a pause.",
            "Prepare a discreet follow-up for the buyer and their adviser.",
        ),
    ),
    brief(
        "trading",
        "Tick Ledger",
        "trading education",
        "paper traders",
        "Market Replay Lab",
        "technical and restrained",
        "Read your trade journal without the hindsight",
        "review a practice trade against the original plan",
        "a timestamped decision log",
        (
            "Record an entry rule before revealing the next candle.",
            "Mark where the original idea would become invalid.",
            "Review the decision separately from the simulated outcome.",
        ),
    ),
    brief(
        "skincare",
        "Washday Ritual",
        "skincare retail",
        "skincare shoppers",
        "The Bathroom Shelf Edit",
        "gentle and friendly",
        "What earns a place on your bathroom shelf?",
        "sort a crowded shelf into a simple morning routine",
        "a product label checklist",
        (
            "Group bottles by what they do, from cleansing to moisturising.",
            "Check label instructions before layering two products.",
            "Make a shopping list from gaps in your routine, not trends.",
        ),
    ),
    brief(
        "coaching",
        "Principal Office",
        "high-ticket business coaching",
        "consultancy founders",
        "Partner Practice",
        "confident and considered",
        "What still waits for your signature?",
        "hand over routine decisions without losing oversight",
        "a delegation register",
        (
            "List decisions that returned to the founder last week.",
            "Agree which exceptions still need a partner’s approval.",
            "Draft a handover note a team lead can act on independently.",
        ),
    ),
)
