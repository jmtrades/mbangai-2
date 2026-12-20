"""Fix + sweep round, 15 Dec 2026, section 3: defects found by the 60-ask chat sweep on two DEMO member workspaces.

1. "Create a client testimonial request email" saved a client called "testimonial request email".
2. "How do I qualify a lead quickly?" was scored as a lead called "How" with a reply drafted to "Hi How,".
3. "Create an offer document for my programme" was titled "Fer document for my programme".
4. A build with no real draft said "didn't finish" twice in one reply; it now says once that nothing was saved or charged."""
import pytest
from operator_ai import agent, agent_lead, system_builder
from operator_ai.areas import clients

U = {"username": "boss", "role": "owner"}


@pytest.mark.parametrize("text", [
    "Create a client testimonial request email", "Create a client onboarding form", "create client intake questionnaire",
    "add client onboarding checklist", "Set up a client welcome email", "Create a client Onboarding Plan"])
def test_a_request_to_write_something_is_never_saved_as_a_client(text):
    assert clients.parse(text, U) == (None, None)


@pytest.mark.parametrize("text", [
    "Add a client called Acme Roofing", "add client Welcome Pack Ltd", 'Create a client called "Email Plans"', "Add client Sam Patel",
    "Add a client called Bright Reports", "Add client Bright Reports", "set up a client: Clear Plans", "Add Acme Roofing as a client"])
def test_real_clients_still_save(text):
    assert clients.parse(text, U)[0] == "client_add"


@pytest.mark.parametrize("text", ["How do I qualify a lead quickly?", "What's the best way to score a prospect?", "Should I qualify every lead before a call?"])
def test_a_how_to_question_is_not_scored_as_a_lead(text):
    from operator_ai import router
    assert agent_lead.howto_question(text) is True
    assert not router.eligible_lead(text)


@pytest.mark.parametrize("text", [
    "Qualify this lead: Sam, runs a gym, wants 10 clients", "Can you qualify this lead? Sam Patel sam@example.com says budget is 2k",
    "score this prospect - Jo from Acme, 20 staff", "New lead just came in, can you qualify and book them in?\nName: Jo\nBudget: 3k"])
def test_a_real_lead_is_still_scored(text):
    from operator_ai import router
    assert agent_lead.howto_question(text) is False and agent_lead.LEAD_Q.search(text)
    assert router.eligible_lead(text)


def test_the_lead_route_checks_for_a_question_first():
    import inspect
    src = inspect.getsource(agent)
    from operator_ai import router
    assert "_intent_router.eligible_lead(text)" in src
    check = inspect.getsource(router.eligible_lead)
    assert check.index("lead.howto_question(text)") < check.index("lead.LEAD_Q.search(text)") < check.index("lead.parse_lead(text)")
    lead = "Qualify this lead: DEMO Lee, asks about the price."
    assert router.eligible_lead(lead.ljust(2999))
    assert not router.eligible_lead(lead.ljust(3000))
    assert not router.eligible_lead("Draft a follow-up sequence for a new lead to book a call.")


@pytest.mark.parametrize("text,kind,title", [
    ("Create an offer document for my programme", "docx", "Offer document for my programme"),
    ("Make me an on-boarding document", "docx", "On-boarding document"),
    ("Create an often asked questions document", "docx", "Often asked questions document"),
    ("create a word doc of my onboarding steps", "docx", "Onboarding steps"),
    ("Make an excel sheet to track ad spend", "xlsx", "Ad spend tracker"),
    ("Build a slide deck about my offer", "pptx", "Offer"),
])
def test_file_titles_keep_whole_words(text, kind, title):
    assert system_builder._title_from(text, kind) == title


def test_a_build_with_no_draft_says_so_once():
    import inspect
    from operator_ai import outbound_filter as OF
    run = inspect.getsource(agent)
    assert 'if isinstance(e, _ofx.NoDraft): r["no_draft"] = True' in run and "turn.say(_ofx.NO_DRAFT)" in run
    assert "nothing was saved and you weren't charged" in OF.NO_DRAFT           # the sentence agent._wrap looks for before adding its own
    class T: text = OF.NO_DRAFT
    said = []
    T.say = lambda self, x: said.append(x)
    T.emit = lambda self, x: None
    agent._wrap(T(), [{"tool": "ideation", "error": True, "no_draft": True}])
    assert said == [], said                                                      # nothing added: no second failure line and no "Done."
    class T2(T): text = ""
    said.clear()
    agent._wrap(T2(), [{"tool": "ideation", "error": True}, {"tool": "coach"}])
    assert any("One step didn't finish" in s for s in said), said               # a partial failure is still reported


@pytest.mark.parametrize("text", [
    "Make me an assistant that writes my reel hooks, short and punchy",       # the app's own example (Help, and the My assistants view)
    "Create an assistant that writes ad copy for my offer", "Make me an assistant that gives me campaign ideas",
    "can you set up an assistant that reviews my sales calls", "Build me an assistant that makes video ads"])
def test_an_order_to_make_an_assistant_makes_the_assistant(text):
    p, _how = agent.plan(text, None, U)
    assert [c.get("tool") for c in p.get("calls") or []] == ["assistant_create"], p


@pytest.mark.parametrize("text,tool", [("Make me 5 hooks", "hooks"), ("Make me ads for my offer", "build"), ("campaign ideas for my offer", "ideation"),
                                       ("I need an assistant, where do I hire a VA?", "growth_task"), ("Show my assistants", "assistants")])
def test_the_other_routes_keep_their_asks(text, tool):
    p, _how = agent.plan(text, None, U)
    assert [c.get("tool") for c in p.get("calls") or []][:1] == [tool], p
