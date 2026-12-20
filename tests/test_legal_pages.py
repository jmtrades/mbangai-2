"""Launch package C: the six public legal pages, visible placeholders + DRAFT banner, readiness, numbers matching the billing code,
the pixel consent gate on member pages, and the terms version recorded at sign-up."""
import os, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, db, legal

PAGES = ("/terms", "/privacy", "/refunds", "/acceptable-use", "/cookies", "/ai-disclaimer", "/data-deletion", "/support", "/dpa")
KEYS = ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_SUPPORT_EMAIL", "OPERATOR_PUBLIC_URL", "OPERATOR_LEGAL_COMPANY_NO", "OPERATOR_LEGAL_VAT_NO", "OPERATOR_LEGAL_TRADING_NAME", "OPERATOR_LEGAL_SHOW_DRAFT")


@pytest.fixture
def c(monkeypatch):
    for k in KEYS: monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)


def test_all_pages_public_with_support_email_placeholders_and_draft(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_LEGAL_SHOW_DRAFT", "1")   # draft mode only when explicitly kept (fix 13 Nov)
    for p in PAGES:
        r = c.get(p)
        assert r.status_code == 200, p
        assert legal.SUPPORT_EMAIL_DEFAULT in r.text, p
        assert legal.DRAFT_TEXT in r.text and "{COMPANY_LEGAL_NAME}" in r.text, p
        for ph in ("{REGISTERED_ADDRESS}", "{COMPANY_NUMBER}", "{VAT_NUMBER}"): assert ph in r.text, (p, ph)
        for q in PAGES: assert f"href='{q}'" in r.text, (p, q)   # every page links every other page (footer + nav)
        assert f"Version {legal.VERSION}" in r.text


def test_set_details_replace_placeholders_and_nothing_is_invented(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_LEGAL_ENTITY", "Example Trading Ltd"); monkeypatch.setenv("OPERATOR_LEGAL_ADDRESS", "1 Test Street, Testtown")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setenv("OPERATOR_LEGAL_COMPANY_NO", "none"); monkeypatch.setenv("OPERATOR_LEGAL_VAT_NO", "none"); monkeypatch.setenv("OPERATOR_LEGAL_TRADING_NAME", "none")
    for p in PAGES:
        t = c.get(p).text
        assert legal.DRAFT_TEXT not in t and "{COMPANY_LEGAL_NAME}" not in t and "Example Trading Ltd" in t and "1 Test Street, Testtown" in t
        assert not legal.PLACEHOLDER_RX.search(t), (p, legal.PLACEHOLDER_RX.search(t))
        assert "company number" not in t and "VAT number" not in t   # declared "none": not shown, not invented
    monkeypatch.setenv("OPERATOR_LEGAL_COMPANY_NO", "12345678"); monkeypatch.setenv("OPERATOR_LEGAL_VAT_NO", "GB123456789")
    t = c.get("/terms").text; assert "company number 12345678" in t and "VAT number GB123456789" in t


def test_readiness_fails_while_any_page_shows_a_placeholder(c, monkeypatch):
    """Phase 4: the readiness check fails on ANY placeholder still visible on a legal page, and passes only when none is left."""
    monkeypatch.setenv("OPERATOR_LEGAL_SHOW_DRAFT", "1")
    full = {"OPERATOR_LEGAL_ENTITY": "E Ltd", "OPERATOR_LEGAL_ADDRESS": "A street", "OPERATOR_PUBLIC_URL": "https://x.test",
            "OPERATOR_LEGAL_COMPANY_NO": "none", "OPERATOR_LEGAL_VAT_NO": "GB1", "OPERATOR_LEGAL_TRADING_NAME": "E Trading"}
    for drop in [None] + list(full):
        for k, v in full.items():
            if k == drop: monkeypatch.delenv(k, raising=False)
            else: monkeypatch.setenv(k, v)
        shown = any(legal.PLACEHOLDER_RX.search(c.get(p).text) for p in PAGES)
        r = legal.readiness()
        assert r["ready"] is (drop is None), (drop, r["missing"])
        if drop != "OPERATOR_PUBLIC_URL": assert shown is (drop is not None), drop   # every missing business detail is visible on a page
    monkeypatch.setenv("OPERATOR_LEGAL_ENTITY", "{COMPANY_LEGAL_NAME}")   # pasting the placeholder itself isn't setting it
    assert not legal.readiness()["ready"]


def test_ai_disclaimer_page_and_support_email(c):
    t = c.get("/ai-disclaimer").text
    for w in ("AI output can be wrong", "Not professional advice", "no income claims", "Not a real person", "hello@mbangai.com"): assert w.lower() in t.lower(), w
    assert "href='/ai-disclaimer'" in c.get("/terms").text and "ai-disclaimer" in legal.readiness()["pages"]


def test_unset_pages_show_no_business_names_other_than_env_or_placeholder(c):
    t = c.get("/terms").text
    for word in re.findall(r"\b[A-Z][A-Za-z]+ (?:Ltd|Limited|LLP|LLC|Inc)\b", t): pytest.fail(f"invented entity: {word}")


def test_readiness_lists_exactly_what_junior_must_supply(c, monkeypatch):
    r = legal.readiness()
    assert {"OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_PUBLIC_URL"} <= set(r["missing_env"]) and r["ready"] is False
    assert "OPERATOR_SUPPORT_EMAIL" not in r["missing_env"]   # the support address has a configured fallback
    assert r["solicitor_reviewed"] is False and r["launch_ready"] is False
    assert {"refunds", "acceptable-use", "cookies", "ai-disclaimer"} <= set(r["pages"]) and len(r["optional_missing"]) == 3
    assert set(r["placeholders"]) == {"{COMPANY_LEGAL_NAME}", "{REGISTERED_ADDRESS}", "{TRADING_NAME}", "{COMPANY_NUMBER}", "{VAT_NUMBER}"}
    for k, v in (("OPERATOR_LEGAL_ENTITY", "E Ltd"), ("OPERATOR_LEGAL_ADDRESS", "A"), ("OPERATOR_PUBLIC_URL", "https://x.test"),
                 ("OPERATOR_LEGAL_COMPANY_NO", "none"), ("OPERATOR_LEGAL_VAT_NO", "none"), ("OPERATOR_LEGAL_TRADING_NAME", "none")): monkeypatch.setenv(k, v)
    r = legal.readiness(); assert r["ready"] and not r["launch_ready"]   # still blocked on the solicitor sign-off
    monkeypatch.setattr(legal, "_reviewed", lambda: {"solicitor_reviewed": True, "reviewed_at": 1, "reviewer_note": "x"})
    assert legal.readiness()["launch_ready"]


def test_signoff_is_box_only():
    from operator_ai import settings
    assert {"legal_reviewed_at", "accountant_vat_signoff_at", "stripe_tax_confirmed_at"} <= settings.BOX_ONLY


def test_refund_page_numbers_come_from_the_billing_code(c):
    from operator_ai import billing_ops, billing_state as BS, price_book, auto_refill
    t = c.get("/refunds").text
    assert f"<span id='refund-days'>{billing_ops.REFUND_DAYS}</span>" in t and billing_ops.REFUND_DAYS == 14
    assert f"<span id='topup-months'>{round(price_book.current()['topup_expiry_days'] / 30.4)}</span>" in t and "<span id='topup-months'>12</span>" in t
    assert "<span id='rollover-pct'>50</span>" in t
    for n in (BS.PAST_DUE_DAYS, BS.GRACE_DAYS, BS.DATA_KEEP_DAYS, BS.FUNNELS_LIVE_DAYS): assert f"{n} days" in t or f"{n} more days" in t
    assert "Top up automatically: when my balance drops below the level I set" in t and "{threshold}" not in t and "{pack}" not in t   # QA audit 8 Dec: described, no unfilled placeholders
    assert auto_refill.CONSENT.startswith("Top up automatically")


def test_aup_and_terms_rules(c):
    a = c.get("/acceptable-use").text
    for w in ("spam", "impersonate", "people who teach the programme", "likeness", "fake testimonials", "income claims", "robots.txt"): assert w in a, w
    t = c.get("/terms").text
    assert "no income claims" in t.lower() and "/refunds" in t and "AI output can be wrong" in t


def test_cookie_policy_lists_what_the_code_sets(c):
    t = c.get("/cookies").text
    for k in ("opai_session", "trk_", "mbai_trk", "theme", "Meta pixel"): assert k in t, k
    assert "only after the visitor chooses Allow" in t


def test_funnel_engine_pixel_waits_for_consent():
    from operator_ai.funnel_engine import generate as G
    tags = [G._pixel("123456789012"), G._gtm("GTM-ABC123")]
    html = G._consented(tags)
    assert "connect.facebook.net" in html and "googletagmanager.com" in html
    # the loaders sit inside load(), which only runs on a stored "1" or a click on Allow
    i = html.index("function load(){"); assert html.index("connect.facebook.net") > i
    assert 'v==="1"){load()}' in html and "data-trk=\"0\"" in html and "data-trk=\"1\"" in html
    assert "<script>!function(f,b,e,v" not in html   # the raw pixel tag is never emitted on its own
    assert G._consented([]) == ""


def test_terms_acceptance_records_the_version():
    with db.use(db.DB):
        db.init(); v = legal.record_acceptance("tester", "t_x", via="signup")
        row = db.q("SELECT * FROM audit WHERE action='terms_accepted' AND target='tenant:t_x' ORDER BY rowid DESC LIMIT 1", one=True)
    assert v == legal.VERSION and row and legal.VERSION in row["detail"]


def test_page_wording_hash_recorded(c):
    c.get("/refunds")
    with db.use(db.DB): r = db.q("SELECT * FROM legal_versions WHERE page='refunds' AND version=?", (legal.VERSION,), one=True)
    assert r and len(r["sha256"]) == 64


def test_logged_out_visitor_sees_no_tokens_and_nothing_invented_and_the_draft_banner(c):
    """Fix 13 Nov (legal P1): with the business details unset, a logged-out visitor sees "Details on request, contact hello@mbangai.com",
    never a raw {COMPANY_*} token or the yellow draft banner, and no invented company number. Readiness still says what is missing."""
    for p in PAGES:
        t = c.get(p).text
        assert not legal.PLACEHOLDER_RX.search(t), (p, legal.PLACEHOLDER_RX.search(t))
        assert legal.DRAFT_TEXT in t and "class='draft'" in t, p   # Launch FINAL A-10 supersedes fix 13 Nov: the banner shows until details land
        assert "hello@mbangai.com" in t and "on request" in t, p
        assert not re.search(r"company number \d", t) and not re.search(r"VAT number [A-Z]{0,2}\d", t), p
        assert "davidmbangelemva" not in t, p
    for p in ("/terms", "/privacy"):   # Junior 5 Dec 2026 (Meta verification): the operator line replaces "Business details: Details on request"
        t = c.get(p).text
        assert "MBang AI is operated by Junior Martin and Ramsey Elkhatib." in t and "Business details: Details on request" not in t, p
    assert not legal.readiness()["ready"] and "{COMPANY_LEGAL_NAME}" in legal.readiness()["placeholders"]   # the owner's checklist is unchanged
    terms = c.get("/terms").text
    refunds = c.get("/refunds").text
    assert "Commas" in terms and "Commas" in refunds
    assert "TBD" not in terms and "TODO" not in terms and "[Company]" not in terms
    for p in PAGES:
        assert c.get(p).status_code == 200, p


def test_robots_never_says_not_production():
    from operator_ai import public_site
    t = public_site.robots_text(production=False)
    assert "OPERATOR_ENV" not in t and "not production" not in t.lower() and "Not live yet" not in t and "Disallow: /" in t


def test_operator_line_on_every_public_page_footer(c):
    """Junior 5 Dec 2026 (Meta business verification): "MBang AI is operated by Junior Martin and Ramsey Elkhatib." in the footer of every public
    server page, and in the landing footer (web/src/door/Door.tsx). No address is published by it."""
    line = "MBang AI is operated by Junior Martin and Ramsey Elkhatib."
    assert legal.OPERATED_BY == line
    for p in list(PAGES) + ["/pricing", "/about", "/contact", "/checkout/whop", "/checkout/whop?plan=yearly"]:
        t = c.get(p).text
        assert line in t, p
        foot = t.split("<footer", 1)[1] if "<footer" in t else t.rsplit("</main>", 1)[0][-400:]
        assert line in foot, p
    door = (Path(__file__).resolve().parents[1] / "web" / "src" / "door" / "Door.tsx").read_text(encoding="utf-8")
    assert line in door.split("function Footer", 1)[1].split("function Legal", 1)[0]
