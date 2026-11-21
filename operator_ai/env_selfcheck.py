"""P2 startup self-check: which configuration NAMES each connector and provider needs, and whether each is present.
Names only, never values (not even a length or a prefix). Each name says whether the canonical OPERATOR_* name or one of its
collected aliases (oauth_connect.ENV_ALIAS) satisfied it, and which alias, so a Render env list can be audited at a glance.
Logged once at startup and shown in the owner System panel (GET /api/owner/command/env)."""
import logging, os

log = logging.getLogger("operator_ai.env_selfcheck")

# Non-OAuth groups (OAuth providers come from oauth_connect.PROV). "required" names gate the feature; "optional" names unlock extras.
EXTRA = [
    dict(id="platform", label="Platform (public URL and proxy)", required=("OPERATOR_PUBLIC_URL", "OPERATOR_ALLOWED_HOSTS", "OPERATOR_TRUST_PROXY"), optional=()),
    dict(id="xai", label="xAI (the AI model)", required=("XAI_API_KEY",), optional=()),
    dict(id="higgsfield", label="Higgsfield (images and video)", required=("OPERATOR_HIGGSFIELD_API_KEY", "OPERATOR_HIGGSFIELD_API_SECRET"),
         optional=("OPERATOR_HIGGSFIELD_WEBHOOK_SECRET", "OPERATOR_HIGGSFIELD_ENABLED", "OPERATOR_HIGGSFIELD_MEMBER_CAP_USD", "OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD")),
    dict(id="funnel_research", label="Funnel research (Ad Library and providers)", required=("OPERATOR_META_AD_LIBRARY_TOKEN",),
         optional=("OPERATOR_FOREPLAY_API_KEY", "OPERATOR_ADLIB_WEB_SCRAPE", "OPERATOR_SITE_AI_FOOTER", "OPERATOR_FUNNEL_RESEARCH_BUDGET")),
    dict(id="activecampaign", label="ActiveCampaign (owner workspace; members paste their own)", required=(),
         optional=("OPERATOR_ACTIVECAMPAIGN_API_URL", "OPERATOR_ACTIVECAMPAIGN_API_KEY")),
    dict(id="discord_bot", label="Discord bot", required=("OPERATOR_DISCORD_BOT_TOKEN",), optional=()),
    dict(id="livekit", label="LiveKit (voice)", required=("OPERATOR_LIVEKIT_URL", "OPERATOR_LIVEKIT_API_KEY", "OPERATOR_LIVEKIT_API_SECRET"), optional=()),
]
# Defaults the funnel engine applies when a switch is unset (shown so the owner sees the effective value, never a secret).
DEFAULTS = {"OPERATOR_ADLIB_WEB_SCRAPE": "0", "OPERATOR_SITE_AI_FOOTER": "0", "OPERATOR_HIGGSFIELD_ENABLED": "1 when keys are present"}
# Legacy / combined names that also satisfy a canonical name, for groups that are not in ENV_ALIAS.
EXTRA_ALIAS = {
    "OPERATOR_HIGGSFIELD_API_KEY": ("HF_API_KEY_ID", "HIGGSFIELD_API_KEY"),
    "OPERATOR_HIGGSFIELD_API_SECRET": ("HF_API_KEY_SECRET", "HIGGSFIELD_API_KEY"),   # HIGGSFIELD_API_KEY holds "KEY_ID:KEY_SECRET"
    "XAI_API_KEY": (),
}
# Names that must never be read as a credential (the object id of a secret, not the secret itself).
NEVER_READ = ("MICROSOFT_CLIENT_SECRET_ID", "OPERATOR_MICROSOFT_CLIENT_SECRET_ID")


def _present(name):
    from . import oauth_connect as oc
    return bool(oc._raw(name))


def resolve(name):
    """(present, satisfied_by): satisfied_by is the canonical name, an alias name, or None. Never returns a value."""
    from . import oauth_connect as oc
    if _present(name): return True, name
    for a in tuple(oc.ENV_ALIAS.get(name, ())) + tuple(EXTRA_ALIAS.get(name, ())):
        if a in NEVER_READ: continue
        if a == "HIGGSFIELD_API_KEY" and ":" not in oc._raw(a): continue   # the combined form only counts when it carries both parts
        if _present(a): return True, a
    return False, None


def _row(name, required):
    ok, via = resolve(name)
    r = {"name": name, "present": ok, "required": required, "via": via if via and via != name else None}
    if not ok and name in DEFAULTS: r["default"] = DEFAULTS[name]
    return r


def report():
    """[{id, label, kind, state: ready|partial|missing|optional, names: [...]}]. Names only."""
    from . import oauth_connect as oc
    groups = []
    for p, d in oc.PROV.items():
        groups.append(dict(id=p, label=d.get("label", p), kind="oauth", names=[_row(n, True) for n in d["env"]] + [_row(n, False) for n in d.get("env_live", ())]))
    for g in EXTRA:
        groups.append(dict(id=g["id"], label=g["label"], kind="config", names=[_row(n, True) for n in g["required"]] + [_row(n, False) for n in g["optional"]]))
    for g in groups:
        req = [n for n in g["names"] if n["required"]]
        have = sum(1 for n in req if n["present"])
        g["state"] = "optional" if not req else "ready" if have == len(req) else "partial" if have else "missing"
    return groups


def summary():
    gs = report()
    n = {s: sum(1 for g in gs if g["state"] == s) for s in ("ready", "partial", "missing", "optional")}
    from . import config
    # J6: where provider keys may come from on this host (no values, no file path). docs/PROVIDER_KEYS.md: rotation = env change + re-run activation.
    src = ("environment only" if not config.secrets_file_allowed() else
           "environment, then OPERATOR_SECRETS_FILE: move these keys to env vars and unset it (J6)" if config.secrets_file_in_use_on_public_host() else
           "environment, then the local OPERATOR_SECRETS_FILE (dev box only)")
    return {"groups": gs, "counts": n, "never_read": list(NEVER_READ), "key_source": src,
            "note": "Names only. Values are never read into this report. 'via' names the alias that satisfied a canonical name."}


def log_startup():
    """One INFO line per group that is not ready (names only)."""
    try:
        for g in report():
            if g["state"] in ("partial", "missing"):
                miss = [n["name"] for n in g["names"] if n["required"] and not n["present"]]
                log.info("env self-check: %s %s, missing: %s", g["id"], g["state"], ", ".join(miss))
    except Exception as e:   # the self-check must never stop the app from starting
        log.warning("env self-check failed: %s", type(e).__name__)
