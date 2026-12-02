"""LAUNCH_TODAY §1.1: one visibility registry for member-facing features (hide-or-fix).

Each key: visible (bool), why (owner-facing reason when hidden), test (the test that proves a visible feature works on live). The web
UI reads /api/me/features; chat routers and Autopilot check the same registry before offering or starting anything. A feature is
either working (visible, with its test) or hidden from members (never shown broken or half-built).
Default launch visibility is the LAUNCH_TODAY proposal; Junior can change it (report any change in HANDOFF).

Junior's decision t854u (recorded 2 Dec 2026, MASTER_LAUNCH_PROMPT_20261202 B-06): launch now without every agentic feature proven,
and show the unproven ones as "Coming soon" (greyed, not clickable, never started from chat). This replaces the older C-21 rule
"fix or hide, never coming soon" for exactly the capabilities in COMING_SOON below and nothing else: the placeholder gate
(scripts/gate_no_placeholder.py) still fails on any other "coming soon" text, and tests/test_b06_coming_soon_allow_list.py fails when
the menu's Coming soon items and this list differ. Connector cards awaiting a provider (connector_states.COMING_SOON) are the other,
separate allowed use (B-05 (5)). Move a capability out of this list only together with its live-proven check."""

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
# The ONLY member capabilities that may be shown as "Coming soon" (Junior t854u). label = the exact menu text
# (web/src/components/SimpleMenu.tsx COMING_SOON); why = what is not proven yet (B-06 / the all-agentic run's failing checks).
COMING_SOON = {
    "autopilot_goals": {"label": "Autopilot goals", "why": "goal run cycles (ads, qualification) and pause / resume / replan are not proven end to end (B-06a-e)"},
    "your_computer": {"label": "Your computer", "why": "the member's browser agent is not proven on live"},
    "voice_video_calls": {"label": "Voice and video calls", "why": "live voice and video calls are not proven on live"},
    "phone_line": {"label": "Phone line", "why": "the AI phone line needs the owner's telephony account and is not proven on live"},
}


def coming_soon(key):
    """True when this capability is shown to members as Coming soon (greyed, not clickable, never started from chat)."""
    return key in COMING_SOON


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
