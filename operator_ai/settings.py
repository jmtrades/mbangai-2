"""Owner settings (brand, scoring weights, thresholds) stored in SQLite; defaults here."""
import json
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
    _init(); db.x("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, json.dumps(v))); db.audit(by, "setting_changed", k, json.dumps(v)[:200])
