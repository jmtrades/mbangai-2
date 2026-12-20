"""Read-only decision aids. Never select a write tool, infer a target or report results."""

import re


def guide(question):
    tokens = re.findall(r"[\w]+", question.casefold())
    w = set(tokens)
    if (
        len(tokens) > 45
        or any(c in question for c in "%$£€@:/")
        or not w & {"coach", "what", "which", "how", "should"}
        or w
        & {
            "draft",
            "send",
            "post",
            "publish",
            "launch",
            "generate",
            "run",
            "approve",
            "schedule",
            "critique",
            "activate",
            "start",
            "set",
            "edit",
            "analyse",
            "analyze",
            "review",
            "rewrite",
            "research",
            "find",
            "book",
            "reporting",
        }
        or any(t.isdigit() and t != "7" for t in tokens)
    ):
        return ""
    if (
        w & {"ad", "advert", "ads"}
        and {"what", "need", "from", "me"} <= w
        and tokens[0] == "what"
    ):
        return (
            "**Start with a demonstration.** If you have no results you can share, show a buyer how one part of the offer works. "
            "A close-up of the actual work gives someone a reason to keep watching.\n\n"
            "1. **Buyer** Who is deciding, and what happened just before they started looking?\n"
            "2. **Offer** What does the buyer get, what does it cost and what is excluded?\n"
            "3. **Evidence** What can we show with permission? A screen recording, a sample or a walkthrough will do. Leave out personal data, testimonials and unverified comparisons.\n"
            "4. **Next step** Where will the ad run, and what single action should a viewer take?\n\n"
            "Reply with the buyer and one thing you can show first. No ad has been created or published."
        )
    if w & {
        "make",
        "build",
        "write",
        "create",
        "prepare",
        "give",
        "show",
        "open",
        "connect",
    }:
        return ""
    if (
        w & {"booking", "scheduling", "appointment"}
        and w & {"window", "leadtime"}
        and w & {"short", "reduce", "shorten", "sooner", "shorter"}
    ):
        return (
            "**Keep the next available slot close and the choice open.** Reserve a few near-term times across different parts of the day. Show the next 48 hours first, with a visible option to choose a later date.\n\n"
            "Try this on the booking page. “Choose a time that suits you. If this week is busy, you can see later dates or change your appointment after booking.” Show the time zone before confirmation.\n\n"
            "Compare appointments due within 48 hours of booking with those booked further ahead. For each group, record attended ÷ due, cancellations and reschedules. "
            "Also watch completed bookings per visitor. A higher show rate is a poor trade if fewer people make it to a call."
        )
    if (
        w & {"sales", "selling", "revenue"}
        and w & {"accountable", "accountability", "habit", "consistent"}
        and w & {"daily", "weekdays", "weekends", "weekday"}
    ):
        return (
            "**Make Friday the finish line.** Divide the weekly sales goal by the days you actually work. Keep weekends out of both the target and the catch-up plan.\n\n"
            "1. Each morning, pick one controllable task, such as reviewing every open proposal with a decision due today. Block time for it before meetings.\n"
            "2. At close, log proposals reviewed, decisions due, sales won and cash collected separately. Record one reason for a delay and one next step with an owner.\n"
            "3. On Friday, compare sales won with the weekly goal. If proposals stalled, inspect the last objection before adding more calls. Carry one test into Monday.\n\n"
            "What is the weekly target, and how many weekdays are available? I can work out a daily pace from that."
        )
    if (
        w
        & {
            "practice",
            "clinic",
            "veterinary",
            "dentist",
            "patients",
            "salon",
            "spa",
            "appointment",
            "appointments",
        }
        and {"booking", "page"} <= w
        and w & {"assess", "measure", "evaluate", "compare", "works", "track", "test"}
    ):
        check = (
            "Check that urgent cases can find the practice phone number without finishing the form. Count routine appointments separately from emergency calls."
            if w & {"veterinary", "vet", "vets", "clinic", "patients"}
            else "Separate new visitors from returning customers and exclude staff tests."
        )
        return (
            "**Use attended appointments per unique visitor as the main measure.** Compare the old page with the new one over matching weekdays, traffic sources and available slots. "
            "If possible split visitors randomly between versions and keep each person on the same version.\n\n"
            "1. Record unique visitors, booking starts, confirmed bookings and visits attended for each version. Wait for the appointments to fall due before comparing attendance.\n"
            "2. If starts fall, check whether visitors can see which appointment to choose. If starts hold but confirmations fall, test the date picker and validation on a phone.\n"
            "3. " + check + " Use anonymous counts only.\n\n"
            "Report raw counts beside each rate. If one or two appointments would reverse the result, keep collecting data before choosing a winner."
        )
    if (
        w & {"studio", "pilates", "yoga", "classes", "gym", "dance"}
        and w & {"report", "dashboard", "track", "figures", "metrics"}
        and w & {"weekly", "week", "figures", "metrics"}
    ):
        return (
            "**Show which classes turn first visits into regular attendance.** Put this week and the previous comparable week side by side.\n\n"
            "1. **Capacity** Record places offered, bookings, people checked in and waitlist size by class time. Occupancy = check-ins ÷ places offered.\n"
            "2. **First visits** Track trials booked, trials due and trials attended. Divide attended by due and show cancellations separately.\n"
            "3. **Repeat visits** Of first-timers who have had 14 days to return, how many attended a second class or bought a pass? Count each person once per measure.\n"
            "4. **Cash** Record membership payments, drop-ins and refunds. Deduct instructor and room costs to compare classes fairly.\n\n"
            "If trials fill but second visits lag, test offering the next suitable class at checkout before adding more sessions."
        )
    if (
        w & {"coach", "coaching", "consultant", "consultancy", "agency", "mentoring"}
        and w & {"measure", "track", "metrics", "monitor"}
        and "first" in w
        and w & {"week", "seven", "7"}
    ):
        return (
            "**Use the first week to locate the first drop in the sales process.** Keep a row for each source and booking date. Leave personal details out of the report.\n\n"
            "1. Track enquiries, qualified enquiries, time to first reply and appointments booked. Agree what counts as a fit before counting.\n"
            "2. For appointments already due, record attended ÷ due, including no-shows in the denominator. Keep future calls separate.\n"
            "3. Record offers made, clients won, cash received, refunds and spend. Compare spend per attended call with cash collected from that same group.\n"
            "4. For new clients, record how many completed their first session. Ask what nearly stopped them from starting.\n\n"
            "On day seven, pick one change. If bookings are healthy but attendance drops, test shorter booking windows. If people attend but rarely buy, review the objections first. "
            "Keep the raw counts beside every rate and mark open deals as pending."
        )
    return ""
