"""Draft a client plan from this profile and this cohort. No cross-client examples."""
import re

from . import verifier

FIELDS = ("offer", "audience", "niche", "pain", "mechanism", "deliverables", "objections", "tone", "funnel")


def confirmed(profile):
    """Only the member's own brief. Research, notes and private contact data stay out."""
    public = {}
    for key in FIELDS:
        field = profile.get(key)
        value = field.get("user") if isinstance(field, dict) else field
        if isinstance(value, str) and value.strip():
            public[key] = value.strip()[:1600]
    return public


def line(text, limit=180):
    if not isinstance(text, str) or len(text) > limit:
        return ""
    if re.search(r"https?://|\S+@\S+|\[(?:E\d+|PROOF[^\]]*|Your [^\]]*)\]", text, re.I):
        return ""
    text = re.sub(r"\s*\(DEMO\)|\bDEMO\s+", "", text)
    return verifier.ad_line(text).strip(" :\t")


def hooks(values):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(filter(None, (line(v) for v in values))))[:5]


def drafts(client, diagnosis):
    """Produce an editable plan even if the writer is offline or its output is incomplete."""
    offer = line(client.get("offer"), 110).rstrip(".")
    name = line(client.get("name"), 90) or "the client"
    audience = line(client.get("audience") or client.get("niche"), 90)
    process = [line(x.strip(), 125) for x in re.split(r"[;\n•]|->|→", str(client.get("mechanism") or ""))]
    steps = [x.rstrip(".") for x in process if x][:4]
    question = line(client.get("objections"))
    angle = question if question.endswith("?") else ""
    instructions = []
    openings = []
    if offer:
        if angle:
            openings.append(angle)
            instructions.append(f"Open with the question “{angle}” and show the answer on screen.")
        if steps:
            openings.append(f"{steps[0]}. That’s the first step in {offer}.")
            instructions.extend(f"Show step {i} in real time. {step}." for i, step in enumerate(steps, 1))
        if audience:
            openings.append(f"{offer} for {audience}. What’s included?")
        if not steps:
            instructions.append(f"Show what someone will do first after choosing {offer}.")
        if len(steps) > 1:
            openings.append(". ".join(steps) + ".")
        if not openings:
            openings.append(f"Who is {offer} for?")
        instructions.append(f"Explain who {offer} suits and when to choose another option.")
        instructions.append("Close with the next step shown on the booking page.")
    first = diagnosis["next_step"]
    stages = diagnosis["stages"]
    observations = " ".join(f'{s["stage"]} was {s["observed"]}.' for s in stages)
    obs = client.get("observations", {})
    if obs.get("booked", 0) > obs.get("attended", 0) and diagnosis["all_below"][:1] == ["Attendance"]:
        missed = obs["booked"] - obs["attended"]
        first = (f"Review the {missed} missed bookings by time between booking and call. "
                 "Compare attendance for calls scheduled within 48 hours with those scheduled later.")
        experiment = "Draft a confirmation with a short agenda and a rescheduling link. Hold it for approval."
        measure = "Compare attended calls per booking for the next group. Keep the booking source the same."
    elif diagnosis["all_below"][:1] == ["Close"]:
        experiment = "Group losses by the first unresolved objection. Rehearse one answer on the next sales review."
        measure = "Compare sales per attended call before and after the change for the same lead source."
    else:
        experiment = (f"Check that the first screen of the booking page matches the promise of {offer}."
                      if offer else f"Confirm the offer, target customer and next step with {name}.")
        measure = "Compare bookings, attended calls and sales for the same date range and lead source."
    plan = [first, experiment, measure, "Keep the change only if more qualified calls convert without a higher cost per sale."]
    report = "\n\n".join(part for part in (f"Weekly review for {name}", observations, first, experiment, measure) if part)
    return {"launch_plan": plan, "ad_hooks": hooks(openings), "vsl_outline": instructions, "client_report": report}


def checked_pack(candidate, fallback):
    """Accept complete sections only. Never queue raw placeholders or broken writer responses."""
    if not isinstance(candidate, dict):
        return fallback
    pack = dict(fallback)
    for field in ("launch_plan", "vsl_outline"):
        values = candidate.get(field)
        if isinstance(values, list) and 3 <= len(values) <= 16:
            valid = [line(x, 700) for x in values]
            if all(valid):
                pack[field] = valid
    safe_hooks = hooks(candidate.get("ad_hooks"))
    if safe_hooks and fallback["ad_hooks"]:
        pack["ad_hooks"] = safe_hooks
    # The report is built directly from the observed counts, independent of generated copy.
    return pack
