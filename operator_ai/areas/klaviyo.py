"""Klaviyo through OAuth (oauth_connect PROV["klaviyo"], PKCE). Access tokens last an hour and refresh before use.
Every call sends the Klaviyo `revision` header (OPERATOR_KLAVIYO_REVISION, default below; verify against Klaviyo's changelog).
  list_lists         lists in the account (read)
  upsert_profile     create or update a profile by email (write gate)
  add_to_list        add profiles to a list without changing consent (write gate)
  subscribe          email-marketing consent; refused unless consent is recorded (write gate)
  unsubscribe        remove email-marketing consent (write gate)
  create_campaign    draft an email campaign for a list (write gate)
  send_campaign      send a drafted campaign (send gate)
  trigger_flow_event record a metric event so an existing flow picks the profile up (send gate; we never design flows)
  list_flows         t945: flows with status and trigger type (read)
  pause_flow         t945: set a flow to draft or manual (internal: stops its sends, no tap)
  set_flow_live      t945: switch a flow live (send gate: it starts emailing people)
Practice never calls Klaviyo."""
from .. import plurals as _pl
import os
from .. import connections, exec_hub as hub

F = connections.F
API = "https://a.klaviyo.com/api"
REVISION_DEFAULT = "2025-07-15"

def _rev(): return (os.environ.get("OPERATOR_KLAVIYO_REVISION") or "").strip() or REVISION_DEFAULT
def _H(ctx):
    h = {"revision": _rev(), "Accept": "application/vnd.api+json", "Content-Type": "application/vnd.api+json"}
    return {**h, "Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else h

def _t(c):
    j = hub.Http("klaviyo", "live").req("GET", f"{API}/accounts/", headers={"Authorization": f"Bearer {c['token']}", "revision": _rev(), "Accept": "application/vnd.api+json"}) or {}
    d = (j.get("data") or [{}])[0]
    return (True, "Klaviyo account connected") if d.get("id") else (False, "Klaviyo didn't return your account")

connections.CONN.setdefault("klaviyo", dict(label="Klaviyo", rows=[], login="Your Klaviyo account",
    how="Press Connect and allow MBang AI to use your Klaviyo account.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _id(p, k, what):
    v = str(p.get(k) or "").strip()
    if not v or not v.replace("-", "").replace("_", "").isalnum(): raise hub.ExError(f"Missing or invalid Klaviyo {what} id.", f"Give the {what} id from Klaviyo.", "invalid")
    return v

def _email(p):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give the profile's email address.", "Klaviyo matches profiles by email here.", "invalid")
    return e

def run_lists(h, p, ctx):
    j = h.req("GET", f"{API}/lists/", headers=_H(ctx)) or {}
    return {"lists": [{"id": l.get("id"), "name": (l.get("attributes") or {}).get("name")} for l in j.get("data") or []]}

def run_profile(h, p, ctx):
    a = {"email": _email(p)}
    for k in ("first_name", "last_name", "phone_number", "organization", "title"):
        if p.get(k): a[k] = str(p[k])
    if isinstance(p.get("properties"), dict): a["properties"] = p["properties"]
    j = h.req("POST", f"{API}/profile-import/", headers=_H(ctx), json_body={"data": {"type": "profile", "attributes": a}}) or {}
    return {"profile_id": (j.get("data") or {}).get("id")}

def run_add(h, p, ctx):
    ids = [str(x) for x in p.get("profile_ids") or [] if str(x).strip()]
    if not ids: raise hub.ExError("Which profiles?", "Give profile_ids (from upsert_profile).", "invalid")
    h.req("POST", f"{API}/lists/{_id(p, 'list_id', 'list')}/relationships/profiles/", headers=_H(ctx), json_body={"data": [{"type": "profile", "id": i} for i in ids[:1000]]})
    return {"added": len(ids[:1000])}

def _sub_body(p, kind, consent):
    prof = {"type": "profile", "attributes": {"email": _email(p)}}
    if consent: prof["attributes"]["subscriptions"] = {"email": {"marketing": {"consent": "SUBSCRIBED"}}}
    return {"data": {"type": kind, "attributes": {"profiles": {"data": [prof]}},
                     "relationships": {"list": {"data": {"type": "list", "id": _id(p, "list_id", "list")}}}}}

def run_subscribe(h, p, ctx):
    if p.get("consent") is not True:
        raise hub.ExError("Klaviyo subscriptions need recorded consent.", "Only subscribe people who opted in; pass consent: true when they did.", "invalid")
    h.req("POST", f"{API}/profile-subscription-bulk-create-jobs/", headers=_H(ctx), json_body=_sub_body(p, "profile-subscription-bulk-create-job", True))
    return {"subscribed": _email(p)}

def run_unsubscribe(h, p, ctx):
    h.req("POST", f"{API}/profile-subscription-bulk-delete-jobs/", headers=_H(ctx), json_body=_sub_body(p, "profile-subscription-bulk-delete-job", False))
    return {"unsubscribed": _email(p)}

def run_campaign(h, p, ctx):
    for k in ("name", "subject", "from_email", "from_label"):
        if not str(p.get(k) or "").strip(): raise hub.ExError(f"The campaign needs a {k.replace('_', ' ')}.", "Give name, subject, from_email and from_label.", "invalid")
    msg = {"type": "campaign-message", "attributes": {"definition": {"channel": "email", "label": str(p["name"]),
           "content": {"subject": str(p["subject"]), "preview_text": str(p.get("preview_text") or ""), "from_email": str(p["from_email"]), "from_label": str(p["from_label"])}}}}
    body = {"data": {"type": "campaign", "attributes": {"name": str(p["name"]), "audiences": {"included": [_id(p, "list_id", "list")], "excluded": []},
                                                       "send_strategy": {"method": "immediate"}, "campaign-messages": {"data": [msg]}}}}
    j = h.req("POST", f"{API}/campaigns/", headers=_H(ctx), json_body=body) or {}
    return {"campaign_id": (j.get("data") or {}).get("id"), "status": "draft"}

def run_send(h, p, ctx):
    cid = _id(p, "campaign_id", "campaign")
    h.req("POST", f"{API}/campaign-send-jobs/", headers=_H(ctx), json_body={"data": {"type": "campaign-send-job", "id": cid}})
    return {"campaign_id": cid, "status": "queued"}

def run_event(h, p, ctx):
    metric = str(p.get("metric") or "").strip()
    if not metric: raise hub.ExError("Which metric starts the flow?", "Give the metric name the flow is triggered by.", "invalid")
    a = {"properties": p.get("properties") if isinstance(p.get("properties"), dict) else {},
         "metric": {"data": {"type": "metric", "attributes": {"name": metric}}},
         "profile": {"data": {"type": "profile", "attributes": {"email": _email(p)}}}}
    h.req("POST", f"{API}/events/", headers=_H(ctx), json_body={"data": {"type": "event", "attributes": a}})
    return {"metric": metric, "email": _email(p)}

FLOW_OFF = ("draft", "manual")

def run_flows(h, p, ctx):
    j = h.req("GET", f"{API}/flows/", headers=_H(ctx), params={"fields[flow]": "name,status,trigger_type,archived"}) or {}
    return {"flows": [{"id": f.get("id"), "name": (f.get("attributes") or {}).get("name"), "status": (f.get("attributes") or {}).get("status"),
                       "trigger": (f.get("attributes") or {}).get("trigger_type")} for f in j.get("data") or [] if not (f.get("attributes") or {}).get("archived")]}

def _flow_status(h, ctx, fid, status):
    j = h.req("PATCH", f"{API}/flows/{fid}/", headers=_H(ctx), json_body={"data": {"type": "flow", "id": fid, "attributes": {"status": status}}}) or {}
    return {"flow_id": fid, "status": ((j.get("data") or {}).get("attributes") or {}).get("status") or status}

def run_pause_flow(h, p, ctx):
    st = str(p.get("status") or "draft").lower()
    if st not in FLOW_OFF: raise hub.ExError("Pausing sets a flow to draft or manual.", "Use set_flow_live to switch it on.", "invalid")
    return _flow_status(h, ctx, _id(p, "flow_id", "flow"), st)

def run_flow_live(h, p, ctx):
    return _flow_status(h, ctx, _id(p, "flow_id", "flow"), "live")

# Phase H, part 2: read a write back from Klaviyo (one GET by id) before chat says it was done.
def _shown(h, ctx, path, rid, what, fix):
    d = ((h.req("GET", f"{API}/{path}/{rid}/", headers=_H(ctx)) or {}).get("data") or {}) if rid else {}
    if not rid or str(d.get("id") or "") != rid: raise hub.ExError(f"Klaviyo doesn't show that {what}.", fix, "not_found")
    return d

def verify_profile(h, p, res, ctx):
    _shown(h, ctx, "profiles", str(res.get("profile_id") or ""), "profile", "Check the profile in Klaviyo."); return {}

def verify_campaign(h, p, res, ctx):
    _shown(h, ctx, "campaigns", str(res.get("campaign_id") or ""), "campaign", "Check your campaigns in Klaviyo."); return {}

def verify_send(h, p, res, ctx):
    _shown(h, ctx, "campaign-send-jobs", str(res.get("campaign_id") or ""), "campaign send", "Check the campaign in Klaviyo before sending again."); return {}

def verify_flow(h, p, res, ctx):
    d = _shown(h, ctx, "flows", str(res.get("flow_id") or ""), "flow", "Check the flow in Klaviyo.")
    if str((d.get("attributes") or {}).get("status") or "").lower() != str(res.get("status") or "").lower():
        raise hub.ExError("Klaviyo doesn't show that flow with the new status.", "Check the flow's status in Klaviyo.", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/flows/"): return {"data": [{"id": "PRACTICEFLOW", "attributes": {"name": "Practice welcome flow", "status": "draft", "trigger_type": "Added to List"}}]}
    if "/flows/" in url and method == "PATCH": return {"data": {"id": url.rstrip("/").rsplit("/", 1)[-1], "attributes": {"status": ((body or {}).get("data") or {}).get("attributes", {}).get("status")}}}
    if url.endswith("/lists/"): return {"data": [{"id": "PRACTICE", "attributes": {"name": "Practice list"}}]}
    if url.endswith("/profile-import/"): return {"data": {"id": "01PRACTICEPROFILE"}}
    if url.endswith("/campaigns/"): return {"data": {"id": "01PRACTICECAMPAIGN"}}
    return {}

hub.area("klaviyo", "Klaviyo", "klaviyo", {
    "list_lists": {"gate": None, "run": run_lists, "describe": lambda p: "List your Klaviyo lists (read only)"},
    "upsert_profile": {"gate": "write", "run": run_profile, "verify": verify_profile, "describe": lambda p: f"Create or update Klaviyo profile {p.get('email')}"},
    "add_to_list": {"gate": "write", "run": run_add, "no_verify": "Klaviyo gives no id back for a list add, and checking it would take one read per profile.",
                    "describe": lambda p: f"Add {_pl.n(len(p.get('profile_ids') or []), 'profile')} to Klaviyo list {p.get('list_id')}"},
    "subscribe": {"gate": "write", "run": run_subscribe, "no_verify": "Klaviyo queues a consent change as a background job and gives no id to look up.",
                  "describe": lambda p: f"Subscribe {p.get('email')} (opted in) to Klaviyo list {p.get('list_id')}"},
    "unsubscribe": {"gate": "write", "run": run_unsubscribe, "no_verify": "Klaviyo queues a consent change as a background job and gives no id to look up.",
                    "describe": lambda p: f"Unsubscribe {p.get('email')} from Klaviyo list {p.get('list_id')}"},
    "create_campaign": {"gate": "write", "run": run_campaign, "verify": verify_campaign, "describe": lambda p: f"Draft Klaviyo campaign '{p.get('name')}' to list {p.get('list_id')}"},
    "send_campaign": {"gate": "send", "run": run_send, "verify": verify_send, "describe": lambda p: f"Send Klaviyo campaign {p.get('campaign_id')} now"},
    "list_flows": {"gate": None, "run": run_flows, "describe": lambda p: "List your Klaviyo flows (read only)"},
    "pause_flow": {"gate": "write", "run": run_pause_flow, "verify": verify_flow, "describe": lambda p: f"Set Klaviyo flow {p.get('flow_id')} to {p.get('status') or 'draft'} (stops its emails)"},
    "set_flow_live": {"gate": "send", "run": run_flow_live, "verify": verify_flow, "describe": lambda p: f"Switch Klaviyo flow {p.get('flow_id')} live: it starts emailing people who trigger it"},
    "trigger_flow_event": {"gate": "send", "run": run_event, "no_verify": "Klaviyo accepts an event without giving back an id, so there is nothing to look up.", "describe": lambda p: f"Record '{p.get('metric')}' for {p.get('email')} (may start an existing Klaviyo flow)"},
}, practice, live_note="Consent and compliance stay yours. MBang AI runs, pauses and triggers your existing flows; new flows are designed in Klaviyo.", test=_t)
