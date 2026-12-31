"""Diagnostic engine (SPEC_MBANG_v2.md milestone M2). Funnel numbers in -> one bottleneck out -> the programme's fix, cited.

Deterministic first, no AI anywhere in this module:
  1. stage conversion rates from the raw counts (outbound DM/email, webinar, ads);
  2. compare each rate with a benchmark taken from the programme owner's own material, each carrying a file + line + verbatim quote
     (tests/test_diagnostic.py checks every quote is really on that line). Where his material has no number for a stage we say
     "no MBang benchmark" and never invent one;
  3. pick ONE bottleneck: the benchmarked stage furthest below its minimum (largest uplift factor), among stages with enough volume;
  4. the fix: a rules-only text written from the cited SOP lines (always available, zero AI) plus passages retrieved live from the
     owner corpus (Kajabi first by source weight). An AI-written prescription is a slot that stays inactive without an AI budget.
Benchmark sources are owner material (licence_status=owner): his signed SOPs, his SOP library, his course transcripts."""
from . import money as _MN
from . import mbang_method as _mm
from pathlib import Path
import math
from . import config

PROFITABLE_NOTE = ("CTR is under 2% but the ads are profitable: the rule is don't change them (duplicate and test instead). "
                   "Never turn off something profitable.")
BASIS = "rules"   # every field this module produces is rule arithmetic from cited lines; no model runs here
UNKNOWN = "unknown"
MIN_SAMPLE = 20   # house rule (not MBang's): a rate on fewer than 20 events is "too few to judge" and can't be the bottleneck
NO_BENCH = "no benchmark set"   # P6 item 6: the scrub turned "no MBang benchmark" into "no the programme benchmark"

def _src(rel):
    root, _, rest = rel.partition("/")
    base = {"sops": config.SOPS_DIR, "course": config.COURSE_DIR}.get(root)
    return (base / rest) if base else Path(config.STORE_VIEW) / rel   # every cited source lives in the knowledge store view

def cite(file, line, quote, title, authorship):
    return {"file": file, "line": line, "quote": quote, "title": title, "authorship": authorship}

C = {  # citations, verbatim substrings of the cited line
 "noshow": cite("sops/if_this_then_that.txt", 102, "20% or less no show rate is good, 30% is ok, anything above 35% is unacceptable", "If This Then That SOP", "library"),
 "noshow_course": cite("course/transcripts/37109ll7so.txt", 136, "16% you should have almost 60%", "Bottleneck Analysis (course lesson)", "course"),
 "close": cite("course/transcripts/tffweetudt.txt", 423, "Up to 35% right that's a healthy range", "Messaging Mastery (course lesson; lines 421-423: 'anywhere between 20 up to 35%')", "course"),
 "warm_reply": cite("sops/cuban_link.txt", 94, "Intro request → reply: 40–70% when a real mutual is used.", "Cuban Link SOP", "library"),
 "warm_book": cite("sops/cuban_link.txt", 95, "Loom → call booked: 20–40%", "Cuban Link SOP", "library"),
 "warm_close": cite("sops/cuban_link.txt", 96, "Call → close: 20–40% warm; 10–20% second‑degree warm.", "Cuban Link SOP", "library"),
 "optin": cite("sops/mastering_webinars.txt", 66, "you should strive for 30-50% opt in rates for your average", "Mastering Webinars SOP", "library"),
 "webinar_show_case": cite("sops/mastering_webinars.txt", 27, "The show rate was about the same ~12%", "Mastering Webinars SOP (a case, not a target)", "library"),
 "webinar_close": cite("course/transcripts/jkdlko33hn.txt", 331, "That's how you get a conversion rate of at least five to seven percent on the webinar", "Webinar Breakdown (course lesson; line 333: 'a thousand people on there')", "course"),
 "ctr": cite("sops/if_this_then_that.txt", 31, "Good CTR is above 2%", "If This Then That SOP", "library"),
 "cpr_hist": cite("sops/thunderdome.txt", 75, "Let an ad set spend at least your historical average cost per result before you make any decisions", "Thunderdome SOP", "library"),
 "no_static": cite("sops/ad_scaling.txt", 109, "There is no static answer for what constitutes a \"good\" CPM, CTR, or any other metric", "Ad Scaling SOP", "library"),
 "cash_per_call": cite("sops/ad_scaling.txt", 342, "If collected dollars per call ÷ cost per call > 10x: Scale aggressively", "Ad Scaling SOP", "library"),
 "under3x": cite("sops/ad_scaling.txt", 345, "If the ratio is under 3x but still profitable enough: Optimize while scaling aggressively", "Ad Scaling SOP", "library"),
 "email_open": cite("sops/hammer_them.txt", 341, "Aim for at least a 40-50% open rate on these emails", "Hammer Them SOP (pre-call nurture emails, not cold outreach)", "library"),
 "choke": cite("sops/if_this_then_that.txt", 40, "put attention on wherever the choke point is", "If This Then That SOP", "library"),
}

# key: (label, numerator, denominator, funnel, benchmark-or-None, note)
#   benchmark = dict(min=, ok=, good=, cite=[...], context=) ; channel-specific benchmarks via "warm" sub-dict
STAGES = [
 ("open_rate", "Sent → opened", "opened", "sent", "outbound", None,
  {"note": "His only open-rate figure is for pre-call nurture emails (40-50%), a different context, so it is not used as a cold-outreach benchmark.", "see": [C["email_open"]]}),
 ("reply_rate", "Opened → quality conversation", "quality_conversation", "opened", "outbound",
  {"warm": dict(min=.40, good=.70, cite=[C["warm_reply"]], context="warm intro with a real mutual")}, None),
 ("link_rate", "Quality conversation → link sent", "link_sent", "quality_conversation", "outbound", None, None),
 ("book_rate", "Link sent → booked", "booked", "link_sent", "outbound",
  {"warm": dict(min=.20, good=.40, cite=[C["warm_book"]], context="warm intro; the source measures Loom sent → call booked")}, None),
 ("show_rate", "Booked → showed", "showed", "booked", "outbound",
  dict(min=.65, ok=.70, good=.80, cite=[C["noshow"], C["noshow_course"]], context="no-show above 35% is unacceptable, 30% ok, 20% or less good"), None),
 ("close_rate", "Showed → closed", "closed", "showed", "outbound",
  dict(min=.20, good=.35, cite=[C["close"]], context="healthy high-ticket close rate 20-35%",
       warm=dict(min=.20, good=.40, cite=[C["warm_close"]], context="warm intro close 20-40%")), None),
 ("optin_rate", "Registration page visitors → registered", "registrations", "page_visitors", "webinar",
  dict(min=.30, good=.50, cite=[C["optin"]], context="30-50% opt-in"), None),
 ("webinar_show_rate", "Registered → attended", "attendees", "registrations", "webinar", None,
  {"note": "Reference case only (not a target): ~12% show rate on a large monthly paid-traffic webinar.", "see": [C["webinar_show_case"]]}),
 ("webinar_close_rate", "Attended → sale", "sales", "attendees", "webinar",
  dict(min=.05, good=.07, cite=[C["webinar_close"]], context="at least 5-7% of attendees"), None),
 ("ads_booking_rate", "Leads → booked calls", "booked_calls", "leads", "ads",
  dict(min=.05, cite=[], context="5% screening threshold for investigation, not a universal target"), None),
 ("ctr", "Impressions → link clicks (CTR)", "clicks", "impressions", "ads",
  dict(min=.02, cite=[C["ctr"]], context="good CTR is above 2%; if the ads are profitable below 2%, don't change them (same rule as above)"), None),
]

def _pct(x): return None if x is None else round(100 * x, 1)

def _bench(spec, channel):
    if not spec: return None
    if "min" not in spec:   # channel-only benchmark
        return spec.get(channel)
    if channel in spec: return spec[channel]
    return {k: v for k, v in spec.items() if k not in ("warm",)}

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


def display_rate(n, d, minimum=None):
    """Show sub-percent rates without rounding a below-target rate up to the target."""
    if not d:
        return None
    pct = 100 * n / d
    shown = round(pct, 1)
    if minimum is not None and pct < minimum <= shown:
        return int(pct * 10) / 10
    return shown


def _num(d, k):
    v = d.get(k)
    if isinstance(v, bool) or v in (None, ""):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(x) or not 0 <= x <= 10**12:
        return None
    if k not in ("cash_collected", "spend", "target_cpl", "target_cpa") and not x.is_integer():
        return None
    return x

def analyse(inp, *, cards=False):
    """inp: {outbound:{sent,opened,quality_conversation,link_sent,booked,showed,closed, channel: cold|warm},
             webinar:{page_visitors,registrations,attendees,sales}, ads:{impressions,clicks,spend,leads,purchases,booked_calls,cash_collected,
             target_cpl,target_cpa}}. Any part may be missing. Returns the full deterministic analysis."""
    inp = {k:v for k,v in inp.items() if k not in ("outbound","webinar","ads","economics") or isinstance(v,dict)}
    stages, eligible, skipped = [], [], []
    for key, label, num, den, funnel, spec, info in STAGES:
        f = inp.get(funnel) or {}
        n, d = _num(f, num), _num(f, den)
        if n is None or d is None:
            if key == "ads_booking_rate": continue
            if f: skipped.append({"key": key, "funnel": funnel, "missing": [k for k, v in ((num, n), (den, d)) if v is None], "rate": UNKNOWN})
            continue
        if n > d:
            skipped.append({"key": key, "funnel": funnel, "missing": [], "rate": UNKNOWN, "invalid": True})
            continue
        channel = "warm" if f.get("channel") == "warm" else "cold"
        rate = (n / d) if d > 0 else None
        b = _bench(spec, channel)
        row = {"key": key, "funnel": funnel, "label": label, "numerator": n, "denominator": d, "rate_pct": _pct(rate), "channel": channel if funnel == "outbound" else None}
        # Keep exact workings for the analytics/chat callers. Round once for the cards.
        if cards:
            row["display_pct"] = row["rate_pct"] = display_rate(n, d, 100 * b["min"] if b else None)
        else:
            row["display_pct"] = round(100 * rate, 4) if rate is not None else None
        if not b:
            row.update(benchmark=NO_BENCH, status="no_benchmark")
            if info: row.update(note=info["note"], see=info["see"])
            elif spec and channel == "cold": row["note"] = "The benchmark covers warm introductions only."
        else:
            row.update(benchmark={"min_pct": _pct(b["min"]), "good_pct": _pct(b.get("good")), "context": b["context"], "cite": b["cite"]})
            if rate is None: row["status"] = "no_data"
            elif d < MIN_SAMPLE: row["status"] = "too_few_to_judge"
            elif rate < b["min"] and key == "ctr" and _profitable(f):
                row.update(status="below_but_profitable", note=PROFITABLE_NOTE,
                           see=[cite("sops/if_this_then_that.txt", 49, "if you’re ads are profitable and still below sub 2% CTR, there is no need to change the creatives", "If This Then That SOP", "library")])
            elif rate < b["min"]:
                row["status"] = "below"; row["uplift_factor"] = round(b["min"] / rate, 2) if rate > 0 else None
                eligible.append(row)
            elif b.get("good") and rate >= b["good"]: row["status"] = "good"
            else: row["status"] = "ok"
        stages.append(row)
    currency = str(inp.get("currency") or (inp.get("ads") or {}).get("currency") or "USD").upper()
    from . import workers
    symbol = workers.SYMBOL.get(currency, currency if currency in workers.SYMBOL.values() else "$")
    ads, ads_unknown = _ads(inp.get("ads") or {}, inp.get("economics"), symbol)
    order = {r["key"]: i for i, r in enumerate(stages)}
    # one bottleneck: furthest below its minimum; tie -> the stage closer to the money (later in the funnel)
    bn = max(eligible, key=lambda r: (r["uplift_factor"] is None, r["uplift_factor"] or 0, order[r["key"]])) if eligible else None
    if bn:
        low, high = interval(bn["numerator"], bn["denominator"])
        bn["range_pct"] = [round(low, 1), round(high, 1)]
        bn["tentative"] = high >= bn["benchmark"]["min_pct"]
        o = inp.get(bn["funnel"]) or {}
        closed = _num(o, "closed" if bn["funnel"] == "outbound" else "sales")
        if closed is not None and closed > 0 and bn["uplift_factor"] is not None:
            bn["if_fixed"] = {"extra_closes_at_benchmark_min": round(closed * (bn["uplift_factor"] - 1), 1),
                              "assumes": "every other stage keeps its current rate (straight-line maths, not a forecast)"}
    unknowns = {"stages": skipped, "ads": ads_unknown}
    return {"currency": symbol, "basis": BASIS, "stages": stages, "ads": ads, "bottleneck": bn, "others_below": [r["key"] for r in eligible if r is not bn],
            "unknowns": unknowns, "confidence": _confidence(inp, stages, unknowns, ads),
            "method": {"rule": "one bottleneck at a time: the benchmarked stage furthest below its minimum, with at least "
                       f"{MIN_SAMPLE} events (house minimum)", "cite": [C["choke"]], "basis": BASIS,
                       "label": "rules from cited lines, not live AI judgment"}}

def _confidence(inp, stages, unknowns, ads):
    """How far the data supports the diagnosis. Starts at 1.0 and falls with every missing or unjudgeable input; deterministic.
    Levels: high >= 0.8, medium >= 0.5, low below. 'none' when nothing could be computed at all."""
    score, reasons = 1.0, []
    if not stages and not ads:
        return {"level": "none", "score": 0.0, "reasons": ["no funnel or ad numbers could be computed from the input"], "basis": BASIS}
    for row in stages:
        if row["status"] == "no_data": score -= 0.15; reasons.append(f"{row['key']}: denominator is zero, rate unknown")
        elif row["status"] == "too_few_to_judge": score -= 0.10; reasons.append(f"{row['key']}: fewer than {MIN_SAMPLE} events, too few to judge")
    for sk in unknowns["stages"]:
        score -= 0.05; reasons.append(f"{sk['funnel']}.{sk['key']}: {', '.join(sk['missing'])} not given")
    for k, why in unknowns["ads"].items():
        score -= 0.05; reasons.append(f"ads.{k}: {why}")
    r = ads.get("cash_per_call_ratio")
    if r and r.get("recommendation") == "prerequisites_unknown":
        score -= 0.10; reasons.append("scale prerequisites (cash, settlement, capacity, margin) unknown")
    score = round(max(0.0, min(1.0, score)), 2)
    unknown_stage = bool(unknowns["stages"]) or any(row["status"] in ("no_data", "too_few_to_judge") for row in stages)
    if unknown_stage and score >= 0.8:   # P9 #11: confidence can't be high while any stage is unknown
        score = 0.79; reasons.append("capped at medium: at least one stage is unknown")
    level = "high" if score >= 0.8 else "medium" if score >= 0.5 else "low"
    return {"level": level, "score": score, "reasons": reasons, "basis": BASIS}

def _profitable(a):
    cash, spend = _num(a, "cash_collected"), _num(a, "spend")
    return bool(cash and spend and cash > spend)

def _ads(a, econ=None, symbol="$"):
    """Ad cost rows (numeric values only; the UI renders them) plus a dict of metrics that could NOT be computed and why.
    A missing metric is reported as unknown; no default CPL/CPA benchmark is ever filled in."""
    out, unknown = {}, {}
    if not a: return out, unknown
    spend = _num(a, "spend")
    for key, num, tgt, label in (("cpl", "leads", "target_cpl", "Cost per lead"), ("cpa", "purchases", "target_cpa", "Cost per acquisition"),
                                 ("cost_per_call", "booked_calls", None, "Cost per booked call")):
        n = _num(a, num)
        if spend is None or not n:
            if spend is None: unknown[key] = f"{UNKNOWN}: spend not given"
            elif n is None: unknown[key] = f"{UNKNOWN}: {num} not given"
            else: unknown[key] = f"{UNKNOWN}: {num} is zero (no denominator)"
            continue
        v = _MN.num(_MN.qd(_MN.div(spend, n), 2)); row = {"label": label, "value": v, "benchmark": NO_BENCH,
              "note": "No fixed target. Compare with your historical average cost per result.", "see": [C["cpr_hist"], C["no_static"]]}
        t = _num(a, tgt) if tgt else None
        if t: row.update(your_target=t, vs_target="above target" if v > t else "at or below target", target_note="your own target, not a programme benchmark")
        out[key] = row
    cash, calls = _num(a, "cash_collected"), _num(a, "booked_calls")
    if cash and calls and spend:
        # (collected cash per booked call) / (ad cost per booked call): dimension-checked, so the inverted source wording
        # ("calls per cash") cannot slip in; money / call over money / call is dimensionless.
        ratio = _MN.num(_MN.qd(_MN.ratio_check(_MN.Qty.of(cash, money=1) / _MN.Qty.of(calls, call=1),
                                                 _MN.Qty.of(spend, money=1) / _MN.Qty.of(calls, call=1)), 2))
        out["cash_per_call_ratio"] = _ratio_row(a, econ, ratio, symbol)
    else:
        missing = [k for k, v in (("cash_collected", cash), ("booked_calls", calls), ("spend", spend)) if not v]
        unknown["cash_per_call_ratio"] = f"{UNKNOWN}: {', '.join(missing)} missing or zero"
    return out, unknown

def _ratio_row(a, econ, ratio, symbol="$"):
    """The SOP's collected-per-call / cost-per-call trigger. The band is the SOP's; the recommendation needs the Package 54
    prerequisites (cash, settlement, capacity, margin). Without them the row says so and never recommends 'scale'."""
    from . import cohort_economics as CE
    band = "scale" if ratio >= 3 else "optimise while scaling (if still profitable)"
    row = {"label": f"Collected {symbol} per booked call ÷ cost per booked call", "value": ratio, "sop_band": band,
           "cite": [C["cash_per_call"]] if ratio >= 3 else [C["under3x"]], "basis": BASIS}
    model = CE.from_ads_input(a, econ)
    if model is None:
        row.update(recommendation="prerequisites_unknown",
                   reading=f"Benchmark band: {band}. Cash, settlement, team capacity and net margin are unknown, so this is not a scale "
                           "recommendation; give cash on hand, cash cycle, fixed opex, COGS/fees/refunds and team capacity first",
                   scale_readiness={"decision": "prerequisites_unknown", "unknown": ["cash", "settlement", "capacity", "margin"], "mode": UNKNOWN, "basis": BASIS})
        return row
    sr = CE.scale_readiness(model, ratio=ratio)
    row.update(recommendation=sr["decision"], scale_readiness=sr,
               reading=f"Benchmark band: {band}. Prerequisites: {sr['decision'].replace('_', ' ')}"
                       + (f" (unknown: {', '.join(sr['unknown'])})" if sr["unknown"] else "")
                       + (f" (unmet: {', '.join(sr['unmet'])})" if sr["unmet"] else "") + f"; mode: {sr['mode']}")
    return row

# Rules-only fixes (zero AI): short paraphrases of the cited SOP lines. Queries feed live retrieval from the owner corpus.
FIXES = {
 "ads_booking_rate": {"text": "Check response times and the booking form. Measure booked calls per lead after each change.", "cite": [], "q": ["lead follow-up"]},
 "show_rate": {"text": "Audit the pre-call automation: turn generic reminders into emails that resell why to show up (with testimonials), add text reminders "
               "(collect phone numbers in the scheduler), send a personal video text from the closer right after the booking, run a small "
               "retargeting campaign to booked callers, and add a confirmation page with a video on what to expect. Combined, this generally keeps no-shows below 20%. "
               "For leads who go quiet: a meme, a personal selfie video and a PDF of proof, and look the lead up on Instagram.",
               "cite": [cite("sops/if_this_then_that.txt", 103, "The best actions for decreasing no show rates start by auditing the marketing automation", "If This Then That SOP", "library"),
                        cite("sops/if_this_then_that.txt", 118, "All of this in combination generally keeps the no shows below 20%", "If This Then That SOP", "library"),
                        cite("sops/show_rate_sales_guide.txt", 114, "the response rate on initial new inbound leads went from 37% to 53%", "Show Rate & Connection Rate guide (signed)", "signed")],
               "q": ["increase show rate no shows booked calls reminders", "show up sequence selfie video text reminder confirmation page", "hammer them before the sales call"]},
 "close_rate": {"text": "Check the call itself before the traffic: discovery on current situation, goal and gap, money maths with the prospect, objections handled "
                "without pressure, and a committed next step. Frame leads before the call (confirmation page, pre-call content) so the call isn't spent answering basic questions.",
                "cite": [C["close"]], "q": ["close rate sales call objections discovery", "how to conduct a closing call", "frame leads before the sales call content"]},
 "reply_rate": {"text": "Lead with value, not a pitch: something specific to their business (their page, their ads), then permission, then a micro-yes before any link. "
                "Use a real mutual for warm intros.", "cite": [C["warm_reply"], cite("sops/show_rate_sales_guide.txt", 436, "I’ll send the link to my calendar then, ok?", "Show Rate & Connection Rate guide (signed)", "signed")],
                "q": ["DM opener value first reply rate", "warm outreach mutual intro reply", "messaging mastery conversation starters"]},
 "book_rate": {"text": "Earn the call with value before the ask: one specific idea for their business (a short personal video works), then confirm with a micro-yes "
               "before sending the calendar link.", "cite": [C["warm_book"], cite("sops/show_rate_sales_guide.txt", 436, "I’ll send the link to my calendar then, ok?", "Show Rate & Connection Rate guide (signed)", "signed")],
               "q": ["book the call after value micro yes calendar link", "cold video pitch book a call", "loom video pitch call booked"]},
 "optin_rate": {"text": "Fix the registration page message first: say who it is for and the outcome they want, put authority and real social proof high on the page, "
                "and keep the form simple and mobile-friendly.", "cite": [C["optin"]],
                "q": ["registration page opt in rate headline", "webinar registration page social proof simple form"]},
 "webinar_close_rate": {"text": "Work on the pitch and the offer: a belief-shifting presentation, the right offer with a reason to act now, and high-ticket buyers sent to a booked call.",
                        "cite": [C["webinar_close"]], "q": ["webinar pitch conversion offer", "webinar breakdown close rate", "webinar sales call booked high ticket"]},
 "ctr": {"text": "Rotate in new creatives every 72 hours until CTR is above 2% (new headlines, body copy, images or video). If the ads are profitable below 2%, "
         "don't touch them; duplicate and test instead. Never turn off something profitable.",
         "cite": [C["ctr"], cite("sops/if_this_then_that.txt", 47, "rotate in new creatives on an every 72 hour basis until the CTR is higher than 2%", "If This Then That SOP", "library")],
         "q": ["CTR below 2% new creatives", "ad fatigue creative rotation 72 hours"]},
}

def prescribe(bn, k=5):
    """Rules-only fix + live owner-corpus passages. No AI call: the AI prescription slot is reported inactive."""
    if not bn: return None
    fx = FIXES.get(bn["key"], {"text": "No rules-only fix written for this stage yet; see the retrieved passages.", "cite": [], "q": [bn["label"]]})
    from . import tools
    try:
        res = [r for r in tools.search(fx["q"], k=k * 3) if getattr(r["chunk"], "licence_status", "owner") == "owner"][:k]
        ev = tools.evidence_from(res, prefix="E", query=fx["q"])
    except Exception as e:   # index not ready: the rules-only text still stands
        ev = []; fx = {**fx, "retrieval_error": type(e).__name__}
    return {"basis": BASIS, "rules_only_fix": fx["text"], "fix_cite": fx["cite"], "evidence": ev,
            "ai_prescription": {"status": "inactive", "reason": "No budget approved. The recommendation above used no credits."}}

@_mm.applies(kind='bottleneck', text=0)
def diagnose(inp, retrieve=True):
    a = analyse(inp, cards=True)
    a["prescription"] = prescribe(a["bottleneck"]) if retrieve else None
    a["demo"] = bool(inp.get("demo"))
    a["method_view"] = method_view(a.get("bottleneck"))
    a["basis"] = BASIS   # no model ran anywhere in this call: rules, not live AI judgment
    return a

_DIAG_FW = {"show_rate": "show_rate", "close_rate": "closing_call", "reply_rate": "personal_outreach", "book_rate": "personal_outreach",
            "link_rate": "personal_outreach", "optin_rate": "icp_messaging", "webinar_show_rate": "webinar", "webinar_close_rate": "webinar", "ctr": "icp_messaging"}
def method_view(bn):
    """t223u: the method layer's framework for the picked bottleneck: what to do first, in order, and what to track (no AI)."""
    try:
        from . import mbang_method
        fw = mbang_method.get(_DIAG_FW.get((bn or {}).get("key"), "bottleneck"))
        buyer = mbang_method.audience() == "buyer"
        v = {"framework": fw["neutral"] if buyer else fw["name"], "first_move": fw["first_move"], "steps": fw["sequence"][:6],
             "rules": fw["decision_rules"][:4], "track": fw["metrics"][:3],
             "decision_order": [x.get("short") or x["rule"] for x in mbang_method.load()["decision_order"]]}
        if not buyer: v["cites"] = [{k: c[k] for k in ("file", "line", "title")} for c in fw["cites"] if c["kind"] == "lesson"][:3]
        else: v = {k: ([mbang_method._neutral(x) for x in val] if isinstance(val, list) else mbang_method._neutral(val)) for k, val in v.items()}
        return v
    except Exception:
        return None

DEMO_INPUT = {"demo": True, "label": "DEMO numbers (fictional), not a real student or client",
              "outbound": {"channel": "cold", "sent": 400, "opened": 260, "quality_conversation": 52, "link_sent": 30, "booked": 24, "showed": 12, "closed": 3},
              "webinar": {"page_visitors": 1200, "registrations": 420, "attendees": 95, "sales": 4},
              "ads": {"impressions": 180000, "clicks": 3100, "spend": 6000, "leads": 420, "booked_calls": 24, "purchases": 3, "cash_collected": 18000}}
