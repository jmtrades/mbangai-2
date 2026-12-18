"""Select actual measurement windows for chat and the editable diagnostic.

An independent observation owns both sides of a rate. Never use profile targets,
the agency pipeline, practice accounts or activity counts as client outcomes.
"""

from __future__ import annotations

import datetime as dt
import math
import re
import time

from . import diagnostic as D

CHECKIN = {
    "outreach": "sent",
    "conversations": "quality_conversation",
    "booked": "booked",
    "shown": "showed",
    "closed": "closed",
}
LABELS = {
    "outbound": {
        "booked": r"(?:calls? )?booked|bookings?|booked calls?",
        "showed": r"showed(?: up)?|shown|shows?|calls? held",
        "closed": r"closed(?: deals?)?|closes?|deals? won",
        "sent": "sent|messages sent",
        "opened": "opened",
        "quality_conversation": "quality conversations?",
        "link_sent": "links? sent",
    },
    "ads": {
        "spend": "ad spend|spent|spend",
        "impressions": "impressions",
        "clicks": "link clicks?|clicks?",
        "leads": "leads",
        "purchases": "purchases",
        "cash_collected": "cash collected",
        "booked_calls": "ad bookings",
    },
    "webinar": {
        "page_visitors": "page visitors|visitors",
        "registrations": "registrations|registered",
        "attendees": "attendees|attended",
        "sales": "webinar sales",
    },
}
MONEY = {"spend", "cash_collected", "target_cpl", "target_cpa"}


def reported_metrics(text):
    """An audit with pasted figures is a calculation, even if the ad account is in practice mode."""
    if not text or not re.search(r"\d", text):
        return False
    return bool(
        re.search(
            r"\b(?:booked|bookings?|shows?|closed|showed|clicks?|impressions|sales|spent|spend|purchases|visitors|"
            r"attendees|registrations|leads|outreach|conversations?|cash collected|messages sent|opened|links? sent)\b",
            text,
            re.I,
        )
    )


def requests_calculation(text):
    if not reported_metrics(text):
        return False
    if re.search(
        r"\b(?:bottlenecks?|diagnose|where am i leaking|what (?:should|do) i fix)\b",
        text,
        re.I,
    ):
        return True
    return bool(
        re.search(r"\b(?:analy[sz]e|audit|calculate|work out|check)\b", text, re.I)
        and re.search(
            r"\b(?:my ads?|ads?|campaigns?|funnel|cpl|ctr|cpa|conversion rates?|figures|numbers)\b",
            text,
            re.I,
        )
        and not re.search(r"\b(?:make|write|build|create|draft|launch)\b", text, re.I)
    )


def from_message(text):
    """Literal labelled counts only. Reject ranges, targets, duplicates and percentages."""
    text = str(text or "")[:4000].lower().replace("’", "'")
    windows = set(
        re.findall(
            r"\b(?:(?:last|previous|this|past|next) (?:\d+ )?(?:days?|weeks?|months?|years?|quarters?)|"
            r"today|yesterday|tomorrow|jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
            r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
            text,
        )
    )
    if len(windows) > 1 or len(set(re.findall(r"[$£€]", text))) > 1:
        return {}
    if re.search(r"\b(?:total|all|outbound|profile) clicks?\b", text):
        return {}
    if re.search(r"\d\s*(?:[-–/]|to)\s*\d", text):
        return {}
    if re.search(
        r"\b(goals?|targets?|example|suppose|imagine|assume|what if|hypothetical|projected|forecast|want(?! to know)|expect|vs|versus|instead of|next (?:week|month|year)|tomorrow)\b",
        text,
    ):
        return {}
    labels = "|".join(
        f"(?P<{k}>{rx})" for group in LABELS.values() for k, rx in group.items()
    )
    num = r"(?P<val>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d+))?"
    matchers = [
        re.compile(
            r"(?<![\w.,+\-/])(?P<unit>[$£€]?)" + num + r"\s+(?:" + labels + r")\b"
        ),
        re.compile(
            r"\b(?:"
            + labels
            + r")\b\s*(?::|=|was|of)?\s*(?P<unit>[$£€]?)"
            + num
            + r"(?!\w|[./-]\d|,\d|\s*%)"
        ),
    ]
    tokens = []
    matches = [m for pattern in matchers for m in pattern.finditer(text)]
    for m in sorted(matches, key=lambda match: match.start()):
        if any(start < m.end() and m.start() < end for start, end, _, _ in tokens):
            continue
        key = next(k for g in LABELS.values() for k in g if m[k])
        if key not in MONEY and (m["unit"] or m["frac"]):
            continue
        n = float(m["val"].replace(",", "") + "." + (m["frac"] or "0"))
        if 0 <= n <= 10**12:
            tokens.append((*m.span(), key, n))
    values = {}
    for _, _, key, n in tokens:
        if key in values:
            return {}
        values[key] = n
    return {
        group: {k: values[k] for k in keys if k in values}
        for group, keys in LABELS.items()
        if keys.keys() & values.keys()
    }


def appointments(provider, start, end):
    """One completed calendar week, based on event dates, including only resolved outcomes."""
    seen, counts = set(), {"showed": 0, "missed": 0, "pending": 0}
    from .crm import _ts

    for e in provider.appointments(start, end):
        try:
            t = _ts(e.get("startTime"))
        except (ValueError, TypeError, OverflowError):
            continue
        if not t or not start.timestamp() <= t <= end.timestamp():
            continue
        key = e.get("id") or e.get("appointmentId")
        if not key or key in seen:
            continue
        seen.add(key)
        status = re.sub("[^a-z]", "", str(e.get("appointmentStatus") or "").lower())
        if status in ("cancelled", "canceled", "invalid", "deleted"):
            continue
        counts[
            "showed"
            if status in ("showed", "attended", "completed")
            else "missed"
            if status in ("noshow", "missed")
            else "pending"
        ] += 1
    return counts


def live_ads(user, client):
    from . import ads_analysis as aa, db

    aa._init()
    item = db.q(
        "SELECT id FROM ads_analysis_runs WHERE by=? AND COALESCE(client,'')=? AND demo=0 AND created>=? "
        "ORDER BY created DESC LIMIT 1",
        (user, str(client or ""), time.time() - 14 * 86400),
        one=True,
    )
    run = aa.get_run(item["id"]) if item else None
    return ad_window(run, user, client, aa._tenant(), dt.date.today())


def ad_window(run, user, client, tenant, today):
    if (
        not run
        or run.get("demo")
        or run.get("tenant") != tenant
        or run.get("by") != user
        or str(run.get("client") or "") != str(client or "")
    ):
        return None
    period = run["range"]
    start, end = (dt.date.fromisoformat(period[k]) for k in ("since", "until"))
    if start > end or not 0 <= (today - end).days <= 14:
        return None
    rows = []
    for p in run["platforms"]:
        if (
            p.get("mode") != "live"
            or p.get("tenant") != tenant
            or not p.get("complete")
            or p.get("status") != "ok"
            or p.get("missing")
            or not p.get("account_id")
        ):
            continue
        totals = p.get("totals") or {}
        values = {
            k: totals.get(v)
            for k, v in (
                ("impressions", "impressions"),
                ("clicks", "link_clicks"),
                ("spend", "spend"),
            )
        }
        if all(D._num(values, k) is not None for k in values) and values["impressions"]:
            rows.append((p["platform"], values))
    # Never add different click definitions, currencies or attribution windows.
    if len(rows) != 1:
        return None
    return {"numbers": rows[0][1], "period": f"{rows[0][0]} ads · {start} to {end}"}


def select(sources, message=""):
    used = {
        s["name"]: s.get("facts") or {} for s in sources if s.get("status") == "used"
    }
    typed = from_message(message)
    out, notes = {g: {} for g in LABELS}, {}
    if typed:
        out.update(typed)
        return out, {k: "Counts supplied in this message" for k in typed}
    if reported_metrics(message):
        return out, {}
    row = used.get("checkins", {}).get("latest") or {}
    saved = {
        name: D._num(row, k)
        for k, name in CHECKIN.items()
        if D._num(row, k) is not None
    }
    cal = used.get("crm", {})
    # The two periods can overlap. Select one, never patch gaps from the other.
    if (
        cal.get("resolved")
        and not cal.get("pending")
        and (
            cal["resolved"] >= D.MIN_SAMPLE or not {"booked", "showed"} <= saved.keys()
        )
    ):
        out["outbound"] = {"booked": cal["resolved"], "showed": cal["showed"]}
        notes["outbound"] = "CRM attendance · " + cal["period"]
    elif saved:
        out["outbound"] = saved
        week = str(row.get("week", ""))
        notes["outbound"] = "Weekly check-in" + (
            " · " + week if re.fullmatch(r"\d{4}-\d\d-\d\d", week) else ""
        )
    if "ads" in used and used["ads"].get("numbers"):
        out["ads"] = used["ads"]["numbers"]
        notes["ads"] = used["ads"]["period"]
    if re.search(r"\b(?:ad|ads|ctr|campaign|paid traffic)\b", message, re.I):
        out["outbound"] = {}
        notes.pop("outbound", None)
    if re.search(r"\bwebinar\b", message, re.I):
        # Unrelated calendar or ad results cannot answer a webinar question.
        return {g: {} for g in LABELS}, {}
    return out, notes


TESTS = {
    "show_rate": "Test a booking confirmation that explains the call and includes a rescheduling link. Compare attendance in the next complete week.",
    "close_rate": "Review lost calls for a repeated objection. Change one part of the offer explanation and compare the next group of attended calls.",
    "reply_rate": "Test one specific opening question with a comparable group of warm introductions.",
    "book_rate": "Test a single booking link and one reason to book with the next group of warm introductions.",
    "optin_rate": "Make the first screen match the invitation. Compare registrations per visitor with the original page.",
    "webinar_close_rate": "Review the transition from teaching to the offer. Test a clearer next step and compare sales per attendee.",
    "ctr": "Keep the original running. Test one new opening shot or headline with the same audience and budget. Compare cost per qualified lead before moving spend.",
}


def interval(count, total):
    """Wilson score interval. Flag comparisons the measured volume cannot resolve."""
    z = 1.95996398454
    p = count / total
    center = count + z * z / 2
    delta = z * math.sqrt(count * (1 - p) + z * z / 4)
    return (
        max(0, (center - delta) / (total + z * z)) * 100,
        min(1, (center + delta) / (total + z * z)) * 100,
    )


def explain(scan):
    d = scan.get("diagnosis") or {}
    bn = d.get("bottleneck")
    sources = scan.get("measurement_sources") or {}
    lines = []
    if d.get("invalid"):
        return "**Check these figures first.** A later step has more results than its starting count. Send one group over the same dates before comparing rates."
    if bn:
        n, den, goal = bn["numerator"], bn["denominator"], bn["min_pct"]
        short = max(0, math.ceil(den * goal / 100 - 1e-9) - n)
        lo, hi = interval(n, den)
        uncertain = hi >= goal
        lines += [
            f"**Check {bn['label']} first.** {n:g} of {den:g} ({bn['rate_pct']:g}%) against a {goal:g}% reference.",
            f"At this volume, reaching that reference takes {short:g} additional {OUTCOMES[bn['key']].replace('_',' ')}. Actual results can vary.",
        ]
        if uncertain:
            lines.append(
                f"The reference falls within the approximate 95% range ({lo:.2f}% to {hi:.2f}%). Collect more observations before changing this step or moving spend."
            )
    elif not any(
        r.get("status") in ("ok", "good", "below_but_profitable")
        for r in d.get("stages", [])
    ):
        lines += [
            "**Insufficient evidence to name a bottleneck.** A benchmark needs at least 20 events at the start of that step."
        ]
    else:
        lines += [
            "**No clear shortfall in the measured steps.** Other steps may still lack data."
        ]
    for r in d.get("stages", []):
        n, den = r["numerator"], r["denominator"]
        if not den:
            continue
        label = {
            "below_but_profitable": "cash exceeds ad spend, check margin before making changes",
            "too_few_to_judge": "small sample",
            "no_benchmark": "no comparable target",
        }.get(r["status"])
        origin = sources.get(r["funnel"], "Reported figures")
        lines.append(
            f"• {r['label']} — {n:g}/{den:g} = {r['rate_pct']:g}% · {origin}"
            + (" · " + label if label else "")
        )
    for cost in d.get("costs", []):
        lines.append(cost + " · " + sources.get("ads", "Reported figures"))

    if bn and not uncertain:
        lines += [TESTS[bn["key"]]]
    elif not d.get("stages") or all(
        s["status"] in ("too_few_to_judge", "no_data", "no_benchmark")
        for s in d["stages"]
    ):
        lines += [
            "Send one complete period, for example “booked 60, showed 42, closed 9”, or provide impressions, link clicks, spend and leads for one ad account."
        ]
    return "\n\n".join(lines)


OUTCOMES = dict(
    show_rate="attendances",
    close_rate="sales",
    reply_rate="conversations",
    book_rate="bookings",
    optin_rate="registrations",
    webinar_close_rate="sales",
    ctr="link clicks",
)
