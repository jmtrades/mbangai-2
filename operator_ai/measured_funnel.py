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


def _working_rate(n, d):
    """Chat shows the arithmetic with four decimals. Diagnostic cards round for display."""
    return round(100 * n / d, 4) if d else None


def reported_metrics(text):
    """An audit with pasted figures is a calculation, even if the ad account is in practice mode."""
    if not text or re.search(r"\b(?:connected|linked)\b.{0,60}\b(?:account|meta|google|crm|ads?)\b|\[Attached|\b(?:csv|spreadsheet|xlsx)\b", text, re.I):
        return False
    clean = re.sub(r"\b(?:\d+[- ](?:days?|weeks?|months?|years?)|Q[1-4]|(?<![$£€])20\d\d)\b", " ", text, flags=re.I)
    return bool(re.search(r"\d",clean) and (from_message(clean) or question(clean)))


def requests_calculation(text):
    if not reported_metrics(text):
        return bool(stated_rates(text) and re.search(r"\b(?:bottlenecks?|diagnose|where am i leaking)\b", text, re.I))   # B6: a rate they state is a figure too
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


# B6: "22 of 35 showed" is one measured pair. Each stage is counted out of the stage before it, never out of another number in the message.
BEFORE = {"showed": "booked", "closed": "showed", "registrations": "page_visitors", "attendees": "registrations", "sales": "attendees", "clicks": "impressions"}
WORD = {"booked": "booked", "showed": "showed", "closed": "closed", "page_visitors": "page visitors", "registrations": "registrations", "attendees": "attendees",
        "sales": "webinar sales", "impressions": "impressions", "clicks": "clicks"}
_ANY = "|".join(f"(?P<{k}>{rx})" for group in LABELS.values() for k, rx in group.items())
_ANY2 = "|".join(f"(?P<x_{k}>{rx})" for group in LABELS.values() for k, rx in group.items())
_N = r"(\d{1,3}(?:,\d{3})+|\d+)"
_OF = r"(?:\s+(?:out\s+)?of\s+(?:the\s+|my\s+|our\s+|those\s+|these\s+)?|\s*/\s*)"
_PAIR_FIRST = re.compile(rf"(?<![\w.,/£$€-]){_N}{_OF}{_N}(?![\w%]|[.,]\d)\s+(?:(?!and\b|but\b|then\b)[a-z'-]+\s+){{0,3}}?(?:{_ANY})\b(?:\s+(?:(?!and\b|but\b|then\b|i\b|we\b)[a-z'-]+\s+){{0,2}}?(?:{_ANY2})\b)?")
_PAIR_LAST = re.compile(rf"\b(?:{_ANY})\b(?:\s+rate)?\s*(?::|=|was|is|of)?\s*{_N}{_OF}{_N}(?![\w%]|[.,]\d)")
_THEM = re.compile(r"(\d)\s+of\s+(?:them|those|these|which|whom)\b")
_NOT_REAL = re.compile(r"\b(goals?|targets?|example|suppose|imagine|assume|what if|hypothetical|projected|forecast|want(?! to know)|expect|vs|versus|instead of|next (?:week|month|year)|tomorrow)\b")


def _int(s): return int(s.replace(",", ""))


def _pairs(text):
    """[(span, count, out of, stage)] for every "N of M <stage>" the member wrote."""
    out = []
    for rx, first in ((_PAIR_FIRST, True), (_PAIR_LAST, False)):
        for m in rx.finditer(text):
            if any(a < m.end() and m.start() < b for (a, b), *_ in out): continue
            named = m.groupdict()
            key = next(k for g in LABELS.values() for k in g if named.get(k))
            later = next((k for g in LABELS.values() for k in g if named.get("x_" + k)), None) if first else None
            end = m.end()
            if later and BEFORE.get(later) == key: key = later   # "22 of 35 booked calls showed"
            elif later: end = m.start("x_" + later)
            nums = [x for x in m.groups() if x and re.fullmatch(r"[\d,]+", x)]
            n, d = _int(nums[0]), _int(nums[1])
            if n > d or "/" in m[0] and n <= 12 and d <= 31: continue   # 7/22 reads as a date
            out.append(((m.start(), end), n, d, key))
    return sorted(out)


def _spelled_out(text):
    """"22 of 35 showed" -> "22 showed" plus "35 booked". -> (text, [(stage, count, [every base given for it])] that don't agree)."""
    text = _THEM.sub(r"\1", text)
    pairs = _pairs(text)
    if not pairs: return text, []
    out, at, bases = [], 0, []
    for (a, b), n, d, key in pairs:
        out += [text[at:a], f"{n} {WORD.get(key) or LABELS_WORD[key]}, "]; at = b
        if BEFORE.get(key): bases.append((key, n, d))
    rest = "".join([*out, text[at:]])
    clash = []
    for key, n, d in bases:
        base = BEFORE[key]
        m = [_int(x[1] or x[2]) for x in re.finditer(rf"(?<![\w.,/£$€-]){_N}\s+(?:{_label(base)})\b|\b(?:{_label(base)})\b\s*(?::|=|was)?\s*{_N}(?![\w%]|[.,/]\d)", rest)]
        if any(v != d for v in m): clash.append((key, n, [d, *[v for v in dict.fromkeys(m) if v != d]]))
        elif not m: rest += f"\n{d} {WORD[base]}"
    return rest, clash


def _label(key): return next(g[key] for g in LABELS.values() if key in g)


LABELS_WORD = {"sent": "sent", "opened": "opened", "quality_conversation": "quality conversations", "link_sent": "links sent", "spend": "spent", "leads": "leads",
               "purchases": "purchases", "cash_collected": "cash collected", "booked_calls": "ad bookings"}
_RATE_NAME = r"(?P<{0}>clos(?:e|ing)|show(?:[- ]?up)?|attendance|opt-?in|booking|reply|conversion)"
_RATE = re.compile(rf"\b{_RATE_NAME.format('a')}\s+rate\b[^.!?\n\d%]{{0,25}}?(?P<x>\d{{1,3}}(?:\.\d+)?)\s*(?:%|per ?cent\b)|(?<![\w.-])(?P<y>\d{{1,3}}(?:\.\d+)?)\s*(?:%|per ?cent)\s+{_RATE_NAME.format('b')}\s+rate\b", re.I)
RATE_KEY = {"clos": "close_rate", "show": "show_rate", "atte": "show_rate", "opti": "optin_rate", "opt-": "optin_rate", "book": "book_rate", "repl": "reply_rate", "conv": "conversion_rate"}
RATE_SAID = {"close_rate": "close rate", "show_rate": "show rate", "optin_rate": "opt-in rate", "book_rate": "booking rate", "reply_rate": "reply rate", "conversion_rate": "conversion rate"}


def stated_rates(text):
    """{stage: percent} for rates the member gives as their own. A target, an example or a question about a rate is not one."""
    out = {}
    for part in re.split(r"(?<=[.!?])\s+|\n+|;", str(text or "")[:4000]):
        if _NOT_REAL.search(part.lower()) or re.search(r"\b(?:average|industry|typical|normal|good|should|could|would|get to|raise|increase|improve|from)\b[^.]{0,40}\d", part, re.I): continue
        if re.search(r"\bclients?\b|\b(?:their|his|her)\b", part, re.I): continue   # a client's rate is not the member's
        for m in _RATE.finditer(part):
            v = float(m["x"] or m["y"])
            if v <= 100: out[RATE_KEY[(m["a"] or m["b"]).lower()[:4]]] = v
    return out


def question(text):
    """One question when the member's own figures give two different bases for the same count, else ''."""
    low = str(text or "")[:4000].lower().replace("’", "'")
    if _NOT_REAL.search(low): return ""
    clash = _spelled_out(low)[1]
    if not clash: return ""
    key, n, bases = clash[0]
    return f"Is that {n} {WORD[key]} out of {' or out of '.join(f'{b:,}' for b in bases[:2])}? The rate is {' or '.join(f'{100 * n / b:.1f}%' for b in bases[:2] if b)}, so I want the right one before I judge it."


def from_message(text):
    """Literal labelled counts only. Reject ranges, targets, duplicates and percentages."""
    text = str(text or "")[:4000].lower().replace("’", "'")
    text, clash = _spelled_out(text)
    if clash: return {}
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
    if _NOT_REAL.search(text):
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
    "ads_booking_rate": "Check the time to first reply and test a shorter booking form.",
    "show_rate": "Test a booking confirmation that explains the call and includes a rescheduling link. Compare attendance in the next complete week.",
    "close_rate": "Review lost calls for a repeated objection. Change one part of the offer explanation and compare the next group of attended calls.",
    "reply_rate": "Test one specific opening question with a comparable group of warm introductions.",
    "book_rate": "Test a single booking link and one reason to book with the next group of warm introductions.",
    "optin_rate": "Make the first screen match the invitation. Compare registrations per visitor with the original page.",
    "webinar_close_rate": "Review the transition from teaching to the offer. Test a clearer next step and compare sales per attendee.",
    "ctr": "Keep the original running. Test one new opening shot or headline with the same audience and budget. Compare cost per qualified lead before moving spend.",
}


def said_rates(sources, message="", earlier=()):
    """{stage: percent} the member stated: this message first, then earlier in the chat, then their profile. Never one of a client's."""
    out = stated_rates(message)
    for t in reversed(list(earlier or ())):
        for k, v in stated_rates(t).items(): out.setdefault(k, v)
    facts = next((s.get("facts") or {} for s in sources or () if s.get("name") == "profile" and s.get("status") == "used"), {})
    for k in ("close_rate", "show_rate"):
        m = re.search(r"\d+(?:\.\d+)?", str(facts.get(k) or ""))
        if not m: continue
        v = float(m[0]); v = v * 100 if v <= 1 and "%" not in str(facts[k]) else v
        if 0 < v <= 100: out.setdefault(k, v)
    return out


def _as_stated(stated, stages):
    """What the member said a rate is stays usable as said. Counts are only needed to compare it with a reference."""
    counted = {r["key"]: r for r in stages if r.get("denominator")}
    keep, ask = [], ""
    for key, pct in stated.items():
        row = counted.get(key)
        if not row: keep.append(f"{RATE_SAID[key]} {pct:g}%")
        elif abs(100 * row["numerator"] / row["denominator"] - pct) >= 1 and not ask:
            ask = f"You said your {RATE_SAID[key]} is {pct:g}%, but {row['numerator']:g} of {row['denominator']:g} is {_working_rate(row['numerator'], row['denominator']):g}%. Which one should I use?"
    said = f"**Your {' and '.join(keep)}**, as you told me. I'll use {'that figure' if len(keep) == 1 else 'those figures'} as given." if keep else ""
    return said, ask


def explain(scan):
    d = scan.get("diagnosis") or {}
    bn = d.get("bottleneck")
    sources = scan.get("measurement_sources") or {}
    lines = []
    if scan.get("question"): return scan["question"]
    said, which = _as_stated(scan.get("stated") or {}, d.get("stages") or [])
    if said: lines.append(said)
    if d.get("invalid"):
        return "**Check these figures first.** A later step has more results than its starting count. Send one group over the same dates before comparing rates."
    over = [f"{k.upper()} is above target ({v['value']:g} versus {v['your_target']:g})."
            for k,v in d.get("ads", {}).items() if k in ("cpa","cpl") and v.get("vs_target") == "above target"]
    lines.extend(over)
    if bn:
        n, den, goal = bn["numerator"], bn["denominator"], bn.get("min_pct") or bn["benchmark"]["min_pct"]
        short = max(0, math.ceil(den * goal / 100 - 1e-9) - n)
        lo, hi = D.interval(n, den)
        uncertain = hi >= goal
        lines += [
            f"**Check {bn['label']} first.** {n:g} of {den:g} ({_working_rate(n,den):g}%) against a {goal:g}% reference.",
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
            "I can't call it high or low against a reference from the percentage alone. For that I need the counts behind it, with at least 20 at the start of the step."
            if said and not d.get("stages") else
            "**Insufficient evidence to name a bottleneck.** A benchmark needs at least 20 events at the start of that step."
        ]
    elif over or any("above target" in cost for cost in d.get("costs", [])):
        rates = [s for s in d.get("stages", []) if s.get("denominator")]
        if rates:
            lowest = min(rates, key=lambda s: s["numerator"] / s["denominator"])
            lines.append(f"Investigate {lowest['label']} first. It has the lowest measured conversion rate.")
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
            f"• {r['label']} — {n:g}/{den:g} = {_working_rate(n,den):g}% · {origin}"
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
    if which: lines.append(which)
    return "\n\n".join(lines)


OUTCOMES = dict(ads_booking_rate="booked calls",
    show_rate="attendances",
    close_rate="sales",
    reply_rate="conversations",
    book_rate="bookings",
    optin_rate="registrations",
    webinar_close_rate="sales",
    ctr="link clicks",
)
