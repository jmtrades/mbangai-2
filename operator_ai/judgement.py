"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-05 (NJ-AP-10): one accessor for the Autopilot judgement defaults (judgement_defaults.RULES).
get(rule_id) -> {"value", "source": "default"|"owner", "changed_by", "changed_at"}. The workspace owner's overrides live in this workspace's
settings (key "judgement_overrides"); every change and reset is audited. Locked rows are hard limits (403); out-of-bounds edits are 422."""
import re
import time

from fastapi import APIRouter, Body, Depends, HTTPException

from . import auth, db, settings
from .judgement_defaults import BY_ID, RULES, NOTE, MIN_QUIET_HOURS

KEY = "judgement_overrides"
router = APIRouter()
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class Invalid(ValueError):
    pass


class Locked(PermissionError):
    pass


def _overrides():
    try: o = settings.get(KEY, {}) or {}
    except Exception: o = {}
    return o if isinstance(o, dict) else {}


def get(rule_id):
    r = BY_ID[rule_id]; o = _overrides().get(rule_id)
    if o and not r.get("locked"):
        return {"value": {**r["value"], **(o.get("value") or {})}, "source": "owner", "changed_by": o.get("by"), "changed_at": o.get("at")}
    return {"value": dict(r["value"]), "source": "default", "changed_by": None, "changed_at": None}


def value(rule_id, field, default=None):
    return get(rule_id)["value"].get(field, default)


def _mins(t): h, m = t.split(":"); return int(h) * 60 + int(m)


def validate(rule_id, new):
    r = BY_ID.get(rule_id)
    if not r: raise KeyError(rule_id)
    if r.get("locked"): raise Locked("This one is a hard limit, so it can't be changed.")
    if not isinstance(new, dict) or not new: raise Invalid("Send the new value.")
    fields = {f[0]: f for f in r["fields"]}
    merged = {**get(rule_id)["value"]}
    for k, v in new.items():
        if k not in fields: raise Invalid(f"'{k}' isn't part of this rule.")
        _, label, kind, lo, hi = fields[k]
        if kind == "number":
            if isinstance(v, bool): raise Invalid(f"{label}: a number, please.")
            try: x = float(v)
            except (TypeError, ValueError): raise Invalid(f"{label}: a number, please.")
            if not (lo <= x <= hi): raise Invalid(f"{label} must be between {lo:g} and {hi:g}.")
            merged[k] = int(x) if float(x).is_integer() and not isinstance(r["value"].get(k), float) else x
        elif kind == "bool":
            if not isinstance(v, bool): raise Invalid(f"{label}: yes or no.")
            merged[k] = v
        elif kind == "time":
            if not isinstance(v, str) or not _TIME.match(v): raise Invalid(f"{label}: a time like 21:00.")
            merged[k] = v
        elif kind == "enum":
            if v not in lo: raise Invalid(f"{label}: one of {', '.join(lo)}.")
            merged[k] = v
        elif kind == "list":
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v) or not (lo <= len(v) <= hi):
                raise Invalid(f"{label}: between {lo} and {hi} names.")
            merged[k] = [x.strip()[:40] for x in v]
    if rule_id == "sms.j.quiet_hours":
        span = (_mins(merged["end"]) - _mins(merged["start"])) % (24 * 60)
        if span < MIN_QUIET_HOURS * 60: raise Invalid(f"Quiet hours must cover at least {MIN_QUIET_HOURS} hours.")
    return merged


def set_value(rule_id, new, by):
    merged = validate(rule_id, new)
    o = _overrides(); o[rule_id] = {"value": merged, "by": by, "at": time.time()}
    settings.put(KEY, o, by)
    db.audit(by, "judgement_changed", rule_id, str(merged)[:300])
    return get(rule_id)


def reset(rule_id, by):
    if rule_id not in BY_ID: raise KeyError(rule_id)
    o = _overrides(); o.pop(rule_id, None); settings.put(KEY, o, by)
    db.audit(by, "judgement_reset", rule_id, "default restored")
    return get(rule_id)


def reset_all(by):
    settings.put(KEY, {}, by)


def _shown(v, fields=(), locked=False):
    """QA audit D10: the value in the owner's words, using each field's own label ("Minimum play rate (%): 50"), never the stored key
    ("play rate min 50", "x 1.5", "on yes"). A stored key with no label is an internal detail and is left out."""
    if locked: return "Always on"
    labels = {f[0]: f[1] for f in fields}
    if list(v) == ["on"]: return "On" if v["on"] else "Off"
    parts = []
    for k, x in v.items():
        if k not in labels: continue
        if isinstance(x, bool): x = "yes" if x else "no"
        elif isinstance(x, list): x = ", ".join(x)
        parts.append(f"{labels[k].rstrip(':')}: {x}")
    return "; ".join(parts)


def rows():
    out = []
    for r in RULES:
        g = get(r["id"])
        fields = [{"key": f[0], "label": f[1], "kind": f[2], **({"options": f[3]} if f[2] == "enum" else {})} for f in r["fields"]]
        out.append({"id": r["id"], "wording": r["wording"], "value": g["value"], "shown": _shown(g["value"], r["fields"], bool(r.get("locked"))), "source": g["source"],
                    "locked": bool(r.get("locked")), "changed_by": g["changed_by"], "changed_at": g["changed_at"], "fields": fields})
    return out


_OWNER = auth.require("settings")


@router.get("/api/owner/judgement")
def api_rows(u=Depends(_OWNER)):
    return {"rows": rows(), "note": NOTE}


# L-09: the same rules for a workspace owner, read and written in their own workspace database (a member never reaches /api/owner/*)
@router.get("/api/autopilot/rules")
def ws_rows(u=Depends(_OWNER)): return api_rows(u)
@router.post("/api/autopilot/rules/{rule_id}")
def ws_set(rule_id: str, p: dict = Body(...), u=Depends(_OWNER)): return api_set(rule_id, p, u)
@router.post("/api/autopilot/rules/{rule_id}/reset")
def ws_reset(rule_id: str, p: dict = Body(default={}), u=Depends(_OWNER)): return api_reset(rule_id, p, u)


@router.post("/api/owner/judgement/{rule_id}")
def api_set(rule_id: str, p: dict = Body(...), u=Depends(_OWNER)):
    if rule_id not in BY_ID: raise HTTPException(404, "No such rule.")
    try: set_value(rule_id, (p or {}).get("value"), u["username"])
    except Locked as e: raise HTTPException(403, str(e))
    except Invalid as e: raise HTTPException(422, str(e))
    return {"row": next(r for r in rows() if r["id"] == rule_id)}


@router.post("/api/owner/judgement/{rule_id}/reset")
def api_reset(rule_id: str, p: dict = Body(default={}), u=Depends(_OWNER)):
    if rule_id not in BY_ID: raise HTTPException(404, "No such rule.")
    reset(rule_id, u["username"])
    return {"row": next(r for r in rows() if r["id"] == rule_id)}
