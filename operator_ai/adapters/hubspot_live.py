"""Read-only HubSpot export for the migration planner. It only ever sends GET; nothing here can change a HubSpot account.

It reads contacts, deals, deal stages, custom contact properties and forms, and returns them in migration.py's snapshot shape. An export cut short by a
limit says so (`truncated`), and migration.dry_run refuses it. Anything it doesn't read is named in `not_exported`, so a missing kind can't look like an empty one.
Opt-out is copied as HubSpot states it. "Not opted out" is never turned into consent, and an unknown opt-out stays unknown.

Needs the owner's box-only switch live_hubspot_enabled and a private-app token holding read scopes only. Nothing here has been run against a real HubSpot account;
the tests use a fake at the network boundary. The mock in hubspot.py stays the DEMO fixture.
"""
import time
from .. import connections, settings
from ..live import net

BASE = "https://api.hubapi.com"
CAPABILITIES = {"mode": "LIVE_READ_ONLY", "mock": False, "live": True, "live_export": True, "live_import": False, "read_only_inventory": True, "migration_proof": False,
                "label": "Read-only HubSpot export (GET only)", "evidence": "read-only export; says nothing about any import into a destination"}
FIELD_TYPES = {"email": "email", "phone": "phone", "mobile_phone": "phone", "single_line_text": "text", "multi_line_text": "textarea", "dropdown": "select", "radio": "radio",
               "single_checkbox": "checkbox", "multiple_checkboxes": "checkbox", "number": "number", "datepicker": "date"}    # anything else keeps its own name, so the dry run reports it
PROP_TYPES = {"string": "TEXT", "number": "NUMERICAL", "date": "DATE", "datetime": "DATE", "enumeration": "SINGLE_OPTIONS", "bool": "CHECKBOX"}
NOT_READ = {"workflow": "HubSpot workflows", "page": "landing and website pages", "media": "file manager", "message_template": "marketing email templates",
            "calendar": "meeting links", "event": "meetings", "link": "tracking URLs", "redirect": "URL redirects", "domain": "connected domains", "pixel": "tracking codes", "tag": "HubSpot has no contact tags; lists aren't read"}
MAX_CUSTOM_PROPS = 100
PAGE = 100


class NotLive(ValueError): pass
class ExportError(ValueError): pass


def gates():
    r = []
    if settings.get("live_hubspot_enabled", False) is not True: r.append("owner switch live_hubspot_enabled is OFF")
    try:
        if not connections.get("hubspot").get("token"): r.append("no HubSpot private-app token in this workspace's vault")
    except Exception: r.append("workspace vault unavailable")
    return {"ok": not r, "reasons": r}


class _Reader:
    def __init__(self, token, tenant):
        self.token, self.tenant, self.calls = token, tenant, []
    def get(self, path, params=None):
        self.calls.append(path)
        try: return net.request("GET", BASE + path, tenant=self.tenant, params=params, headers={"Authorization": f"Bearer {self.token}"}, rate=8.0).json()
        except net.LiveError as e:   # the status only: a response body isn't repeated into errors
            raise ExportError(f"HubSpot didn't answer {path} (HTTP {e.status or 'no answer'}). The export stopped and nothing was kept.") from None
        except ValueError:
            raise ExportError(f"HubSpot's answer to {path} wasn't readable. The export stopped and nothing was kept.") from None
    def pages(self, path, params, limit):
        """Up to `limit` rows, following paging. Returns (rows, truncated)."""
        rows, after = [], None
        while True:
            j = self.get(path, {**params, "limit": PAGE, **({"after": after} if after else {})})
            rows += j.get("results") or []
            after = ((j.get("paging") or {}).get("next") or {}).get("after")
            if not after: return rows, False
            if len(rows) >= limit: return rows[:limit], True


def _optout(props):
    v = str(props.get("hs_email_optout") if props.get("hs_email_optout") is not None else "").strip().lower()
    return True if v == "true" else (False if v == "false" else None)


def _contact(r, custom):
    p = r.get("properties") or {}
    opt = _optout(p)
    it = {"kind": "contact", "id": str(r.get("id")), "email": p.get("email"), "firstname": p.get("firstname"), "lastname": p.get("lastname"), "lifecycle": p.get("lifecyclestage") or "lead", "tags": [], "opt_out": opt}
    if opt is True: it["consent"] = {"marketing": "withdrawn"}
    if opt is None: it["opt_out_unknown"] = True
    for name in custom:
        if p.get(name) not in (None, "") and name not in it: it[name] = p[name]
    return it


def _deal(r):
    p = r.get("properties") or {}
    links = (((r.get("associations") or {}).get("contacts") or {}).get("results")) or []
    try: amount = float(p["amount"]) if p.get("amount") not in (None, "") else None
    except (TypeError, ValueError): amount = None
    return {"kind": "deal", "id": str(r.get("id")), "contact_id": str(links[0]["id"]) if links else None, "name": p.get("dealname"), "amount": amount, "currency": p.get("deal_currency_code"),
            "stage": p.get("dealstage"), "pipeline": p.get("pipeline"), **({"other_contacts": [str(x["id"]) for x in links[1:]]} if len(links) > 1 else {})}


def _form(r):
    fields = []
    for g in r.get("fieldGroups") or []:
        for f in g.get("fields") or []:
            ft = str(f.get("fieldType") or "")
            fields.append({"name": f.get("name"), "type": FIELD_TYPES.get(ft, ft), "required": bool(f.get("required"))})
    return {"kind": "form", "id": str(r.get("id")), "name": r.get("name"), "fields": fields}


def export(tenant_id, expected_account, *, max_rows=5000, now=None):
    """One GET-only snapshot. The connected account must be the one the plan names, and that's checked before any record is read."""
    g = gates()
    if not g["ok"]: raise NotLive("HubSpot export is off: " + "; ".join(g["reasons"]))
    rd = _Reader(connections.get("hubspot")["token"], tenant_id)
    portal = rd.get("/account-info/v3/details").get("portalId")
    if portal is None or str(portal) != str(expected_account):
        raise ExportError("The connected HubSpot account isn't the one this plan names, so no records were read.")
    items, truncated, not_exported = [], [], [{"kind": k, "reason": f"not read by this export: {why}"} for k, why in NOT_READ.items()]
    not_exported.append({"kind": "contact_subscriptions", "reason": "per-subscription email preferences aren't read; only the account-wide hs_email_optout is"})

    props = [p for p in (rd.get("/crm/v3/properties/contacts").get("results") or []) if p.get("hubspotDefined") is False and not p.get("hidden")]
    names = [p["name"] for p in props if p.get("name")]
    if len(names) > MAX_CUSTOM_PROPS:
        not_exported.append({"kind": "custom_field_values", "reason": f"values of {len(names) - MAX_CUSTOM_PROPS} of {len(names)} custom properties weren't read"})
    read_names = names[:MAX_CUSTOM_PROPS]
    items += [{"kind": "custom_field", "id": p["name"], "name": p["name"], "type": PROP_TYPES.get(p.get("type"), str(p.get("type") or "TEXT"))} for p in props if p.get("name")]

    seen = set()
    for pl in rd.get("/crm/v3/pipelines/deals").get("results") or []:
        for st in pl.get("stages") or []:
            if st.get("id") in seen: continue
            seen.add(st.get("id"))
            items.append({"kind": "pipeline_stage", "id": str(st.get("id")), "name": st.get("label"), "pipeline": pl.get("label")})

    want = ["email", "firstname", "lastname", "lifecyclestage", "hs_email_optout"] + read_names
    contacts, cut = rd.pages("/crm/v3/objects/contacts", {"properties": ",".join(want)}, max_rows)
    if cut: truncated.append("contact")
    items += [_contact(r, read_names) for r in contacts]
    deals, cut = rd.pages("/crm/v3/objects/deals", {"properties": "dealname,amount,deal_currency_code,dealstage,pipeline", "associations": "contacts"}, max_rows)
    if cut: truncated.append("deal")
    items += [_deal(r) for r in deals]
    forms, cut = rd.pages("/marketing/v3/forms", {}, max_rows)
    if cut: truncated.append("form")
    items += [_form(r) for r in forms]
    return {"label": "LIVE_READ_ONLY", "controlled": False, "evidence": CAPABILITIES["evidence"], "tenant_id": tenant_id, "source_platform": "hubspot",
            "source_account_id": str(portal), "taken_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now or time.time())), "truncated": truncated, "not_exported": not_exported, "items": items}
