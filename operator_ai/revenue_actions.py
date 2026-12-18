"""Revenue decisions for explicitly targeted Meta jobs. No provider writes here."""

import math
import re
from decimal import Decimal

from . import playbook

# These can be overlapping aggregates of the same events. Keep count and value
# on a single reporting basis. Never add the pixel subset to the total.
PURCHASES = ("purchase", "omni_purchase", "offsite_conversion.fb_pixel_purchase")


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return x if math.isfinite(x) and 0 <= x < 1e15 else None


def purchase_data(row):
    def one(rows, name):
        found = [a.get("value") for a in rows if a.get("action_type") == name]
        return _number(found[0]) if len(found) == 1 else None

    actions = row.get("actions") or []
    amounts = row.get("action_values") or []
    name = next(
        (k for k in PURCHASES if any(a.get("action_type") == k for a in actions)), None
    )
    count = one(actions, name) if name else None
    value = one(amounts, name) if name else None
    valid = (
        count is not None
        and count.is_integer()
        and value is not None
        and (count > 0 or value == 0)
        and _number(row.get("spend")) is not None
    )
    return {
        "purchases": int(count or 0),
        "revenue": round(value or 0, 2),
        "purchase_basis": name if valid else None,
    }


_RATE = r"(?<![\w.,$£€-])(\d{1,4}(?:\.\d{1,3})?)\s*[x×](?!\w)"
_ROAS = r"(?:roas|return on ad spend)"
_TARGET = re.compile(
    rf"\b(?:target(?:ing)?(?: of)?|aim for|maintain|at least|minimum|goal of|want|reach|hit)\s+(?:a\s+)?{_RATE}\s*{_ROAS}\b"
    rf"|\b{_ROAS}\s+(?:target|goal|of|at least|above|minimum)\s*(?:of|is|=|:)?\s*{_RATE}"
    rf"|\btarget\s+{_ROAS}\s*(?:of|is|=|:)?\s*{_RATE}",
    re.I,
)


def target(text):
    values = {float(x) for m in _TARGET.finditer(text) for x in m.groups() if x}
    return next(iter(values)) if len(values) == 1 and min(values) > 0 else None


def validate(goal, caps):
    if "target_roas" not in goal:
        return
    if not _number(goal["target_roas"]) or "target_cpr" in goal:
        raise ValueError("Use one positive ROAS target per job.")
    for key in ("daily_budget_cap", "monthly_spend_cap", "max_step_pct"):
        if key in caps and not _number(caps[key]):
            raise ValueError("Use a positive spend limit.")
    goal["target_roas"] = float(goal["target_roas"])


def evidence(rows, dates, currency, target):
    """Require the exact dates from this read. Missing/restated days never
    inherit the totals of a past run. No division of revenue by lead counts."""
    window = playbook.rule("ads.refresh")["of_days"]
    if len(dates) != window or sorted(r["date"] for r in rows) != dates:
        return None
    basis = {r.get("purchase_basis") for r in rows}
    if len(basis) != 1 or not basis.issubset(PURCHASES):
        return None
    if not currency or any(
        r.get("currency") != currency
        or not _number(r.get("spend"))
        or _number(r.get("revenue")) is None
        for r in rows
    ):
        return None
    spend = sum(Decimal(str(r["spend"])) for r in rows)
    revenue = sum(Decimal(str(r["revenue"])) for r in rows)
    threshold = Decimal(str(target))
    good = sum(
        Decimal(str(r["revenue"])) >= threshold * Decimal(str(r["spend"])) for r in rows
    )
    purchases = sum(r["purchases"] for r in rows)
    verdict = "hold"
    if purchases >= window:
        if (
            good >= playbook.rule("ads.keep")["good_days"]
            and revenue > spend * threshold
        ):
            verdict = "scale"
        elif (
            window - good >= playbook.rule("ads.refresh")["bad_days"]
            and revenue < spend * threshold
        ):
            verdict = "refresh"
    return {
        "revenue": float(revenue),
        "spend": float(spend),
        "purchases": purchases,
        "roas": round(float(revenue / spend), 4),
        "target_roas": target,
        "currency": currency,
        "since": dates[0],
        "until": dates[-1],
        "days_on_target": good,
        "days": window,
        "basis": next(iter(basis)),
        "verdict": verdict,
    }


def increase(active, variant, caps, step, currency, goal):
    """Propose a single increase. Include every other active budget in full.
    A campaign budget is shared and cannot be edited through an ad set."""
    daily = _number(caps.get("daily_budget_cap"))
    monthly = _number(caps.get("monthly_spend_cap"))
    if not daily or not currency or goal.get("currency") != currency:
        return None
    if any(v.get("shared_budget") or not _number(v.get("budget")) for v in active):
        return None
    pct = min(step, float(caps.get("max_step_pct", step)))
    if pct < playbook.rule("ads.scale")["step_range"][0]:
        return None
    before = float(variant["budget"])
    after = round(before * (1 + pct / 100), 2)
    total = round(
        sum(float(v["budget"]) for v in active if v["id"] != variant["id"]) + after, 2
    )
    if after <= before or total > daily or (monthly and 31 * total > monthly):
        return None
    return {
        "budget": before,
        "new_budget": after,
        "step_pct": pct,
        "daily_cap": daily,
        "total_after": total,
    }


def _plan(j, data, step):
    from . import operator_brain as brain

    active = [v for v in data["variants"] if str(v.get("status")).upper() == "ACTIVE"]
    if not active:
        return [], "There are no active Meta ad sets to measure."
    target = j["goal"]["target_roas"]
    readings = []
    for v in active:
        rows = data["observations"].get(v["id"], [])
        if any(
            v.get("budget") and brain.is_spike(r["spend"], v["budget"]) for r in rows
        ):
            return (
                [],
                "Meta reported a spend spike. Review the daily budgets before scaling.",
            )
        facts = evidence(rows, data["dates"], data["currency"], target)
        if facts:
            readings.append((v, facts))
    readings.sort(key=lambda pair: pair[1]["roas"], reverse=True)
    if not readings:
        return [], (
            "I need three complete days of matching Meta spend, purchase counts and purchase values "
            "in the account currency. Check purchase tracking and value reporting. I'll check again tomorrow."
        )
    if len(active) == len(readings) and readings[0][1]["verdict"] == "scale":
        v, facts = readings[0]
        proposal = increase(active, v, j["caps"], step, data["currency"], j["goal"])
        if proposal:
            facts.update(proposal)
    return readings, ""


def _summary(brain, j, variant, facts):
    return (
        f"{variant['name']} · {facts['since']} to {facts['until']}. "
        f"Meta attributed {brain._money(j,facts['revenue'])} from {facts['purchases']} purchases "
        f"on {brain._money(j,facts['spend'])} spend. Return was {facts['roas']:.2f}× against "
        f"your {facts['target_roas']:g}× target, met on {facts['days_on_target']} of {facts['days']} days. "
    )


def run(j, c, data, day, now):
    """One review per completed window. At most one draft and one proposal."""
    from . import autonomy, db, operator_brain as brain

    def note(text, vid="", facts=None):
        return brain._decide(
            j,
            day,
            now,
            stage="purchase return",
            variant=vid,
            rule=None,
            action="diagnose" if facts else "wait",
            params={},
            shown=facts or {},
            entry=text,
            status="applied",
        )

    if autonomy.paused():
        return []
    if c.mode != "live" or not data.get("verified_account"):
        return [
            note(
                "Connect a live Meta account with its currency and time zone to measure purchase return. No budget changed."
            )
        ]
    db.x("""CREATE TABLE IF NOT EXISTS brain_return_checks(
          job_id INTEGER, through_day TEXT, PRIMARY KEY(job_id,through_day))""")
    if not db.xn(
        """INSERT OR IGNORE INTO brain_return_checks(job_id,through_day)
                 SELECT id, ? FROM brain_jobs WHERE id=? AND status='running'""",
        (data["dates"][-1], j["id"]),
    ):
        return []
    # A card from an earlier window cannot pass the delivery recheck. Retire it
    # before presenting the next recommendation so it cannot block future runs.
    for old in db.q(
        """SELECT id,queue_id,shown FROM brain_decisions WHERE job_id=? AND stage='purchase return'
                       AND action='set_budget' AND status='queued' AND approval='queued'""",
        (j["id"],),
    ):
        if brain._j(old["shown"], {}).get("until", "") < data["dates"][-1]:
            if db.xn(
                """UPDATE queue SET status='rejected',decided=?,decided_by='system',note='Measurement window expired'
                        WHERE id=? AND status IN ('pending','blocked_guardrail')""",
                (now, old["queue_id"]),
            ):
                db.x(
                    "UPDATE brain_decisions SET status='expired',approval='expired' WHERE id=?",
                    (old["id"],),
                )
    readings, why = _plan(j, data, brain.scale_step())
    if why:
        return [note(why)]
    out = []
    winner, best = readings[0]
    low, worst = readings[-1]
    if best["verdict"] == "scale":
        brain._mem(j, "roas_creative", winner["name"], "won", "Meta ROAS", best["roas"])
    pending = db.q(
        """SELECT 1 FROM brain_decisions d JOIN brain_jobs j ON j.id=d.job_id
                      WHERE d.action IN ('set_budget','pause') AND d.status='queued'
                      AND j.domain='ads' AND j.status!='stopped' AND json_extract(j.source,'$.account')=? LIMIT 1""",
        (j["source"]["account"],),
        one=True,
    )
    last_change = brain._since_last(j["id"], winner["id"])
    if (
        "new_budget" in best
        and not pending
        and (last_change < 0 or day - last_change >= best["days"])
    ):
        if autonomy.paused() or brain.job(j["id"])["status"] != "running":
            return []
        text = _summary(brain, j, winner, best)
        text += (
            f"Raise its daily budget from {brain._money(j,best['budget'])} to {brain._money(j,best['new_budget'])}? "
            f"Active daily budgets would total {brain._money(j,best['total_after'])} within your "
            f"{brain._money(j,best['daily_cap'])} limit. Waiting for your approval."
        )
        out.append(
            brain._act(
                j,
                c,
                day,
                now,
                stage="purchase return",
                v=winner,
                rule="ads.scale",
                op="set_budget",
                params={"budget": best["new_budget"]},
                shown=best,
                risk="spend",
                entry_done="",
                entry_queued=text,
            )
        )
    else:
        reason = "Budget held. I'll measure again tomorrow."
        if pending:
            reason = "An ad decision still needs review. I haven't queued another budget change."
        elif best["verdict"] == "scale" and "new_budget" not in best:
            reason = (
                "Budget held. Scaling requires complete reporting, separate ad set budgets and "
                "room within a daily cap in the account currency."
            )
        out.append(note(_summary(brain, j, winner, best) + reason, winner["id"], best))
    if (
        worst["verdict"] == "refresh"
        and not autonomy.paused()
        and brain.job(j["id"])["status"] == "running"
    ):
        last = db.q(
            "SELECT MAX(day) AS d FROM brain_decisions WHERE job_id=? AND variant=? AND action='draft' AND status='applied'",
            (j["id"], low["id"]),
            one=True,
        )["d"]
        if last is None or day - last >= worst["days"]:
            memory = brain.best_memory(
                j["member"], "ads", brain._memory_kind(j, "roas_creative")
            )
            seed = (
                winner["name"]
                if best["verdict"] == "scale"
                else (memory or {}).get("value")
            )
            if seed == low["name"]:
                seed = None
            out.append(
                brain._decide(
                    j,
                    day,
                    now,
                    stage="purchase return",
                    variant=low["id"],
                    rule="ads.refresh",
                    action="draft",
                    params={"kind": "creative", "from": seed},
                    shown=worst,
                    entry=_summary(brain, j, low, worst)
                    + "I'm drafting a new creative to test against the current ad.",
                    status="applied",
                )
            )
    return out


def revalidate(j, c, decision, now):
    """A queued increase expires when its figures, account or limits change."""
    from . import autonomy, operator_brain as brain

    def allowed():
        return brain.job(j["id"])["status"] == "running" and not autonomy.paused()

    if not allowed() or c.mode != "live" or not 0 <= now - decision["ts"] < brain.DAY:
        return False
    data = c.read(brain._day(j, now), at=now)
    if data["warnings"] or not data.get("verified_account"):
        return False
    readings, _ = _plan(j, data, brain.scale_step())
    if not readings:
        return False
    v, facts = readings[0]
    return (
        v["id"] == decision["variant"]
        and "new_budget" in facts
        and facts == brain._j(decision["shown"], {})
        and facts["new_budget"] == decision["params"]["budget"]
        and allowed()
    )
