"""fix1 (post-launch): funnel review uses details given in chat; memory never keeps policy placeholders; a domain held in another
workspace falls through to the next available name (or a clear list of alternatives) instead of a generic failure."""
import secrets, pytest
from operator_ai import db, domains, member_memory as MM, domain_agent as da, sites
from operator_ai.agent import given_details
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

def test_review_uses_details_described_in_chat():
    d = given_details("Review my landing page funnel and tell me the top 3 fixes: headline 'Get fit fast', one testimonial, a 12-field form, button 'Submit'.")
    assert d and "Get fit fast" in d and "12-field form" in d and len(d.split()) >= 15
    assert given_details("review my funnel") == ""
    assert given_details("Can you review my landing page please and tell me what you think of it") == ""

def test_placeholders_never_saved_or_shown():
    assert MM.scrub("My business: [rewrite without an outcome claim]") is None
    assert MM.scrub("- **Result:** [rewrite: no outcome claim]") is None
    assert MM.scrub("**Offer:** [your offer here]") is None
    assert MM.scrub("I sell coaching [Proof: a real member story, used with written consent] to dads") == "I sell coaching to dads"
    assert MM.scrub("My niche is dad fitness") == "My niche is dad fitness"
    assert MM.scrub("See [the guide](http://x) now") == "See [the guide](http://x) now"
    u = "fx-" + secrets.token_hex(3)
    with db.use(db.DB):
        assert MM.save(u, "fact", "My business: [rewrite without an outcome claim]", key="my business") is None
        MM.save(u, "fact", "My niche is dad fitness", key="my niche")
        MM._insert(u, "fact", "My offer: [rewrite without an outcome claim]", "chat", None)   # an old row from before the filter
        texts = [r["text"] for r in MM.list_(u, ["fact"])]
        assert texts == ["My niche is dad fitness"]
        rid = MM.list_(u, ["fact"])[0]["id"]
        with pytest.raises(ValueError): MM.edit(u, rid, "My niche is [your niche]")

@pytest.fixture
def _offline(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(domains, "price", lambda d: {"registration": 11.08, "renewal": 11.08, "currency": "USD"})

def test_domain_held_elsewhere_falls_through_to_next_available(_offline):
    b = "Heldbrand " + secrets.token_hex(2)
    first = da.acquire(b, tenant="tOther", checker=lambda d: "available")
    assert first["ok"]
    r = da.acquire(b, tenant="tMine", checker=lambda d: "available")
    assert r["ok"] and r["domain"] != first["domain"]
    assert "already held in another workspace" in r["reason"]
    assert any(c["domain"] == first["domain"] and c["status"] == "held" for c in r["candidates"])

def test_domain_all_held_returns_alternatives_not_an_exception(_offline, monkeypatch):
    b = "Allheld " + secrets.token_hex(2)
    def boom(self, d, ctx): raise ValueError(f"{d} is already held in another workspace.")
    monkeypatch.setattr(da.SandboxRegistrar, "register", boom)
    r = da.acquire(b, tenant="tMine", checker=lambda d: "available")
    assert not r["ok"] and "already held in another workspace" in r["why"] and r["alternatives"] and "Available alternatives" in r["why"]

def test_memory_echo_never_becomes_a_placeholder_in_chat():
    from operator_ai.agent import safe
    f = "My business: I coach busy dads to get fit in 6 weeks, £497 programme, for dads aged 35-50 with desk jobs"
    shown = safe("Got it, saved to your memory:\n- " + MM.echo(f) + "\n- " + MM.echo("My niche is dad fitness"))
    assert "[rewrite" not in shown and "£497 programme" in shown and "dad fitness" in shown
    assert MM.echo("My niche is dad fitness") == "My niche is dad fitness"

def test_context_only_ack_shows_no_placeholder():
    txt = "My business: I coach busy dads to get fit in 6 weeks, £497 programme, for dads aged 35-50 with desk jobs. My niche is dad fitness."
    got = MM.extract(txt)
    assert got and all("[" not in MM.echo(x[1]) for x in got)
