"""Opt-in Render release verification for the platform workspace.

Exact commit match only, in the leader, off the serving thread. Emit state
codes only. Never send messages, open checkout, start a render, act on member
accounts or invent an OAuth grant to test app credentials.
"""
import os
import re
import threading
from urllib.parse import urlsplit

from . import shutdown

_lock = threading.Lock()
_started = False
_RESULT = frozenset({
    "missing_price", "price_not_json", "price_response_error", "zero_estimate", "currency_mismatch",
    "conflicting_quotes", "no_recent_evidence", "recent_usage",
    "catalog_verified", "quote_verified", "over_approved_price", "read_verified", "unavailable", "invalid_credentials", "usage_verified",
    "usage_unavailable", "rate_limited", "forbidden", "unexpected_response",
    "not_configured", "missing_access", "needs_key", "disabled", "scope_mismatch",
    "check_failed", "location_mismatch", "needs_api_key_or_mode", "registered",
    "check_webhook_subscription", "configuration_incomplete", "provider_unverified",
    "missing_key", "unverified", "not_connected", "redirect_refused",
    "provider_timeout", "network_unavailable", "provider_error", "request_rejected",
})


def _env(name):
    return (os.getenv(name) or "").strip()


def _status(code):
    return {401: "invalid_credentials", 403: "forbidden", 429: "rate_limited"}.get(code, "unavailable")


def _read(url, headers, check, method="GET"):
    import requests
    r = requests.request(method, url, headers=headers, allow_redirects=False, timeout=(4, 10))
    if r.status_code != 200:
        return _status(r.status_code)
    reply = r.json()
    if not isinstance(reply, dict) or reply.get("error") or reply.get("success") is False:
        return "unexpected_response"
    return "read_verified" if check(reply) else "missing_access"


def _location():
    """A private integration is bound to one location. Never fall back to a different one."""
    from . import test_accounts as accounts
    # Never pair the production token with another location. An explicitly
    # provisioned sandbox credential is only valid for the named test account.
    token = _env("OPERATOR_TEST_GHL_PRIVATE_INTEGRATION_TOKEN")
    if token:
        bound = accounts.ghl_location()
    else:
        token = _env("GHL_PRIVATE_INTEGRATION_TOKEN")
        bound = _env("GHL_LOCATION_ID")
    return verify_location(token, bound)


def verify_location(token, bound):
    from . import test_accounts as accounts
    from .live import ghl_http, net
    if not token or not bound:
        return "not_configured"
    if (not accounts.in_scope() or bound not in accounts.ghl_allowed()
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", bound)):
        return "scope_mismatch"
    try:
        reply = ghl_http.request("GET", f"/locations/{bound}", token=token, location_id=bound,
                                 where="release_check", attempts=1, timeout=10)
    except ghl_http.Refused:
        return "scope_mismatch"
    except net.LiveError as exc:
        return _status(exc.status)
    if reply.status_code != 200:
        return _status(reply.status_code)
    return "read_verified" if ghl_http.matches_location(reply.json(), bound) else "location_mismatch"


def _platform(cid):
    from . import oauth_connect as oc
    if cid == "meta":
        from .live import meta
        key = _env("OPERATOR_META_SYSTEM_USER_TOKEN") or _env("META_SYSTEM_USER_TOKEN")
        if not key or not re.fullmatch(r"v[0-9]+\.[0-9]+", meta.GRAPH_VERSION):
            return "not_configured"
        return _read(f"https://graph.facebook.com/{meta.GRAPH_VERSION}/me?fields=id", {"Authorization":"Bearer "+key},
                     lambda j: isinstance(j.get("id"),str) and j["id"].isdigit())
    if cid in ("recent_video","recent_image"):
        from . import higgsfield
        return higgsfield.history_check(cid.split("_")[1])
    if cid in ("higgsfield_video","higgsfield_image"):
        from . import higgsfield
        return higgsfield.quote_check(cid.split("_")[1])
    if cid == "higgsfield":
        from . import higgsfield
        return higgsfield.usage_check()["state"]
    if cid == "ghl":
        return _location()
    if cid == "commas":
        from . import commas_billing
        return commas_billing.connection_check()["state"]
    if cid == "xai":
        from . import llm
        # Use the exact source and origin used by chat. Do not try alternate keys.
        key = llm._load_key()
        if not key:
            return "not_configured"
        return _read(llm.BASE + "/models", {"Authorization": f"Bearer {key}"},
                     lambda j: isinstance(j.get("data"), list)
                     and any(isinstance(x, dict) and x.get("id") for x in j["data"]))
    if cid == "activecampaign":
        from .areas import activecampaign
        root = oc.env("OPERATOR_ACTIVECAMPAIGN_API_URL").rstrip("/")
        key = oc.env("OPERATOR_ACTIVECAMPAIGN_API_KEY")
        parsed = urlsplit(root)
        if not key or not activecampaign.url_ok(root) or parsed.netloc.lower() != parsed.hostname or parsed.query or parsed.fragment:
            return "not_configured"
        return _read(root + "/api/3/users/me", {"Api-Token": key},
                     lambda j: isinstance(j.get("user"), dict) and j["user"].get("id"))
    if cid == "telegram":
        token = _env("TELEGRAM_BOT_TOKEN")
        if not token or not re.fullmatch(r"[0-9]+:[a-zA-Z0-9_-]+", token):
            return "not_configured"
        return _read(f"https://api.telegram.org/bot{token}/getMe", {},
                     lambda j: j.get("ok") is True and isinstance(j.get("result"), dict) and j["result"].get("id"))
    env, url, scheme, validate = {
        "slack": ("SLACK_BOT_TOKEN", "https://slack.com/api/auth.test", "Bearer",
                  lambda j: j.get("ok") is True and j.get("user_id")),
        "sendgrid": ("OPERATOR_SIGNUP_MAIL_SENDGRID_KEY", "https://api.sendgrid.com/v3/scopes", "Bearer",
                     lambda j: isinstance(j.get("scopes"), list) and "mail.send" in j["scopes"]),
        "discord": ("OPERATOR_DISCORD_BOT_TOKEN", "https://discord.com/api/v10/users/@me", "Bot",
                    lambda j: j.get("id") and j.get("bot") is True),
        "stripe": ("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "https://api.stripe.com/v1/account", "Bearer",
                   lambda j: j.get("object") == "account" and j.get("id")),
        "cloudflare": ("OPERATOR_CLOUDFLARE_API_TOKEN", "https://api.cloudflare.com/client/v4/user/tokens/verify", "Bearer",
                       lambda j: j.get("success") is True and isinstance(j.get("result"), dict) and j["result"].get("status") == "active"),
    }[cid]
    key = oc.env(env)
    if not key:
        return "not_configured"
    return _read(url, {"Authorization": f"{scheme} {key}"}, validate, "POST" if cid == "slack" else "GET")


PROVIDERS = ("higgsfield", "higgsfield_video", "higgsfield_image", "recent_video", "recent_image", "meta", "ghl", "commas", "slack", "discord", "sendgrid", "activecampaign",
             "stripe", "xai", "cloudflare", "telegram")


def _check(fn, cid):
    try:
        result = fn(cid)
        return result if result in _RESULT else "unverified"
    except Exception:
        # Request exceptions can include provider URLs or headers.
        return "check_failed"


def _saved(cid):
    from . import connections
    if not connections.has(cid):
        return "not_connected"
    r = connections.test(cid, "release_check")
    if r.get("ran") and r.get("ok") and (r.get("badge") or {}).get("state") == "connected":
        return "read_verified"
    return "check_failed"


def _route(cid):
    """Configuration eligibility only. Never create an authorization or read a member account."""
    from . import connections
    from .connector_states import COMING_SOON
    from .private_connections import HELP
    try:
        info = connections.connect_info(cid, connections._wiring_map().get(cid), member=True)
        if info.get("available") is False and info.get("status_text") == COMING_SOON:
            return "setup_blocked"
        if info.get("kind") == "key":
            return "key_setup"
        if info.get("available"):
            return "oauth_eligible"
        if info.get("alt_key") or cid in HELP:
            return "alternate_setup"
        return "setup_blocked"
    except Exception:
        return "unverified"


def _run(sha):
    from . import connections, db, exec_hub, tenancy
    if tenancy.current() is not None:
        return

    def emit(label, state):
        print(f"provider-check release={sha[:12]} {label}={state}", flush=True)

    try:
        with db.use(db.DB):
            for cid in PROVIDERS:
                if shutdown.requested():
                    return
                emit("platform." + cid, _check(_platform, cid))
            exec_hub.load_areas()
            absent = 0
            for cid in sorted(connections.CONN):
                if shutdown.requested():
                    return
                if cid not in connections.PLATFORM_ONLY and re.fullmatch("[a-z0-9_]{1,48}", cid):
                    emit("route." + cid, _route(cid))
                state = _check(_saved, cid)
                if state == "not_connected":
                    absent += 1
                else:
                    emit("vault." + cid, state)
            emit("vault.not_connected", absent)
            # A public industry query and read-only page checks under the same one-shot release switch.
            # Never use a customer profile, post forms, expose URLs in logs or invoke a model.
            if not shutdown.requested():
                from . import market_patterns
                report = market_patterns.collect("release-" + sha[:12], {"niche": "appointment scheduling"})
                emit("platform.funnel_sources", len(report.get("sources") or []))
            emit("finished", "yes")
    except Exception:
        emit("finished", "incomplete")


def start():
    """Single opt-in check per leader process. A later revision never inherits the switch."""
    global _started
    sha = _env("RENDER_GIT_COMMIT")
    if not re.fullmatch("[0-9a-f]{40}", sha) or sha != _env("OPERATOR_VERIFY_PROVIDERS_SHA"):
        return False
    with _lock:
        if _started:
            return False
        threading.Thread(target=_run, args=(sha,), daemon=True, name="provider-check").start()
        _started = True
    return True
