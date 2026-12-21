"""Client pack forecasts use planning inputs. Diagnosis uses reported observations only."""
import math

DEFAULTS = {"monthly_goal": 20000, "offer_value": 3000, "close_rate": .2,
            "show_rate": .6, "book_rate": .1, "cost_per_lead": 15}
# CTR is in percentage points. The rest are proportions.
CHECKS = {
    "ctr": (2.0, "Click-through", "Compare the first line and creative against the same audience."),
    "opt_in_rate": (.30, "Opt-in", "Check the page promise against the ad and test a shorter form."),
    "show_rate": (.65, "Attendance", "Review booking delays and test a confirmation within 48 hours of booking."),
    "close_rate": (.20, "Close", "Review lost calls for qualification gaps and the objection that ended each call."),
}


def number(value, label, minimum, maximum):
    try:
        if isinstance(value, bool):
            raise ValueError
        n = float(value)
        if math.isfinite(n) and minimum <= n <= maximum:
            return n
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError(f"Enter {label.replace('_', ' ')} between {minimum} and {maximum}.")


def validated(data):
    from .agents.sales import money
    result = dict(data)
    for key in ("model", "metrics"):
        if key in data and not isinstance(data[key], dict):
            raise ValueError("Enter the figures as individual numbers.")
    model = {}
    given = data.get("model", {})
    for field in DEFAULTS:
        val = given.get(field)
        if val in (None, ""):
            top = {"monthly_goal": "monthly_goal", "offer_value": "price"}.get(field)
            if not top or data.get(top) in (None, ""):
                continue
            val = money(data[top])
        bounds = (.000001, 1) if field.endswith("_rate") else (0 if field == "cost_per_lead" else .01, 1e12)
        model[field] = number(val, field, *bounds)
    result["model"] = model
    metrics = {k: number(v, k, 0, 100 if k == "ctr" else 1)
               for k, v in data.get("metrics", {}).items() if k in CHECKS}
    if "observations" in data:
        obs = data["observations"]
        fields = ("booked", "attended", "sales")
        if not isinstance(obs, dict) or any(obs.get(k) in (None, "") for k in fields):
            raise ValueError("Enter bookings, attended calls and sales for the same period.")
        values = [number(obs[k], k, 0, 1_000_000_000) for k in fields]
        if any(not n.is_integer() for n in values):
            raise ValueError("Call and sale counts must be whole numbers.")
        booked, attended, sales = map(int, values)
        if not (sales <= attended <= booked):
            raise ValueError("Sales cannot exceed attended calls, and attendance cannot exceed bookings.")
        result["observations"] = dict(zip(fields, (booked, attended, sales)))
        # Empty denominators are unknown, never an inferred 0% close rate.
        metrics.pop("show_rate", None)
        metrics.pop("close_rate", None)
        if booked:
            metrics["show_rate"] = attended / booked
        if attended:
            metrics["close_rate"] = sales / attended
    result["metrics"] = metrics
    return result


def diagnose(client):
    met = client["metrics"]
    obs = client.get("observations", {})
    counts = {"show_rate": (obs.get("attended"), obs.get("booked")),
              "close_rate": (obs.get("sales"), obs.get("attended"))}
    source = "client-supplied metrics" if met or obs else "DEFAULT metrics (assumption, not client results)"
    stages = []
    for key, (target, label, action) in CHECKS.items():
        if key not in met:
            continue
        amount, sample = counts.get(key, (None, None))
        rate = met[key]
        scale = 1 if key == "ctr" else 100
        observed = f"{rate * scale:.1f}%"
        if sample:
            observed = f"{amount} of {sample} ({observed})"
        stages.append({"stage": label, "observed": observed, "reference": f"{target * scale:g}%",
                       "sample": sample, "relative": rate / target, "action": action})
    below = sorted((s for s in stages if s["relative"] < 1), key=lambda s: s["relative"])
    if below:
        first = below[0]
        title = f'{first["stage"]} at {first["observed"]} against a {first["reference"]} planning reference.'
        if not first["sample"] or first["sample"] < 20:
            title += " Treat this as a first check. Confirm with more calls or the underlying counts."
        action = first["action"]
    elif stages:
        title = "No shortfall in the reported stages against these planning references."
        action = "Compare lead cost, collected revenue and refunds for the same period before changing spend."
    else:
        title = "There are no conversion rates to compare yet."
        action = "Record bookings, attended calls and sales for the same group before choosing a bottleneck."
    return {"metrics": met, "metrics_source": source, "bottleneck": title, "next_step": action,
            "stages": stages, "all_below": [s["stage"] for s in below],
            "note": source + ". References are planning guides and do not establish a cause."}
