"""AJ-10 (CLAUDE_COMPLETE_MASTER_81b79317): a page the chat can't open costs nothing. agent._open_page / t_browse hold the per-page
browser charge while the page opens; a BrowseError, a blocked page or a login wall gives it back and writes a 0-credit "No charge"
row (credits.no_charge, as G18 does for reviews). A page that opens is charged once. No network: browse.read is faked."""
import uuid

import pytest

from operator_ai import agent, browse, credits, db, tenancy

PW = "correct-horse-battery-1"
URL = "https://dadfit.example/vsl"
TEXT = ("Busy dads over 40: get strong in 20 minutes, three times a week. My 12-week coaching plan fits around work and family. "
        "You get a weekly call, a simple training plan and a food guide. Book a free call to see if it suits you.")


class Turn:
    """The bits of agent.Turn the browse tool touches."""
    def __init__(self): self.steps, self.said, self.cards = [], [], []
    def step(self, sid, **k): self.steps.append(k)
    def say(self, t): self.said.append(t)
    def emit(self, e): self.cards.append(e)
    def question(self, t, opts): self.said.append(t)
    user_text = f"open {URL}"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"aj{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, f"AJ-10 {t} (TEST DELETE ME)", "client", owner_username=f"{t}@example.invalid", owner_password=PW)
    with tenancy.use(t):
        db.init(); credits.set_plan("growth"); credits._wallet()
    monkeypatch.setattr(browse, "enabled", lambda: True)
    monkeypatch.setattr(browse, "check", lambda url: url)   # the fake links are "public"; no DNS in tests
    # t966u: when the browser can't open a page, agent.t_browse tries a plain read (link_reader.read_page) before giving up. dadfit.example
    # does not exist; in production that read fails at once. The offline resolver stand-in in conftest lets the name through, so the plain
    # read's browser fallback would start a real "Web research" task. Keep this test hermetic: the plain read finds nothing.
    from operator_ai import link_reader as _lr
    def _nothing(url, *a, **k): raise _lr.LinkError("That address doesn't resolve.", "not_found")
    monkeypatch.setattr(_lr, "read_page", _nothing)
    return t


def _bal(t):
    with tenancy.use(t): return credits.balance()["balance"]


def _rows(t):
    with tenancy.use(t): return credits.history(50)


def _page_rows(t): return [r for r in _rows(t) if r["kind"] == "debit" and str(r.get("ref") or "") == "browser_page"]


def _no_charge(t): return [r for r in _rows(t) if r["kind"] == "no_charge"]


def _fake_read(monkeypatch, result):
    seen = []
    def read(url, shots=True, timeout_s=25, charge=True):
        seen.append(charge)
        assert charge is False, "the chat holds the page's credits itself: browse.read must not charge a second time"
        if isinstance(result, Exception): raise result
        return dict(result)
    monkeypatch.setattr(browse, "read", read)
    return seen


def test_page_price_is_not_zero(ws):
    with tenancy.use(ws): assert credits.cost("browser_page", 1) > 0   # otherwise the tests below prove nothing


def test_browse_error_leaves_the_balance_unchanged_and_writes_a_no_charge_row(ws, monkeypatch):
    seen = _fake_read(monkeypatch, browse.BrowseError("I couldn't open that page (it didn't load)."))
    before = _bal(ws)
    turn = Turn()
    with tenancy.use(ws): out = agent.t_browse(turn, 1, {"url": URL}, {"username": "boss"})
    assert seen == [False]
    assert out["blocked"] is True and out["credits"] == 0
    assert _bal(ws) == before
    assert not _page_rows(ws)
    nc = _no_charge(ws)
    assert len(nc) == 1 and nc[0]["amount"] == 0 and nc[0]["label"] == "No charge" and "Web page not opened" in nc[0]["detail"], nc
    assert any("Nothing was charged" in s for s in turn.said), turn.said
    assert not any(c.get("kind") == "page" for c in turn.cards)


def test_login_wall_is_not_charged(ws, monkeypatch):
    _fake_read(monkeypatch, {"url": URL, "final_url": "https://dadfit.example/login", "title": "Log in", "text": "Log in to continue", "words": 4})
    before = _bal(ws)
    with tenancy.use(ws), pytest.raises(browse.BrowseError, match="behind a login"):
        agent._open_page(Turn(), URL)
    assert _bal(ws) == before and not _page_rows(ws)
    assert len(_no_charge(ws)) == 1


def test_a_non_public_link_is_refused_before_anything_is_held(ws, monkeypatch):
    def refuse(url): raise ValueError("non-public address")
    monkeypatch.setattr(browse, "check", refuse)
    _fake_read(monkeypatch, {"url": URL, "final_url": URL, "title": "x", "text": TEXT, "words": 60})
    before = _bal(ws)
    with tenancy.use(ws), pytest.raises(browse.BrowseError, match="public web pages"):
        agent._open_page(Turn(), "http://10.0.0.1/")
    assert _bal(ws) == before and not _page_rows(ws) and not _no_charge(ws)   # nothing was held, so no "No charge" row either


def test_a_page_that_opens_is_charged_once(ws, monkeypatch):
    _fake_read(monkeypatch, {"url": URL, "final_url": URL, "title": "Dad Fit 12", "text": TEXT, "words": len(TEXT.split()), "shots": None})
    before = _bal(ws)
    with tenancy.use(ws): price = credits.cost("browser_page", 1)
    turn = Turn()
    with tenancy.use(ws): out = agent.t_browse(turn, 1, {"url": URL}, {"username": "boss"})
    assert out["url"] == URL and out["words"] == len(TEXT.split())
    rows = _page_rows(ws)
    assert len(rows) == 1 and abs(rows[0]["amount"] + price) < 1e-6, rows
    assert abs((before - _bal(ws)) - price) < 1e-6
    assert not _no_charge(ws)
    assert any(c.get("kind") == "page" for c in turn.cards)
    with tenancy.use(ws):   # the page is counted once as usage too (daily limit), never twice
        n = db.q("SELECT COUNT(*) n FROM usage_events WHERE kind='browser_page'", one=True)["n"]
    assert n == 1


def test_browse_read_still_charges_by_default_for_other_callers(ws, monkeypatch):
    """The research / ad-library readers call browse.read() directly: their behaviour is unchanged (charged up front)."""
    import inspect
    assert inspect.signature(browse.read).parameters["charge"].default is True
    src = inspect.getsource(browse.read)
    assert 'if charge:' in src and '_um.record("browser_page", 1, url[:120], enforce=True)' in src
