"""Package 55: ethical local SEO / service-area page workflow (approval-ready drafts only; nothing published).

Deterministic HTML / manifest assertions only. Anything that would need a crawl, a rank check or a provider is NOT here: the
'measurement' block is a proposal and the tests assert it says so. All fixture businesses are DEMO."""
import io, re, zipfile
import pytest
from operator_ai import local_seo as L, sites


# ---------------------------------------------------------------- DEMO fixtures: two contrasting members
def plumber():
    return {"business_name": "Harrow Heat (DEMO)", "services": [{"name": "Boiler installation", "detail": "Gas boiler replacement and new installs by Gas Safe registered engineers."}, "Boiler repair"],
            "coverage": [{"name": "Harrow", "evidence": ["Our two engineers are based in Pinner, ten minutes from Harrow town centre.", "We completed boiler installs in HA1 and HA2 flats and terraces throughout 2025."],
                          "demand": "11 enquiries from Harrow postcodes in Q3 2025 (CRM export)"},
                         {"name": "Wembley", "evidence": ["Wembley jobs are mostly older semi-detached houses with back-boiler conversions.", "Parking near the stadium on event days changes our arrival times; we book around the fixture list."],
                          "demand": "4 enquiries from Wembley postcodes in Q3 2025 (CRM export)"},
                         {"name": "Ruislip"}],
            "capacity": "2 engineers; up to 6 installs a week", "hours": "Mon-Fri 8am-6pm", "address": {"line": "12 Demo Road, Pinner", "location": "Pinner", "verified": True, "source": "lease"}}

def dentist():
    return {"business_name": "Calm Dental (DEMO)", "services": ["Invisible aligners", "Dental hygiene"],
            "coverage": [{"name": "Shoreditch", "evidence": ["The practice is on the Shoreditch High Street side of the Overground; most aligner patients come in before work.", "Evening aligner reviews on Tuesdays and Thursdays."],
                          "demand": "unknown"},
                         {"name": "Hackney", "evidence": ["Hackney patients are mostly referred from the two NHS practices we share a hygienist rota with.", "Saturday morning hygiene slots are booked by Hackney families first."]}],
            "capacity": "1 dentist, 1 hygienist; 10 new aligner starts a month", "address": {"line": "4 Demo Street, Shoreditch", "location": "Shoreditch", "verified": True, "source": "CQC registration"}}

PAGES_P = {"/": "Home", "/boiler-installation/": "Boiler installation", "/contact/": "Contact us"}
PAGES_D = {"/": "Home", "/invisible-aligners/": "Invisible aligners", "/book/": "Book a visit"}
U = {"username": "seo_member", "role": "member"}


def test_two_contrasting_members_adapt_without_leakage():
    mp = L.plan(U, plumber(), [("Harrow", "Boiler installation"), ("Wembley", "Boiler installation")], PAGES_P, domain="harrowheat.example", save=False)
    md = L.plan(U, dentist(), [("Shoreditch", "Invisible aligners"), ("Hackney", "Invisible aligners")], PAGES_D, domain="calmdental.example", save=False)
    assert mp["status"] == "approval_ready" and md["status"] == "approval_ready"
    hp = [L.render(d) for d in mp["drafts"]]; hd = [L.render(d) for d in md["drafts"]]
    assert "Pinner" in hp[0] and "HA1" in hp[0] and "fixture list" in hp[1] and "fixture list" not in hp[0]   # distinct location intent per page
    assert "working from 12 Demo Road, Pinner" not in hp[0] and "service area" in hp[0]   # the address is in Pinner, not Harrow: no fake local address
    assert "working from 4 Demo Street, Shoreditch" in hd[0] and "working from" not in hd[1]   # the dentist's verified address only on the page for its own place
    for h in hd: assert "boiler" not in h.lower() and "Harrow" not in h and "engineer" not in h.lower()   # no leakage between members
    for h in hp: assert "aligner" not in h.lower() and "Shoreditch" not in h
    for d in mp["drafts"] + md["drafts"]:   # demand / capacity / offer fit are explicit, never silently guessed
        assert d["demand"] and d["capacity"] and d["offer_fit"]
    assert md["drafts"][1]["demand"].startswith("unknown")   # Hackney gave no demand figure -> says so
    assert md["drafts"][0]["demand"] == "unknown"


def test_unknown_location_or_service_fails_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(L.config, "DATA_DIR", str(tmp_path))
    with pytest.raises(L.LocalSeoError, match="location not in your coverage"):
        L.plan(U, plumber(), [("Watford", "Boiler repair")], PAGES_P)
    with pytest.raises(L.LocalSeoError, match="service not in your service list"):
        L.plan(U, plumber(), [("Harrow", "Solar panels")], PAGES_P)
    with pytest.raises(L.LocalSeoError, match="doorway"):   # a coverage entry with no distinct evidence
        L.plan(U, plumber(), [("Ruislip", "Boiler repair")], PAGES_P)
    assert not list((tmp_path / "local_seo").rglob("*.json")) if (tmp_path / "local_seo").exists() else True   # nothing saved on refusal


def test_fake_address_reviews_ranking_promises_and_link_spam_rejected():
    f = plumber(); f["address"] = {"line": "1 Fake Parade, Harrow"}   # no verification, no source
    with pytest.raises(L.LocalSeoError, match="address rejected"): L.plan(U, f, [("Harrow", "Boiler repair")], PAGES_P, save=False)
    f = plumber(); f["proof"] = [{"text": "5 stars, best plumber in Harrow"}]
    with pytest.raises(L.LocalSeoError, match="proof rejected"): L.plan(U, f, [("Harrow", "Boiler repair")], PAGES_P, save=False)
    f = plumber(); f["coverage"][0]["evidence"].append("We will rank you on page one in 30 days.")
    with pytest.raises(L.LocalSeoError, match="ranking promise"): L.plan(U, f, [("Harrow", "Boiler repair")], PAGES_P, save=False)
    f = plumber(); f["offer_fit"] = "Guaranteed #1 on Google for Harrow boilers"
    with pytest.raises(L.LocalSeoError, match="ranking promise"): L.plan(U, f, [("Harrow", "Boiler repair")], PAGES_P, save=False)
    with pytest.raises(L.LocalSeoError, match="link rejected"):   # a link to a page that does not exist
        L.plan(U, plumber(), [("Harrow", "Boiler repair")], PAGES_P, want_links=["/best-plumber-harrow-cheap/"], save=False)
    many = {f"/p{i}/": f"Page {i}" for i in range(8)}
    with pytest.raises(L.LocalSeoError, match="link spam"):
        L.plan(U, plumber(), [("Harrow", "Boiler repair")], many, want_links=list(many), save=False)
    # consented, sourced proof is allowed and rendered with its source
    f = plumber(); f["proof"] = [{"text": "Replaced our boiler in a day and tidied up after.", "source": "email from client, 2 Oct 2025", "consent": True}]
    m = L.plan(U, f, [("Harrow", "Boiler repair")], PAGES_P, save=False)
    assert "source: email from client" in L.render(m["drafts"][0])


def test_duplicate_doorway_pages_detected():
    f = plumber()
    same = ["Friendly local engineers who know the area well.", "Fast, tidy boiler work at fair prices."]
    f["coverage"] = [{"name": "Harrow", "evidence": list(same)}, {"name": "Wembley", "evidence": list(same)}]   # only the place name differs
    with pytest.raises(L.LocalSeoError, match="duplicate pages rejected"):
        L.plan(U, f, [("Harrow", "Boiler repair"), ("Wembley", "Boiler repair")], PAGES_P, save=False)
    assert L.shingle_overlap("Boiler repair in Harrow by friendly local engineers who know the area", "Boiler repair in Wembley by friendly local engineers who know the area", mask=("Harrow", "Wembley")) == 1.0
    assert L.shingle_overlap("Our two engineers are based in Pinner ten minutes away", "Parking near the stadium on event days changes our arrival times") == 0.0


def test_html_is_sanitised_links_valid_and_preview_noindex():
    f = plumber(); f["coverage"][0]["evidence"].append('<script>alert(1)</script> Bathrooms "quoted" on site & fitted.')
    m = L.plan(U, f, [("Harrow", "Boiler installation")], PAGES_P, domain="harrowheat.example", save=False)
    d = m["drafts"][0]; h = L.render(d)
    assert "<script>" not in h and "</script>" not in h and "alert(1) Bathrooms" in h   # tags stripped from a fact, the text kept as text
    assert "&amp; fitted" in h and "&quot;quoted&quot;" in h   # everything else escaped
    assert '<meta name="robots" content="noindex">' in h and "rel=\"canonical\"" not in h and "Draft for approval" in h
    hrefs = re.findall(r'href="([^"]+)"', h)
    assert hrefs and set(hrefs) <= set(PAGES_P) and "/boiler-installation/" in hrefs and "/contact/" in hrefs   # contextual links only to existing pages
    assert not re.search(r'href="https?://', h)
    assert d["path"] == "/boiler-installation/harrow/" and d["target_url"] == "https://harrowheat.example/boiler-installation/harrow/"
    assert d["canonical"] is None and d["indexability"]["gate_approved"] is False and "blocked until the publishing gate" in d["indexability"]["production"]
    assert m["production"]["status"] == "blocked" and m["production"]["sitemap"] is None and "Disallow: /" in m["production"]["robots"]
    assert not L.RANK_PROMISE.search(re.sub(r"<[^>]+>", " ", h))   # no ranking promise anywhere in the page
    ms = d["measurement"]; assert "proposal" in ms["status"] and "no ranking position" in ms["no_promise"] and "sessions" in ms["denominator"]


def test_production_robots_canonical_sitemap_only_behind_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(L.config, "DATA_DIR", str(tmp_path))
    blocked = L.plan(U, plumber(), [("Harrow", "Boiler installation")], PAGES_P, domain="harrowheat.example")
    live = L.plan(U, plumber(), [("Harrow", "Boiler installation")], PAGES_P, domain="harrowheat.example", gate=True)
    assert blocked["production"]["status"] == "blocked" and "canonical" not in L.render(blocked["drafts"][0], production=True)   # no gate: even production render stays noindex
    p = live["production"]; d = live["drafts"][0]
    assert p["status"] == "approved" and "Allow: /" in p["robots"] and "Sitemap: https://harrowheat.example/sitemap.xml" in p["robots"]
    assert p["canonical"] == {"/boiler-installation/harrow/": "https://harrowheat.example/boiler-installation/harrow/"} and d["canonical"] == p["canonical"][d["path"]]
    assert "<loc>https://harrowheat.example/boiler-installation/harrow/</loc>" in p["sitemap"]
    h = L.render(d, production=True)
    assert 'content="index,follow"' in h and 'rel="canonical" href="https://harrowheat.example/boiler-installation/harrow/"' in h and "noindex" not in h
    assert '<meta name="robots" content="noindex">' in L.render(d)   # the preview of the same draft is still noindex
    # per-tenant storage: the member sees only their own; another tenant (even its owner) sees nothing of this one
    assert {m["id"] for m in L.mine(U)} == {blocked["id"], live["id"]} and blocked["tenant"] == "main"
    assert L.mine({"username": "someone_else", "role": "member"}) == []
    monkeypatch.setattr(L, "_tid", lambda: "other_tenant")
    assert L.mine({"username": "seo_member", "role": "owner"}) == []


def test_autofunnel_bundle_indexing_follows_the_gate(monkeypatch):
    from operator_ai import autofunnel
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    s = sites.build("vsl", {"username": "seo_member"}, "# Offer\n- A clear plan for clinics", "Demo VSL")
    m = sites._meta(s["slug"]); m["domain_funnel"] = {"domain": "demo-funnel.example", "sandbox": True}
    z = zipfile.ZipFile(io.BytesIO(autofunnel.bundle(m, "https://app.example")))
    assert "sitemap.xml" not in z.namelist() and "Disallow: /" in z.read("robots.txt").decode()
    assert 'content="noindex"' in z.read("watch.html").decode() and "canonical" not in z.read("watch.html").decode()
    z2 = zipfile.ZipFile(io.BytesIO(autofunnel.bundle(m, "https://app.example", publish_gate=True)))
    r, sm, w = z2.read("robots.txt").decode(), z2.read("sitemap.xml").decode(), z2.read("watch.html").decode()
    assert "Allow: /" in r and "<loc>https://demo-funnel.example/watch.html</loc>" in sm and 'href="https://demo-funnel.example/watch.html"' in w and "noindex" not in w
    assert sorted(re.findall(r"<loc>([^<]+)</loc>", sm)) == sorted(f"https://demo-funnel.example/{p}.html" for p in m["pages"])


# ---------------------------------------------------------------- Package 27 money-sentence fix in sites.copy_for
def test_member_price_sentence_kept_ai_money_dropped_conditional_redacted(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    member = sites.member_money({"price": 3000}, {}, "Refunds within 14 days unless you attended the first session, which costs £500.")
    assert sites.money_policy("The programme is £3,000, paid in full before we start.", member) == "The programme is £3,000, paid in full before we start."   # member price: kept
    assert sites.money_policy("Refunds within 14 days unless you attended the first session, which costs £500.", member).endswith("costs £500.")      # member's own terms sentence: kept
    assert sites.money_policy("Clients typically pay us $10k in month one.", member) == ""                                                            # AI money aimed at the prospect: dropped
    assert sites.money_policy("Good plan. Our clients spend $5,000 on ads.", member) == "Good plan."
    assert sites.money_policy("You get a full refund if you cancel within 7 days of paying the £250 deposit.", member) == "You get a full refund if you cancel within 7 days of paying the [price] deposit."
    assert sites.money_policy("Never spend more than £2k on ads before the first call.", member) == "Never spend more than [price] on ads before the first call."
    assert sites.money_policy("Only if you have $1,500 to invest.", member) == "Only if you have [price] to invest."
    assert sites.money_policy("Our clients spend $5,000 on ads.", member, member_filled=True) == "Our clients spend $5,000 on ads."   # a field the member filled
    assert sites.money_policy("Pay £99 a month.", sites.member_money({}, {"keep_money": True})) == "Pay £99 a month."                 # explicit keep_money flag
    assert sites.money_policy("Pay £99 a month.", sites.member_money({}, {})) == ""


def test_pages_keep_member_price_and_strip_ai_money(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    md = ("# Clinic growth plan\n- The price is £3,000, paid before we start.\n- Most clinics spend $5,000 on ads in month one.\n"
          "- Refunds are available for 14 days unless you have attended the first session.\n- The full step by step framework for clinics\n- A weekly review call with your coach")
    c, _ = sites.copy_for("vsl", md, {"price": 3000, "niche": "clinics"}, {}, "Clinic plan")
    bullets = " | ".join(c["bullets"])
    assert "£3,000" in bullets                       # the member's price (profile price = 3000) survives on the page
    assert "$5,000" not in bullets and "5,000" not in bullets   # the AI-written money line does not
    assert "unless you have attended" in bullets      # the refund condition survives
    c2, _ = sites.copy_for("vsl", md, {"niche": "clinics"}, {}, "Clinic plan")   # no member price given: the bare price line is AI money and goes
    assert "£" not in " | ".join(c2["bullets"]) and "unless you have attended" in " | ".join(c2["bullets"])
    # a conditional AI money sentence on a page field keeps its condition with [price]
    c3, _ = sites.copy_for("vsl", "# Plan\n- You only pay the £500 balance if you decide to continue after week one.\n- A weekly review call with your coach", {}, {}, "Plan")
    assert any("[price] balance if you decide to continue" in b for b in c3["bullets"])
    for b in c3["bullets"]: assert "£500" not in b
