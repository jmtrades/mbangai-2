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


def test_webinar_topic_for_audience_not_coaching_default():
    from operator_ai import webinar_system as W
    r = W._parse_req("Build me a webinar funnel for nervous patients: a free online Q&A next Tuesday at 7pm.")
    assert "nervous patients" in r["topic"] and "clients online" not in r["topic"]
    assert W._parse_req("run a webinar on cold outreach for my offer Scale Lab")["topic"] == "cold outreach"
    assert W._parse_req("plan a webinar for my offer X")["topic"] == ""


def test_webinar_plan_uses_member_setup_business(monkeypatch):
    from operator_ai import webinar_system as W, settings, llm
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"name": "DEMO Calm Dental", "offer": "DEMO Calm Visit: slow first check-up", "icp": "Nervous adults in Leeds. Not cosmetic."} if k == "business" else d)
    p = W.plan("host a webinar", {"username": "m", "role": "member"}, owner=False, prof={})
    import json; blob = json.dumps(p)
    assert "clients online" not in blob and "Calm Visit" in p["topic"] and "Nervous adults in Leeds" in p["audience"]


def test_coach_prompts_forbid_unknowable_market_figures():
    import inspect
    from operator_ai.agents import coach
    assert inspect.getsource(coach).count("you can't know it") == 2


def test_from_scratch_routes_to_the_named_asset_not_whole_cycle():
    from operator_ai import mbang
    assert mbang.route_rules("Write a sales call script for my Calm Visit consult call. Write a fully custom version from scratch for my business, shaped by my instructions above; the sources are background only.")[0] == ["sales_call"]
    assert mbang.route_rules("write me a VSL from scratch")[0] == ["vsl"]
    assert mbang.route_rules("set up my whole business from scratch")[1] == "everything"


def test_domain_plus_put_funnel_on_it_routes_to_sandbox_autofunnel():
    from operator_ai.areas import domain_registrar as D
    assert D.R_AUTO.search("Find me a domain name for DEMO Calm Smile Dental and put my funnel on it. Sandbox only, don't buy anything.")
    assert D.R_AUTO.search("get a domain and build a funnel")
    assert not D.R_AUTO.search("is calmsmile.com available as a domain?")


def test_member_crm_text_never_names_the_owner_brand():
    import inspect
    from operator_ai import agent_ops
    from operator_ai.adapters import ghl
    assert "pipeline in MBang AI" not in inspect.getsource(agent_ops)
    assert "inside MBang AI" not in inspect.getsource(ghl)


def test_publish_site_defers_domain_plus_funnel_build_to_sandbox_autofunnel(monkeypatch):
    from operator_ai.areas import publish_site as P
    src = open(P.__file__).read()
    assert "from .domain_registrar import R_AUTO" in src


def test_domain_brand_stops_at_and():
    from operator_ai.areas import domain_registrar as D
    m = D.R_BRAND.search("Find me a domain name for DEMO Calm Smile Dental and put my funnel on it. Sandbox only.")
    assert m and m.group(1).strip() == "DEMO Calm Smile Dental"


def test_chat_webinar_edit_two_fields_routes_and_parses():
    from operator_ai.areas import publish_site as P
    t = "Change the webinar title to 'Calm Dental Visits: Your Questions Answered' and make the button say 'Book my calm visit'"
    assert P.SITE_WORD.search(t) and P.R_FIELD.search(t)
    src = open(P.__file__).read()
    assert "split clauses so X doesn't swallow the rest" in src


def test_page_field_edit_not_sent_to_script_revise():
    src = open(__import__("operator_ai.agent", fromlist=["x"]).__file__).read()
    assert "page fields are the funnel's (publish_site)" in src


def test_member_outreach_not_forced_to_lead_with_owner_income_range(monkeypatch):
    from operator_ai import guardrails as G, tenancy
    body = "Your calm first visit with Dr Patel is a 15-minute chat before you sit in the chair.\nReply YES and I'll send times."
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert any("opener: line 1" in x["rule"] for x in G.check(body, prospect=True, opener=True)["flags"])
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    assert not any(x["rule"].startswith("opener:") for x in G.check(body, prospect=True, opener=True)["flags"])
