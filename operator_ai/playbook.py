"""addendum c87a9f85 OB-2 / OB-6: the operator brain's playbook store. The decision rules the training actually teaches, as data.

Every rule carries its source (lesson transcript or SOP file, line, and an anchor phrase that must appear on that line; tests check it
against the knowledge store), so a threshold can't drift away from the lesson it came from. Parts the training doesn't give a number
for (a minimum sample, a zero-result day) are marked judgement=True: the brain labels those steps "judgement, not from a lesson" and
uses the most conservative option. No benchmark here comes from anywhere but the lines cited.

Member-facing text uses `title` only: a neutral lesson title (no people, platforms, course names or module numbers)."""
from __future__ import annotations

from pathlib import Path

# Where each cited file lives under the knowledge store's read view (config.TRANSCRIPTS_DIR / config.SOPS_DIR).
LESSON, SOP = "lesson", "sop"

SOURCES = {
    "ads_not_working": {"kind": LESSON, "file": "4efllssh61.txt", "title": "When ads or funnels stop working"},
    "ad_troubleshooting": {"kind": SOP, "file": "if_this_then_that.txt", "title": "Ad and funnel troubleshooting guide"},
    "webinar_guide": {"kind": SOP, "file": "mastering_webinars.txt", "title": "Webinar guide"},
    "setter_outreach": {"kind": LESSON, "file": "c6ylwiroxn.txt", "title": "Outreach and reply rates"},
    "reverse_engineer": {"kind": LESSON, "file": "9kz5hou4m6.txt", "title": "Reverse-engineering your numbers"},
}

JUDGEMENT = "judgement, not from a lesson"


def _src(key, line, anchor):
    s = SOURCES[key]
    return {"key": key, "kind": s["kind"], "file": s["file"], "line": line, "anchor": anchor, "title": s["title"]}


# Each rule: id, domain, what it decides, the numbers it uses, the action, and where the training says so.
RULES = [
    # ---------------------------------------------------------------- ads
    {"id": "ads.window", "domain": "ads", "kind": "window", "window_days": 3,
     "says": "Look at the numbers every 72 hours.", "source": _src("ads_not_working", 186, "72 hour rule")},
    {"id": "ads.keep", "domain": "ads", "kind": "keep", "good_days": 2, "of_days": 3,
     "says": "Two good days and one bad day in the window: keep it running, no refresh needed.",
     "source": _src("ads_not_working", 189, "two good days and one bad day")},
    {"id": "ads.refresh", "domain": "ads", "kind": "kill", "bad_days": 2, "of_days": 3,
     "says": "Two bad days and one good day in the window: switch things up. In a test, the losing version is turned off and its budget moves to the winner.",
     "source": _src("ads_not_working", 192, "two bad days and one good day")},
    {"id": "ads.scale", "domain": "ads", "kind": "scale", "step_pct": 20, "step_range": [10, 30],
     "says": "Scale a winner by raising its budget 10 to 30% at a time; more than that makes cost per result jump.",
     "source": _src("ads_not_working", 313, "increase the budget by 10 to 30%")},
    {"id": "ads.scale_cap", "domain": "ads", "kind": "guard", "max_step_pct": 30,
     "says": "A budget raised more than 10-30% in a day can push cost per result up sharply.",
     "source": _src("ad_troubleshooting", 94, "10-30%")},
    {"id": "ads.cpa_high", "domain": "ads", "kind": "fix", "cut_pct": 20,
     "says": "Cost per result too high with nothing to move the budget to: drop the daily budget 20% until it comes down, then scale back up.",
     "source": _src("ad_troubleshooting", 81, "dropping the daily budget 20%")},
    {"id": "ads.ctr_good", "domain": "ads", "kind": "benchmark", "metric": "ctr", "min": 2.0,
     "says": "Good click-through is above 2%.", "source": _src("ad_troubleshooting", 31, "Good CTR is above 2%")},
    {"id": "ads.ctr_low", "domain": "ads", "kind": "fix", "metric": "ctr", "below": 2.0,
     "says": "Below 2% click-through: rotate in new creative every 72 hours until it's above 2%.",
     "source": _src("ad_troubleshooting", 47, "every 72 hour basis")},
    {"id": "ads.profitable_low_ctr", "domain": "ads", "kind": "guard",
     "says": "Profitable but under 2% click-through: don't change that campaign; test new creative in a duplicate.",
     "source": _src("ad_troubleshooting", 49, "no need to change the creatives")},
    {"id": "ads.zero_result_day", "domain": "ads", "kind": "sample", "judgement": True,
     "says": "A day with no results only counts as bad once it has spent at least your target cost per result; less than that is too little data to judge.",
     "source": None},
    # ---------------------------------------------------------------- funnel / webinar registration page
    {"id": "funnel.optin", "domain": "funnel", "kind": "fix", "metric": "optin_rate", "below": 30.0,
     "says": "Registration and opt-in pages should convert 30-50% on average; below that the page's message isn't landing.",
     "source": _src("webinar_guide", 66, "30-50% opt in")},
    {"id": "funnel.min_visits", "domain": "funnel", "kind": "sample", "judgement": True, "min_visits": 100,
     "says": "Wait for at least 100 visits on a page version before judging its opt-in rate.", "source": None},
    {"id": "funnel.no_show", "domain": "funnel", "kind": "fix", "metric": "no_show_rate", "above": 35.0, "ok": 30.0, "good": 20.0,
     "says": "No-shows at 20% or less are good, 30% is ok, above 35% is unacceptable: tighten the show-up sequence.",
     "source": _src("ad_troubleshooting", 102, "35% is unacceptable")},
    {"id": "webinar.optin", "domain": "webinar", "kind": "fix", "metric": "optin_rate", "below": 30.0,
     "says": "Webinar registration pages should convert 30-50%; below that, rework the page's promise.",
     "source": _src("webinar_guide", 66, "30-50% opt in")},
    {"id": "webinar.min_regs", "domain": "webinar", "kind": "sample", "judgement": True, "min_visits": 100, "min_regs": 20,
     "says": "Wait for at least 100 page visits and 20 registrations on a title before comparing titles.", "source": None},
    # ---------------------------------------------------------------- outreach
    {"id": "outreach.reply", "domain": "outreach", "kind": "fix", "metric": "reply_rate", "below": 7.0, "per": 100,
     "says": "Expect about seven replies for every 100 messages; fewer than that means the opener needs changing.",
     "source": _src("setter_outreach", 375, "every 100 DMs")},
    {"id": "outreach.min_sent", "domain": "outreach", "kind": "sample", "min_sent": 100,
     "says": "Judge an opener per 100 messages sent.", "source": _src("setter_outreach", 375, "every 100 DMs")},
    {"id": "outreach.scale", "domain": "outreach", "kind": "scale", "judgement": True, "step_pct": 20,
     "says": "An opener at or above the reply rate gets 20% more messages drafted next round (each one still waits for approval).",
     "source": None},
    # ---------------------------------------------------------------- organic content (no taught number: judged against the member's own posts)
    {"id": "organic.winner", "domain": "organic", "kind": "scale", "judgement": True, "vs_median": 2.0,
     "says": "A post with at least twice your median views is a winner: make more posts on that angle.", "source": None},
    {"id": "organic.loser", "domain": "organic", "kind": "kill", "judgement": True, "vs_median": 0.5, "min_posts": 3,
     "says": "An angle under half your median views after 3 posts is dropped.", "source": None},
    # ---------------------------------------------------------------- sales calls (planning number, the conservative one taught)
    {"id": "sales.close_plan", "domain": "sales", "kind": "benchmark", "metric": "close_rate", "min": 15.0,
     "says": "Plan on a 15% close rate, not the higher number people quote.", "source": _src("reverse_engineer", 179, "15% close rate")},
]

BY_ID = {r["id"]: r for r in RULES}


def rule(rid): return BY_ID[rid]


def rules_for(domain): return [r for r in RULES if r["domain"] == domain]


def is_judgement(r): return bool(r.get("judgement")) or not r.get("source")


def cite(r):
    """What the member sees for this rule: the neutral lesson title, or the judgement label."""
    return JUDGEMENT if is_judgement(r) else r["source"]["title"]


def trail(r):
    """What the internal evidence trail stores: rule id + lesson file/line, or the judgement label."""
    if is_judgement(r): return {"rule": r["id"], "judgement": True, "label": JUDGEMENT}
    s = r["source"]
    return {"rule": r["id"], "judgement": False, "kind": s["kind"], "lesson": s["file"].rsplit(".", 1)[0], "line": s["line"], "title": s["title"]}


def _root(kind):
    from . import config
    return Path(config.TRANSCRIPTS_DIR if kind == LESSON else config.SOPS_DIR)


def verify_sources():
    """[(rule id, problem)] for every cited line that doesn't contain its anchor phrase (empty = every citation is real)."""
    bad = []
    for r in RULES:
        s = r.get("source")
        if not s: continue
        p = _root(s["kind"]) / s["file"]
        try: lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError: bad.append((r["id"], f"missing {s['file']}")); continue
        if not (0 < s["line"] <= len(lines)) or s["anchor"].lower() not in lines[s["line"] - 1].lower():
            bad.append((r["id"], f"{s['file']}:{s['line']} lacks {s['anchor']!r}"))
    return bad
