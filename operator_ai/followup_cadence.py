"""G22: the ONE follow-up cadence (days after the first contact) used by every path that drafts follow-ups: the sales agent,
the daily no-reply sweep (lead_followups), the owner's outreach loop and the per-lead outreach drafts (POST /api/leads/{id}/outreach).

Owner-configurable through the normal settings screen / POST /api/settings as `followup_cadence` (a list of whole days, ascending,
1-6 steps, each 1-90). Default 3/7/14 (master coverage row 13 and the house rules). Follow-ups are always drafts in the approval
queue: nothing here sends anything."""

DEFAULT = (3, 7, 14)
KEY = "followup_cadence"


def clean(v):
    """A valid cadence as a tuple, or None. Strictly ascending whole days, 1-6 steps, each between 1 and 90."""
    if isinstance(v, (str, bytes)) or not hasattr(v, "__iter__"): return None
    try: xs = [int(x) for x in v if not isinstance(x, bool)]
    except (TypeError, ValueError): return None
    if not 1 <= len(xs) <= 6 or any(x < 1 or x > 90 for x in xs) or xs != sorted(set(xs)): return None
    return tuple(xs)


def days():
    """The workspace's cadence (owner setting), or the default when unset or invalid."""
    try:
        from . import settings
        return clean(settings.get(KEY)) or DEFAULT
    except Exception:
        return DEFAULT


def step_of(day, cad=None):
    """Position of `day` in the cadence (0-based); a day not in it counts the steps before it."""
    cad = cad or days(); d = int(day)
    return cad.index(d) if d in cad else sum(1 for x in cad if x < d)


def pick(bodies, day, cad=None):
    """One body from a {day: text} map written for the default 3/7/14: the exact day when present, else by step position (so an owner
    cadence of 2/5/10 still gets the first, second and last-note texts in order, never the same text three times)."""
    d = int(day)
    if d in bodies: return bodies[d]
    vals = list(bodies.values())
    return vals[min(step_of(d, cad), len(vals) - 1)]
