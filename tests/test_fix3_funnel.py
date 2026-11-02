"""fix3 #3: 'create a lead magnet funnel' must build (not open the CRM add-lead form); a landing page has no empty VSL player."""
from operator_ai import agent_ops, sites

def test_lead_magnet_is_not_crm():
    for t in ["create a lead magnet funnel for nervous patients", "create a lead gen page for my clinic", "create a lead form for whitening"]:
        assert not agent_ops.CRM.search(t), t
    for t in ["add a new lead called Sam Jones", "add a contact named Ann Lee", "move Sam Jones to won"]:
        assert agent_ops.CRM.search(t), t

def test_wants_video():
    assert sites._wants_video("write me a VSL funnel", "")
    assert sites._wants_video("", "Video sales letter for X")
    assert not sites._wants_video("I need a landing page for my teeth whitening offer", "Teeth Whitening Landing Page Copy")
    assert not sites._wants_video("build my funnel", "Your Dental Growth Funnel Map")

C = {"brand": "DEMO Clinic", "eyebrow": "e", "headline": "H", "sub": "s", "cta": "Book", "bullets": ["a", "b", "c"], "for_who": ["x"], "how": ["1", "2", "3"],
     "faq": [], "apply_head": "Apply", "apply_sub": "s", "questions": ["q"], "steps": ["a"]}

def test_landing_has_no_empty_player():
    h = sites.render("vsl", "watch", dict(C, landing=True), lambda p: "/" + p)
    assert "Your VSL plays here" not in h and "NEXT STEP" in h and "Landing page" in h
    h2 = sites.render("vsl", "watch", dict(C), lambda p: "/" + p)
    assert "Your VSL plays here" in h2
    assert sites.page_label({"copy": {"landing": True}}, "watch") == "Landing page"
    assert sites.page_label({"copy": {"landing": True, "video": "https://www.youtube.com/embed/x"}}, "watch") == "VSL page"


def test_asked_cta_extracted():
    from operator_ai.sites import _asked_cta
    assert _asked_cta("warmer tone, and change the button to Book my calm consult") == "Book my calm consult"
    assert _asked_cta('CTA: "Apply now"') == "Apply now"
    assert _asked_cta("make the headline warmer") == ""


def test_studio_funnels_builds_pages(monkeypatch):
    from operator_ai import api_v4, sites
    seen = {}
    def fake_build(kind, user, md, title, **kw):
        seen.update(kind=kind, title=title, md=md, ask=kw.get("ask")); return {"slug": "x", "url": "/s/x/register", "pages": []}
    monkeypatch.setattr(sites, "build", fake_build)
    out = api_v4._studio_pages("funnels", {"business": "Demo Dental", "event": "Smile night", "when": "Thursday 6pm"},
                               {"assets": [{"title": "Reg", "body": "copy"}], "note": "Drafts only."}, {"username": "m"})
    assert out["site"]["slug"] == "x" and seen["kind"] == "webinar" and seen["title"] == "Smile night" and "Thursday 6pm" in seen["ask"]
    assert api_v4._studio_pages("ads", {}, {"assets": []}, {"username": "m"}) == {"assets": []}


def test_studio_registration_template_grammar():
    from operator_ai import studio
    a = [x for x in studio._assets("funnels", {"audience": "nervous adults", "outcome": "a calm first check-up"}) if "how to a" in x["body"]]
    assert not a
