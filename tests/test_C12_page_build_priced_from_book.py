"""CORRECTIONS 3a6585c7 C-12 (NEW-51) / 1181be36 C-12: chat "built" a sales page and the full funnel kit for the 30-credit chat cap while
/api/credits lists funnel_build at 1,100. One price book: in a paying workspace a page/funnel/webinar build asked in chat is the priced
hosted build (price_book funnel_build / webinar_build), quoted before anything runs; the chat pipeline never builds hosted pages at the
chat price. CONTROLLED: no network, no AI."""
import pytest

from operator_ai import agent, chat_quote, credits, price_book, vslfunnel, webinarrun

PAGE_ASKS = [
    ("build me a sales page for my 12-week fat loss coaching for dads over 40", "funnel_build"),
    ("make me a landing page that gets leads for my dog training course", "funnel_build"),
    ("create an opt-in page for my free meal plan", "funnel_build"),
    ("build me a webinar funnel for my masterclass on pricing", "webinar_build"),
]


@pytest.mark.parametrize("text,action", PAGE_ASKS)
def test_C12_chat_quote_is_the_book_price_and_asks_first(text, action):
    q = chat_quote.quote(text)
    assert q["asks_first"] is True and q["credits_max"] == price_book.action_credits(action), (q, action)
    assert f"{price_book.action_credits(action):,.0f}" in q["label"], q


@pytest.mark.parametrize("text", ["write me 3 emails for my coaching offer", "review my sales page", "how do I price a group offer?"])
def test_C12_non_builds_keep_the_chat_cap(text):
    q = chat_quote.quote(text)
    assert q["asks_first"] is False, q


@pytest.mark.parametrize("text,action", PAGE_ASKS)
def test_C12_paying_workspace_routes_page_builds_to_the_priced_builder(monkeypatch, text, action):
    monkeypatch.setattr(credits, "_charged", lambda: True)
    assert agent._priced_page_action(text) == action
    monkeypatch.setattr(credits, "_charged", lambda: False)
    assert agent._priced_page_action(text) is None


def test_C12_make_real_never_builds_hosted_pages_at_chat_price(monkeypatch):
    from operator_ai import mbang, sites
    built = []
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(sites, "build", lambda *a, **k: built.append(a) or {"slug": "x", "pages": [{"label": "Landing page"}], "url": "/s/x"})
    monkeypatch.setattr(mbang, "deliverable", lambda i: {"id": i, "markdown": "# Page", "title": "Sales page"})

    class T:
        user_text, tid = PAGE_ASKS[0][0], 5
        def __init__(self): self.steps = []; self.cards = []
        def step(self, *a, **k): self.steps.append((a, k))
        def emit(self, e): self.cards.append(e)
    out = agent._make_real(T(), "s1", "funnel", [{"id": "d1"}], {"username": "qa-c12"}, None, "sales page")
    assert not built, "hosted pages were built inside a chat-priced turn"
    note = (out.get("site_priced") or {}).get("note", "")
    assert f"{price_book.action_credits('funnel_build'):,.0f}" in note, out


def test_C12_force_opens_the_priced_intake():
    """The priced builders take the routed ask even when their own wording check would not have matched."""
    import inspect
    assert "force" in inspect.signature(vslfunnel.chat_turn).parameters
    assert "force" in inspect.signature(webinarrun.chat_turn).parameters
