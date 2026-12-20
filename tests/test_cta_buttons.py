"""Every generated guide, funnel, PDF and static-ad card ships a CTA that actually goes somewhere."""
from pathlib import Path

from operator_ai import build_kit, cta_dest, pdfout, sites, system_builder as SB, webinar_chain, webinar_system

C = {"brand": "DEMO Clinic", "eyebrow": "e", "headline": "H", "sub": "s", "cta": "Book a call", "bullets": ["a", "b", "c"],
     "for_who": ["x"], "how": ["1", "2", "3"], "faq": [], "apply_head": "Apply", "apply_sub": "s", "questions": ["q"],
     "steps": ["a"], "optin_cta": "Get free access", "optin_head": "Free plan", "optin_sub": "Start here"}

ROOT = Path(__file__).resolve().parents[1]


def test_dead_and_placeholder_urls_are_rejected():
    for bad in ("", "#", "javascript:void(0)", "https://example.com/book", "https://your-link.com/x", "https://x.com/your-landing-page"):
        assert cta_dest.is_dead(bad) or not cta_dest.clean(bad), bad
    assert cta_dest.clean("https://calendly.com/demo/call") == "https://calendly.com/demo/call"
    assert cta_dest.clean("#cta-form") == "#cta-form"
    assert cta_dest.clean("/s/abc123abc123/apply") == "/s/abc123abc123/apply"


def test_html_funnel_landing_and_order_pages_have_no_dead_ctas():
    pages = [
        sites.render("vsl", "watch", dict(C, landing=True), lambda p: "/" + p),
        sites.render("vsl", "watch", dict(C), lambda p: "/" + p),
        sites.render("vsl", "apply", dict(C), lambda p: "/" + p),
        sites.render("webinar", "register", dict(C), lambda p: "/" + p),
        sites.render("vsl", "order", dict(C), lambda p: "/" + p),
        sites.render("vsl", "order", dict(C, pay_url="https://buy.stripe.com/test_abc123"), lambda p: "/" + p),
    ]
    for html in pages:
        assert cta_dest.dead_html_ctas(html) == [], (cta_dest.dead_html_ctas(html), html[html.find("btn") - 40:html.find("btn") + 80])
        assert 'href="#"' not in html and "href='#'" not in html
        assert "example.com" not in html and "your-link.com" not in html
    order = pages[-2]
    assert 'href="/apply"' in order
    assert "Pay securely with Stripe" not in order
    paid = pages[-1]
    assert 'href="https://buy.stripe.com/test_abc123"' in paid


def test_generated_html_guides_have_a_working_cta():
    html = SB.preview_html({"title": "Lead magnet guide"}, [("h1", "Lead magnet guide"), ("p", "Three steps."), ("li", "Do the first one")]).decode()
    assert cta_dest.dead_html_ctas(html) == []
    assert 'href="#"' not in html
    assert ("Book a call" in html) and ("cta-form" in html or "href=" in html)
    chain = webinar_chain.render_page("registration_page", "Headline: Free class\nButton: Save my seat\nField: First name\nField: Email\n- One\n- Two", {"brand": "Demo", "demo": True})
    assert "<button" in chain and 'type="submit"' in chain
    assert '<div class="btn">' not in chain and "<div class=btn>" not in chain
    assert cta_dest.dead_html_ctas(chain) == []


def test_webinar_room_cta_is_never_a_hash():
    ev = {"id": "evt1", "plan": {"title": "Demo", "cta": "Apply for a call", "slides": [], "total_min": 30},
          "when": {"starts": 0, "label": "soon"}, "status": "live", "site": {}}
    html = webinar_system.room_html(ev, token="", replay=True, now=10)
    assert 'href="#"' not in html
    assert "Apply for a call" in html
    assert cta_dest.dead_html_ctas(html) == []


def test_pdf_guides_and_decks_carry_clickable_uri_annotations():
    dest = "https://calendly.com/demo/call"
    pdf = build_kit.pdf_bytes([("h1", "Static guide"), ("p", "Read this, then book.")], "Static guide")
    assert pdf.startswith(b"%PDF")
    assert cta_dest.pdf_has_uri(pdf)
    doc = pdfout.Doc("Guide", "Intro")
    doc.p("A short guide.")
    doc.cta("Book a call", dest)
    out = doc.bytes()
    assert b"/URI" in out and dest.encode() in out
    slides = pdfout.slides_pdf([{"title": "Close", "bullets": ["Book a call"]}], "Deck", cta_url=dest)
    assert b"/URI" in slides and dest.encode() in slides


def test_static_image_cards_wire_a_real_cta_control():
    files = [
        ROOT / "web/src/components/CtaLink.tsx",
        ROOT / "web/src/components/YourAds.tsx",
        ROOT / "web/src/components/AdGenerator.tsx",
        ROOT / "web/src/components/CreativeSet.tsx",
        ROOT / "web/src/components/MetaCards.tsx",
    ]
    src = {p.name: p.read_text() for p in files}
    assert "cta-destination" in src["CtaLink.tsx"]
    assert "href={live}" in src["CtaLink.tsx"]
    for name in ("YourAds.tsx", "AdGenerator.tsx", "CreativeSet.tsx", "MetaCards.tsx"):
        assert "CtaLink" in src[name], name
    ads = src["YourAds.tsx"]
    assert "<CtaLink" in ads
    # The decorative CTA on example cards is now a real control, not a dead pill.
    media = (ROOT / "web/src/components/media.tsx").read_text()
    assert "<button type=\"button\"" in media or "<a href=" in media
