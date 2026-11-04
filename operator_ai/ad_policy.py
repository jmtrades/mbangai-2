"""Ad-account action policy (Junior, 3 Nov 2026): the ONE classification every ad write path uses.

The AI may do everything in an ad account EXCEPT three things, which stay hard-blocked behind spend_guard's exact human approval:
  1. pause            (any status change that stops delivery: pause, stop, disable, archive, delete, remove)
  2. resume           (unpause, activate, enable, launch, go live, start delivery, publish/submit an ad for delivery)
  3. spend            (budgets, bid caps, bid strategy, budget schedules, CBO/ABO moves, lifetime-budget / end-date edits,
                       duplicating with a budget or from an active object, creating anything active or with a budget)
Allowed for the AI: reviewing performance + reporting, drafting, restructuring (paused, no budget), copy, targeting, renaming,
organising, proposing. Even an allowed write to a REAL ad platform still needs the outgoing approval gate (one human tap);
only demo / practice / test sandboxes may be written without one.

Fail closed: an unknown op, an unknown field, a status field in any form (alias, nested, inside a batch), or any error here
counts as BLOCKED. A batch is blocked whole if any item is blocked (split() can separate the allowed items for a fresh proposal).
Every classification is written to the audit log. The Ramsey Ads account is never writable from here (read-only, untouched)."""
import json, re

BLOCKED_CLASSES = ("pause", "resume", "spend", "unknown", "protected")
ALLOWED_CLASSES = ("read", "report", "draft", "restructure", "copy", "targeting", "rename", "organize", "propose")
NON_WRITE = ("read", "report", "draft", "propose")   # nothing reaches the platform
READ_ONLY_ACCOUNTS = {"act_2947906705578457", "2947906705578457"}   # Ramsey Ads: read-only, never written, never queued for a write

def _n(s): return re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")

# ---------------------------------------------------------------- fields
STATUS_FIELDS = {"status", "effective_status", "configured_status", "operation_status", "opt_status", "delivery_status", "state",
                 "enabled", "enable", "is_enabled", "active", "is_active", "paused", "is_paused", "serving_status", "primary_status",
                 "ad_status", "adset_status", "campaign_status", "adgroup_status", "ad_group_status", "run_status", "secondary_status"}
SPEND_FIELD_RX = re.compile(r"budget|bid|spend|cost_?cap|roas|cpa|cpc|cpm|micros|pacing|amount|price|cbo|abo|optimi[sz]ation_goal|"
                            r"billing_event|end_time|stop_time|start_time|end_date|start_date|schedule|dayparting|adset_schedule|"
                            r"lifetime|daily|cap$|max_|min_|frequency_cap|campaign_id$|adset_id$|ad_group_id$|parent", re.I)
ALLOWED_FIELDS = {
    "rename": {"name", "title", "label_name", "display_name"},
    "copy": {"headline", "headlines", "primary_text", "body", "text", "description", "descriptions", "message", "call_to_action", "cta",
             "link_description", "caption", "creative", "creative_id", "image_hash", "image_url", "video_id", "url_tags", "link", "link_url",
             "display_url", "media_ref", "media", "image", "video", "thumbnail_url", "final_url", "final_urls", "path1", "path2", "ad_text", "copy", "creative_text"},
    "targeting": {"targeting", "audience", "audiences", "geo", "geo_locations", "locations", "age_min", "age_max", "genders", "interests",
                  "behaviors", "custom_audiences", "excluded_custom_audiences", "placements", "publisher_platforms", "keywords",
                  "negative_keywords", "languages", "locales", "devices", "device_platforms", "exclusions", "lookalike"},
    "organize": {"labels", "label", "tags", "tag", "notes", "note", "folder", "group", "color"},
}
META_FIELDS = {"id", "ids", "target", "object_id", "account", "account_id", "ad_account_id", "customer_id", "advertiser_id", "level",
               "object_type", "type", "cur", "currency", "reason", "why", "draft", "dry_run", "fields", "date_preset", "since", "until",
               "time_range", "breakdowns", "metrics", "limit", "probe", "mode", "kind", "platform", "source"}

# ---------------------------------------------------------------- ops
OP_RULES = [   # (class, regex on the normalised op name); first match wins; checked in this order (blocked first)
    ("resume", r"(^|_)(un_?pause|resume|re_?activate|activate|enable|re_?enable|launch|go_?live|start|turn_on|switch_on|unarchive|restore|publish|submit|boost|hook_test|launch_test)(_|$)"),
    ("pause", r"(^|_)(pause|stop|disable|turn_off|switch_off|archive|delete|remove|kill|halt|end)(_|$)"),
    ("spend", r"(budget|bid|spend|scale|cbo|abo|rebalance|reallocate|move_budget|duplicate|clone|copy_campaign|copy_adset|copy_ad_set|copy_ad$|"
              r"increase|decrease|raise|lower|cost_cap|roas|cpa|pacing|schedule|extend|lifetime|move_adset|move_ad_set|move_to)"),
    ("read", r"(^|_)(read|get|list|fetch|insights?|perf|performance|stats|metrics|search|audit|review|check|inspect|slots|accounts?)(_|$)"),
    ("report", r"(^|_)(report|summary|summari[sz]e|digest|export_report)(_|$)"),
    ("draft", r"(^|_)(draft|plan|suggest|recommend)(_|$)"),
    ("propose", r"(^|_)(propose)(_|$)"),
    ("rename", r"(^|_)(rename|set_name|retitle)(_|$)"),
    ("targeting", r"(targeting|audience|placement|geo|keywords?|exclusion)"),
    ("copy", r"(^|_)(copy|creative|upload_creative|headline|ad_text|primary_text|write_copy|set_copy|caption)(_|$)"),
    ("organize", r"(^|_)(label|labels|tag|tags|organi[sz]e|folder|group|note)(_|$)"),
    ("restructure", r"(^|_)(create|create_campaign|create_adset|create_ad_set|create_ad|create_ad_group|restructure|new)(_|$)"),
    ("update", r"(^|_)(update|edit|modify|set|patch|change|batch|bulk|apply|save|upsert|mutate)(_|$)"),
]
_OPS = [(c, re.compile(r)) for c, r in OP_RULES]

def _walk(params, path=""):
    """Every (dotted_key, value) leaf AND every key, including nested dicts / lists (batches, 'changes', 'fields')."""
    if isinstance(params, dict):
        for k, v in params.items():
            kk = f"{path}.{k}" if path else str(k)
            yield kk, k, v
            if isinstance(v, (dict, list)) and _n(k) not in ALLOWED_FIELDS["targeting"] | {"creative"}:   # targeting / creative specs are opaque
                yield from _walk(v, kk)
    elif isinstance(params, list):
        for i, v in enumerate(params): yield from _walk(v, f"{path}[{i}]")

def _field_class(k, v):
    n = _n(k)
    if n in STATUS_FIELDS or n.endswith("_status") or n in ("pause", "resume", "activate", "on", "off", "live"):
        sv = _n(v)
        return "pause" if sv in ("paused", "pause", "stopped", "disabled", "off", "false", "0", "archived", "deleted", "removed", "inactive") else "resume"
    if n in META_FIELDS: return "meta"
    for cls, fs in ALLOWED_FIELDS.items():
        if n in fs: return cls
    if SPEND_FIELD_RX.search(n): return "spend"
    if n in ("items", "batch", "operations", "changes", "updates", "edits", "ops", "adsets", "ad_sets", "ads", "campaigns", "objects"): return "container"
    return "unknown"

CREATE_OK = {"campaign_id", "adset_id", "ad_set_id", "ad_group_id", "adgroup_id", "parent", "parent_id", "objective", "buying",
             "buying_type", "special_ad_categories", "optimization_goal", "billing_event", "destination_type", "promoted_object", "pixel_id"}
def _zero(v):
    try: return v is None or v == "" or float(v) == 0
    except (TypeError, ValueError): return False

BATCH_KEYS = ("items", "batch", "operations", "changes", "updates", "edits", "ops")

def _verdict(cls, category, reason, fields=None, account="", sandbox=False, classes=None):
    blocked = cls in BLOCKED_CLASSES
    return {"allowed": not blocked, "class": cls, "classes": sorted(set(classes or [cls])), "category": category, "reason": reason, "fields": fields or [],
            "needs_tap": True if blocked else (False if cls in NON_WRITE else not sandbox),          # allowed + real platform: still the one outgoing tap
            "may_execute_without_tap": (not blocked) and (sandbox or cls in NON_WRITE),
            "approval": ("spend_guard exact human approval (owner tap on this exact action)" if blocked else
                         "none needed: read-only / draft" if cls in NON_WRITE else
                         ("none needed: demo/test sandbox" if sandbox else "one human tap (outgoing approval gate)"))}

def _has_write_fields(params):
    return any(_field_class(k, v) in ("pause", "resume", "spend") for _, k, v in _walk(params or {}))

def _classify(op, params, prior=None, account="", sandbox=False):
    a = _n(account)
    nop = _n(op)
    opcls = next((c for c, rx in _OPS if rx.search(nop)), None)
    if opcls in NON_WRITE and not _has_write_fields(params): pass   # reading/reporting on the read-only account is fine
    elif a and "2947906705578457" in a:
        return _verdict("protected", "protected", "This ad account is read-only; nothing can be written to it.", account=account, sandbox=False)
    for kk, k, v in ([] if (opcls in NON_WRITE and not _has_write_fields(params)) else _walk(params or {})):
        if _n(k) in READ_ONLY_ACCOUNTS or (isinstance(v, str) and "2947906705578457" in v):
            return _verdict("protected", "protected", "This ad account is read-only; nothing can be written to it.", [kk])
    # 1. a blocked op name is blocked whatever the fields say
    if opcls in ("pause", "resume", "spend"):
        return _verdict(opcls, opcls, f"'{op}' is a {opcls} action: it needs your exact approval tap.", sandbox=sandbox)
    # 2. every field, nested and in batches: status = pause/resume, money = spend, unknown = blocked (fail closed)
    bad, seen = [], set()
    if opcls in NON_WRITE:   # the op's code path only reads/drafts; its params are filters/thresholds (e.g. target_cpa for verdicts)
        return _verdict(opcls, opcls, f"'{op}' only reads or drafts; nothing reaches the platform.", sandbox=sandbox)
    for kk, k, v in _walk(params or {}):
        fc = _field_class(k, v)
        if opcls == "restructure":
            if fc == "pause": fc = "meta"   # a NEW object created PAUSED stops nothing (any other status = resume)
            elif _n(k) in CREATE_OK: fc = "meta"   # where it lives / what it optimises for: no money committed while paused at zero
            elif fc == "spend" and (_n(k).startswith(("proposed_", "suggested_")) or _zero(v)): fc = "meta"   # a 0 budget / a proposal commits nothing
        seen.add(fc)
        if fc in ("pause", "resume", "spend"): bad.append((fc, kk))
        elif fc == "unknown" and opcls not in ("read", "report", "draft", "propose"): bad.append(("unknown", kk))
    if bad:
        order = {"resume": 0, "spend": 1, "pause": 2, "unknown": 3}
        cls = sorted(bad, key=lambda b: order[b[0]])[0][0]
        return _verdict(cls, cls if cls != "unknown" else "unknown", f"'{op}' touches {', '.join(sorted({b[1] for b in bad})[:6])}"
                        + (" (status/delivery)" if cls in ("pause", "resume") else " (money committed)" if cls == "spend" else " (not on the allowed list)")
                        + ": blocked unless you approve that exact change.", sorted({b[1] for b in bad}), sandbox=sandbox, classes=[b[0] for b in bad])
    # 3. creates: must be PAUSED (forced by the writers) and carry no budget (checked above); duplicating is 'spend' (rule 1)
    if opcls == "restructure":
        return _verdict("restructure", "restructure", f"'{op}': created paused with no budget; going live is a separate approval.", sandbox=sandbox)
    if opcls in ALLOWED_CLASSES: return _verdict(opcls, opcls, f"'{op}' is allowed ({opcls}).", sandbox=sandbox)
    if opcls == "update":
        kinds = seen - {"meta", "container"}
        if kinds and kinds <= set(ALLOWED_FIELDS):
            c = "targeting" if "targeting" in kinds else "copy" if "copy" in kinds else "rename" if "rename" in kinds else "organize"
            return _verdict(c, c, f"'{op}' only changes allowed fields ({', '.join(sorted(kinds))}).", sandbox=sandbox)
        return _verdict("unknown", "unknown", f"'{op}' is a generic update with nothing I can confirm is safe: blocked.", sandbox=sandbox)
    return _verdict("unknown", "unknown", f"'{op}' isn't on the allowed list, so it counts as blocked.", sandbox=sandbox)

def classify(op, params=None, *, system="", prior=None, account="", sandbox=False, audit=True, by="system", ref=""):
    """-> verdict dict. Never raises: any error = blocked ('unknown')."""
    try: v = _classify(op, params, prior, account, bool(sandbox))
    except Exception as e: v = _verdict("unknown", "unknown", f"Couldn't classify '{op}' safely ({type(e).__name__}): blocked.")
    if audit:
        try:
            from . import db
            db.audit(by or "system", "ad_policy_" + ("allowed" if v["allowed"] else "blocked"), str(ref or f"{system}:{op}")[:120],
                     json.dumps({"system": system, "op": op, "class": v["class"], "fields": v["fields"][:8], "sandbox": bool(sandbox), "needs_tap": v["needs_tap"]})[:600])
        except Exception: pass
    return v

def split(op, items, **kw):
    """Batch helper: (allowed_items, blocked_items_with_verdicts). The caller proposes allowed ones as a NEW batch; blocked ones each need a tap."""
    ok, no = [], []
    for it in items or []:
        v = classify(op, it, audit=False, **kw)
        (ok if v["allowed"] else no).append(it if v["allowed"] else {"item": it, "verdict": v})
    return ok, no

def is_blocked_class(c): return c in BLOCKED_CLASSES
