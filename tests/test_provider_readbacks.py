"""Exercise each saved card through the owner API with the transport replaced.

No real credentials, payments, network access, messages or ads. A missing
read-back must fail, including a successful HTTP status with an empty body.
"""

from types import SimpleNamespace
import imaplib
import requests

from operator_ai import browser_service, connections as C
from operator_ai.areas import community_discord
from operator_ai.live import net
from tests.test_botfix_connections import owner  # noqa: F401
from tests.test_k11_connections_sweep import _vals
from tests.sbx_kit import SANDBOX_LOC

GUILD = "123456789012345678"
TENANT = "10000000-0000-4000-a000-000000000001"
MERCHANT = "ABCDEFGH1234"
COMPANY = "biz_Sample01"
VALUES = {
    "activecampaign": dict(api_url="https://demo.api-us1.com"),
    "clickfunnels": dict(team_url="https://demo.myclickfunnels.com", workspace_id="42"),
    "community": dict(platform="telegram"),
    "discord": dict(guild_id=GUILD),
    "drive": dict(folder_id="folder"),
    "email_send": dict(provider="sendgrid", sendgrid_api_key="stub"),
    "ghl": dict(location_id=SANDBOX_LOC),
    "google_ads": dict(customer_id="1000000000"),
    "google_calendar": dict(calendar_id="primary"),
    "hosting": dict(public_base_url="https://example.invalid"),
    "linkedin_ads": dict(ad_account_id="123"),
    "mailchimp": dict(dc="us1"),
    "meta_ads": dict(ad_account_id="act_123"),
    "notify": dict(channel="whatsapp", phone_number_id="123"),
    "paypal_pay": dict(merchant_id=MERCHANT),
    "pinterest_ads": dict(ad_account_id="123"),
    "pipedrive": dict(api_domain="https://test.pipedrive.com"),
    "quickbooks": dict(realm_id="123"),
    "salesforce": dict(instance_url="https://test.my.salesforce.com"),
    "social_meta": dict(page_id="123"),
    "square_pay": dict(location_id="L1", merchant_id=MERCHANT),
    "tiktok_ads": dict(advertiser_id="123"),
    "twilio": dict(account_sid="AC123"),
    "voice": dict(provider="elevenlabs"),
    "whatsapp": dict(phone_number_id="123"),
    "whop": dict(company_id=COMPANY),
    "xero": dict(tenant_id=TENANT),
}
VALID = {
    "activecampaign": {"user": {"id": "u"}},
    "airtable": {"id": "u"},
    "asana": {"data": {"gid": "u"}},
    "calendly": {"resource": {"uri": "https://api.calendly.com/users/u"}},
    "canva": {"team_user": {"user_id": "u"}},
    "clickfunnels": {"id": 42},
    "clickup": {"user": {"id": "u"}},
    "close": {"id": "u"},
    "community": {"ok": True, "result": {"id": 1, "username": "bot"}},
    "discord": {"id": GUILD},
    "drive": {"id": "folder", "mimeType": "application/vnd.google-apps.folder"},
    "dropbox": {"account_id": "u"},
    "email_send": {"scopes": ["mail.send"]},
    "figma": {"id": "u"},
    "ghl": {"location": {"id": SANDBOX_LOC}},
    "google_ads": [
        {"results": [{"customer": {"id": "1000000000", "testAccount": True}}]}
    ],
    "google_calendar": {"calendars": {"primary": {"busy": []}}},
    "hosting": {"ok": True},
    "hubspot": {"portalId": 123},
    "keap": {"sub": "u"},
    "kit": {"account": {"id": "u"}},
    "klaviyo": {"data": [{"id": "u"}]},
    "linkedin": {"sub": "u"},
    "linkedin_ads": {"id": 123},
    "mailbox": {"status": "OK"},
    "mailchimp": {"account_id": "u"},
    "meta_ads": {"id": "act_123", "account_status": 1},
    "microsoft_calendar": {"mail": "user@example.invalid"},
    "microsoft_files": {"mail": "user@example.invalid"},
    "microsoft_mail": {"mail": "user@example.invalid"},
    "microsoft_teams": {"mail": "user@example.invalid"},
    "monday": {"data": {"me": {"id": "u"}}},
    "netlify": {"id": "u"},
    "notify": {"id": "123"},
    "notion": {"id": "u"},
    "paypal_pay": {"payer_id": MERCHANT},
    "pinterest": {"username": "account"},
    "pinterest_ads": {"id": "123"},
    "pipedrive": {"data": {"id": "u"}},
    "porkbun": {"status": "SUCCESS"},
    "quickbooks": {"CompanyInfo": {"CompanyName": "Demo"}},
    "salesforce": {"user_id": "u"},
    "sheets": {"access_token": "stub"},
    "slack": {"ok": True, "user_id": "u"},
    "social_meta": {"id": "123", "name": "Demo"},
    "square_pay": {
        "locations": [{"id": "L1", "status": "ACTIVE", "merchant_id": MERCHANT}]
    },
    "stripe": {"object": "balance", "livemode": False},
    "stripe_pay": {"object": "balance", "livemode": False},
    "telegram": {"ok": True, "result": {"id": 123}},
    "tiktok_ads": {"code": 0, "data": {"list": [{"advertiser_id": "123"}]}},
    "tiktok_content": {"data": {"user": {"open_id": "u"}}},
    "twilio": {"sid": "AC123"},
    "typeform": {"email": "user@example.invalid"},
    "vimeo": {"uri": "/users/u"},
    "voice": {"subscription": {"tier": "free"}},
    "whatsapp": {"id": "123"},
    "whop": {"data": []},
    "xero": {"Organisations": [{"Name": "Demo"}]},
}

WRONG = {
    "clickfunnels": {"id": 44},
    "community": {"ok": True, "result": {}},
    "drive": {"id": "folder", "mimeType": "text/plain"},
    "email_send": {"scopes": ["mail.stats.read"]},
    "ghl": {"location": {"id": "other"}},
    "google_calendar": {"calendars": {"other": {"busy": []}}},
    "meta_ads": {"id": "act_321"},
    "notify": {"id": "other"},
    "paypal_pay": {"payer_id": "OTHERACCOUNT"},
    "social_meta": {"id": "other"},
    "square_pay": {"locations": [{"id": "L2", "status": "ACTIVE"}]},
    "twilio": {"sid": "AC456"},
    "whatsapp": {"id": "other"},
}


def test_owner_connection_checks_need_real_provider_evidence(owner, monkeypatch):
    # Keep the actual card validators, HTTP payload builders and badge updates.
    # Every HTTP call ends at these mocks, with socket access denied by owner.
    calls = []
    active = ["", None]

    def reply(method, url, *args, **kw):
        cid, payload = active
        calls.append((cid, method))
        assert method == "GET" or (
            method == "POST"
            and cid
            in {
                "dropbox",
                "google_ads",
                "google_calendar",
                "monday",
                "porkbun",
                "sheets",
                "slack",
            }
        ), cid
        if "oauth2.googleapis.com/token" in url and cid != "sheets":
            payload = {"access_token": "stub", "expires_in": 3600}
        if "listAccessibleCustomers" in url:
            payload = {"resourceNames": ["customers/1000000000"]}
        return SimpleNamespace(
            status_code=200,
            headers={"content-type": "application/json"},
            content=b"{}",
            json=lambda: payload,
            text="{}",
            ok=True,
        )

    class Inbox:
        def __init__(self, *a, **kw):
            pass

        def login(self, *a):
            pass

        def logout(self):
            pass

        def select(self, folder, readonly):
            assert readonly and folder == "INBOX"
            calls.append(("mailbox", "SELECT"))
            return active[1].get("status", "NO"), []

    monkeypatch.setattr(imaplib, "IMAP4_SSL", Inbox)
    monkeypatch.setattr(browser_service, "guard_url", lambda url, **kw: url)
    monkeypatch.setattr(community_discord, "bot_token", lambda: "test")
    monkeypatch.setattr(requests, "request", reply)
    monkeypatch.setattr(net, "request", reply)
    failures = []
    assert set(VALID) <= set(C.CONN)
    for cid, valid in VALID.items():
        path = f"/api/owner/connections/{cid}"
        values = {**_vals(cid), **VALUES.get(cid, {})}
        saved = owner.post(path, json={"values": values})
        if saved.status_code != 200 or not saved.json()["ready"]:
            failures.append((cid, "save", saved.status_code))
            continue
        for name, payload, expected in [
            ("empty", {}, False),
            ("mismatch", WRONG.get(cid, {}), False),
            ("valid", valid, True),
        ]:
            if name == "mismatch" and cid not in WRONG:
                continue
            active[:] = [cid, payload]
            calls.clear()
            response = owner.post(path + "/test", json={})
            report = response.json()
            if (
                response.status_code != 200
                or not calls
                or not report.get("ran")
                or report.get("ok") is not expected
                or (report.get("badge", {}).get("state") == "connected") != expected
            ):
                failures.append(
                    (
                        cid,
                        name,
                        len(calls),
                        report.get("ok"),
                        report.get("message", "")[:70],
                    )
                )
        assert owner.delete(path).status_code == 200
    assert not failures, "\n".join(map(str, failures))
