"""Angle-specific, non-promissory creative exercises when an ad writer is unavailable."""

import re
from . import verifier
from . import inhouse_ad as design

_NAME = re.compile(
    r"""(?i:\bfor|brand:|business:)\s+(?i:DEMO\s+)?["“]?([A-Z][\w’'&-]*(?:\s+(?:[A-Z][\w’'&-]*|&)){1,5})["”]?(?=[.,!?:\n]|\s+(?:with|using|in|to|that|aimed|helping|for)\b|\s*$)"""
)


def _line(value, limit=56):
    text = verifier.ad_line(value)
    if (
        not text
        or len(text) > limit
        or re.search(r"[<>@/{}\[\]]|\bDEMO\b", text, re.I)
        or design._health_flag(text)
    ):
        return ""
    return design.clean(text, limit)


def _exercises(topic):
    # These are tasks for the reader. Never infer a price, product feature or track record from a name.
    if re.search(
        r"\b(?:ledger|account(?:ant|ants|ing)|bookkeep\w*|tax firms?|payroll)\b",
        topic,
        re.I,
    ):
        return [
            (
                "Scope creep",
                "Who paid for the extra work?",
                "Pick one invoice. Now open the emails behind it.",
                [
                    "Mark each extra request",
                    "Check the agreed scope",
                    "Price the next exception",
                ],
            ),
            (
                "Review capacity",
                "Another client. Who reviews the file?",
                "Before booking another call, open next month’s calendar.",
                [
                    "Find the filing deadlines",
                    "Count the review slots",
                    "Leave room for corrections",
                ],
            ),
            (
                "Fee review",
                "Same retainer. Twice the questions?",
                "Put last month’s timesheet beside the fee agreement.",
                ["Include the calls", "Count the revisions", "Check the fee per hour"],
            ),
        ]
    if re.search(
        r"\b(?:fitness|pilates|lifting|strength|training|runners?|running)\b",
        topic,
        re.I,
    ):
        return [
            (
                "Travel days",
                "A week away from the gym?",
                "Make a travel version of one familiar session.",
                [
                    "Choose a familiar movement",
                    "Check the space available",
                    "Pick a time before you travel",
                ],
            ),
            (
                "Timing",
                "When does a workout actually fit?",
                "Open last week’s diary before planning the next one.",
                [
                    "Mark the late finishes",
                    "Find a reliable opening",
                    "Plan a shorter backup",
                ],
            ),
            (
                "Tracking",
                "What made the last session work?",
                "Leave a note for the next time you train.",
                ["Record the warm-up", "Note the pace", "Choose one change to try"],
            ),
        ]
    if re.search(r"\b(?:skin\w*|cosmetic\w*|serums?|beauty)\b", topic, re.I):
        return [
            (
                "Texture",
                "What goes under your makeup?",
                "Compare the finishes of the products on your shelf.",
                ["Read the directions", "Note the texture", "Check how the layers sit"],
            ),
            (
                "Product choice",
                "Two bottles. The same job?",
                "Check what each product is designed to do.",
                ["Read each label", "Compare intended uses", "List any overlap"],
            ),
            (
                "Routine",
                "Which bottle stays untouched?",
                "Before adding a step, look at the one you keep skipping.",
                [
                    "Check the timing",
                    "Consider the fragrance",
                    "Choose a texture you enjoy",
                ],
            ),
        ]
    if re.search(
        r"\b(?:ceramics?|pottery|stoneware|potters?|kiln|glazes?)\b", topic, re.I
    ):
        return [
            (
                "Daily use",
                "Which mug do you reach for first?",
                "Pick it up by the handle before you decide.",
                ["Notice the weight", "Check the grip", "Look at the rim"],
            ),
            (
                "Surface",
                "Same shape. Which glaze?",
                "Compare how the light moves across the two surfaces.",
                ["Turn each piece", "Check the edges", "Compare the finish"],
            ),
            (
                "Pairing",
                "Do your bowls stack?",
                "Make space on the shelf before adding to the set.",
                ["Measure the shelf", "Compare the rims", "Try stacking a pair"],
            ),
        ]
    return []


def _supplied(value, limit=40):
    """Do not turn a redacted or truncated fragment into a customer claim."""
    raw = str(value or "").strip()
    if not raw or len(raw) > limit or verifier.inspect(raw) or design.SLOP.search(raw):
        return ""
    return raw if _line(raw, limit) == raw else ""


def _points(value):
    raw = re.split(r"[;•\n]|→|->", str(value or ""))
    return list(dict.fromkeys(filter(None, (_supplied(x) for x in raw))))[:3]


def _member_edit(request, name):
    # Only an explicit, single-line instruction in this brief. Ignore conflicting edits.
    matches = re.findall(rf"(?im)^[ \t]*{name}[ \t]*:[ \t]*([^\r\n]+)$", request or "")
    return matches[0].strip() if len(matches) == 1 else ""


def _print_brief(offer):
    # These are composition exercises, not claims that a class supplies a
    # particular technique, material, outcome, or number of places.
    if not re.search(r"\b(?:printmaking|linocuts?|block printing)\b", offer, re.I):
        return []
    coastal = bool(re.search(r"\b(?:coastal|seaside|seascape|shoreline)\b", offer, re.I))
    edge = "the horizon" if coastal else "the outline"
    subject = "a coastline" if coastal else "a print"
    return [
        (
            "Negative space",
            "What would you leave unprinted?",
            f"Sketch {subject}. Leave the lightest shapes on the paper.",
            [f"Trace {edge}", "Circle the lightest shapes", "Leave those areas white"],
        ),
        (
            "Colour study",
            "Which colour goes down first?",
            f"Try {subject} with just two colours.",
            ["Start with one flat shape", "Overlap a second colour", "Look where the inks meet"],
        ),
        (
            "Reverse image",
            "Turn the drawing over",
            "Hold your sketch up to a window and look through the back.",
            ["Check the reversed view", "Move the focal point", "Compare the two sketches"],
        ),
    ]


def _angles(request, profile, offer, context):
    """Prefer the supplied process and materials over a broad industry example."""
    instructions = _member_edit(request, "Steps")
    steps = _points(instructions or profile.get("mechanism"))
    items = _points(profile.get("deliverables"))
    question = next(
        (line for key in ("objections", "pain")
         if (line := _supplied(profile.get(key), 60)).endswith("?")),
        "",
    )
    angles = _print_brief(offer) or _exercises(context)
    if len(steps) == 3:
        method = ("Process", offer, " → ".join(steps), steps)
        if angles:
            angles[1] = method
        else:
            angles = [
                ("Opening", steps[0], offer, steps),
                method,
                ("Final step", steps[-1], f"{steps[0]} → {steps[-1]}", steps),
            ]
    if not angles:
        return []
    if len(items) == 3:
        angles[2] = ("What's included", items[0], offer, items)
    if question and len(steps) == 3:
        angles[0] = ("Buyer question", question, offer, steps)
    return angles


def package(request, profile):
    """Only for newly created outlines, never applied to an existing creative or model-written package."""
    named = _NAME.search(request or "")
    brand = _line(
        named[1] if named else profile.get("business_name") or profile.get("business"),
        48,
    )
    if named and not brand:
        return []
    saved = _line(profile.get("business_name") or profile.get("business"), 48)
    if named and (not saved or saved.casefold() != brand.casefold()):
        profile = {}
    supplied_offer = _supplied(_member_edit(request, "Offer"), 56)
    saved_offer = _line(profile.get("offer"))
    if supplied_offer and supplied_offer.casefold() != saved_offer.casefold():
        profile = {}  # do not make a new product inherit a different product's details
    offer = supplied_offer or saved_offer or brand
    if not offer:
        return []
    title = brand or offer
    context = " ".join(
        [title, offer, _line(profile.get("avatar")), _line(profile.get("niche"))]
    )
    angles = _angles(request, profile, offer, context)
    if not angles:
        parts = _points(profile.get("mechanism"))
        focus = parts[0] if parts else offer
        angles = [
            (
                "Fit",
                f"Is {offer} a fit?",
                "Start with the decision you want help making.",
                [
                    "Name the decision",
                    "List your constraints",
                    "Bring a recent example",
                ],
            ),
            (
                "First step",
                focus,
                "Which part would you want to see in practice?",
                parts
                or [
                    "Choose a specific task",
                    "Describe what got in the way",
                    "Ask for a walkthrough",
                ],
            ),
            (
                "Comparison",
                "How will you compare your options?",
                f"Questions to ask about {offer}.",
                [
                    "What is included?",
                    "What time will it take?",
                    "How will you track progress?",
                ],
            ),
        ]
    result = []
    cta = _supplied(_member_edit(request, "CTA"), 34)
    if not cta:
        cta = "View the workshop" if re.search(r"\bworkshop\b", offer, re.I) else "Learn more"
    first = _supplied(_member_edit(request, "Headline"), 60)
    if first and first.casefold() not in {a[1].casefold() for a in angles[1:]}:
        angles[0] = (angles[0][0], first, angles[0][2], angles[0][3])
    for (angle, headline, hook, bullets), aspect in zip(angles, ["4:5", "1:1", "9:16"]):
        cuts = [headline, *bullets, title, cta]
        copy = design.norm_copy(
            {
                "grounded": True,
                "outline_brand": title,
                "headline": headline,
                "sub": hook,
                "eyebrow": title,
                "offer": offer,
                "pain": headline,
                "highlight": headline.split()[-1].strip("?."),
                "cta": cta,
                "bullets": bullets,
                "hook_lines": cuts,
                "vo": " ".join(x if x.endswith((".", "?")) else x + "." for x in cuts),
            }
        )
        if any(
            verifier.inspect(x)
            for x in (
                copy["headline"],
                copy["sub"],
                copy["cta"],
                copy["vo"],
                *copy["bullets"],
            )
        ):
            return []
        result.append(
            dict(
                angle=angle,
                headline=headline,
                hook=hook,
                aspect=aspect,
                cta=cta,
                outline=copy,
            )
        )
    return result


def artwork(copy, kit):
    """A brief for a different business must not pick up the active client's photos or logo."""
    from hashlib import sha256
    from . import ad_design

    title = copy.get("outline_brand")
    if not title:
        return kit
    if title.casefold() == _line(kit.get("name"), 48).casefold():
        return dict(kit, name=title)
    seed = sha256(title.casefold().encode()).digest()
    palettes = [
        ("#172823", "#f4f2e4", "#ae422a", "#e49056"),
        ("#20203b", "#fff7eb", "#3b4ec0", "#f29940"),
        ("#2d182a", "#faf4f9", "#974052", "#e4939f"),
        ("#0d232d", "#f6f1e9", "#096b72", "#8ed8bf"),
        ("#241e18", "#f3f1e9", "#725626", "#ddaf55"),
    ]
    ink, paper, accent, accent2 = palettes[seed[0] % len(palettes)]
    return dict(
        ad_design.DEFAULT,
        name=title,
        ink=ink,
        paper=paper,
        accent=accent,
        accent2=accent2,
        style=("bold-type", "minimal-frame", "sticker")[seed[1] % 3],
        images={},
        independent_artwork=True,
    )
