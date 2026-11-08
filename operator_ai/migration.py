"""Faithful cross-platform funnel/CRM migration (e.g. HubSpot -> GoHighLevel) as DATA: plan, dry run, approved action list.

What this module is
  * A MigrationPlan bound to one tenant, one SOURCE account and one DESTINATION location. The source is a read-only,
    licensed inventory (a snapshot the Builder exported with their own credentials); the plan never edits it.
  * dry_run(plan, snapshot) accounts for EVERY source item as mapped / unsupported / skipped-with-reason (no silent loss),
    with exact counts, a diff against the destination, the source hash, target versions, rights and dependencies.
  * apply(plan, snapshot, approval) refuses without a valid, unexpired, unrevoked approval record whose source hash still
    matches, and even then only returns an ORDERED ACTION LIST whose items are `outgoing: True`. Nothing here opens a
    network connection, logs in anywhere or writes to any provider. Executing the list is the Builder's call
    (`requires: ["builder_credentials"]`), with Junior authority on the approval record.
  * Imported workflow triggers, messages, pixels and publication (pages/domains/redirects going live) are DISABLED by
    default and stay disabled until an independent review record is attached per class.
  * Secrets appear as REFERENCES only (vault://...). The validator rejects anything that looks like a key or token.
  * Rollback and non-destructive backup/restore verification are plan data; apply refuses until the backup is verified.

What it is not: proof that a live migration works. The DEMO fixture (demo_snapshot) is a CONTROLLED, fictional inventory
built from the mock adapters, labelled as such.
"""
from __future__ import annotations

import copy, datetime as dt, hashlib, json, re, time, uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VERSION = "migration-plan-v1"
GHL_API_VERSION = "2021-07-28"            # LeadConnector API version the destination payloads are shaped for
REQUIRES = ["builder_credentials"]
DEFAULT_APPROVAL_TTL_H = 24

# destination item kinds this plan knows how to shape; anything else is reported unsupported (never dropped)
SUPPORTED_KINDS = ("custom_field", "tag", "pipeline_stage", "contact", "deal", "media", "form", "page", "calendar", "event",
                   "link", "redirect", "domain", "pixel", "message_template", "workflow")
APPLY_ORDER = {k: i for i, k in enumerate(SUPPORTED_KINDS)}       # dependencies before dependants
SUPPORTED_FORM_FIELDS = {"text", "email", "phone", "textarea", "select", "radio", "checkbox", "date", "number", "hidden", "url"}
# imported classes that must stay off until independently reviewed
DISABLED_BY_DEFAULT = {"workflow": "workflows", "message_template": "messages", "pixel": "pixels",
                       "page": "publication", "domain": "publication", "redirect": "publication"}
# fields an import may never write: opt-out / consent state is a union, never reset by a migration
PROTECTED_TARGET_FIELDS = {"dnd", "dndSettings", "opt_out", "optOut", "unsubscribed", "consent", "marketing_consent"}
# purchase evidence: only these source signals may land a contact in a "won"/customer stage
PURCHASE_EVIDENCE_STAGES = {"closedwon", "won", "purchased", "paid"}
LIFECYCLE_TO_STAGE_KEY = {"subscriber": "lead", "lead": "lead", "marketingqualifiedlead": "qualified", "salesqualifiedlead": "qualified",
                          "opportunity": "qualified", "customer": "customer", "evangelist": "customer"}

_SECRET_PATTERNS = [
    re.compile(r"\bsk_(live|test)_[A-Za-z0-9]{8,}"),            # Stripe
    re.compile(r"\bpat-[a-z0-9]{2,4}-[0-9a-f-]{20,}", re.I),      # HubSpot private app token
    re.compile(r"\bpit-[0-9a-f-]{20,}", re.I),                    # GHL private integration token
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                          # AWS
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),                  # GitHub
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),                # Slack
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),    # JWT
    re.compile(r"\bBearer\s+[A-Za-z0-9._-]{16,}", re.I),
    re.compile(r"(?<![A-Za-z0-9])[A-Fa-f0-9]{40,}(?![A-Za-z0-9])"),   # long hex blob
    re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{48,}={0,2}(?![A-Za-z0-9+/=])"),  # long base64 blob
]
_SECRET_KEY_NAMES = re.compile(r"(token|secret|password|passwd|api[_-]?key|private[_-]?key|client[_-]?secret)$", re.I)
_REF_OK = re.compile(r"^(vault|secretref|builder)://[A-Za-z0-9_./:-]+$")


class MigrationError(ValueError):
    """Raised for structurally invalid plans / snapshots (fail closed)."""


# ----------------------------------------------------------------------------------------------- secrets: references only
def looks_like_secret(value) -> bool:
    if not isinstance(value, str) or len(value) < 12: return False
    if _REF_OK.match(value): return False
    return any(p.search(value) for p in _SECRET_PATTERNS)


def find_secret_like(obj, path="plan") -> list:
    """Every place in a nested structure that carries a key-like VALUE, or a secret-named key whose value isn't a vault reference."""
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            here = f"{path}.{k}"
            if isinstance(v, str) and _SECRET_KEY_NAMES.search(str(k)) and not _REF_OK.match(v):
                hits.append(f"{here}: secret-named field must hold a vault:// reference, not a value")
            hits += find_secret_like(v, here)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj): hits += find_secret_like(v, f"{path}[{i}]")
    elif looks_like_secret(obj):
        hits.append(f"{path}: value looks like a key/token; store a vault:// reference instead")
    return hits


# ----------------------------------------------------------------------------------------------- hashing / time helpers
def _canon(obj) -> str: return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha(obj) -> str: return hashlib.sha256(_canon(obj).encode("utf-8")).hexdigest()


def snapshot_hash(snapshot: dict) -> str:
    """Hash of the source inventory content (account + items). Any change in the source after approval = drift."""
    return _sha({"source_platform": snapshot.get("source_platform"), "source_account_id": snapshot.get("source_account_id"),
                 "items": snapshot.get("items", [])})


def _now(now=None) -> float: return float(now if now is not None else time.time())


def _iso(ts: float) -> str: return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat()


# ----------------------------------------------------------------------------------------------- plan
def new_plan(tenant_id: str, source_platform: str, source_account_id: str, dest_location_id: str, *, dest_platform="ghl",
             licence_ref: str = "", field_map=None, stage_map=None, tag_map=None, asset_map=None, form_rules=None, calendar=None,
             tracking=None, links=None, privacy=None, currency=None, secret_refs=None, reviews=None, rollback=None, backup=None,
             label="", now=None) -> dict:
    """A plan is plain data (JSON-able) so it can be pinned, diffed and reviewed before anything is approved."""
    created = _now(now)
    plan = {
        "version": VERSION, "plan_id": "mig_" + uuid.uuid4().hex[:12], "label": label or f"{source_platform} -> {dest_platform} migration",
        "created_at": _iso(created), "requires": list(REQUIRES),
        "binding": {"tenant_id": tenant_id, "source_platform": source_platform, "source_account_id": source_account_id,
                    "source_access": "read_only", "licence_ref": licence_ref,
                    "dest_platform": dest_platform, "dest_location_id": dest_location_id},
        "field_map": dict(field_map or {"email": "email", "firstname": "firstName", "lastname": "lastName", "phone": "phone"}),
        "stage_map": dict(stage_map or {}),            # source deal stage / lifecycle key -> destination stage id
        "tag_map": dict(tag_map or {}),                # source tag -> destination tag (identity when absent)
        "asset_map": dict(asset_map or {}),            # source media id -> destination folder/path
        "form_rules": {"allow_partial_forms": False, "require_consent_field": True, "consent_default": "none", **(form_rules or {})},
        "calendar": {"source_tz": "UTC", "dest_tz": "UTC", "keep_existing_bookings": True, "rebook_existing": False, **(calendar or {})},
        "tracking": {"pixels_enabled": False, "consent_mode": "required", "ip_anonymised": True, **(tracking or {})},
        "links": {"keep_source_live": True, "redirects_enabled": False, "domain_cutover": "manual_after_review", **(links or {})},
        "privacy": {"pii_scope": "minimum_needed", "export_messages_bodies": False, "retention_days": 30, **(privacy or {})},
        "currency": {"dest": "GBP", "policy": "preserve", "fx_conversion": "none", **(currency or {})},
        "secret_refs": dict(secret_refs or {}),        # name -> vault:// reference held by the Builder; never a value
        "imported_defaults": {"workflows_enabled": False, "messages_enabled": False, "pixels_enabled": False, "publication_enabled": False},
        "reviews": dict(reviews or {}),                # class -> {"reviewed_by","at","note"}; required before enabling that class
        "rollback": list(rollback or default_rollback_steps()),
        "backup": list(backup or default_backup_steps()),
    }
    return plan


def default_backup_steps() -> list:
    return [
        {"step": 1, "op": "export_destination_snapshot", "what": "destination location export (contacts, opportunities, forms, calendars, pages)",
         "non_destructive": True, "verify": "row counts + content hash recorded", "outgoing": True},
        {"step": 2, "op": "store_backup_manifest", "what": "manifest with hashes, counts, taken_at, location id", "non_destructive": True,
         "verify": "manifest readable, hash matches export", "outgoing": False},
        {"step": 3, "op": "restore_drill_to_sandbox", "what": "restore the backup into a scratch location/sandbox and read it back",
         "non_destructive": True, "verify": "readback counts == manifest counts; no production write", "outgoing": True},
    ]


def default_rollback_steps() -> list:
    return [
        {"step": 1, "op": "disable_imported_automation", "what": "keep every imported workflow/message/pixel/publication OFF", "outgoing": True},
        {"step": 2, "op": "delete_created_by_external_id", "what": "remove only items this plan created (matched by external id / idempotency key)", "outgoing": True},
        {"step": 3, "op": "restore_updated_from_backup", "what": "restore pre-migration values for items this plan updated", "outgoing": True},
        {"step": 4, "op": "readback_verify", "what": "destination readback equals backup manifest", "outgoing": True},
        {"step": 5, "op": "source_untouched_check", "what": "source hash still equals the approved snapshot hash (source never edited)", "outgoing": False},
    ]


def validate_plan(plan: dict) -> list:
    """Structural + policy checks. Empty list = valid."""
    errs = []
    b = plan.get("binding") or {}
    for k in ("tenant_id", "source_platform", "source_account_id", "dest_platform", "dest_location_id"):
        if not b.get(k): errs.append(f"binding.{k} missing")
    if b.get("source_access") != "read_only": errs.append("binding.source_access must be read_only (the plan never edits the source)")
    if plan.get("requires") != REQUIRES: errs.append(f"requires must be {REQUIRES}")
    errs += find_secret_like(plan)
    for name, ref in (plan.get("secret_refs") or {}).items():
        if not isinstance(ref, str) or not _REF_OK.match(ref): errs.append(f"secret_refs.{name} must be a vault:// / builder:// reference")
    for src, tgt in (plan.get("field_map") or {}).items():
        if tgt in PROTECTED_TARGET_FIELDS: errs.append(f"field_map.{src} -> {tgt}: opt-out/consent fields are never written by an import")
    for cls, flag in (("workflows", "workflows_enabled"), ("messages", "messages_enabled"), ("pixels", "pixels_enabled"), ("publication", "publication_enabled")):
        if (plan.get("imported_defaults") or {}).get(flag) and not (plan.get("reviews") or {}).get(cls):
            errs.append(f"imported_defaults.{flag} is on without an independent review record for '{cls}'")
    if (plan.get("tracking") or {}).get("pixels_enabled") and not (plan.get("reviews") or {}).get("pixels"):
        errs.append("tracking.pixels_enabled without review record 'pixels'")
    if (plan.get("links") or {}).get("redirects_enabled") and not (plan.get("reviews") or {}).get("publication"):
        errs.append("links.redirects_enabled without review record 'publication'")
    if not (plan.get("calendar") or {}).get("keep_existing_bookings", True): errs.append("calendar.keep_existing_bookings must stay true (old bookings remain valid)")
    if (plan.get("currency") or {}).get("fx_conversion", "none") != "none": errs.append("currency.fx_conversion must be 'none' (no invented FX rates)")
    for tz_key in ("source_tz", "dest_tz"):
        try: ZoneInfo((plan.get("calendar") or {}).get(tz_key, "UTC"))
        except (ZoneInfoNotFoundError, ValueError, TypeError): errs.append(f"calendar.{tz_key} is not a known IANA timezone")
    if not plan.get("backup"): errs.append("backup steps missing")
    if not plan.get("rollback"): errs.append("rollback steps missing")
    return errs


def mapping_version(plan: dict) -> str:
    return _sha({k: plan.get(k) for k in ("field_map", "stage_map", "tag_map", "asset_map", "form_rules", "calendar", "tracking", "links", "privacy", "currency")})[:16]


# ----------------------------------------------------------------------------------------------- snapshot helpers
def _items_by_kind(items):
    out = {}
    for it in items: out.setdefault(it.get("kind"), []).append(it)
    return out


def _index(items):
    return {(it.get("kind"), it.get("id")): it for it in items}


def _duplicates(items):
    seen, dups = set(), []
    for it in items:
        key = (it.get("kind"), it.get("id"))
        if key in seen: dups.append(key)
        seen.add(key)
    return dups


def _convert_tz(start_utc: str, tz_name: str):
    t = dt.datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
    if t.tzinfo is None: t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(ZoneInfo(tz_name)).isoformat()


# ----------------------------------------------------------------------------------------------- per-item mapping
def contact_target_stage(contact: dict, deals: list, stage_map: dict):
    """Purchased != form submitted. A contact lands in a won/customer stage ONLY with purchase evidence (a deal in a won stage).
    Lifecycle 'customer' without a won deal is mapped as a lead-equivalent and flagged."""
    won = [d for d in deals if str(d.get("stage", "")).lower() in PURCHASE_EVIDENCE_STAGES]
    if won:
        return stage_map.get(won[0]["stage"]) or stage_map.get("customer") or stage_map.get("won"), None
    key = LIFECYCLE_TO_STAGE_KEY.get(str(contact.get("lifecycle", "lead")).lower(), "lead")
    warn = None
    if key == "customer":
        key, warn = "lead", f"contact {contact.get('id')}: lifecycle 'customer' without purchase evidence (no won deal); not treated as purchased"
    return stage_map.get(key) or stage_map.get("lead"), warn


def _map_contact(it, plan, ctx):
    deals = [d for d in ctx["by_kind"].get("deal", []) if d.get("contact_id") == it.get("id")]
    stage_id, warn = contact_target_stage(it, deals, plan["stage_map"])
    consent = (it.get("consent") or {})
    withdrawn = str(consent.get("marketing", "none")).lower() in ("withdrawn", "revoked", "unsubscribed") or bool(it.get("opt_out"))
    existing = ctx["target"].get(("contact", it.get("id")))
    dnd = withdrawn or bool(existing and existing.get("dnd"))          # union: an import can only ADD suppression, never remove it
    fields = {}
    for src, tgt in plan["field_map"].items():
        if src in it and tgt not in PROTECTED_TARGET_FIELDS: fields[tgt] = it[src]
    tags = [plan["tag_map"].get(t, t) for t in (it.get("tags") or [])]
    tags += [f"form:{f}" for f in (it.get("form_submissions") or [])]  # a submission is a submission, never a purchase tag
    payload = {**fields, "tags": sorted(set(tags)), "pipelineStageId": stage_id, "dnd": dnd,
               "dnd_reason": ("source opt-out / withdrawn consent preserved" if withdrawn else ("destination already opted out; kept" if dnd else None)),
               "marketing_consent": ("withdrawn" if withdrawn else consent.get("marketing", plan["form_rules"]["consent_default"])),
               "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    notes = []
    if warn: notes.append(warn)
    if withdrawn: ctx["suppressed"].append(it.get("id"))
    if stage_id is None: return "unsupported", f"no stage mapping for contact {it.get('id')} (lifecycle {it.get('lifecycle')})", payload, notes
    return "mapped", None, payload, notes


def _map_deal(it, plan, ctx):
    if ("contact", it.get("contact_id")) not in ctx["source"]:
        return "skipped", f"deal {it.get('id')}: contact {it.get('contact_id')} not in source inventory", None, []
    stage_id = plan["stage_map"].get(it.get("stage"))
    if not stage_id: return "unsupported", f"deal stage '{it.get('stage')}' has no destination stage mapping", None, []
    cur = it.get("currency") or plan["currency"]["dest"]
    notes = []
    if cur != plan["currency"]["dest"]:
        if plan["currency"]["policy"] == "require_match":
            return "unsupported", f"deal {it.get('id')} currency {cur} != destination {plan['currency']['dest']} (policy require_match)", None, []
        notes.append(f"deal {it.get('id')}: currency {cur} preserved as-is; destination default {plan['currency']['dest']}; no FX conversion")
    payload = {"name": it.get("name"), "monetaryValue": it.get("amount"), "currency": cur, "pipelineStageId": stage_id,
               "contactExternalId": f"{plan['binding']['source_platform']}:{it.get('contact_id')}", "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, notes


def _map_form(it, plan, ctx):
    bad = [f for f in (it.get("fields") or []) if f.get("type") not in SUPPORTED_FORM_FIELDS]
    for f in bad:
        ctx["unsupported_fields"].append({"form": it.get("id"), "field": f.get("name"), "type": f.get("type"),
                                          "reason": f"form field type '{f.get('type')}' has no destination equivalent"})
    has_consent = any(f.get("type") == "checkbox" and "consent" in str(f.get("name", "")).lower() for f in it.get("fields") or []) or it.get("consent_field")
    notes = []
    if plan["form_rules"]["require_consent_field"] and not has_consent:
        notes.append(f"form {it.get('id')}: no explicit consent checkbox; destination form gets consent_default='{plan['form_rules']['consent_default']}' (never opt-in by default)")
    if bad and not plan["form_rules"]["allow_partial_forms"]:
        return "unsupported", f"form {it.get('id')} has unsupported field(s): " + ", ".join(f"{f.get('name')}:{f.get('type')}" for f in bad), None, notes
    payload = {"name": it.get("name"), "fields": [f for f in (it.get("fields") or []) if f.get("type") in SUPPORTED_FORM_FIELDS],
               "dropped_fields": [f.get("name") for f in bad], "consent_default": plan["form_rules"]["consent_default"],
               "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, notes


def _map_media(it, plan, ctx):
    if not it.get("available", True) or not it.get("url"):
        return "unsupported", f"media {it.get('id')} missing at source (not available / no url); dependants will be skipped", None, []
    payload = {"source_url": it.get("url"), "sha256": it.get("sha256"), "dest_path": plan["asset_map"].get(it.get("id"), f"migrated/{it.get('id')}"),
               "verify": "byte hash after copy", "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, []


def _map_page(it, plan, ctx):
    missing = [m for m in (it.get("media") or []) if ctx["disposition"].get(("media", m)) != "mapped"]
    if missing: return "skipped", f"page {it.get('id')} depends on unavailable media {missing}", None, []
    badforms = [f for f in (it.get("forms") or []) if ctx["disposition"].get(("form", f)) != "mapped"]
    if badforms: return "skipped", f"page {it.get('id')} embeds form(s) {badforms} that are not mapped", None, []
    payload = {"name": it.get("name"), "source_url": it.get("url"), "published": False, "publication": "disabled until independent review",
               "source_stays_live": plan["links"]["keep_source_live"], "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, []


def _map_calendar(it, plan, ctx):
    tz = it.get("tz") or plan["calendar"]["source_tz"]
    try: ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, TypeError): return "unsupported", f"calendar {it.get('id')} has unknown timezone '{tz}'", None, []
    payload = {"name": it.get("name"), "timezone": plan["calendar"]["dest_tz"], "source_timezone": tz, "source_booking_url": it.get("booking_url"),
               "source_booking_url_stays_valid": plan["calendar"]["keep_existing_bookings"], "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    if it.get("booking_url"): ctx["old_links"].append({"kind": "booking", "url": it["booking_url"], "stays_valid": True, "why": "source not edited; keep_existing_bookings"})
    return "mapped", None, payload, []


def _map_event(it, plan, ctx):
    if ctx["disposition"].get(("calendar", it.get("calendar_id"))) != "mapped":
        return "skipped", f"event {it.get('id')}: calendar {it.get('calendar_id')} not mapped", None, []
    if it.get("contact_id") and ctx["disposition"].get(("contact", it.get("contact_id"))) != "mapped":
        return "skipped", f"event {it.get('id')}: contact {it.get('contact_id')} not mapped", None, []
    cal = ctx["source"].get(("calendar", it.get("calendar_id"))) or {}
    src_tz = it.get("tz") or cal.get("tz") or plan["calendar"]["source_tz"]
    try:
        start_src, start_dest = _convert_tz(it["start_utc"], src_tz), _convert_tz(it["start_utc"], plan["calendar"]["dest_tz"])
    except Exception as e:
        return "unsupported", f"event {it.get('id')}: cannot interpret start ({e})", None, []
    payload = {"start_utc": it["start_utc"], "start_local_source": start_src, "start_local_dest": start_dest, "same_instant": True,
               "status": it.get("status", "confirmed"), "contactExternalId": f"{plan['binding']['source_platform']}:{it.get('contact_id')}",
               "calendarExternalId": f"{plan['binding']['source_platform']}:{it.get('calendar_id')}", "source_booking_link": it.get("booking_link"),
               "source_booking_link_stays_valid": True, "rebook": plan["calendar"]["rebook_existing"], "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    if it.get("booking_link"): ctx["old_links"].append({"kind": "event", "url": it["booking_link"], "stays_valid": True, "why": "existing booking kept at the same instant"})
    return "mapped", None, payload, []


def _map_link(it, plan, ctx):
    payload = {"source_url": it.get("url"), "target_url": it.get("target") or it.get("url"), "source_stays_live": plan["links"]["keep_source_live"],
               "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    ctx["old_links"].append({"kind": it.get("kind"), "url": it.get("url"), "stays_valid": True, "why": "keep_source_live; cutover is a separate reviewed step"})
    if it.get("kind") in ("redirect", "domain"): payload.update({"enabled": False, "activation": "disabled until independent review (publication)"})
    return "mapped", None, payload, []


def _map_pixel(it, plan, ctx):
    pid = it.get("pixel_id_ref") or it.get("pixel_id")
    if looks_like_secret(pid or "") or (it.get("access_token") and not _REF_OK.match(str(it.get("access_token")))):
        return "unsupported", f"pixel {it.get('id')} carries a token-like value; only references are migrated", None, []
    payload = {"provider": it.get("provider"), "pixel_id_ref": pid, "enabled": False, "consent_mode": plan["tracking"]["consent_mode"],
               "ip_anonymised": plan["tracking"]["ip_anonymised"], "activation": "disabled until independent review (pixels)",
               "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, []


def _map_workflow(it, plan, ctx):
    deps = [t for t in (it.get("templates") or []) if ctx["disposition"].get(("message_template", t)) != "mapped"]
    if deps: return "skipped", f"workflow {it.get('id')} references unmapped template(s) {deps}", None, []
    payload = {"name": it.get("name"), "triggers": [{**t, "enabled": False} for t in (it.get("triggers") or [])], "enabled": False,
               "activation": "disabled until independent review (workflows)", "suppression": "honours dnd / withdrawn consent at run time",
               "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, []


def _map_template(it, plan, ctx):
    if looks_like_secret(_canon(it)): return "unsupported", f"message template {it.get('id')} contains a key-like value", None, []
    body = it.get("body") if plan["privacy"]["export_messages_bodies"] or it.get("is_template", True) else "[body not exported: privacy.export_messages_bodies=false]"
    payload = {"name": it.get("name"), "channel": it.get("channel", "email"), "body": body, "enabled": False,
               "activation": "disabled until independent review (messages)", "externalId": f"{plan['binding']['source_platform']}:{it.get('id')}"}
    return "mapped", None, payload, []


def _map_simple(it, plan, ctx):
    k = it.get("kind")
    if k == "tag": payload = {"name": plan["tag_map"].get(it.get("name"), it.get("name"))}
    elif k == "pipeline_stage":
        tgt = plan["stage_map"].get(it.get("id")) or plan["stage_map"].get(it.get("name"))
        if not tgt: return "unsupported", f"pipeline stage '{it.get('name') or it.get('id')}' has no destination stage mapping", None, []
        payload = {"source_stage": it.get("id"), "dest_stage_id": tgt}
    else:  # custom_field
        payload = {"name": it.get("name"), "dataType": it.get("type", "TEXT"), "target_key": plan["field_map"].get(it.get("name"), it.get("name"))}
    payload["externalId"] = f"{plan['binding']['source_platform']}:{it.get('id')}"
    return "mapped", None, payload, []


_MAPPERS = {"contact": _map_contact, "deal": _map_deal, "form": _map_form, "media": _map_media, "page": _map_page, "calendar": _map_calendar,
            "event": _map_event, "link": _map_link, "redirect": _map_link, "domain": _map_link, "pixel": _map_pixel, "workflow": _map_workflow,
            "message_template": _map_template, "tag": _map_simple, "pipeline_stage": _map_simple, "custom_field": _map_simple}


# ----------------------------------------------------------------------------------------------- dry run
def dry_run(plan: dict, snapshot: dict, target_snapshot: dict | None = None, now=None) -> dict:
    """Account for every source item. Returns a report; `ok` is False when anything fails closed (binding mismatch,
    invalid plan, duplicate ids). Never touches the source, never writes anywhere."""
    blocked = validate_plan(plan)
    b = plan.get("binding") or {}
    if snapshot.get("tenant_id") != b.get("tenant_id"): blocked.append(f"tenant mismatch: snapshot {snapshot.get('tenant_id')!r} vs plan {b.get('tenant_id')!r}")
    if snapshot.get("source_account_id") != b.get("source_account_id"): blocked.append(f"source account mismatch: snapshot {snapshot.get('source_account_id')!r} vs plan {b.get('source_account_id')!r}")
    if snapshot.get("source_platform") and snapshot.get("source_platform") != b.get("source_platform"): blocked.append("source platform mismatch")
    if target_snapshot is not None:
        if target_snapshot.get("location_id") != b.get("dest_location_id"): blocked.append(f"destination location mismatch: target {target_snapshot.get('location_id')!r} vs plan {b.get('dest_location_id')!r}")
        if target_snapshot.get("tenant_id") not in (None, b.get("tenant_id")): blocked.append("destination tenant mismatch")
    items = list(snapshot.get("items") or [])
    dups = _duplicates(items)
    if dups: blocked.append("duplicate source ids: " + ", ".join(f"{k}:{i}" for k, i in dups))
    if snapshot.get("truncated"): blocked.append("the source export was cut short at its row limit (" + ", ".join(map(str, snapshot["truncated"])) + "): a partial export can't be planned from")
    blocked += find_secret_like({"snapshot_meta": {k: v for k, v in snapshot.items() if k != "items"}}, "snapshot")

    report = {"ok": False, "status": "refused" if blocked else "ok", "blocked": blocked, "plan_id": plan.get("plan_id"), "mapping_version": mapping_version(plan),
              "source_hash": snapshot_hash(snapshot), "taken_at": snapshot.get("taken_at"), "ran_at": _iso(_now(now)),
              "fixture": {"label": snapshot.get("label"), "controlled": bool(snapshot.get("controlled")), "evidence": snapshot.get("evidence")},
              "target_versions": {"plan": VERSION, "dest_platform": b.get("dest_platform"), "dest_api_version": GHL_API_VERSION if b.get("dest_platform") == "ghl" else "unknown",
                                  "dest_location_id": b.get("dest_location_id"), "mapping_version": mapping_version(plan),
                                  "dest_snapshot_version": (target_snapshot or {}).get("version")},
              "rights": {"source_access": "read_only", "source_edits": 0, "licence_ref": b.get("licence_ref") or None,
                         "destination_writes_in_dry_run": 0, "credentials": "Builder-held references only; none in this plan", "requires": list(REQUIRES),
                         "outgoing_actions_in_dry_run": 0},
              "counts": {}, "items": [], "unsupported": [], "skipped": [], "unsupported_form_fields": [], "diff": {"create": 0, "update": 0, "noop": 0, "by_kind": {}},
              "dependencies": [], "disabled_by_default": [], "suppressed_contacts": [], "old_links": [], "no_silent_loss": False,
              "not_exported": list(snapshot.get("not_exported") or []),      # kinds the source export didn't read: not in this count, so they can't look migrated
              "warnings": [f"not read from the source: {x.get('kind')} ({x.get('reason')})" for x in (snapshot.get("not_exported") or [])]}
    if blocked:
        report["counts"] = {"total": len(items), "mapped": 0, "unsupported": 0, "skipped": 0}
        return report

    ctx = {"by_kind": _items_by_kind(items), "source": _index(items), "target": _index((target_snapshot or {}).get("items") or []),
           "disposition": {}, "unsupported_fields": [], "suppressed": [], "old_links": []}
    ordered = sorted(items, key=lambda it: (APPLY_ORDER.get(it.get("kind"), 999), str(it.get("id"))))
    counts = {"total": len(items), "mapped": 0, "unsupported": 0, "skipped": 0}
    for it in ordered:
        kind = it.get("kind")
        if kind not in _MAPPERS:
            disp, reason, payload, notes = "unsupported", f"item kind '{kind}' is not supported by this plan", None, []
        else:
            disp, reason, payload, notes = _MAPPERS[kind](it, plan, ctx)
        ctx["disposition"][(kind, it.get("id"))] = disp
        counts[disp] += 1
        entry = {"kind": kind, "id": it.get("id"), "disposition": disp, "reason": reason}
        if payload is not None:
            entry["payload"] = payload
            existing = ctx["target"].get((kind, it.get("id")))
            if existing is None: op = "create"
            else: op = "noop" if all(existing.get(k) == v for k, v in payload.items() if k != "externalId") else "update"
            entry["diff"] = op
            report["diff"][op] += 1
            report["diff"]["by_kind"].setdefault(kind, {"create": 0, "update": 0, "noop": 0})[op] += 1
        if kind in DISABLED_BY_DEFAULT and disp == "mapped":
            report["disabled_by_default"].append({"kind": kind, "id": it.get("id"), "class": DISABLED_BY_DEFAULT[kind], "enabled": False,
                                                  "until": "independent review record for this class"})
        report["items"].append(entry)
        if disp == "unsupported": report["unsupported"].append({"kind": kind, "id": it.get("id"), "reason": reason})
        if disp == "skipped": report["skipped"].append({"kind": kind, "id": it.get("id"), "reason": reason})
        report["warnings"] += notes
        for dep_key, dep_field in (("deal", "contact_id"), ("event", "calendar_id"), ("event", "contact_id")):
            if kind == dep_key and it.get(dep_field):
                report["dependencies"].append({"kind": kind, "id": it.get("id"), "depends_on": {"kind": dep_field[:-3], "id": it.get(dep_field)}})
        for dep_field, dep_kind in (("media", "media"), ("forms", "form"), ("templates", "message_template")):
            for d in it.get(dep_field) or []: report["dependencies"].append({"kind": kind, "id": it.get("id"), "depends_on": {"kind": dep_kind, "id": d}})
    report["counts"] = {**counts, "by_kind": {k: len(v) for k, v in ctx["by_kind"].items()}}
    report["unsupported_form_fields"] = ctx["unsupported_fields"]
    report["suppressed_contacts"] = ctx["suppressed"]
    report["old_links"] = ctx["old_links"]
    report["no_silent_loss"] = counts["mapped"] + counts["unsupported"] + counts["skipped"] == counts["total"] == len(report["items"])
    report["ok"] = report["no_silent_loss"]
    if not report["ok"]: report["status"] = "refused"; report["blocked"].append("accounting mismatch: not every source item has a disposition")
    return report


# ----------------------------------------------------------------------------------------------- approval records
def approval_record(plan: dict, dry_report: dict, *, approved_by: str, role: str, builder_clearance: bool, authority: str,
                    backup_verified: bool, rollback_acknowledged: bool, ttl_hours: float = DEFAULT_APPROVAL_TTL_H, now=None) -> dict:
    """An explicit approval is a pinned record: who, which plan, which source hash, which tenant/location, until when.
    It carries the gates apply() checks; it is data, not a credential."""
    t = _now(now)
    return {"approval_id": "apr_" + uuid.uuid4().hex[:10], "plan_id": plan.get("plan_id"), "source_hash": dry_report.get("source_hash"),
            "mapping_version": dry_report.get("mapping_version"), "tenant_id": plan["binding"]["tenant_id"], "dest_location_id": plan["binding"]["dest_location_id"],
            "approved_by": approved_by, "role": role, "authority": authority, "builder_clearance": bool(builder_clearance),
            "backup_verified": bool(backup_verified), "rollback_acknowledged": bool(rollback_acknowledged),
            "approved_at": _iso(t), "expires_at": _iso(t + ttl_hours * 3600), "revoked_at": None, "revoked_by": None, "revoke_reason": None,
            "dry_run_ok": bool(dry_report.get("ok")), "dry_run_counts": dry_report.get("counts")}


def revoke_approval(approval: dict, by: str, reason: str, now=None) -> dict:
    a = dict(approval); a.update({"revoked_at": _iso(_now(now)), "revoked_by": by, "revoke_reason": reason}); return a


def check_approval(plan: dict, snapshot: dict, approval, now=None) -> list:
    """Why apply() must refuse. Empty list = approval is live for this plan + this exact source."""
    if not isinstance(approval, dict) or not approval.get("approval_id"): return ["no explicit approval record"]
    r = []
    if approval.get("plan_id") != plan.get("plan_id"): r.append("approval is for a different plan")
    if approval.get("tenant_id") != plan["binding"]["tenant_id"]: r.append("approval tenant != plan tenant")
    if approval.get("dest_location_id") != plan["binding"]["dest_location_id"]: r.append("approval destination location != plan destination location")
    if approval.get("mapping_version") != mapping_version(plan): r.append("plan mappings changed after approval")
    if not approval.get("dry_run_ok"): r.append("approval was recorded on a dry run that was not ok")
    if not approval.get("builder_clearance"): r.append("Builder clearance missing")
    if not approval.get("authority"): r.append("approving authority missing")
    if not approval.get("backup_verified"): r.append("non-destructive backup/restore not verified")
    if not approval.get("rollback_acknowledged"): r.append("rollback plan not acknowledged")
    if approval.get("revoked_at"): r.append(f"approval revoked by {approval.get('revoked_by')}: {approval.get('revoke_reason')}")
    try:
        exp = dt.datetime.fromisoformat(approval.get("expires_at"))
        if exp.timestamp() <= _now(now): r.append(f"approval expired at {approval.get('expires_at')}")
    except Exception: r.append("approval has no valid expiry")
    cur = snapshot_hash(snapshot)
    if approval.get("source_hash") != cur: r.append(f"source hash drift: approved {str(approval.get('source_hash'))[:12]}... current {cur[:12]}...; re-run dry run and re-approve")
    return r


# ----------------------------------------------------------------------------------------------- journal (resume / cancel)
def new_journal(plan_id: str) -> dict:
    return {"plan_id": plan_id, "entries": {}, "cancelled_at": None, "cancel_reason": None}


def record_result(journal: dict, idempotency_key: str, status: str, native_id=None, readback=None, error=None, now=None) -> dict:
    """What the Builder's executor reports back per action: done (with the native id + readback), failed, timeout or crash."""
    journal["entries"][idempotency_key] = {"status": status, "native_id": native_id, "readback": readback, "error": error, "at": _iso(_now(now))}
    return journal


def cancel_run(journal: dict, reason: str, now=None) -> dict:
    journal["cancelled_at"] = _iso(_now(now)); journal["cancel_reason"] = reason; return journal


def idempotency_key(plan_id: str, kind: str, source_id) -> str:
    return _sha({"plan": plan_id, "kind": kind, "id": source_id})[:24]


# ----------------------------------------------------------------------------------------------- apply (action list only)
def apply(plan: dict, snapshot: dict, approval, *, target_snapshot=None, journal=None, now=None) -> dict:
    """Refuses without a live approval. Otherwise returns the ordered action list. Every item is `outgoing: True`
    (it would touch the destination when the Builder executes it) and nothing is executed here. With a journal, actions
    already done (native id + readback recorded) are not re-issued; timeouts/failures/crashes come back as retries with
    the SAME idempotency key and a verify-first readback so a half-applied item is found, not duplicated."""
    refusals = check_approval(plan, snapshot, approval, now=now)
    if journal and journal.get("cancelled_at"):
        refusals.append(f"run cancelled at {journal['cancelled_at']}: {journal.get('cancel_reason')}")
    if refusals:
        done = [k for k, e in ((journal or {}).get("entries") or {}).items() if e.get("status") == "done"]
        return {"ok": False, "status": "refused", "reasons": refusals, "actions": [], "network": "none", "plan_id": plan.get("plan_id"),
                "completed_actions": done, "rollback": plan.get("rollback") if done else []}
    report = dry_run(plan, snapshot, target_snapshot=target_snapshot, now=now)
    if not report["ok"]:
        return {"ok": False, "status": "refused", "reasons": ["dry run not ok"] + report["blocked"], "actions": [], "network": "none", "plan_id": plan.get("plan_id")}
    entries = (journal or {}).get("entries") or {}
    actions, seq = [], 0
    src = plan["binding"]["source_platform"]
    for step in plan["backup"]:
        seq += 1
        actions.append({"seq": seq, "phase": "backup_verify", "op": step["op"], "what": step["what"], "outgoing": True, "non_destructive": True,
                        "verify": step.get("verify"), "requires": list(REQUIRES), "idempotency_key": idempotency_key(plan["plan_id"], "backup", step["step"]),
                        "status": "pending", "enabled": True})
    for entry in report["items"]:
        if entry["disposition"] != "mapped": continue
        kind, sid = entry["kind"], entry["id"]
        key = idempotency_key(plan["plan_id"], kind, sid)
        prev = entries.get(key)
        seq += 1
        act = {"seq": seq, "phase": "import", "op": f"{entry['diff']}_{kind}", "kind": kind, "source_id": sid, "external_id": f"{src}:{sid}",
               "idempotency_key": key, "payload": entry["payload"], "outgoing": True, "requires": list(REQUIRES),
               "enabled": kind not in DISABLED_BY_DEFAULT, "activation": (f"disabled until independent review ({DISABLED_BY_DEFAULT[kind]})" if kind in DISABLED_BY_DEFAULT else None),
               "readback": {"op": "get_by_external_id", "kind": kind, "external_id": f"{src}:{sid}", "expect": {k: v for k, v in entry["payload"].items() if k in ("externalId", "dnd", "pipelineStageId", "enabled")}},
               "status": "pending", "native_id": None, "attempt": 1}
        if prev:
            if prev.get("status") == "done" and prev.get("native_id") and (prev.get("readback") or {}).get("externalId") == f"{src}:{sid}":
                act.update({"status": "already_applied", "native_id": prev["native_id"], "skip": True, "why": "journal has native id + matching readback"})
            elif prev.get("status") == "done":
                act.update({"status": "verify_required", "verify_first": True, "why": "journal says done but readback is missing or mismatched; read back before any write"})
            else:
                act.update({"status": "retry", "verify_first": True, "attempt": 2, "why": f"previous attempt {prev.get('status')}: {prev.get('error') or 'no detail'}; same idempotency key, readback first"})
        actions.append(act)
    seq += 1
    actions.append({"seq": seq, "phase": "verify", "op": "readback_all", "what": "read every created/updated item back by external id and compare to payload", "outgoing": True,
                    "requires": list(REQUIRES), "idempotency_key": idempotency_key(plan["plan_id"], "verify", "all"), "status": "pending", "enabled": True})
    seq += 1
    actions.append({"seq": seq, "phase": "verify", "op": "source_untouched_check", "what": "source hash equals approved hash", "expect_hash": approval["source_hash"],
                    "outgoing": True, "requires": list(REQUIRES), "idempotency_key": idempotency_key(plan["plan_id"], "verify", "source"), "status": "pending", "enabled": True})
    inverse = []
    for a in actions:
        if a.get("phase") != "import": continue
        if a["op"].startswith("create"): inverse.append({"op": "delete_by_external_id", "kind": a["kind"], "external_id": a["external_id"], "native_id": a.get("native_id"), "outgoing": True})
        elif a["op"].startswith("update"): inverse.append({"op": "restore_from_backup", "kind": a["kind"], "external_id": a["external_id"], "outgoing": True})
    return {"ok": True, "status": "action_list", "plan_id": plan["plan_id"], "approval_id": approval["approval_id"], "source_hash": approval["source_hash"],
            "network": "none (ordered action list only; execution needs builder_credentials)", "requires": list(REQUIRES), "actions": actions,
            "pending": sum(1 for a in actions if a["status"] in ("pending", "retry", "verify_required")),
            "pending_imports": sum(1 for a in actions if a["phase"] == "import" and a["status"] in ("pending", "retry", "verify_required")),
            "already_applied": sum(1 for a in actions if a["status"] == "already_applied"),
            "disabled_by_default": report["disabled_by_default"], "suppressed_contacts": report["suppressed_contacts"], "old_links": report["old_links"],
            "rollback": {"plan_steps": plan["rollback"], "per_action_inverse": inverse}, "dry_run": {k: report[k] for k in ("counts", "diff", "unsupported", "skipped", "warnings")}}


# ----------------------------------------------------------------------------------------------- DEMO fixture (controlled)
def demo_snapshot(tenant_id="t_demo", source_account_id="hs_DEMO_account", now=None) -> dict:
    """CONTROLLED DEMO inventory: fictional HubSpot-shaped items, built from the mock adapter plus static funnel assets.
    Labelled so no report can read as live HubSpot proof."""
    from .adapters import mock
    hs = mock("hubspot")
    inv = hs.export_inventory()
    have = {(i["kind"], i["id"]) for i in inv["items"]}
    items = list(inv["items"])
    if ("contact", "hs_DEMO_c1") not in have:
        items += [{"kind": "contact", "id": "hs_DEMO_c1", "email": "ava.brooks@example.com", "firstname": "Ava", "lastname": "Brooks", "lifecycle": "lead",
                   "tags": ["webinar"], "form_submissions": ["hs_DEMO_form1"], "consent": {"marketing": "granted"}, "opt_out": False},
                  {"kind": "contact", "id": "hs_DEMO_c2", "email": "leo.marsh@example.com", "firstname": "Leo", "lastname": "Marsh", "lifecycle": "customer",
                   "tags": [], "consent": {"marketing": "granted"}, "opt_out": False},
                  {"kind": "contact", "id": "hs_DEMO_c3", "email": "maya.okafor@example.com", "firstname": "Maya", "lastname": "Okafor", "lifecycle": "lead",
                   "tags": ["webinar"], "consent": {"marketing": "withdrawn", "withdrawn_at": "2026-10-01T09:00:00Z"}, "opt_out": True},
                  {"kind": "deal", "id": "hs_DEMO_d1", "contact_id": "hs_DEMO_c2", "name": "DEMO 12-week", "amount": 3000, "currency": "GBP", "stage": "closedwon"},
                  {"kind": "deal", "id": "hs_DEMO_d2", "contact_id": "hs_DEMO_c1", "name": "DEMO strategy call", "amount": 0, "currency": "GBP", "stage": "appointmentscheduled"}]
    items += [
        {"kind": "custom_field", "id": "hs_DEMO_f_budget", "name": "budget_band", "type": "TEXT"},
        {"kind": "tag", "id": "hs_DEMO_tag_webinar", "name": "webinar"},
        {"kind": "pipeline_stage", "id": "appointmentscheduled", "name": "Appointment scheduled"},
        {"kind": "pipeline_stage", "id": "closedwon", "name": "Closed won"},
        {"kind": "media", "id": "hs_DEMO_m1", "url": "https://files.example.com/DEMO/hero.jpg", "available": True, "sha256": "demo"},
        {"kind": "form", "id": "hs_DEMO_form1", "name": "DEMO webinar registration",
         "fields": [{"name": "email", "type": "email", "required": True}, {"name": "first_name", "type": "text"}, {"name": "marketing_consent", "type": "checkbox"}]},
        {"kind": "page", "id": "hs_DEMO_p1", "name": "DEMO webinar page", "url": "https://demo.example.com/webinar", "media": ["hs_DEMO_m1"], "forms": ["hs_DEMO_form1"], "published": True},
        {"kind": "calendar", "id": "hs_DEMO_cal1", "name": "DEMO strategy call", "tz": "America/New_York", "booking_url": "https://meetings.example.com/DEMO/strategy"},
        {"kind": "event", "id": "hs_DEMO_ev1", "calendar_id": "hs_DEMO_cal1", "contact_id": "hs_DEMO_c1", "start_utc": "2026-11-20T15:00:00Z",
         "booking_link": "https://meetings.example.com/DEMO/strategy/ev1"},
        {"kind": "link", "id": "hs_DEMO_l1", "url": "https://demo.example.com/go/webinar", "target": "https://demo.example.com/webinar"},
        {"kind": "redirect", "id": "hs_DEMO_r1", "url": "https://demo.example.com/old", "target": "https://demo.example.com/webinar"},
        {"kind": "domain", "id": "hs_DEMO_dom1", "url": "demo.example.com"},
        {"kind": "pixel", "id": "hs_DEMO_px1", "provider": "meta", "pixel_id_ref": "vault://t_demo/meta/pixel_id"},
        {"kind": "message_template", "id": "hs_DEMO_tpl1", "name": "DEMO reminder", "channel": "email", "body": "DEMO: your call is tomorrow.", "is_template": True},
        {"kind": "workflow", "id": "hs_DEMO_wf1", "name": "DEMO reminder flow", "triggers": [{"type": "form_submitted", "form": "hs_DEMO_form1"}], "templates": ["hs_DEMO_tpl1"]},
    ]
    return {"label": "DEMO", "controlled": True, "evidence": inv["evidence"], "tenant_id": tenant_id, "source_platform": "hubspot",
            "source_account_id": source_account_id, "taken_at": _iso(_now(now)), "items": items}


def demo_plan(tenant_id="t_demo", source_account_id="hs_DEMO_account", dest_location_id="loc_DEMO_ghl", now=None) -> dict:
    """Plan matching demo_snapshot: HubSpot stages -> the MockGHL DEMO pipeline stage ids."""
    return new_plan(tenant_id, "hubspot", source_account_id, dest_location_id, licence_ref="builder://licence/DEMO-readonly-export",
                    stage_map={"appointmentscheduled": "stg_booked", "qualifiedtobuy": "stg_qualified", "presentationscheduled": "stg_booked",
                               "decisionmakerboughtin": "stg_qualified", "contractsent": "stg_qualified", "closedwon": "stg_won", "closedlost": "stg_lost",
                               "lead": "stg_new", "qualified": "stg_qualified", "customer": "stg_won"},
                    calendar={"source_tz": "America/New_York", "dest_tz": "Europe/London"}, currency={"dest": "GBP"},
                    secret_refs={"ghl_private_token": "vault://t_demo/ghl/private_token", "hubspot_readonly_token": "vault://t_demo/hubspot/readonly_export"},
                    label="DEMO HubSpot -> GHL migration (controlled fixture)", now=now)
