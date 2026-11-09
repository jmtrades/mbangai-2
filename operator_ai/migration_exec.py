"""The executor for an approved migration plan: the only code that writes migration.apply's action list into a destination.

migration.py plans, dry-runs and refuses; it never writes. This module takes the same approval record and the same journal:
  * no live approval, no write (migration.apply refuses, and that refusal is final here);
  * no backup receipt, no write;
  * imported workflows, messages, pixels and publication stay disabled: they are never sent to the destination;
  * every write has a stable idempotency key and is read back by external id before it counts as done;
  * a timeout is an unknown outcome: the run stops and is held. The next run reads back first and writes again only if the item is really absent;
  * a kind this destination can't write is reported as not written, never as done.

GhlDestination's request shapes follow the LeadConnector v2 API as documented; they have NOT been exercised against a real account,
so migration_proof stays False. HubSpot stays a read-only source: adapters/hubspot_live.py has no write path and this module doesn't add one.
"""
from __future__ import annotations

import httpx

from . import migration as M, settings

NATIVE_CONTACT_KEYS = ("firstName", "lastName", "name", "email", "phone", "address1", "city", "state", "postalCode", "country", "timezone", "website", "source", "tags", "dnd")


class DestinationTimeout(Exception):
    """The destination may or may not have applied the write."""


class ControlledDestination:
    """A labelled in-memory destination for tests. Not an account: nothing here is evidence about a real provider."""
    label = "CONTROLLED TEST DESTINATION (not a real account)"; controlled = True
    KINDS = ("tag", "custom_field", "contact")

    def __init__(self):
        self.rows, self.writes, self.fail_next, self._n = {}, [], None, 0

    def read(self, kind, external_id, payload):
        return self.rows.get((kind, external_id))

    def write(self, kind, external_id, payload, key):
        f, self.fail_next = self.fail_next, None
        if f == "timeout_before": raise DestinationTimeout("timed out before the destination applied it")
        if f == "error": raise RuntimeError("destination refused")
        self._n += 1; row = {**payload, "id": f"native-{self._n}", "externalId": external_id}
        self.rows[(kind, external_id)] = row; self.writes.append({"kind": kind, "external_id": external_id, "key": key, "payload": payload})
        if f == "timeout_after": raise DestinationTimeout("the answer was lost after the destination applied it")
        return row


class GhlDestination:
    label = "HighLevel location (official API)"; controlled = False
    KINDS = ("tag", "custom_field", "contact")

    def __init__(self, location_id, client=None):
        if not settings.get("live_migration_enabled"): raise PermissionError("Live migration writes are switched off for this workspace.")
        from .adapters import ghl
        self.location, self.c = location_id, client or ghl.adapter()

    def _call(self, method, path, **kw):
        try: return self.c._req(method, path, **kw) or {}
        except httpx.TimeoutException as e: raise DestinationTimeout(type(e).__name__)

    def read(self, kind, external_id, payload):
        if kind == "contact":
            email = str(payload.get("email") or "").lower()
            if not email: return None
            rows = self._call("GET", "/contacts/", params={"locationId": self.location, "query": email, "limit": 5}).get("contacts") or []
            hit = next((r for r in rows if str(r.get("email") or "").lower() == email), None)
            return {**hit, "externalId": external_id} if hit else None
        path = {"tag": "tags", "custom_field": "customFields"}[kind]
        rows = self._call("GET", f"/locations/{self.location}/{path}").get("tags" if kind == "tag" else "customFields") or []
        hit = next((r for r in rows if r.get("name") == payload.get("name")), None)
        return {**hit, "externalId": external_id} if hit else None

    def write(self, kind, external_id, payload, key):
        if kind == "contact":
            body = {k: payload[k] for k in NATIVE_CONTACT_KEYS if payload.get(k) not in (None, "")}
            if payload.get("dnd"): body["dnd"] = True      # suppression only ever goes one way
            else: body.pop("dnd", None)
            custom = [{"key": k, "field_value": v} for k, v in sorted(payload.items())
                      if k not in NATIVE_CONTACT_KEYS and k not in ("externalId", "dnd_reason", "marketing_consent", "pipelineStageId") and v not in (None, "")]
            if custom: body["customFields"] = custom
            r = self._call("POST", "/contacts/upsert", json={**body, "locationId": self.location})
            return {**(r.get("contact") or {}), "externalId": external_id}
        if kind == "tag":
            r = self._call("POST", f"/locations/{self.location}/tags", json={"name": payload.get("name")})
            return {**(r.get("tag") or {}), "externalId": external_id}
        r = self._call("POST", f"/locations/{self.location}/customFields", json={"name": payload.get("name"), "dataType": payload.get("dataType") or "TEXT"})
        return {**(r.get("customField") or {}), "externalId": external_id}


def execute(plan, snapshot, approval, journal, dest, *, backup_receipt=None, target_snapshot=None, now=None):
    """Runs the approved action list against dest. Returns what happened, item by item. Stops at the first unclear or failed write."""
    res = M.apply(plan, snapshot, approval, target_snapshot=target_snapshot, journal=journal, now=now)
    out = {"plan_id": plan.get("plan_id"), "destination": getattr(dest, "label", type(dest).__name__), "controlled": bool(getattr(dest, "controlled", False)), "migration_proof": False,
           "written": [], "reconciled": [], "already_applied": [], "disabled": [], "not_written_unsupported": [], "held": None, "failed": None}
    if not res["ok"]: return {**out, "status": "refused", "reasons": res.get("reasons") or []}
    if not (backup_receipt or {}).get("verified"): return {**out, "status": "refused", "reasons": ["no verified backup receipt: nothing was written"]}
    for act in res["actions"]:
        if act.get("phase") != "import": continue
        key, kind, xid = act["idempotency_key"], act["kind"], act["external_id"]
        if journal.get("cancelled_at"): return {**out, "status": "cancelled", "reasons": [str(journal.get("cancel_reason"))]}
        if act.get("skip"): out["already_applied"].append(xid); continue
        if not act.get("enabled", True): out["disabled"].append(xid); continue
        if kind not in dest.KINDS: out["not_written_unsupported"].append(xid); continue
        payload = act["payload"]
        try:
            if act.get("verify_first"):
                seen = dest.read(kind, xid, payload)
                if seen:
                    M.record_result(journal, key, "done", native_id=seen.get("id"), readback={"externalId": xid}, now=now); out["reconciled"].append(xid); continue
            row = dest.write(kind, xid, payload, key)
            seen = dest.read(kind, xid, payload)
        except DestinationTimeout as e:
            M.record_result(journal, key, "timeout", error=str(e)[:160], now=now); out["held"] = {"item": xid, "why": "outcome unknown: read back on the next run, never repeated blind"}
            return {**out, "status": "held"}
        except Exception as e:
            M.record_result(journal, key, "failed", error=type(e).__name__, now=now); out["failed"] = {"item": xid, "why": type(e).__name__}
            return {**out, "status": "failed"}
        if not seen:
            M.record_result(journal, key, "failed", error="not found on read-back", now=now); out["failed"] = {"item": xid, "why": "not found on read-back"}
            return {**out, "status": "failed"}
        M.record_result(journal, key, "done", native_id=(seen.get("id") or row.get("id")), readback={"externalId": xid}, now=now); out["written"].append(xid)
    return {**out, "status": "completed"}
