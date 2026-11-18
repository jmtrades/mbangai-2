"""P6 items 3, 7, 8 and 9 (live test 17 Nov). Offline: no network, no Stripe, no spend.
3  no income figure in outreach drafts; the claims guard catches "$X a month" promises in any copy (/terms: "We make no income claims").
7  LinkedIn "Scope openid is not authorized" names the LinkedIn products to add (openid stays: /v2/userinfo needs it).
8  /acceptable-use names no person.
9  the owner can remove a suspended test client workspace (confirm = id), data moved aside, never the owner workspace."""
import re, uuid, pytest
from operator_ai import guardrails, tenancy, oauth_connect, db

# ---------------------------------------------------------------- 3
PROMISES = ["Let me make Acme Coaching $50k-$100k a month through webinars, starting with the no-shows.",
            "We'll get you to £10k a month in 90 days.", "This could bring in $20k/mo for your practice.",
            "Build a $50k–$100k/month coaching business", "I can help you make $5,000 a month from one webinar.",
            "you could earn €8k per month with this funnel"]
FINE = ["Spend £50 a day on the test campaign.", "Your offer is $2,000; aim for two calls a week.", "Cost per lead was $40 last month.",
        "Let me help Acme Coaching grow through webinars, starting with the no-shows."]

def test_claims_guard_catches_dollar_a_month_promises_in_any_copy():
    for t in PROMISES:
        f = [x for x in guardrails.scan(t) if x["group"] in ("claims", "deception")]   # the specific income-claim label may win
        assert f, t
    for t in FINE:
        assert not [x for x in guardrails.scan(t) if x["rule"].startswith("income claim ($X")], t

def test_prospect_copy_allows_no_figure_not_even_the_old_range():
    assert guardrails.check("Let me make Acme $50k-$100k a month through ads, starting with the leads you have.", prospect=True, opener=True)["blocked"]
    ok = guardrails.check("Let me help Acme grow through ads, starting with the leads you already have.", prospect=True, opener=True)
    assert not ok["blocked"], ok["flags"]

def test_sales_target_line_never_carries_a_figure():
    from operator_ai.agents import sales
    for tier in ("hot", "warm", "cold"):
        tg = sales.target({"brand": "Acme", "bottleneck": "no-shows"}, tier)
        line = sales.target_line(tg)
        assert tg["figure"] is None and "$" not in line and line.startswith("Let me help Acme grow through")

def test_outreach_drafts_carry_no_figure():
    from operator_ai import outreach_loop
    for d in (outreach_loop.draft_opener("Acme", "runs webinars"), outreach_loop.draft_followup("Acme", 7), outreach_loop.draft_booking("Acme", ["Mon 10:00 UK", "Mon 14:00 UK"])):
        assert "$" not in d["body"] and not re.search(r"\d\s?k\b", d["body"]) and not d["guard"]["blocked"], d

# ---------------------------------------------------------------- 7
def test_linkedin_scope_error_names_the_products(monkeypatch):
    assert "openid" in oauth_connect.LI_SCOPES["linkedin"]   # /v2/userinfo (author id for posts) needs it
    h = oauth_connect.LI_PRODUCT_HINT
    assert "Sign In with LinkedIn using OpenID Connect" in h and "Share on LinkedIn" in h and "Advertising API" in h

# ---------------------------------------------------------------- 8
def test_acceptable_use_names_no_person():
    from fastapi.testclient import TestClient
    from operator_ai import app as A
    with db.use(db.DB): db.init()
    a = TestClient(A.app).get("/acceptable-use").text
    assert "impersonate" in a and not re.search(r"haynes|jeremy|including MBang,", a, re.I)

# ---------------------------------------------------------------- 9
PW = "correct-horse-battery-1"
def test_owner_removes_a_suspended_test_workspace_only_with_the_id_confirmed():
    t = f"qa{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "QA live test", "client", owner_username=f"u{t}", owner_password=PW)
    tenancy.add_login(f"u{t}", t); assert tenancy.login_tenant(f"u{t}")["id"] == t
    with pytest.raises(tenancy.TenantError, match="suspend"): tenancy.remove(t, t)
    tenancy.suspend(t)
    with pytest.raises(tenancy.TenantError, match="confirm"): tenancy.remove(t, "wrong")
    out = tenancy.remove(t, t, by="test")
    assert out["removed"] and out["logins_removed"] == 1 and out["moved_to"] and "/.removed/" in out["moved_to"].replace("\\", "/")
    assert tenancy.get(t) is None and tenancy.login_tenant(f"u{t}") is None
    with pytest.raises(tenancy.TenantError, match="no such"): tenancy.remove(t, t)

def test_owner_workspace_and_legacy_cannot_be_removed():
    with pytest.raises(tenancy.TenantError): tenancy.remove("owner", "owner")

# ---------------------------------------------------------------- 5
def test_three_line_funnel_page_does_not_score_100():
    from operator_ai import coaching, critique
    page = "Free workshop for coaches\nLearn how to get booked calls from webinars\nRegister now: save my seat"
    for kind in ("funnel", "registration_page", "landing_page"):
        r = coaching.review(page, kind) if kind == "funnel" else critique.score(page, kind)
        assert r["score"] < 100 and r["score"] <= critique.SHORT_CAP, (kind, r["score"])

def test_kind_vsl_is_scored_as_a_vsl_not_a_dm():
    from operator_ai import coaching
    r = coaching.review("If you run a coaching offer, here's how the offer works. This is not for beginners. Click below to book a call.", "vsl")
    assert r["kind"] == "vsl" and r["critique_kind"] == "vsl_script" and "VSL" in r["label"]
    assert coaching.review("hey, quick one", "dm")["critique_kind"] == "dm_opener"
