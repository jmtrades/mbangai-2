"""Facts for an already selected coaching turn. These helpers cannot dispatch a job."""

import re

from .. import measured_funnel


def call_sample(question):
    """One explicitly labelled cohort. Never combine call, ad and webinar figures."""
    if len(question) > 1500 or any(c in question for c in "$£€"):
        return {}
    q = question.casefold()
    if any(
        k in q
        for k in (
            "webinar",
            "registration",
            "event",
            "visitors",
            "tickets",
            "click",
            "versus",
            "different",
            "other campaign",
            "combined",
            "previously",
            "not sure",
            "approximately",
            "roughly",
            "between",
            "goal ",
            "at least ",
            "more than ",
            "fewer than ",
            "about ",
            "around ",
        )
    ) or any(c in q for c in "%~<>+"):
        return {}
    # Preserve the existing parser's window, unit, target and duplicate guards.
    q = re.sub(
        r"(?<![\w.$£€,/-])(\d+) out of (\d+) (?:scheduled |booked )?calls (?:took place|happened|went ahead)\b",
        r"\2 booked, \1 showed",
        q,
    )
    if not re.search(r"\b(?:bookings?|booked)\b", q):
        return {}
    q = re.sub(r"\battended\b", "showed", q)
    q = re.sub(r"\bone (?:buyer|deal|sale) closed\b", "1 closed", q)
    q = re.sub(r"\b(\d+) (?:buyers?|deals?) closed\b", r"\1 closed", q)
    q = re.sub(r"\b(\d+) sales?\b", r"\1 closed", q)
    # A partial match on extra unlabeled numbers could silently mix cohorts.
    if len(re.findall(r"\d+", q)) != 3:
        return {}
    stages = measured_funnel.from_message(q)
    if set(stages) != {"outbound"}:
        return {}
    calls = stages["outbound"]
    if set(calls) != {"booked", "showed", "closed"}:
        return {}
    if (
        not 0 <= calls["closed"] <= calls["showed"] <= calls["booked"]
        or not calls["booked"]
    ):
        return {}
    return {k: int(v) for k, v in calls.items()}


def explain_calls(calls):
    if not calls:
        return ""
    booked, held, won = (calls[key] for key in ("booked", "showed", "closed"))

    def rate(n, d):
        return f"{n}/{d} = {n / d:.2%}".rstrip("%").rstrip("0").rstrip(".") + "%"

    lines = [
        f"**Show rate** {rate(held, booked)}. {booked - held} missed appointments."
    ]
    if held:
        lines.append(f"**Close rate on attended calls** {rate(won, held)}.")
    else:
        lines.append("No calls took place, so there is no close rate yet.")
    lines.append(f"**Booking to sale** {rate(won, booked)}.")
    if held / booked < 0.6:
        lines.append(
            "Test attendance first. Offer a slot within 48 hours, confirm the time zone "
            "and make rescheduling easy. Compare attended calls and sales for the next group of bookings."
        )
    else:
        lines.append(
            f"Review the {held - won} attended calls that did not close. Separate poor fit, "
            "unclear value and timing before changing the offer. Test one change on the next group."
            if held > won
            else "Check delivery capacity and margin before taking more bookings."
        )
    if booked < 20 or held < 20:
        lines.append(
            "The sample is small. Treat this as a first test and keep measuring before drawing a conclusion."
        )
    lines.append(
        "These counts alone cannot justify changing ad spend. What was the spend for this group, "
        "how many of the sales came from ads and how much margin did each sale leave?"
    )
    return "\n\n".join(lines)


def product_help(question):
    """Narrow reference material for workspace questions, never a general creative instruction."""
    from .guidance import guide

    help_text = guide(question)
    if help_text:
        return help_text
    words = set(re.findall(r"[\w]+", question.casefold()))
    if len(words) > 24 or not (words & {"how", "where", "can"}):
        return ""
    if words & {
        "draft",
        "critique",
        "build",
        "review",
        "write",
        "generate",
        "rewrite",
        "design",
        "create",
        "send",
        "publish",
        "schedule",
        "book",
    }:
        return ""
    if (
        "calendar" in words
        and words & {"connect", "link", "reconnect"}
        and not words & {"website", "page", "funnel", "embed", "content", "editorial"}
    ):
        return (
            "Open **Connections** in the workspace that owns the bookings. Search for your calendar provider. "
            "If Connect is available, choose the account that holds your availability and review the permissions. "
            "If the provider is unavailable or you don’t have access, ask the workspace owner to check setup.\n\n"
            "Select **Test connection**. That checks read access only. Before sharing your booking page, "
            "check its time zone and confirm a busy time is blocked. No appointment has been created."
        )
    if (
        words & {"transfer", "handoff", "hand", "pass"}
        and words & {"human", "person", "teammate"}
        and words & {"enquiry", "inquiry", "conversation", "lead", "dm", "chat"}
        and not words & {"call", "phone", "email", "webinar"}
    ):
        return (
            "For an Instagram or Messenger conversation, the workspace owner can open **Autopilot** "
            "and find **Instagram & Messenger setter**. Match the name and network, then select **Take over**. "
            "Check for **Handed to you** before replying in the connected inbox.\n\n"
            "Review any pending drafts to avoid a duplicate reply. Choose **Resume on next DM** only when "
            "the person handling it is finished. This answer leaves the conversation unchanged."
        )
    if (
        words
        & {
            "change",
            "switch",
            "turn",
            "find",
            "enable",
            "set",
            "select",
            "choose",
            "toggle",
            "use",
        }
        and words & {"light", "dark"}
        and words & {"mode", "theme"}
        and not words
        & {
            "funnel",
            "page",
            "site",
            "website",
            "ad",
            "email",
            "logo",
            "slides",
            "video",
            "browser",
            "phone",
            "instagram",
            "facebook",
            "calendar",
            "google",
            "slack",
            "youtube",
            "tiktok",
        }
    ):
        return (
            "Use the sun or moon button at the top of your workspace to switch between light and dark mode. "
            "If you see the Colour theme controls, choose Light, Dark or Match system. "
            "This changes the workspace in this browser. Saved designs keep their colours."
        )
    if {"custom", "domain"} <= words and words & {"page", "funnel", "landing", "site"}:
        return (
            "Open the saved page or funnel card and choose **Custom domain**. "
            "If your main website is already in use, choose a separate subdomain such as join.example.com.\n\n"
            "Review the proposed change first. Copy only the DNS records shown for that host to your domain provider. "
            "Keep existing email records. Return to the card and choose **Refresh** to check verification. "
            "Visitors need both a verified domain and a published page. Check the final address in a private window."
        )
    return ""
