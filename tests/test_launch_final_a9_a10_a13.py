"""Launch FINAL A-9 (no demo widget on the landing; cookie notice capped), A-10 (draft banner until legal details land; ICO number),
A-13 (members never see switch names or 'vault' in channel status)."""
import json, pathlib
from operator_ai import whitelabel as WL, legal

WEB = pathlib.Path(__file__).resolve().parents[1] / "web" / "src" / "door" / "Door.tsx"


def test_landing_has_no_demo_widget_and_a_capped_cookie_notice():
    d = WEB.read_text(encoding="utf-8")
    assert "AiCoachCall" not in d and "DEMO" not in d and "Stock avatar" not in d
    assert "max-h-[25vh]" in d and 'aria-label="Cookies"' in d


def test_legal_banner_until_details_then_ico(monkeypatch):
    for k in ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_LEGAL_SHOW_DRAFT", legal.ICO_ENV):
        monkeypatch.delenv(k, raising=False)
    t = legal._page("Terms of Service", "<p>x</p>", "terms").body.decode()
    assert legal.DRAFT_TEXT in t
    assert legal.DRAFT_TEXT not in legal._page("About", "<p>x</p>", "about").body.decode()   # business pages carry no legal banner
    for k, v in (("OPERATOR_LEGAL_ENTITY", "Acme Ltd"), ("OPERATOR_LEGAL_ADDRESS", "1 High St"), ("OPERATOR_SUPPORT_EMAIL", "help@acme.test"),
                 ("OPERATOR_PUBLIC_URL", "https://app.acme.test"), ("OPERATOR_LEGAL_COMPANY_NO", "01234567"), ("OPERATOR_LEGAL_VAT_NO", "none"), ("OPERATOR_LEGAL_TRADING_NAME", "none"),
                 (legal.ICO_ENV, "ZA123456")):
        monkeypatch.setenv(k, v)
    t = legal._page("Terms of Service", "<p>x</p>", "terms").body.decode()
    assert legal.DRAFT_TEXT not in t and "ICO registration ZA123456" in t and "company number 01234567" in t and "on request" not in t


def test_member_channel_reasons_are_plain():
    raw = json.dumps({"reasons": ["owner switch live_telegram_enabled is OFF", "no telegram keys in this tenant's vault",
                                  "stored-only path: drafts are kept, nothing can be delivered until a provider is wired"]})
    out = WL.json_text(raw); j = json.loads(out)
    assert j["reasons"][0] == "Not connected yet: connect Telegram in Settings → Connections." == j["reasons"][1]
    for bad in ("owner switch", "vault", "live_telegram_enabled", "provider is wired"): assert bad not in out


def test_transactional_mail_skips_the_prospect_name_rule_only():
    """A-12: a low-balance notice titled 'MBang AI: ...' is not held by the course-provider-name rule; a claim still blocks it."""
    from operator_ai import guardrails as G
    meta = {"transactional": True, "category": "low_balance", "prospect_facing": False, "opener": False}
    assert not G.check_item(meta, "MBang AI: your credits are running low", "You have 40 credits left. Top up any time in Billing.")["blocked"]
    # P0-7 (fix-all 81b79317): the exact product name is allowed in any platform-originated item; bare "MBang" is still held
    assert not G.check_item({"prospect_facing": False}, "MBang AI: your credits are running low", "You have 40 credits left.")["blocked"]
    assert G.check_item({"prospect_facing": False}, "MBang: your credits are running low", "You have 40 credits left.")["blocked"]
    assert G.check_item(meta, "MBang AI: receipt", "Guaranteed results or your money back.")["blocked"]
    assert G.check_item({**meta, "prospect_facing": True}, "MBang AI: hi", "hello")["blocked"]


def test_data_deletion_page_states_the_30_day_route():
    """A-11 minimum: until self-serve delete/export ships, /data-deletion states the email route and the 30-day limit."""
    t = legal.data_deletion_page().body.decode()
    assert "hello@mbangai.com" in t and "within 30 days" in t and "export my data" in t and "delete my" in t
