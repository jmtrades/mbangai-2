"""LAUNCH_TODAY §1.1: one visibility registry for member-facing features (hide-or-fix).

Each key: visible (bool), why (owner-facing reason when hidden), test (the test that proves a visible feature works on live). The web
UI reads /api/me/features; chat routers and Autopilot check the same registry before offering or starting anything. A feature is
either working (visible, with its test) or hidden from members (never shown broken, half-built or "coming soon").
Default launch visibility is the LAUNCH_TODAY proposal; Junior can change it (report any change in HANDOFF)."""

FEATURES = {
    # Autopilot job types
    "autopilot.ads": {"visible": True, "test": "tests/test_L06_no_unrequested_jobs.py"},
    "autopilot.funnel": {"visible": False, "why": "the funnel reader isn't built yet (NEW-09 part 4)"},
    "autopilot.outreach": {"visible": False, "why": "the outreach reader isn't built yet (NEW-09 part 4)"},
    "autopilot.organic": {"visible": False, "why": "the organic reader isn't built yet (NEW-09 part 4)"},
    "autopilot.webinar": {"visible": False, "why": "the webinar reader isn't proven on live yet"},
    "autopilot.standing_spend": {"visible": False, "why": "STANDING_SPEND stays off until Junior decides (d4)"},
    # L-08: connections a member may start. Hidden ones are not listed and their start is a plain 404 (never "coming soon").
    "connect.meta": {"visible": True, "test": "tests/test_L08_oauth_visible_ones_work.py"},
    "connect.google": {"visible": False, "why": "Google start + callback not proven on live with a test user (consent screen O-2)"},
    "connect.calendly": {"visible": False, "why": "Calendly callback not proven on live yet"},
    "connect.ghl": {"visible": False, "why": "HighLevel connect path not proven on live yet"},
    "connect.tiktok": {"visible": False, "why": "TikTok needs app review on MBang's side"},
}
_HIDDEN_CONN = {"google": "google", "google_ads": "google", "google_calendar": "google", "sheets": "google", "drive": "google",
                "email_send": "google", "calendly": "calendly", "ghl": "ghl", "crm": "ghl", "highlevel": "ghl", "leadconnector": "ghl", "ghl_full": "ghl",
                "tiktok": "tiktok", "tiktok_ads": "tiktok", "tiktok_content": "tiktok"}


def connector_hidden(cid, provider=""):
    """True when a member must not see or start this connection (its provider's connect path isn't proven on live)."""
    for x in (cid, provider):
        p = _HIDDEN_CONN.get(str(x or "").lower())
        if p and not visible(f"connect.{p}"): return True
    return False


def visible(key):
    f = FEATURES.get(key)
    return bool(f and f.get("visible"))


def autopilot_domains():
    """The Autopilot job types a member may start at launch."""
    return [k.split(".", 1)[1] for k, f in FEATURES.items() if k.startswith("autopilot.") and k != "autopilot.standing_spend" and f.get("visible")]


def member_view():
    """What the member UI may show: keys and visibility only, never the owner-facing reasons."""
    return {k: bool(f.get("visible")) for k, f in FEATURES.items()}
