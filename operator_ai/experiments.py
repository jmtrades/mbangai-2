"""Controlled experiments (Package 57): a typed, member/account-bound experiment plan and a READ-ONLY evaluation contract.

Teaching basis (copywriting_secrets 160-194; tested_advertising_methods 5-11, 36-59): an explicit control, ONE variable changed at a
time, conversions rather than engagement alone, and "exact-looking numbers are not evidence". This module records what an experiment
really is before anything runs, then reads results without ever declaring a winner on thin, broken or observational data.

What it does NOT do: launch, change budgets, pick winners for you or scale anything. `publish_proposal` only returns an approval card
payload marked outgoing=True for an adapter (Meta / TikTok executor) to queue behind the owner's tap. Source templates stay illustrative
hypotheses: no benchmark percentage from the course is adopted as a target here."""
from __future__ import annotations
import hashlib, json, math, time
from statistics import NormalDist

FACTORS = ("hook", "headline", "visual", "body", "cta", "offer", "price", "landing_page", "audience", "subject_line", "title", "creative", "format")
DESIGNS = {
    "provider_split_test": "randomised: the platform's own split test assigns people to arms (provider evidence required)",
    "separate_ad_sets": "observational comparison: separate auction ad sets compete for different people; not a randomised split",
    "sequential": "observational comparison: arms ran at different times; seasonality and audience drift are confounded",
    "holdout": "randomised only if the holdout was assigned at random by a system that recorded it (evidence required)",
}
RANDOMISED = {"provider_split_test", "holdout"}
# Planning assumptions, stated as assumptions: the minimum before any read is more than noise. Not benchmarks, not promises.
DEFAULT_MIN_EVIDENCE = {"min_denominator_per_arm": 200, "min_numerator_per_arm": 10, "min_days": 3, "alpha": 0.05, "srm_z": 3.0,
                        "note": "assumptions for this plan, not benchmarks; raise them for low-volume or high-ticket funnels"}
GUARDRAILS = {"refund_rate": 0.02, "qualification_rate": -0.05, "cost_per_result": 1.25}   # abs worse, abs worse, ratio worse than control

class PlanError(ValueError):
    def __init__(self, errors):
        self.errors = list(errors) if isinstance(errors, (list, tuple)) else [str(errors)]
        super().__init__("; ".join(self.errors))

def _hash(content):
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()[:16]

def _changed(control, variant):
    keys = set(control or {}) | set(variant or {})
    return {k for k in keys if (control or {}).get(k) != (variant or {}).get(k)}

def _num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

# ------------------------------------------------------------------ the plan
def plan(*, tenant, account, member, hypothesis, factor, control, variants, audience, allocation, metric, limits, design="separate_ad_sets",
         provider_evidence=None, multivariate=False, interference=None, min_evidence=None, now=None):
    """A typed experiment record. Raises PlanError listing every problem rather than guessing.

    control/variants: {"name": str, "content": {factor: value, ...}} (the full creative or page content that actually runs, so the hash is real).
    audience: {"cohort": str, "eligible": description, "exclusions": [...], "overlap_with": [...]}; allocation: {arm_name: share} summing to 1.
    metric: {"name", "numerator", "denominator"}; limits: {"max_spend", "currency", "start", "end", "approved", "approved_by"}."""
    errs = []
    for k, v in (("tenant", tenant), ("account", account), ("member", member), ("hypothesis", hypothesis)):
        if not (isinstance(v, str) and v.strip()): errs.append(f"{k} is required")
    if factor not in FACTORS: errs.append(f"factor must be one of {', '.join(FACTORS)} (got {factor!r})")
    if design not in DESIGNS: errs.append(f"design must be one of {', '.join(DESIGNS)}")
    ctrl = control if isinstance(control, dict) and isinstance(control.get("content"), dict) else None
    if not ctrl: errs.append("control needs {'name', 'content': {...}}")
    vs = [v for v in (variants or []) if isinstance(v, dict) and isinstance(v.get("content"), dict)]
    if not vs: errs.append("at least one variant with content is required")
    comparison = "single_factor:" + str(factor)
    arms = []
    if ctrl:
        arms.append({"name": str(ctrl.get("name") or "control"), "role": "control", "hash": _hash(ctrl["content"]), "content": ctrl["content"], "changed": []})
        for v in vs:
            ch = _changed(ctrl["content"], v["content"])
            if not ch: errs.append(f"variant {v.get('name')!r} is identical to the control"); continue
            if ch != {factor}:
                if multivariate: comparison = "multivariate"
                else: errs.append(f"variant {v.get('name')!r} changes {sorted(ch)}, not only {factor!r}: hold the rest fixed or pass multivariate=True to label it honestly")
            arms.append({"name": str(v.get("name") or f"variant{len(arms)}"), "role": "variant", "hash": _hash(v["content"]), "content": v["content"], "changed": sorted(ch)})
    names = [a["name"] for a in arms]
    if len(set(names)) != len(names): errs.append("arm names must be unique")
    alloc = allocation if isinstance(allocation, dict) else {}
    if arms and set(alloc) != set(names): errs.append(f"allocation must name exactly the arms {names}")
    else:
        shares = [_num(x) for x in alloc.values()]
        if any(s is None or s <= 0 for s in shares): errs.append("every allocation share must be a positive number")
        elif abs(sum(shares) - 1.0) > 0.001: errs.append(f"allocation shares must sum to 1 (got {sum(shares):.3f})")
    m = metric if isinstance(metric, dict) else {}
    if not (m.get("name") and m.get("numerator") and m.get("denominator")): errs.append("metric needs name, numerator and denominator")
    elif m.get("numerator") == m.get("denominator"): errs.append("metric numerator and denominator must differ")
    L = limits if isinstance(limits, dict) else {}
    spend = _num(L.get("max_spend")); start, end = _num(L.get("start")), _num(L.get("end"))
    if spend is None or spend <= 0: errs.append("limits.max_spend must be a positive number")
    if not L.get("currency"): errs.append("limits.currency is required")
    if start is None or end is None or end <= start: errs.append("limits.start/end must be timestamps with end after start")
    approved = bool(L.get("approved")) and bool(L.get("approved_by"))
    if L.get("approved") and not L.get("approved_by"): errs.append("limits.approved needs approved_by")
    aud = audience if isinstance(audience, dict) else {}
    if not aud.get("cohort"): errs.append("audience.cohort is required (who is eligible)")
    if design == "provider_split_test" and not (isinstance(provider_evidence, dict) and provider_evidence.get("provider") and provider_evidence.get("experiment_id")):
        errs.append("a provider split test needs provider_evidence {provider, experiment_id}; without it label the design separate_ad_sets")
    if errs: raise PlanError(errs)
    notes = list(interference or [])
    if aud.get("overlap_with"): notes.append(f"audience overlaps with {', '.join(map(str, aud['overlap_with']))}: people may see more than one arm (interference)")
    if design == "separate_ad_sets": notes.append("separate ad sets: the auction, not a coin flip, decides who sees which arm (selection effects)")
    randomised = design in RANDOMISED and bool(provider_evidence)
    me = {**DEFAULT_MIN_EVIDENCE, **(min_evidence or {})}
    t0 = now or time.time()
    core = {"tenant": tenant, "account": account, "member": member, "factor": factor, "arms": [(a["name"], a["hash"]) for a in arms], "metric": m, "start": start, "end": end}
    return {"id": "xp" + _hash(core)[:12], "created": t0, "status": "planned" if approved else "draft_unapproved",
            "tenant": tenant, "account": account, "member": member, "hypothesis": hypothesis.strip(), "factor": factor, "comparison": comparison,
            "design": design, "design_note": DESIGNS[design], "randomised": randomised,
            "causal_label": "randomised experiment" if randomised else "observational comparison",
            "provider_evidence": provider_evidence or None, "arms": arms, "audience": aud, "allocation": {k: float(v) for k, v in alloc.items()},
            "metric": {"name": m["name"], "numerator": m["numerator"], "denominator": m["denominator"]},
            "limits": {"max_spend": spend, "currency": L["currency"], "start": start, "end": end, "approved": approved, "approved_by": L.get("approved_by") if approved else None},
            "interference": notes, "min_evidence": me, "outgoing": False, "cancelled": None}

def cancel(p, by, reason=""):
    """Stop a plan: evaluation of a cancelled plan returns 'cancelled' and no proposal can be made from it."""
    return {**p, "status": "cancelled", "cancelled": {"by": by, "reason": str(reason)[:200], "at": time.time()}}

def is_expired(p, now=None):
    return float((p.get("limits") or {}).get("end") or 0) < (now or time.time())

def summary(p):
    """The short honest line a card shows."""
    L = p.get("limits") or {}
    return {"id": p.get("id"), "status": p.get("status"), "factor": p.get("factor"), "comparison": p.get("comparison"), "causal_label": p.get("causal_label"),
            "arms": len(p.get("arms") or []), "metric": (p.get("metric") or {}).get("name"), "max_spend": L.get("max_spend"), "currency": L.get("currency"),
            "approved": L.get("approved", False), "min_evidence": {k: v for k, v in (p.get("min_evidence") or {}).items() if k != "note"}}

# ------------------------------------------------------------------ read-only evaluation
def _z_crit(alpha):
    return NormalDist().inv_cdf(1 - alpha / 2)

def _two_prop_z(k1, n1, k2, n2):
    p1, p2 = k1 / n1, k2 / n2; pp = (k1 + k2) / (n1 + n2)
    se = math.sqrt(pp * (1 - pp) * (1 / n1 + 1 / n2)) if 0 < pp < 1 else 0.0
    return ((p2 - p1) / se) if se else 0.0

def evaluate(p, observations, now=None):
    """Read observations against the plan and say what they support. Never writes, never launches, never scales.

    observations: {"tenant", "account", "arms": {name: {"numerator", "denominator", "spend", "window": [start, end], "attribution", "tracking_ok",
                   "refunds", "qualified"}}, "peeks": looks so far, "comparisons": optional override}
    Verdicts: rejected | cancelled | inconclusive | observational_comparison | no_detectable_difference | variant_better | control_better."""
    now = now or time.time()
    out = {"verdict": None, "flags": [], "reasons": [], "arms": {}, "winner": None, "scale": False, "read_only": True, "outgoing": False,
           "causal_label": p.get("causal_label"), "recommendation": None}
    def done(verdict, *reasons):
        out["verdict"] = verdict; out["reasons"] += [r for r in reasons if r]
        if out["recommendation"] is None:
            out["recommendation"] = {"rejected": "Fix the plan or the data binding; nothing was read.", "cancelled": "The plan was cancelled; nothing to act on.",
                                     "inconclusive": "Keep the control running within the approved limits, fix what is flagged, and read again; do not scale.",
                                     "observational_comparison": "A difference between separate auction ad sets is a hint, not a cause. If it matters, propose a provider split test for approval; do not scale on this.",
                                     "no_detectable_difference": "No detectable difference at the planned evidence level; keep the control.",
                                     "variant_better": "A variant beat the control at the planned evidence level. Scaling is a separate, approval-gated proposal, not an automatic step.",
                                     "control_better": "The control held; keep it and retire the variant."}[verdict]
        return out
    obs = observations if isinstance(observations, dict) else {}
    if obs.get("tenant") != p.get("tenant") or obs.get("account") != p.get("account"):
        return done("rejected", "observations belong to a different tenant/account than the plan (cross-tenant data is never read)")
    if p.get("status") == "cancelled": return done("cancelled", "plan cancelled")
    if p.get("status") != "planned": return done("rejected", f"plan status is {p.get('status')}: approved limits are required before results are read")
    arms = obs.get("arms") if isinstance(obs.get("arms"), dict) else {}
    control = next((a for a in p["arms"] if a["role"] == "control"), None)
    variants = [a for a in p["arms"] if a["role"] == "variant"]
    if not control or control["name"] not in arms: return done("inconclusive", "missing baseline: no control observations")
    missing = [a["name"] for a in variants if a["name"] not in arms]
    if missing: return done("inconclusive", f"missing observations for {missing}")
    me = p.get("min_evidence") or DEFAULT_MIN_EVIDENCE
    if is_expired(p, now): out["flags"].append("plan window has ended: this is a final read, not a live one")
    bad = []
    for name in [control["name"]] + [a["name"] for a in variants]:
        a = arms[name] or {}
        k, n = _num(a.get("numerator")), _num(a.get("denominator"))
        if a.get("tracking_ok") is False: bad.append(f"tracking failure on {name}")
        if k is None or n is None or n <= 0 or k < 0 or k > n: bad.append(f"{name}: numerator/denominator unusable ({a.get('numerator')}/{a.get('denominator')})")
        out["arms"][name] = {"numerator": k, "denominator": n, "rate": (k / n if k is not None and n else None), "spend": _num(a.get("spend")),
                             "window": a.get("window"), "attribution": a.get("attribution")}
    if bad: return done("inconclusive", *bad)
    wins = {json.dumps(arms[n].get("window"), default=str) for n in out["arms"]}; attrs = {str(arms[n].get("attribution")) for n in out["arms"]}
    if len(wins) > 1 or len(attrs) > 1: return done("inconclusive", "mismatched event windows or attribution settings between arms: the arms do not measure the same thing")
    win = arms[control["name"]].get("window")
    if isinstance(win, (list, tuple)) and len(win) == 2 and _num(win[0]) is not None and _num(win[1]) is not None:
        days = (_num(win[1]) - _num(win[0])) / 86400
        if days < float(me.get("min_days", 0)): out["flags"].append(f"window is {days:.1f} days, under the planned minimum of {me.get('min_days')}")
    N = sum(out["arms"][n]["denominator"] for n in out["arms"])
    for name, share in (p.get("allocation") or {}).items():
        n = out["arms"][name]["denominator"]; exp = N * share
        sd = math.sqrt(N * share * (1 - share)) if 0 < share < 1 else 0
        if sd and abs(n - exp) / sd > float(me.get("srm_z", 3.0)): out["flags"].append(f"sample ratio mismatch on {name}: {n} seen vs {exp:.0f} expected")
    if any(f.startswith("sample ratio mismatch") for f in out["flags"]):
        return done("inconclusive", "sample ratio mismatch: the split did not happen as planned, so the arms are not comparable")
    low = [n for n in out["arms"] if out["arms"][n]["denominator"] < me["min_denominator_per_arm"] or out["arms"][n]["numerator"] < me["min_numerator_per_arm"]]
    if low: return done("inconclusive", f"insufficient evidence on {low}: under the planned minimum of {me['min_denominator_per_arm']} {p['metric']['denominator']} and {me['min_numerator_per_arm']} {p['metric']['numerator']} per arm")
    if any(f.startswith("window is") for f in out["flags"]): return done("inconclusive", "observation window shorter than planned")
    peeks = int(obs.get("peeks") or 1); k = int(obs.get("comparisons") or len(variants))
    alpha = float(me.get("alpha", 0.05))
    if peeks > 1: out["flags"].append(f"early peeking: {peeks} looks so far; significance is inflated, so the threshold is tightened ({alpha / peeks:.4f})")
    if k > 1: out["flags"].append(f"multiple comparisons: {k} variants against one control; Bonferroni threshold {alpha / k:.4f}")
    alpha_adj = alpha / max(1, k) / max(1, peeks)
    c = arms[control["name"]]; cr = out["arms"][control["name"]]
    guard = []
    for v in variants:
        a = arms[v["name"]]; vr = out["arms"][v["name"]]
        if _num(a.get("refunds")) is not None and _num(c.get("refunds")) is not None and vr["numerator"] and cr["numerator"]:
            if _num(a["refunds"]) / vr["numerator"] > _num(c["refunds"]) / cr["numerator"] + GUARDRAILS["refund_rate"]: guard.append(f"{v['name']}: refund rate worse than control")
        if _num(a.get("qualified")) is not None and _num(c.get("qualified")) is not None and vr["numerator"] and cr["numerator"]:
            if _num(a["qualified"]) / vr["numerator"] < _num(c["qualified"]) / cr["numerator"] + GUARDRAILS["qualification_rate"]: guard.append(f"{v['name']}: qualification rate worse than control")
        if vr["spend"] is not None and cr["spend"] is not None and vr["numerator"] and cr["numerator"]:
            if (vr["spend"] / vr["numerator"]) > GUARDRAILS["cost_per_result"] * (cr["spend"] / cr["numerator"]): guard.append(f"{v['name']}: cost per result more than {GUARDRAILS['cost_per_result']:.2f}x the control")
    out["flags"] += [f"guardrail: {g}" for g in guard]
    if not p.get("randomised"):
        out["flags"].append("observational comparison: separate ad sets / periods, no provider randomisation evidence; differences are not causal")
        return done("observational_comparison", "no randomised assignment: a winner cannot be declared from this design")
    best, zbest = None, 0.0
    zc = _z_crit(alpha_adj)
    for v in variants:
        vr = out["arms"][v["name"]]
        z = _two_prop_z(cr["numerator"], cr["denominator"], vr["numerator"], vr["denominator"])
        out["arms"][v["name"]]["z_vs_control"] = round(z, 3); out["arms"][v["name"]]["significant"] = abs(z) >= zc
        if abs(z) >= zc and abs(z) > abs(zbest): best, zbest = v["name"], z
    if best is None: return done("no_detectable_difference", f"no variant cleared z={zc:.2f} (alpha {alpha_adj:.4f})")
    if zbest > 0:
        if any(g.startswith(best + ":") for g in guard): return done("inconclusive", f"{best} looks better on {p['metric']['name']} but breaks a guardrail; not a winner")
        out["winner"] = best
        out["proposal"] = {"outgoing": True, "requires_approval": True, "action": f"scale {best} within approved limits", "note": "proposal only; nothing changes until approved"}
        return done("variant_better", f"{best} beat the control (z={zbest:.2f})")
    return done("control_better", f"the control beat {best} (z={zbest:.2f})")

# ------------------------------------------------------------------ publishing: proposals only
def publish_proposal(p, adapter, payload=None, now=None):
    """An approval-card payload for an executor adapter (meta_ads / tiktok_ads). Nothing is sent here; outgoing=True marks it for the
    owner's tap. Refused for unapproved, invalid, cancelled or expired plans."""
    if p.get("status") != "planned": raise PlanError([f"plan is {p.get('status')}: only a planned (approved-limits) experiment can be proposed"])
    if is_expired(p, now): raise PlanError(["plan window has already ended"])
    return {"outgoing": True, "status": "proposal", "requires_approval": True, "adapter": adapter, "experiment": p["id"], "tenant": p["tenant"], "account": p["account"],
            "member": p["member"], "comparison": p["comparison"], "causal_label": p["causal_label"], "limits": p["limits"],
            "arms": [{"name": a["name"], "role": a["role"], "hash": a["hash"], "share": p["allocation"].get(a["name"])} for a in p["arms"]],
            "payload": payload or {}, "note": "Proposal only: nothing is published or spent until the owner approves this exact card."}

# ------------------------------------------------------------------ bridge from the video hook test
def hook_test_plan(pkg, creatives, *, member, tenant, account, max_spend, currency, days, approved_by=None, now=None, metric=None):
    """A plan for video_ads.launch_creatives output: factor 'hook'; the control is the top hook. With the copy held fixed the set is
    single-factor; if headline/text/CTA differ per ad it is labelled multivariate. Separate ad sets -> observational comparison."""
    from . import video_ads as VA
    crs = sorted([c for c in creatives or [] if c.get("job")], key=lambda c: (not c.get("control"), c.get("hook") or 0))
    if len(crs) < 2: raise PlanError(["a hook test needs at least two finished cuts (control plus one variant)"])
    # the opening line IS the cut: each arm's hook value carries its text and the rendered cut id, so one key changes and the hash is of what really runs
    def content(c): return {"hook": f"{c.get('hook_text') or 'hook ' + str(c.get('hook'))} [{c.get('job')}]", "headline": c.get("headline"), "text": c.get("text"), "cta": c.get("cta")}
    label = VA.comparison_label(crs)
    ctrl = {"name": f"hook{crs[0].get('hook')}", "content": content(crs[0])}
    vs = [{"name": f"hook{c.get('hook')}", "content": content(c)} for c in crs[1:]]
    names = [ctrl["name"]] + [v["name"] for v in vs]; share = round(1.0 / len(names), 6)
    alloc = {n: share for n in names}; alloc[names[-1]] = round(1.0 - share * (len(names) - 1), 6)
    t0 = now or time.time()
    return plan(tenant=str(tenant or "owner"), account=str(account or "practice"), member=str(member), hypothesis="A stronger opening line lifts the result rate; everything else held constant.",
                factor="hook", control=ctrl, variants=vs, audience={"cohort": "the launch spec's audience (same targeting on every ad set)", "overlap_with": ["each other: one person can be in several ad sets' auctions"]},
                allocation=alloc, metric=metric or {"name": "link_click_rate", "numerator": "link_clicks", "denominator": "impressions"},
                limits={"max_spend": max_spend, "currency": currency, "start": t0, "end": t0 + float(days or 7) * 86400, "approved": bool(approved_by), "approved_by": approved_by},
                design="separate_ad_sets", multivariate=(label == "multivariate"),
                interference=["engagement (clicks) is the planned read; bookings/sales need their own denominator before any scale decision"], now=t0)
