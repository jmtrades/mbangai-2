import pytest
from operator_ai import agent, vslfunnel

@pytest.mark.parametrize("t", [
    "Read https://en.wikipedia.org/wiki/Landing_page and give me 5 takeaways for a coaching landing page.",
    "Give me 5 takeaways from https://en.wikipedia.org/wiki/Landing_page for a coaching landing page.",
])
def test_link_read_is_not_page_build(t):
    assert agent._site_kind(None, t) is None

@pytest.mark.parametrize("t", ["Build me a landing page", "Give me a landing page for my coaching offer", "Make me a sales page",
                               "Create a funnel for my gym", "Read https://x.com/a and build me a landing page like it"])
def test_real_page_builds_still_route(t):
    assert agent._site_kind(None, t) == "vsl"

def test_vsl_scripts_plan_is_coached_not_funnel():
    assert vslfunnel.wants_funnel("Give me a step-by-step plan for VSL scripts in ecommerce skincare.") is False
    assert vslfunnel.wants_funnel("Build me a VSL funnel") is True
