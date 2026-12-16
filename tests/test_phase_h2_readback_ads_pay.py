"""Phase H, part 2: the read-back contract (tests/_readback_contract.py) for the ad, social and money tools: TikTok Ads (and the TikTok
one-tap fixes), LinkedIn Ads, Pinterest (+ Ads), Instagram + Facebook, Square, Stripe, QuickBooks, Xero. All ids and names are fake DEMO data."""
import pytest

from operator_ai import exec_hub as hub
from tests import _readback_contract as C
from tests.exec_fakes import Resp, net  # noqa: F401

TT = {"access_token": "tt_demo_tok", "advertiser_id": "7000000000000000001"}
LI = {"token": "li_demo_tok", "ad_account_id": "500000123"}
PN = {"token": "pin_demo_tok"}
PNA = {"token": "pin_demo_tok", "ad_account_id": "549755880001"}
FB = {"page_access_token": "page_demo_tok", "page_id": "1000001"}
SQ = {"token": "sq_demo_tok", "merchant_id": "MDEMO0001", "location_id": "LDEMO0001"}
ST = {"secret_key": "rk_test_demo"}
QB = {"token": "qb_demo_tok", "realm_id": "9130000000000001"}
XE = {"token": "xero_demo_tok", "tenant_id": "00000000-0000-0000-0000-00000000aaaa"}
X1, X2 = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


def tt(rows): return {"code": 0, "message": "OK", "data": {"list": rows}}


CASES = [
    # ---- TikTok Ads (the id travels in the `filtering` query, so `get` is the endpoint; test_tiktok_reads_the_right_ids checks the ids)
    dict(area="tiktok_ads", op="launch", conn=TT, payload={"name": "DEMO launch"}, res={"campaign_id": "1801", "adgroup_id": "1802", "ad_ids": ["1803"], "video_id": "v1", "status": "ENABLE"},
         get="/campaign/get/", found=tt([{"campaign_id": "1801", "operation_status": "ENABLE"}]), other=tt([{"campaign_id": "9999"}])),
    dict(area="tiktok_ads", op="hook_test", conn=TT, payload={"name": "DEMO hook test"}, res={"campaign_id": "1811", "adgroups": [{"hook": "A", "adgroup_id": "1812"}], "status": "ENABLE"},
         get="/campaign/get/", found=tt([{"campaign_id": "1811"}]), other=tt([])),
    dict(area="tiktok_ads", op="budget", conn=TT, payload={"adgroup_id": "1822", "was": 20, "daily_budget": 24}, res={"adgroup_id": "1822", "was": 20.0, "now": 24.0},
         get="/adgroup/get/", found=tt([{"adgroup_id": "1822", "budget": 24}]), other=tt([{"adgroup_id": "1822", "budget": 20}])),
    dict(area="tiktok_ads", op="pause", conn=TT, payload={"campaigns": ["1831", "1832"]}, res={"paused": ["1831", "1832"]},
         get="/campaign/get/", found=tt([{"campaign_id": "1831", "operation_status": "DISABLE"}, {"campaign_id": "1832", "operation_status": "DISABLE"}]),
         other=tt([{"campaign_id": "1831", "operation_status": "DISABLE"}])),
    dict(area="adsfix_tiktok", op="pause", conn=TT, payload={"platform": "tiktok", "id": "1842", "level": "adgroup", "name": "DEMO ad group"}, res={"paused": "1842", "name": "DEMO ad group"},
         get="/adgroup/get/", found=tt([{"adgroup_id": "1842", "operation_status": "DISABLE"}]), other=tt([{"adgroup_id": "1842", "operation_status": "ENABLE"}])),
    dict(area="adsfix_tiktok", op="scale", conn=TT, payload={"platform": "tiktok", "id": "1852", "was": "20.00", "daily_budget": "24.00"}, res={"adgroup": "1852", "was": "20.00", "now": "24.00"},
         get="/adgroup/get/", found=tt([{"adgroup_id": "1852", "budget": 24.0}]), other=tt([{"adgroup_id": "1852", "budget": 20.0}])),
    # ---- LinkedIn Ads
    dict(area="linkedin_ads", op="pause_campaign", conn=LI, payload={"campaign_id": "9001"}, res={"campaign_id": "9001", "status": "PAUSED"},
         get="/adAccounts/500000123/adCampaigns/9001", found={"id": 9001, "name": "DEMO campaign", "status": "PAUSED"}, other={"id": 9002, "status": "PAUSED"}),
    dict(area="linkedin_ads", op="set_daily_budget", conn=LI, payload={"campaign_id": "9011", "daily_budget": 30}, res={"campaign_id": "9011", "daily_budget": 30.0, "currency": "USD"},
         get="/adAccounts/500000123/adCampaigns/9011", found={"id": 9011, "dailyBudget": {"amount": "30.00", "currencyCode": "USD"}}, other={"id": 9011, "dailyBudget": {"amount": "20.00"}}),
    # ---- Pinterest
    dict(area="pinterest", op="create_board", conn=PN, payload={"name": "DEMO board"}, res={"board_id": "7001", "name": "DEMO board"},
         get="/v5/boards/7001", found={"id": "7001", "name": "DEMO board"}, other={"id": "7999"}),
    dict(area="pinterest", op="create_pin", conn=PN, payload={"board_id": "7001", "image_url": "https://example.com/demo.jpg", "title": "DEMO pin"}, res={"pin_id": "7101"},
         get="/v5/pins/7101", found={"id": "7101"}, other={"id": "7999"}),
    dict(area="pinterest_ads", op="pause_campaign", conn=PNA, payload={"campaign_id": "7201"}, res={"campaign_id": "7201", "status": "PAUSED", "ok": True},
         get="/ad_accounts/549755880001/campaigns/7201", found={"id": "7201", "status": "PAUSED"}, other={"id": "7201", "status": "ACTIVE"}),
    dict(area="pinterest_ads", op="set_daily_cap", conn=PNA, payload={"campaign_id": "7211", "daily_cap": 25}, res={"campaign_id": "7211", "daily_cap": 25.0, "ok": True},
         get="/ad_accounts/549755880001/campaigns/7211", found={"id": "7211", "daily_spend_cap": 25_000_000}, other={"id": "7211", "daily_spend_cap": 20_000_000}),
    # ---- Instagram + Facebook
    dict(area="social_meta", op="post", conn=FB, payload={"network": "facebook", "message": "DEMO post"}, res={"network": "facebook", "post_id": "1000001_555", "scheduled_for": None},
         get="/1000001_555", found={"id": "1000001_555", "permalink_url": "https://www.facebook.com/1000001/posts/555"}, link="https://www.facebook.com/1000001/posts/555", other={"id": "1000001_556"}),
    dict(area="social_meta", op="post", conn=FB, payload={"network": "instagram", "caption": "DEMO post", "image_url": "https://example.com/demo.jpg"}, res={"network": "instagram", "media_id": "17900001"},
         get="/17900001", found={"id": "17900001", "permalink": "https://www.instagram.com/p/DEMO1/"}, link="https://www.instagram.com/p/DEMO1/", other={"id": "17900002"}),
    # ---- Square
    dict(area="square_pay", op="create_payment_link", conn=SQ, payload={"name": "DEMO payment", "amount": 10}, res={"payment_link_id": "PLDEMO01", "url": "https://sandbox.square.link/u/DEMO01", "order_id": "ODEMO01"},
         get="/v2/online-checkout/payment-links/PLDEMO01", found={"payment_link": {"id": "PLDEMO01", "url": "https://sandbox.square.link/u/DEMO01"}}, link="https://sandbox.square.link/u/DEMO01",
         other={"payment_link": {"id": "PLOTHER"}}),
    dict(area="square_pay", op="create_customer", conn=SQ, payload={"email": "demo.buyer@example.com", "first_name": "DEMO"}, res={"customer_id": "CUSTDEMO01"},
         get="/v2/customers/CUSTDEMO01", found={"customer": {"id": "CUSTDEMO01"}}, other={"customer": {"id": "CUSTOTHER"}}),
    dict(area="square_pay", op="create_invoice", conn=SQ, payload={"customer_id": "CUSTDEMO01", "amount": 10, "due_date": "2027-01-31"},
         res={"invoice_id": "inv:0-DEMO01", "status": "UNPAID", "public_url": "https://sandbox.squareup.com/pay-invoice/DEMO01"},
         get="/v2/invoices/inv:0-DEMO01", found={"invoice": {"id": "inv:0-DEMO01", "status": "UNPAID", "public_url": "https://sandbox.squareup.com/pay-invoice/DEMO01"}},
         link="https://sandbox.squareup.com/pay-invoice/DEMO01", other={"invoice": {"id": "inv:0-DEMO01", "status": "DRAFT"}}),
    dict(area="square_pay", op="refund_payment", conn=SQ, payload={"payment_id": "PAYDEMO0000001", "amount": 5}, res={"refund_id": "PAYDEMO0000001_RFDEMO", "status": "PENDING"},
         get="/v2/refunds/PAYDEMO0000001_RFDEMO", found={"refund": {"id": "PAYDEMO0000001_RFDEMO", "status": "PENDING"}}, other={"refund": {"id": "OTHER"}}),
    # ---- Stripe
    dict(area="stripe_pay", op="payment_link", conn=ST, payload={"name": "DEMO call", "amount": 150, "currency": "gbp"},
         res={"url": "https://buy.stripe.com/test_DEMO01", "price_id": "price_demo01", "link_id": "plink_demo01", "amount": "GBP 150.00", "name": "DEMO call"},
         get="/v1/payment_links/plink_demo01", found={"id": "plink_demo01", "url": "https://buy.stripe.com/test_DEMO01"}, link="https://buy.stripe.com/test_DEMO01", other={"id": "plink_other"}),
    dict(area="stripe_pay", op="invoice", conn=ST, payload={"email": "demo.buyer@example.com", "amount": 50, "currency": "gbp"},
         res={"invoice_id": "in_demo01", "url": "https://invoice.stripe.com/i/DEMO01", "amount": "GBP 50.00", "to": "demo.buyer@example.com", "due_days": 7, "state": "sent", "receipt": "provider"},
         get="/v1/invoices/in_demo01", found={"id": "in_demo01", "status": "open", "hosted_invoice_url": "https://invoice.stripe.com/i/DEMO01"}, link="https://invoice.stripe.com/i/DEMO01",
         other={"id": "in_demo01", "status": "draft"}),
    dict(area="stripe_pay", op="refund", conn=ST, payload={"case_id": "DEMO-case", "charge_ref": "ch_demo01", "amount_minor": 500, "currency": "gbp", "idempotency_key": "a" * 24},
         res={"refund": {"id": "re_demo01", "object": "refund", "status": "succeeded", "amount": 500, "currency": "gbp", "charge": "ch_demo01"}, "refund_id": "re_demo01", "amount": "GBP 5.00",
              "state": "succeeded", "receipt": "provider", "provider_mode": "test", "replayed": False},
         get="/v1/refunds/re_demo01", found={"id": "re_demo01", "status": "succeeded"}, other={"id": "re_other"}),
    # ---- QuickBooks
    dict(area="quickbooks", op="create_customer", conn=QB, payload={"name": "DEMO customer"}, res={"customer_id": "501", "name": "DEMO customer"},
         get="/company/9130000000000001/customer/501", found={"Customer": {"Id": "501"}}, other={"Customer": {"Id": "599"}}),
    dict(area="quickbooks", op="create_item", conn=QB, payload={"name": "DEMO item", "income_account_id": "79"}, res={"item_id": "511", "name": "DEMO item"},
         get="/company/9130000000000001/item/511", found={"Item": {"Id": "511"}}, other={"Item": {"Id": "599"}}),
    dict(area="quickbooks", op="create_invoice", conn=QB, payload={"customer_id": "501", "amount": 100}, res={"invoice_id": "521", "number": "1001", "total": 100.0},
         get="/company/9130000000000001/invoice/521", found={"Invoice": {"Id": "521", "DocNumber": "1001"}}, other={"Invoice": {"Id": "599"}}),
    dict(area="quickbooks", op="send_invoice", conn=QB, payload={"invoice_id": "531"}, res={"invoice_id": "531", "email_status": "EmailSent", "sent_to": "demo.buyer@example.com"},
         get="/company/9130000000000001/invoice/531", found={"Invoice": {"Id": "531", "EmailStatus": "EmailSent"}}, other={"Invoice": {"Id": "531", "EmailStatus": "NeedToSend"}}),
    dict(area="quickbooks", op="record_payment", conn=QB, payload={"customer_id": "501", "invoice_id": "521", "amount": 100}, res={"payment_id": "541", "amount": 100.0},
         get="/company/9130000000000001/payment/541", found={"Payment": {"Id": "541"}}, other={"Payment": {"Id": "599"}}),
    dict(area="quickbooks", op="create_expense", conn=QB, payload={"amount": 12, "payment_account_id": "35", "expense_account_id": "7"}, res={"expense_id": "551", "amount": 12.0},
         get="/company/9130000000000001/purchase/551", found={"Purchase": {"Id": "551"}}, other={"Purchase": {"Id": "599"}}),
    # ---- Xero
    dict(area="xero", op="create_contact", conn=XE, payload={"name": "DEMO contact"}, res={"contact_id": X1, "name": "DEMO contact"},
         get=f"/Contacts/{X1}", found={"Contacts": [{"ContactID": X1}]}, other={"Contacts": [{"ContactID": X2}]}),
    dict(area="xero", op="create_invoice", conn=XE, payload={"contact_id": X2, "amount": 100, "account_code": "200"}, res={"invoice_id": X1, "number": "INV-DEMO", "status": "DRAFT", "total": 100},
         get=f"/Invoices/{X1}", found={"Invoices": [{"InvoiceID": X1, "Status": "DRAFT"}]}, other={"Invoices": []}),
    dict(area="xero", op="record_payment", conn=XE, payload={"invoice_id": X2, "account_code": "090", "amount": 100}, res={"payment_id": X1, "amount": 100.0},
         get=f"/Payments/{X1}", found={"Payments": [{"PaymentID": X1}]}, other={"Payments": [{"PaymentID": X2}]}),
    dict(area="xero", op="create_bank_transaction", conn=XE, payload={"type": "SPEND", "contact_id": X2, "bank_account_code": "090", "account_code": "400", "amount": 12},
         res={"bank_transaction_id": X1, "type": "SPEND"}, get=f"/BankTransactions/{X1}", found={"BankTransactions": [{"BankTransactionID": X1}]}, other={"BankTransactions": [{"BankTransactionID": X2}]}),
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['area']}.{c['op']}.{c['payload'].get('network') or c['payload'].get('level') or ''}".rstrip("."))
def test_read_back_contract(net, case):  # noqa: F811
    C.run(net, case)


def test_tiktok_reads_the_right_ids(net):  # noqa: F811
    """TikTok's reads carry the ids in the `filtering` query, not the path: the read-back must ask for exactly the ids just written."""
    import json
    for case in [c for c in CASES if c["area"] in ("tiktok_ads", "adsfix_tiktok")]:
        net.routes.clear(); del net.calls[:]
        net.on("GET", case["get"], case["found"])
        assert C._confirm(case).get("confirmed") is True
        (call,) = net.calls
        want = case["res"].get("paused") or case["res"].get("campaign_id") or case["res"].get("adgroup_id") or case["res"].get("adgroup")
        want = [str(x) for x in (want if isinstance(want, list) else [want])]
        assert call["params"]["advertiser_id"] == TT["advertiser_id"]
        assert list(json.loads(call["params"]["filtering"]).values()) == [want], (case["op"], call["params"])


def test_adsfix_tiktok_ad_level_pause_reads_the_ad(net):  # noqa: F811
    case = dict(area="adsfix_tiktok", op="pause", conn=TT, payload={"platform": "tiktok", "id": "1861", "level": "ad", "name": "DEMO ad"}, res={"paused": "1861", "name": "DEMO ad"},
                get="/ad/get/", found=tt([{"ad_id": "1861", "operation_status": "DISABLE"}]), other=tt([{"ad_id": "1861", "operation_status": "ENABLE"}]))
    C.run(net, case)


@pytest.mark.parametrize("area,op,wrong", [
    ("tiktok_ads", "pause", tt([{"campaign_id": "1831", "operation_status": "DISABLE"}, {"campaign_id": "1832", "operation_status": "ENABLE"}])),
    ("linkedin_ads", "pause_campaign", {"id": 9001, "status": "ACTIVE"}),
])
def test_a_change_the_provider_does_not_show_is_not_confirmed(net, area, op, wrong):  # noqa: F811
    """The id is there but the provider still shows the old state: held as unknown, never 'done'."""
    case = next(c for c in CASES if c["area"] == area and c["op"] == op)
    net.on("GET", case["get"], wrong)
    with pytest.raises(hub.ExError) as e: C._confirm(case)
    assert e.value.kind == "unknown" and all(c["method"] == "GET" for c in net.calls)


def test_every_gated_op_in_these_areas_has_exactly_one_of_verify_or_no_verify():
    hub.load_areas()
    areas = ("adsfix_meta", "adsfix_google", "adsfix_tiktok", "google_ads", "tiktok_ads", "tiktok_content", "linkedin", "linkedin_ads", "pinterest", "pinterest_ads",
             "social_meta", "social_schedule", "paypal_pay", "square_pay", "stripe_pay", "quickbooks", "xero")
    for aid in areas:
        for op, o in hub.AREAS[aid]["ops"].items():
            v, nv = o.get("verify"), o.get("no_verify")
            if not o.get("gate"):   # a pure read carries neither
                assert not v and not nv, f"{aid}.{op} is a read: no verify / no_verify"; continue
            assert bool(v) != bool(nv), f"{aid}.{op} needs exactly one of verify / no_verify"
            if nv: assert isinstance(nv, str) and len(nv) > 20 and not any(w in nv for w in ("Claude", "GPT", "SOP")), (aid, op)
            else: assert callable(v), (aid, op)
