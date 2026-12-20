"""A revenue objective is a planning constraint, never evidence of a customer result."""

import re


def apply(draft, brief):
    """Offer a concrete diagnostic exercise when the member supplied an unverified sales goal."""
    if not brief.get("client_outcome_revenue") or not brief.get("who"):
        return draft
    who = str(brief["who"]).strip()
    practice = re.search(
        r"\b(accounting|accountants?|bookkeeping|bookkeepers?|tax advisers?|audit firms?)\b",
        who,
        re.I,
    )
    retail = re.search(
        r"\b(shop|store|commerce|ecommerce|retail|product brands?)\b", who, re.I
    )
    if practice:
        hook = "Which clients take more hours than their fee covers?"
        intro = (
            "Compare the work in your engagement letters with last month’s timesheets. "
            "The gap can tell you whether to revisit a fee, narrow the scope or take on a new client."
        )
        steps = [
            (
                "Check the scope",
                "Choose a recent engagement. Mark every task the team completed outside the agreed scope.",
            ),
            (
                "Compare fees per hour",
                "Divide the monthly fee by the hours spent on delivery, including review and client questions.",
            ),
            (
                "Find capacity",
                "Before accepting another account, check how many review hours remain during a filing week.",
            ),
        ]
        bring = "Bring a fee, the hours behind it and an anonymised example of work outside scope."
        question = "Which engagement would you review first, and why?"
    elif retail:
        hook = "Would the next order cover its acquisition cost?"
        intro = (
            "Compare order value with product cost, fulfilment and returns before raising your acquisition budget. "
            "The margin left on each order sets the limit."
        )
        steps = [
            (
                "Choose a product",
                "Start with one item and use its average selling price after discounts.",
            ),
            (
                "Include returns",
                "Deduct fulfilment, payment fees, expected returns and the cost of the product.",
            ),
            (
                "Price the next order",
                "Compare the contribution left with what you paid to acquire a first-time buyer.",
            ),
        ]
        bring = "Bring a recent order breakdown with all customer details removed."
        question = "Where does the biggest cost arise between checkout and delivery?"
    else:
        hook = "How much extra work can you deliver next month?"
        intro = (
            "Start with a recent sale. Compare the fee with delivery time and the cost of winning the work. "
            "Then decide whether to focus on pricing, capacity or new enquiries."
        )
        steps = [
            (
                "Check the numbers",
                "Choose one sale and subtract the direct cost of delivering it.",
            ),
            (
                "Test capacity",
                "Compare the hours it took with the time available for extra work next month.",
            ),
            (
                "Trace the sale",
                "Count the enquiries and conversations that led to that purchase. Where did people drop out?",
            ),
        ]
        bring = "Bring the price, delivery cost and time spent on one recent sale."
        question = "What limits the next sale today?"
    title = f"Where can {who} find room for revenue growth?"
    draft.update(
        headline=title,
        headlines=[title, hook, f"A revenue planning exercise for {who}"],
        sub=intro,
        eyebrow=brief.get("mechanism") or "Revenue planning",
        chapters=[heading for heading, _ in steps] + ["Decide whether to apply"],
        bullets=[body for _, body in steps],
        bullets_title="Try this before the call",
        letter=[
            {
                "h": hook,
                "p": bring
                + " Use your own figures and leave out names and contact details.",
            }
        ],
        faq=[
            {"q": "What should I prepare?", "a": bring},
            {
                "q": "How should I use a revenue target?",
                "a": "Treat your target as a starting point for planning. Costs, available time and demand all affect the outcome.",
            },
            {
                "q": "What will we discuss?",
                "a": question + " We’ll start there and decide whether the offer fits.",
            },
        ],
    )
    for lines in draft["script"].values():
        lines[0]["say"] = f"For {who}, start with this question. {hook} {intro}"
        lines[1]["say"] = "Use a real example from your own business. " + bring
        lines[2]["say"] = " ".join(body for _, body in steps)
        lines[4]["say"] = (
            question
            + " Your target gives us a starting point. Compare the estimates with your own records."
        )
        lines[7]["say"] = (
            "Check the calculation against the time and costs you actually recorded. What would change your decision?"
        )
    draft["received"]["resource"] = {
        "title": hook,
        "points": [body for _, body in steps],
    }
    draft["emails"] = [
        {"subject": title, "body": body + " " + question} for title, body in steps
    ] + [{"subject": "What to bring to our call", "body": bring}]
    draft["nurture"] = {"subject": hook, "body": steps[0][1] + " " + steps[1][1]}
    return draft
