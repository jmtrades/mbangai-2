"""12 Dec 2026: Whop checkout has no inline event-handler attributes (CSP), the claim email input has a placeholder,
and member-pasted Ad Library links on fb.com / meta.com are recognised like facebook.com."""
import re
from operator_ai.funnel_engine.providers import member_links


def test_whop_pages_have_no_inline_onerror_attribute():
    src = open("operator_ai/whop_billing.py").read()
    assert "onerror='window.__whopErr=1'" not in src
    assert src.count("addEventListener('error'") >= 2


def test_claim_email_has_placeholder():
    src = open("operator_ai/paywall.py").read()
    assert "placeholder='Email you paid with'" in src


def test_ad_library_hosts():
    for host in ("https://www.facebook.com", "https://facebook.com", "https://m.facebook.com", "https://fb.com", "https://www.meta.com"):
        p = member_links.parse(host + "/ads/library/?id=123456789")
        assert p["ad_ids"] == ["123456789"], host
    p = member_links.parse("https://www.facebook.com/ads/library/?view_all_page_id=42 https://example.com/vsl")
    assert p["page_ids"] == ["42"] and p["landing_urls"] == ["https://example.com/vsl"]
    assert member_links.parse("https://www.instagram.com/p/abc/")["ignored"]
