"""Small editorial library for disconnected workspaces. Never guess missing offer terms.

Each subject has observable details for an exercise, a common choice and an
observable constraint. A mismatch leaves the original full builder available.
"""

import re

from .. import verifier

# A subject, the decision to demonstrate, two concrete choices and a check.
SUBJECTS = (
    (
        {"drawing", "sketching", "illustration"},
        "drawing",
        "sketch a cup",
        "outline",
        "shadow",
        "where the handle joins the cup",
    ),
    (
        {"piano", "keyboard"},
        "piano",
        "play a short melody",
        "chords",
        "rhythm",
        "where the beat lands",
    ),
    (
        {"guitar", "ukulele"},
        "playing",
        "play a chord change",
        "fingering",
        "strumming pattern",
        "which note rings out last",
    ),
    (
        {"cycling", "cyclist", "cyclists"},
        "cycling",
        "take a familiar hill",
        "gear choice",
        "cadence",
        "where the climb starts to feel harder",
    ),
    (
        {"garden", "gardening", "landscaping", "landscape"},
        "garden design",
        "plan a border",
        "planting plan",
        "watering routine",
        "which areas stay in shade at midday",
    ),
    (
        {"wedding", "weddings", "bridal"},
        "wedding planning",
        "walk through a ceremony",
        "vendor schedule",
        "guest arrival plan",
        "who gives the cue to begin",
    ),
    (
        {"solar", "photovoltaic"},
        "solar",
        "read a quote",
        "system size",
        "battery capacity",
        "how much power the home uses after sunset",
    ),
    (
        {"skincare", "cosmetics", "beauty"},
        "skincare",
        "read a product label",
        "ingredient list",
        "directions for use",
        "which claims the packaging actually supports",
    ),
    (
        {"notebooks", "notebook", "stationery", "journals"},
        "stationery",
        "compare two notebooks",
        "binding",
        "paper weight",
        "whether ink shows through the page",
    ),
    (
        {"pottery", "ceramics", "glazes"},
        "ceramics",
        "compare two test tiles",
        "clay body",
        "glaze thickness",
        "where the glaze pools",
    ),
    (
        {"photography", "photographers", "portraits"},
        "photography",
        "take two portraits",
        "angle",
        "light source",
        "where the shadow falls",
    ),
    (
        {"bread", "sourdough", "baking"},
        "baking",
        "compare two loaves",
        "kneading time",
        "proofing time",
        "how the crumb changes",
    ),
)
LIVE_FIRE = {
    "es": [
        "¿Brasas o llama? Aprende a leer el fuego antes de cocinar",
        "Una parrilla, dos zonas de calor y una cena al aire libre",
        "Del primer carbón al último plato, cocina al ritmo de las brasas",
        "¿En qué momento conviene apartar la comida del fuego?",
        "Una clase de cocina al aire libre para perderle el miedo a la parrilla",
    ],
    "fr": [
        "Quand les braises sont-elles prêtes à cuire ?",
        "Un gril, deux zones de cuisson et un repas en plein air",
        "De la première flamme au dernier plat, cuisinez au rythme des braises",
    ],
    "pt": [
        "Como saber se a brasa está no ponto?",
        "Uma grelha, duas zonas de calor e um jantar ao ar livre",
        "Da primeira chama ao último prato, cozinhe no ritmo das brasas",
    ],
}
SOLAR = [
    "What should I bring? Have a recent electricity bill and, if possible, a full year of usage. Cover account numbers before sharing anything.",
    "Will my roof work? Orientation, usable area, shade and roof condition all matter. A final answer needs a site assessment.",
    "How big a system do I need? Compare your daytime usage with expected production by month. Flag any plans for an electric car or heat pump.",
    "Do I need a battery? Ask to compare the same design with and without storage. Check evening usage, backup needs and your export tariff.",
    "How can I compare quotes? Ask for an itemised price, the assumptions behind the generation estimate, warranties and exclusions. Check which costs could change after the site visit.",
    "What happens if I move? Ask which warranties can transfer and whether any finance agreement would have to be settled.",
]


def options(text, kind, lang):
    w = set(re.findall(r"\w+", text.casefold()))
    if (
        kind == "headlines"
        and w
        & {"grill", "barbecue", "bbq", "grilling", "parrilla", "brasas", "campfire"}
        or (kind == "headlines" and {"outdoor", "cooking"} <= w)
    ):
        return LIVE_FIRE.get(lang, [])
    if lang != "en":
        return []
    if (
        kind == "outline"
        and "cleaning" in w
        and w & {"residential", "house", "home", "domestic"}
    ):
        schedule = (
            "We clean on weekdays. Which day fits your routine?"
            if "weekdays" in w and not "weekends" in w
            else "What time would a visit fit around your household?"
        )
        return [
            "Open on a kitchen timer and a crowded worktop. “If you handed over one part of the housework this week, where would you start?”",
            "Walk from the front door to that room. “Tell us which room matters most and what you’d like left exactly as it is.”",
            f"Cut to a calendar. “{schedule}”",
            "Show a written scope beside the room. “Before you agree, check the rooms, what’s included and how we’ll arrange access.”",
            "End on the enquiry form. “Tell us your postcode and the room you’d like help with first.”",
        ]
    matches = [row for row in SUBJECTS if w & row[0]]
    if len(matches) != 1:
        return []
    _, topic, exercise, a, b, check = matches[0]
    if kind == "faq" and topic == "solar":
        return SOLAR
    if kind == "discovery":
        return [
            f"Think back to the last time you had to {exercise}. What changed at the last minute?",
            f"Who owns the {a}, and where do other people see the latest version?",
            f"When the {b} changes, who tends to hear about it too late?",
            "What did you try last time, and which part still needed your attention?",
            "What has to stay under your control, even if someone else takes over the routine work?",
            "Which upcoming date would make a useful first test, and who else needs to agree?",
        ]
    if kind == "onboarding":
        steps = (
            [
                "Client and project lead agree the boundaries of the site. Mark them on a plan and confirm access, utilities, pets and restricted areas.",
                "Designer records light, drainage and soil conditions. Walk the site together and agree which plants and features must stay.",
            ]
            if topic == "garden design"
            else [
                f"Client shows one recent example of their {topic} work. Write down the decision the project needs to improve.",
                f"Project lead documents the current {a} and {b}. Confirm which one can change.",
            ]
        )
        return steps + [
            "Client names the budget holder and the person who can approve changes. Record both in the project brief.",
            "Project lead separates included work, exclusions and optional extras. Ask the client to confirm the scope and cost in writing.",
            f"Agree the first milestone together. For example, {exercise} and check {check}.",
            "Project lead shares a handover checklist with dates, responsibilities and a route for raising issues. Confirm the client can open it.",
        ]
    if kind == "welcome":
        return [
            f"Welcome to {topic} class! To begin, we’ll {exercise}. Bring one rough attempt if you have one. A first try in class is fine too.\n\nFor now, just notice {check}. You don’t need to fix anything yet. We’ll compare what we noticed and try one small change together.\n\nWhat’s one thing you’d love to try by the end of class?"
        ]
    if kind == "agenda":
        return [
            f"0–3 min · Opening poll. Which is harder to judge, the {a} or the {b}? Use the majority answer to choose the first demonstration.",
            f"3–10 min · Live example. Together, {exercise}. Ask the audience to identify {check}.",
            f"10–15 min · Compare two examples with the same {a}. Ask what the {b} changes and which details are still missing.",
            "15–20 min · Paired practice. Give viewers a fresh example and a minute to write down the first question they would ask. Compare two approaches.",
            "20–25 min · Questions. Revisit the opening poll, answer one question from each group and ask viewers which check they will try next.",
        ]
    if kind == "poll":
        return [
            f"Which would you rather practise first, {a} or {b}? Open the workshop with the most popular choice.",
            f"When you {exercise}, can you tell {check}? Offer three choices, every time, sometimes or unsure. If unsure leads, demonstrate how to spot it.",
            "Where do you get stuck, deciding what to do, trying it or doing it consistently? Choose a walkthrough, guided practice or a repeatable drill accordingly.",
            "Which format helps you most, a live demonstration, small groups or individual feedback? Use that vote to plan the practice section.",
        ]
    if kind == "concepts":
        if topic == "piano" and "jazz" in w:
            return [
                "Reel · Can you hear the swing? Play the same short phrase with straight eighths and then with swing. Keep the camera on one hand. Ask viewers to tap along and pick the take they would play again.",
                "Carousel · A jazz chord under two fingers. Show middle C, then E and B flat together. Add a C bass note on the next slide to reveal the C7 sound. Invite beginners to save the fingering for practice.",
                "Story · Finish my phrase. Play a short question using only black keys. Leave four beats of silence for a reply, then play a second ending. Poll the audience on whether their answer went up or down.",
            ]
        return [
            f"Reel · Can you spot the change? {exercise.capitalize()} twice, changing only the {a}. Replay both attempts side by side and invite viewers to name the difference.",
            f"Carousel · Show a close-up before revealing the full scene. Ask readers to look for {check}. On the last slide, mark the exact detail to check next time.",
            f"Story · Which would you change first, the {a} or the {b}? Put the two options to a vote. Film a follow-up testing the winning choice.",
        ]
    if kind == "opening" and topic == "stationery" and w & {"sell", "selling", "sales"}:
        name = re.search(r"\bfor (?:DEMO )?([A-Z][\w &’-]{2,52}?) about\b", text)
        intro = (
            f"Welcome to {name[1]}. " if name and not verifier.inspect(name[1]) else ""
        )
        return [
            intro
            + "Hold a notebook up to the camera, closed. What can you tell about it? You can see the cover and the colour. Now open it flat, write a line with a fountain pen and turn the page over. Would you buy it for journalling? What about sketching?\n\nIf you sell handmade notebooks online, your customer can’t pick one up and try that pen. Today we’ll turn that little desk test into product photographs and a caption. Pick one notebook you make and put it beside you. In the chat, tell me the first thing someone usually asks when they see it at a market."
        ]
    return []
