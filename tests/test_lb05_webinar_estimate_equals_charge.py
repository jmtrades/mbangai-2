"""LB-05 (F-21 / E-10 / P0-9): the chat webinar build and the Webinars page use ONE estimate, and the charge never goes above it.

Live evidence (scorecard): the chat build was charged 30 (the chat-turn cap) while the Webinars page said "about 80 credits"; the page's
own build (POST /api/webinar -> webinar_ops agent run) was settled with cap=1e12, so nothing kept it at or under the 80 it showed.
Fix: usage.webinar_cap() reads price_book.estimate("webinar_script"); the page run is capped by it; the chat composer quote for a script
webinar ask names it before sending; the chat build lifts the turn's cap to it, never past what the quote showed.
CONTROLLED: member workspace, no network, no AI (token counts are set directly)."""
import inspect
import pathlib
import random

import pytest

from operator_ai import chat_quote, credits, price_book, tenancy, usage
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _ttl(monkeypatch):
    monkeypatch.setattr(credits, "_STATE_TTL", 0)


def _est():
    return float(price_book.estimate("webinar_script")["credits"])


ASKS = ["Build my webinar", "Write my webinar script and slides", "Build me a webinar for my coaching offer",
        "Plan my webinar outline", "Can you create a 60 minute webinar for my offer?"]


def test_lb05_chat_quote_names_the_page_estimate():
    """Shown in the composer BEFORE the message is sent: the same figure the Webinars page shows."""
    est = _est()
    for t in ASKS:
        q = chat_quote.quote(t)
        assert q["credits_max"] == est, (t, q)
        assert q.get("action") == "webinar_script", (t, q)
        assert f"{est:g}" in q["label"] and "never more" in q["label"].lower(), q["label"]


def test_lb05_other_asks_keep_their_quote():
    cap = usage.chat_cap()
    for t in ("What is a good webinar length?", "Write a VSL script", "How did my last webinar do?"):
        assert chat_quote.quote(t)["credits_max"] == cap, t


def test_lb05_page_button_goes_through_the_capped_build(app, boss, monkeypatch):
    """The Webinars page "Build my webinar" button posts /api/assistant/ask with skills=["webinar"]."""
    from operator_ai import api_mbang
    c, ten = owner(app)
    seen = {}
    monkeypatch.setattr(api_mbang.runtime, "launch", lambda fn, *a, **k: seen.setdefault("fn", fn) and 1)
    with tenancy.use(ten):
        credits.grant(1000, by="test", why="TEST DELETE ME float")
    r = c.post("/api/assistant/ask", json={"text": "Build my webinar", "skills": ["webinar"]})
    assert r.status_code == 200, r.text
    assert seen["fn"] is api_mbang.webinar_build


def test_lb05_page_build_never_above_estimate(app, boss, monkeypatch):
    """Before: every model call of the page build was its own uncapped debit (runtime.launch boxes only agents.* runs)."""
    from operator_ai import api_mbang, mbang
    c, ten = owner(app)
    est = _est(); rnd = random.Random(505)

    def fake_run(text, user, skills=None, _started=None, **k):
        for _ in range(3):   # a build makes several model calls
            usage.record("tokens", fake_run.tok // 3)
        return {"deliverables": []}
    monkeypatch.setattr(mbang, "run", fake_run)
    with tenancy.use(ten):
        credits.grant(9_000_000, by="test", why="TEST DELETE ME float")
        top = 0
        for _ in range(200):
            fake_run.tok = rnd.choice([rnd.randint(3, 5000), rnd.randint(50_000, 400_000), rnd.randint(400_000, 8_000_000)])
            b0 = credits.balance()["balance"]
            api_mbang.webinar_build("Build my webinar", {"username": "ex-boss", "role": "owner"}, ["webinar"])
            spent = b0 - credits.balance()["balance"]
            assert spent <= est + 1e-9, (fake_run.tok, spent, est)
            top = max(top, spent)
        assert top > usage.chat_cap()   # big builds really reach past the chat cap: the estimate, not 30, is what holds them


def test_lb05_chat_build_never_above_the_quote(app, boss):
    """The chat turn: box capped at the chat cap, budget from the quote, the webinar build lifts the cap to the estimate."""
    c, ten = owner(app)
    est = _est(); rnd = random.Random(55)
    with tenancy.use(ten):
        credits.grant(9_000_000, by="test", why="TEST DELETE ME float")
        top = 0
        for _ in range(300):
            tok = rnd.choice([rnd.randint(1, 5000), rnd.randint(50_000, 400_000), rnd.randint(400_000, 8_000_000)])
            with usage.one_charge("AI chat", label="TEST DELETE ME", cap=usage.chat_cap()) as box:
                usage.turn_budget(chat_quote.quote("Build my webinar")["credits_max"])
                assert usage.build_cap(usage.webinar_cap())
                box["tokens"] = tok
            assert box["credits"] <= est + 1e-9, (tok, box["credits"], est)
            top = max(top, box["credits"])
        assert top > usage.chat_cap()
        # a turn whose quote was the plain chat cap stays at it, even if it routes to a webinar build
        with usage.one_charge("AI chat", label="TEST DELETE ME", cap=usage.chat_cap()) as box:
            usage.turn_budget(usage.chat_cap())
            usage.build_cap(usage.webinar_cap())
            box["tokens"] = 8_000_000
        assert box["credits"] <= usage.chat_cap() + 1e-9


def test_lb05_one_estimate_everywhere(app, boss):
    """The page reads /api/credits estimates.webinar_script; it is the same figure the cap and the quote use."""
    c, ten = owner(app)
    j = c.get("/api/credits").json()
    assert float(j["estimates"]["webinar_script"]["credits"]) == _est() == usage.webinar_cap()
    ops = (ROOT / "web/src/views/WebinarOps.tsx").read_text(encoding="utf-8")
    assert 'key: "webinar_script"' in ops and "never more" in ops


def test_lb05_chat_build_lifts_the_cap_for_a_webinar():
    from operator_ai import agent
    src = inspect.getsource(agent)
    assert 'if sk == "webinar": usage.build_cap(usage.webinar_cap())' in src
