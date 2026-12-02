"""B-05 (2) (MASTER_LAUNCH_PROMPT_20261202): a member never gets an add-key form for a provider that has OAuth. The member's control is
Connect, or "Coming soon" while the provider is not usable that way yet. Key forms stay only for providers with no OAuth by design
(Twilio, Telegram, WhatsApp Cloud API, ActiveCampaign, Porkbun, SMTP/SendGrid) and, for owners, the cards they set up themselves.

The "Slack app" coach card was a token-paste form for members: Connect with Slack asks for chat:write + incoming-webhook only, not the
event scopes that card needs (app_mentions:read, im:history), so it cannot be one click yet. Members now see Coming soon."""
from operator_ai import connections, connector_states as cs, oauth_connect as O

NO_OAUTH_BY_DESIGN = {"twilio", "telegram", "whatsapp", "activecampaign", "porkbun", "community", "sms", "email", "smtp", "mailbox"}


def _cards(member):
    return {c["id"]: c for c in connections.status(for_member=member)}


def test_b05_member_never_gets_a_key_form_for_an_oauth_provider():
    oauth_ids = set(O.PROV) | {"slack", "hubspot", "stripe", "drive", "google_calendar", "meta_ads", "social_meta"}
    for cid, c in _cards(True).items():
        k = c["connect"]
        if k["kind"] == "key":
            assert cid in NO_OAUTH_BY_DESIGN, f"member key form for {cid}"
            assert cid not in oauth_ids, cid


def test_b05_member_slack_card_is_coming_soon_with_a_plain_reason():
    k = _cards(True)["slack"]["connect"]
    assert k["kind"] == "oauth" and not k["available"] and k["status_text"] == cs.COMING_SOON
    assert k["reason"] and "env" not in k["reason"].lower() and "OPERATOR_" not in k["reason"] and "missing_env" not in k


def test_b05_owner_keeps_the_guided_slack_form():
    k = _cards(False)["slack"]["connect"]
    assert k["kind"] == "key" and k["guided"]
