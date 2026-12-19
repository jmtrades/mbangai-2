"""Owner settings (brand, scoring weights, thresholds) stored in SQLite; defaults here."""
import json
import math
import time
from contextlib import closing
from . import db, config
DEFAULTS = {"brand": config.BRAND, "lead_weights": {"revenue": 25, "capital": 25, "timeline": 20, "decision": 15, "bottleneck": 15},
            "hot_threshold": 70, "warm_threshold": 40, "risk_checkin_days": 10, "risk_min_outreach": 50, "ads_target_cost_per_call": 150,
            "llm_concurrency": 12, "accent": "#5b8cff",
            # live switches (24 Oct): OFF until Junior says yes directly; flipped only on the box (scripts/tenant_admin.py)
            "live_meta_enabled": False, "live_calendar_enabled": False, "meta_allowlist": [],
            # 28 Oct parity build: every new live adapter is OFF by default and flipped only on the box (scripts/tenant_admin.py)
            "live_phone_enabled": False, "live_sms_enabled": False, "live_telegram_enabled": False, "live_slack_enabled": False,
            "live_whatsapp_enabled": False, "live_ghl_enabled": False, "ghl_live_locked": False, "live_hubspot_enabled": False, "live_voice_enabled": False, "live_voice_clone_enabled": False, "live_web_read_enabled": False,
            # J7/D12: source names (Kajabi, Haynes, Jeremy...) on the OWNER-only pages; false = neutral "Library source A/B". Members: always neutral
            "show_source_names": True,
            # video call with MBang (avatar_call.py): the owner kill switch (ON) and limits, in the owner database; never env flips
            "avatar_call_enabled": True, "avatar_call_per_member_per_day": 1, "avatar_call_max_seconds": 300, "avatar_call_global_daily_minutes": 20,
            # G22: the one follow-up cadence (days after first contact) for sales, lead_followups, outreach_loop and lead outreach drafts
            "followup_cadence": [3, 7, 14]}
LIVE_SWITCHES = ("live_phone_enabled", "live_sms_enabled", "live_telegram_enabled", "live_slack_enabled", "live_whatsapp_enabled",
                 "live_ghl_enabled", "live_hubspot_enabled", "live_voice_enabled", "live_voice_clone_enabled", "live_web_read_enabled")
# billing v2 flags (operator_ai/price_book.py): owner database, flipped only on the box (scripts/tenant_admin.py billing-flag)
BILLING_FLAGS = ("billing_v2_enabled", "auto_refill_enabled", "founding_enabled", "welcome_grant_enabled", "video_4k_enabled",
                 "stripe_tax_enabled", "dunning_enabled", "revshare_reports_enabled", "billing_mail_preapproved")
# launch sign-offs (legal.py / launch_readiness.py): only a human on the box records them (scripts/tenant_admin.py); Claude never sets them
SIGNOFF_FLAGS = ("legal_reviewed_at", "legal_reviewer_note", "accountant_vat_signoff_at", "stripe_tax_confirmed_at", "stripe_account_verified_at")
# d1 (GA-01) platform sending: the box-only MASTER kill switch (owner database, scripts/tenant_admin.py platform-send). The owner console
# switch platform_send_enabled (member_sender.py) only works while this is ON too. Both default OFF.
SEND_FLAGS = ("live_platform_send_enabled",)
BOX_ONLY = {"autodial_calls_enabled", "live_meta_enabled", "live_calendar_enabled", "meta_allowlist", "use_test_accounts", "ghl_live_locked", "member_course_stills", "approved_course_stills", *LIVE_SWITCHES, *BILLING_FLAGS, *SIGNOFF_FLAGS, *SEND_FLAGS}   # never writable over HTTP
_ready = {}
def _init():
    """Once per database file per process (was a CREATE TABLE write-statement on EVERY settings read). A replaced file re-inits."""
    p = str(db.path()); k = db._key(p)
    if k is not None and _ready.get(p) == k[:2]: return
    db.x("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
    k = db._key(p)
    if k: _ready[p] = k[:2]
def get(k, default=None):
    _init(); r = db.q("SELECT v FROM settings WHERE k=?", (k,), one=True)
    return json.loads(r["v"]) if r else DEFAULTS.get(k, default)
def all_settings():
    _init(); s = dict(DEFAULTS)
    for r in db.q("SELECT * FROM settings"):
        try: s[r["k"]] = json.loads(r["v"])
        except (TypeError, ValueError): pass   # launch48: one corrupt row must not 500 the whole settings screen; the default stands
    return s
def put(k, v, by="owner"):
    from . import live_guard as _LG
    if _LG.protected_setting(k): _LG.check_db(f"setting {k}")   # Meta config / ad-safety settings: never from tests against live
    _init(); db.x("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, json.dumps(v))); db.audit(by, "setting_changed", k, audit_detail(k, v))

# Only form fields belong in a settings response. This table also contains
# account metadata, suppression lists, integration state and signing material.
_FORM = frozenset({
    "brand", "accent", "lead_weights", "hot_threshold", "warm_threshold",
    "risk_checkin_days", "risk_min_outreach", "ads_target_cost_per_call", "followup_cadence",
})
_OWNER = frozenset({
    "show_source_names", "ai_token_budget", "critique_token_budget", "llm_concurrency",
    "avatar_call_enabled", "avatar_call_per_member_per_day", "avatar_call_max_seconds",
    "avatar_call_global_daily_minutes",
})


def owner_controls(user):
    from . import tenancy
    return user.get("role") == "owner" and not tenancy.is_client() and not user.get("demo")


def _weights(value):
    return (isinstance(value, dict) and value.keys() == DEFAULTS["lead_weights"].keys()
            and all(type(n) is int and 0 <= n <= 100 for n in value.values())
            and sum(value.values()) == 100)


def _readable(key, value):
    # A damaged legacy value must not make the form unusable or crash the JSON
    # response. Only repair it on an explicit edit, never during a read.
    if key == "lead_weights":
        return _weights(value)
    if key in ("hot_threshold", "warm_threshold"):
        return type(value) is int and 0 <= value <= 100
    if key == "ads_target_cost_per_call":
        return type(value) in (int, float) and 0 < value < float("inf")
    if key in ("llm_concurrency", "risk_min_outreach", "risk_checkin_days"):
        return type(value) is int and value >= (1 if key == "llm_concurrency" else 0)
    if key in ("brand", "accent"):
        return isinstance(value, str) and bool(value.strip())
    return True


def form_values(user, conn=None):
    keys = _FORM
    if owner_controls(user):
        keys = keys | _OWNER
    if user.get("demo"):
        keys = keys | {"demo_story", "scale_test"}
    values = {k: DEFAULTS[k] for k in keys if k in DEFAULTS}
    sql = "SELECT k,v FROM settings WHERE k IN (" + ",".join("?" for _ in keys) + ")"
    if conn is None:
        _init()
        rows = db.q(sql, tuple(keys))
    else:
        rows = conn.execute(sql, tuple(keys))
    for r in rows:
        try:
            key, value = r["k"], json.loads(r["v"])
            if _readable(key, value):
                values[key] = value
        except (TypeError, ValueError):
            continue
    return values


def audit_detail(key, value):
    # Keep the change history. Never copy private settings into the audit log.
    return json.dumps(value)[:200] if key in _FORM | _OWNER else ""


def change_choice(key, name, choice, allowed, by, action, *, omit=None):
    """Merge one approval preference with the latest complete map inside the write lock."""
    if key not in ("office_tool_rules", "automation_internal") or choice not in allowed:
        raise ValueError("Unknown approval preference.")
    _init()
    with closing(db.conn()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
        try:
            values = json.loads(row["v"]) if row else {}
            if not isinstance(values, dict) or any(v not in allowed for v in values.values()):
                raise ValueError
        except (TypeError, ValueError, RecursionError):
            raise ValueError("Your saved rules need review. Nothing was changed.") from None
        if choice == omit:
            values.pop(name, None)
        else:
            values[name] = choice
        c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (key, json.dumps(values)))
        c.executemany("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)", [
            (time.time(), by, "setting_changed", key, audit_detail(key, values)),
            (time.time(), by, action, name, choice),
        ])


def save_form(user, changes):
    from fastapi import HTTPException
    from . import live_guard

    if changes.keys() - (_FORM | (_OWNER if owner_controls(user) else set())):
        raise HTTPException(403, "You cannot change this setting in this workspace.")
    for k, v in changes.items():
        if live_guard.protected_setting(k):
            live_guard.check_db(f"setting {k}")
        if k == "lead_weights":
            if not _weights(v):
                raise HTTPException(400, "Use whole percentages for all five lead scores. They must add up to 100.")
        if k in ("hot_threshold", "warm_threshold"):
            if type(v) is not int or not 0 <= v <= 100:
                raise HTTPException(400, "Enter a whole lead score from 0 to 100.")
        if k in ("risk_checkin_days", "risk_min_outreach", "llm_concurrency"):
            if type(v) is not int or v < (1 if k == "llm_concurrency" else 0):
                raise HTTPException(400, "Use non-negative whole numbers and at least one parallel task.")
        if k == "ads_target_cost_per_call":
            if type(v) not in (int, float) or v <= 0 or (isinstance(v, float) and not math.isfinite(v)):
                raise HTTPException(400, "The target cost must be a positive amount.")
        if k == "show_source_names" and type(v) is not bool:
            raise HTTPException(400, "Choose whether to show source names.")

    _init()
    with closing(db.conn()) as c, c:
        # Validate dependent fields against the current values inside the same
        # transaction. A simultaneous settings tab cannot invalidate this pair.
        c.execute("BEGIN IMMEDIATE")
        if changes.keys() & {"hot_threshold", "warm_threshold"}:
            current = {**form_values(user, c), **changes}
            warm, hot = current["warm_threshold"], current["hot_threshold"]
            if not (type(warm) is int and type(hot) is int and 0 <= warm < hot <= 100):
                raise HTTPException(400, "The warm score must be lower than the hot score.")
        for k, v in changes.items():
            c.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, json.dumps(v)))
            c.execute("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)",
                      (time.time(), user["username"], "setting_changed", k, audit_detail(k, v)))
        return form_values(user, c)
