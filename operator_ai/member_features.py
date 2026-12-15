"""LAUNCH_TODAY §1.1: one visibility registry for member-facing features (hide-or-fix).

Each key: visible (bool), why (owner-facing reason when hidden), test (the test that proves a visible feature works on live). The web
UI reads /api/me/features; chat routers and Autopilot check the same registry before offering or starting anything. A feature is
either working (visible, with its test) or hidden from members (never shown broken, half-built or "coming soon"), EXCEPT the
capabilities in COMING_SOON below (Junior's decision t854u/t858u, 2 Dec 2026, B-06g).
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
    # t944u: Junior switched Google on for all members before Google's verification (unverified-app warning and 100-user cap accepted).
    "connect.google": {"visible": True, "test": "tests/test_t943u_google_verification.py"},
    "connect.calendly": {"visible": False, "why": "Calendly callback not proven on live yet"},
    "connect.ghl": {"visible": False, "why": "HighLevel connect path not proven on live yet"},
    "connect.tiktok": {"visible": False, "why": "TikTok needs app review on MBang's side"},
    # Upgrade round, phase A: the brand kit (colours, fonts, logo, photos, tone, niche from public pages or the member) and the member's
    # own image uploads. Off = the routes answer 404, chat never offers it and every older path behaves as before.
    "brand.kit": {"visible": True, "test": "tests/test_brand_kit.py"},
    # Upgrade round, phase B: decks drawn by the design engine (operator_ai/deck_design.py): the member's palette and fonts, 8 deck styles,
    # layouts picked per slide, a self-check before saving, and "Customise design" with version history. Off = every deck is drawn by its
    # old plain renderer, exactly as before; a deck that fails its own check also falls back to it.
    "design.decks": {"visible": True, "test": "tests/test_deck_design.py"},
    "design.creatives": {"visible": True, "test": "tests/test_creative_sets.py"},
    "memory.style": {"visible": True, "test": "tests/test_member_style.py"},
    "agent.research": {"visible": True, "test": "tests/test_research_agent.py"},
    "home.momentum": {"visible": True, "test": "tests/test_member_momentum.py"},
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


# B-06g (MASTER_LAUNCH_PROMPT_20261202). Junior's decision, t854u / t858u (2 Dec 2026): launch now without every agentic feature
# proven end to end; the unproven ones are SHOWN as "Coming soon" (greyed, not clickable, chat never starts them for a member) instead of
# hidden. This replaces the older "never coming soon" rule ONLY for the capabilities listed here. Everything else must still be working
# or hidden, and scripts/gate_no_placeholder.py still fails on any new placeholder text. A capability leaves COMING_SOON only by moving
# to PROVEN with the check that proves it. tests/test_b06g_coming_soon_labels.py keeps this list, the menu and chat in step.
COMING_SOON = {
    "autopilot.goals": {"label": "Autopilot goals", "why": "the goal engine's 6 failing checks are fixed offline (B-06a-f) but not re-run on live with the all-agentic harness"},
    "computer": {"label": "Your computer", "why": "the member computer needs bubblewrap and the root launcher, which the Render image does not have (GA-10)"},
    # t990u: member voice and video calls with the AI avatar work (/video-call, avatar_call.py), so the menu row is no longer labelled
    # "Coming soon" (label None). The key stays listed because outbound calls to leads are still not connected (auto_dial.py).
    "voice.calls": {"label": None, "why": "member voice/video calls with the AI avatar work; outbound calls to leads go through the member's own CRM telephony (Auto-dial) and are not connected yet"},
    "phone.line": {"label": "Phone line", "why": "needs a paid Twilio number and a UK sender id or US A2P registration (J-13)"},
    "publish.social": {"label": None, "why": "direct publishing to social accounts is not proven on live"},
    "ads.spend_changes": {"label": None, "why": "ad spend changes need a live Meta sandbox ad account (AG-F4); spend stays behind the approval card"},
    "send.sms_whatsapp": {"label": None, "why": "SMS / WhatsApp sending needs a paid sender (Twilio / WhatsApp Business) not set up"},
    "calendar.booking_notify": {"label": None, "why": "calendar booking that notifies the client is not proven on live (Google connect hidden, O-2)"},
    # launch-push (3 Dec 2026)
    "build.code_run": {"label": None, "why": "build_runner is an audit hook + rlimits in the web container, not a VM (security A11); off unless OPERATOR_CODE_RUN=1 on a host with network namespaces"},
    "connect.stripe": {"label": None, "why": "Stripe Connect uses another platform's client id; it opens when MBang's own Connect app is registered (OPERATOR_PROVIDERS_READY=stripe)"},
}
# launch-push (Junior t888u, 3 Dec 2026): shipped to members, labelled Beta, with every approval gate on. Proven offline end to end with a real
# headless browser against a local test site; not yet run on live. A Beta capability is started from chat (unlike Coming soon).
BETA = {
    "browser.actions": {"label": "Web tasks (Beta)", "test": "tests/test_web_agent.py",
                        "why": "acting on websites for a member (forms, sign-ups, bookings, posts) in their own supervised browser: sign-ins by member takeover, "
                               "every consequential step approved by the member, 2 browsers at once on the 2 GB box with a queue"},
}
BETA["build.webapp"] = {"label": "Web apps (Beta)", "test": "tests/test_webapps_domains.py",
                        "why": "web apps with their own database: built, changed and published by chat on the member's mbangai.com/a/<slug>/ link (t936u, "
                               "tests/test_webapps_hosted_t936u.py); the studio keeps preview and download; a member's own domain stays Beta until hosting is approved"}
PROVEN = {   # capability -> the check that proves it offline (live check id once it has run on live with Junior's 'deploy')
    "build.files": {"test": "tests/test_system_builder_chat.py", "live": None},
    "build.tools": {"test": "tests/test_member_office_cards.py", "live": None},
    "course.answers": {"test": "tests/test_live_fixes_sb_coach.py", "live": None},
    "web.research": {"test": "tests/test_live_fixes_sb_web_calls.py", "live": None},
}


def beta(key):
    """True when this capability is live for members but labelled Beta."""
    return key in BETA


def coming_soon(key):
    """True when this capability is shown to members as Coming soon (greyed, not clickable, never started from chat)."""
    return key in COMING_SOON

