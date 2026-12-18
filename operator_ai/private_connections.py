"""Workspace-owner access when a provider also supports a personal or private integration.
No application secrets, callback state, or platform credentials are used by this flow.
"""
import re

from . import connections as C

HELP = {
    "ghl": ("Private integration", "In the CRM sub-account, open Settings → Private Integrations. Create a token with location read access and just the permissions you need. Copy the Location ID from Settings → Business Profile."),
    "close": ("API key", "Create a key in Close under Settings → API Keys for the organization you want to connect."),
    "figma": ("Personal access token", "In Figma account settings, generate a personal access token with access to read your profile and the files you need."),
    "typeform": ("Personal access token", "In Typeform settings, create a personal token with account read access and the form permissions you need."),
    "clickfunnels": ("Workspace token", "Create a ClickFunnels API access token for your team. Enter the team's HTTPS address and numeric workspace ID."),
    "calendly": ("Personal access token", "In Calendly, open Integrations & apps → API and webhooks. Create a personal access token for your account."),
    "notion": ("Integration token", "Create a Notion internal integration, then share the pages you need with that integration."),
    "asana": ("Personal access token", "Create a personal access token in the Asana developer console for your own account."),
    "airtable": ("Personal access token", "Create a personal access token in Airtable's developer hub. Select only the bases and permissions you need."),
}


def _candidate(cid, raw):
    if cid not in HELP or not isinstance(raw, dict):
        raise C.ConnValueError("This connection needs an account sign-in.")
    fields = {f["id"]: f for f in C.CONN[cid]["fields"]}
    values = {}
    for key, f in fields.items():
        value = raw.get(key, "")
        if not f["required"] and cid != "ghl":
            continue
        if not isinstance(value, str) or value.strip().startswith(C.PLATFORM_PREFIX):
            raise C.ConnValueError("Enter your own connection details.")
        value = value.strip()
        if not value and not f["required"]:
            continue
        if not re.fullmatch(r"[!-~]{1,8192}", value):
            raise C.ConnValueError("Enter each required value without spaces or line breaks.")
        if key in ("location_id", "pipeline_id", "calendar_id") and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
            raise C.ConnValueError("Enter just the ID from your sub-account.")
        values[key] = value
    if cid == "clickfunnels":
        from .areas.clickfunnels import team_ok
        if not team_ok(values["team_url"]) or not re.fullmatch(r"[0-9]{1,30}", values["workspace_id"]):
            raise C.ConnValueError("Check the ClickFunnels team URL and numeric workspace ID.")
    if cid == "figma" and not values["token"].startswith("figd_"):
        raise C.ConnValueError("Enter a Figma personal access token.")
    if cid == "close" and not values["token"].startswith("api_"):
        raise C.ConnValueError("Enter a Close API key.")
    return values


def _read(cid, values):
    if cid == "ghl":
        from .live import ghl_http
        loc = values["location_id"]
        code, data = ghl_http.call("GET", f"/locations/{loc}", token=values["private_token"], location_id=loc,
                                   tenant=C._scope(), where="private_connect")
        return code, loc if ghl_http.matches_location(data, loc) else None

    from .areas import airtable, asana, calendly, close_crm, figma, notion, typeform
    routes = {
        "asana": (asana.API + "/users/me", ("data", "gid")),
        "notion": (notion.API + "/users/me", ("id",)),
        "airtable": (airtable.API + "/meta/whoami", ("id",)),
        "calendly": (calendly.API + "/users/me", ("resource", "uri")),
        "typeform": (typeform.API + "/me", ("email",)),
        "close": (close_crm.API + "/me/", ("id",)),
        "figma": (figma.API + "/me", ("id",)),
    }
    if cid == "clickfunnels":
        url = values["team_url"].rstrip("/") + "/api/v2/workspaces/" + values["workspace_id"]
        keys = ("id",)
    else:
        url, keys = routes[cid]
    headers = {"Authorization": "Bearer " + values["token"]}
    if cid == "notion": headers["Notion-Version"] = notion._ver()
    if cid in ("close", "figma"):
        source = close_crm if cid == "close" else figma
        headers = source._H({"mode": "live", "conn": values})
    code, data = C._http("GET", url, headers, timeout=12, redirects=False)
    if not isinstance(data, dict) or data.get("error") or data.get("success") is False:
        return code, None
    result = data
    for key in keys:
        result = result.get(key) if isinstance(result, dict) else None
    if not isinstance(result, (str, int)) or isinstance(result, bool) or not str(result).strip():
        return code, None
    if cid == "clickfunnels" and str(result) != values["workspace_id"]:
        return code, None
    return code, str(result)


def connect(cid, raw, by):
    values = _candidate(cid, raw)
    C._ghl_location_gate(cid, values, by)
    generation = C.generation(cid)
    if C.has(cid):
        raise C.ConnValueError("Disconnect the current account before switching to a private token.")
    try:
        status, account = _read(cid, values)
    except Exception:
        raise C.ConnValueError("The provider did not answer. Nothing was saved. Try again shortly.") from None
    if status != 200 or not account:
        message = {401: "The provider rejected this key. Check that it is active.",
                   403: "Check the key's permissions and selected account.",
                   429: "The provider is busy. Wait a moment and try again."}.get(status, "The provider did not confirm this account. Check the key and account details.")
        raise C.ConnValueError(message + " Nothing was saved.")
    C.save_verified(cid, values, by, generation, provider=cid, account=account)
    return {"ok": True, "badge": C.badge(cid)}
