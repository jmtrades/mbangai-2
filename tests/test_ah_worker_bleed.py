"""A6.4: a worker thread is used again. Work for one workspace, finished or failed, leaves nothing for the next one on the same thread.

Each case runs the code that really sets the value. The second workspace then looks at what is left."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from operator_ai import (agent, claim_check, deck_design, display_request, full_build, llm, mbang, mbang_method, member_context as MC, offer_scope, provider_scrub, review_input,
                         tenancy, turn_evidence)
from operator_ai.agents import reviewer
from operator_ai.roles import core
from tests.test_reporting_window_evidence import tenant

MARK = "canary-one"


def _with(cm):
    def go(work):
        with cm(): work()
    return go


def _review(work):
    """A review of somebody else's page, through the chat tool."""
    t = type("T", (), {"tid": None, "mid": None, "user_text": "review this ad: " + "buy our boots today " * 10, "_outside_page": MARK, "step": lambda *a, **k: None,
                       "question": lambda *a, **k: None, "say": lambda *a, **k: None, "emit": lambda *a, **k: None})()
    return agent.TOOLS["review_work"](t, "s1", {"text": "Buy our boots today. " * 10, "kind": "ad"}, {"username": "ah64", "role": "student"})


def _deck(work):
    deck_design.COUNT.set(0)   # the count is set by the caller's own scope; only EXACT is under test
    tok = deck_design.COUNT.set(1)
    try: deck_design.build([{"headline": "One", "body": ["a"]}], "T")
    finally: deck_design.COUNT.reset(tok)


# name -> (variable, what an idle worker holds, how the product sets it, what it hooks to look inside)
CASES = {
    "client": (MC.FOR_CLIENT, _with(lambda: MC.for_saved_client("ah64", None))),
    "message": (MC.MESSAGE, None),
    "web sources": (provider_scrub.SOURCED, _with(lambda: provider_scrub.sourced(MARK))),
    "build guidance": (full_build._GUIDANCE, lambda work: full_build._ctx_runner((MARK,))(work)),
    "deck footer": (full_build._DECK_FOOTER, None),
    "exact deck": (deck_design.EXACT, _deck),
    "member rules": (mbang._RULES, lambda work: mbang._member_rules(lambda user: work())({"username": "ah64"})),
    "no page build": (mbang._NO_BUILD, lambda work: mbang.run_chat("x", {"username": "ah64"})),
    "method topic": (mbang_method._TOPIC, _with(lambda: mbang_method.topic(MARK))),
    "allowed numbers": (core._ALLOW, lambda work: core.scrub_for("ah64", "I have 150 members", "150 members")),
    "claim mode": (claim_check.MODE, _with(lambda: claim_check.mode("prospect"))),
    "asked words": (display_request.ASKED, None),
    "product brief": (offer_scope.CURRENT, _with(lambda: offer_scope.bound({"product": MARK}))),
    "outside page": (review_input.OUTSIDE, _review),
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


@pytest.mark.parametrize("fails", [False, True], ids=["finished", "failed"])
@pytest.mark.parametrize("name", [n for n, c in CASES.items() if c[1]])
def test_the_next_workspace_starts_clean(name, fails, monkeypatch):
    var, run = CASES[name]
    seen = []

    def work(*a, **k):
        seen.append(var.get())
        if fails: raise RuntimeError("stopped")
        return ("", "")
    # where the wrapper calls product code of its own, look from inside that
    monkeypatch.setattr(mbang, "run", work)
    monkeypatch.setattr(deck_design, "_build", work)
    monkeypatch.setattr(core, "scrub", work)
    monkeypatch.setattr(reviewer, "run", work)

    def first():
        with tenancy.use(tenant()):
            try: run(work)
            except Exception: pass   # the failure itself is not under test

    def second():
        with tenancy.use(tenant()): return var.get()
    with ThreadPoolExecutor(1) as one:
        idle = one.submit(var.get).result()
        one.submit(first).result()
        assert seen, "the work ran and looked"
        assert one.submit(second).result() == idle


def test_the_two_set_inside_a_longer_function_are_put_back_when_it_fails(monkeypatch):
    """The deck footer and the member's words: set round one call, in a try with a finally."""
    import ast, inspect, textwrap
    for fn, var in ((full_build._w_assemble, "_DECK_FOOTER"), (agent.t_build, "ASKED"), (mbang.revise, "ASKED")):
        tree = ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(fn))))
        sets = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "set" and ast.unparse(n.func.value).endswith(var)]
        resets = [n for t in ast.walk(tree) if isinstance(t, ast.Try) for s in t.finalbody for n in ast.walk(s)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "reset" and ast.unparse(n.func.value).endswith(var)]
        assert sets and len(sets) == len(resets), (fn.__name__, var)


@pytest.mark.parametrize("fails", [False, True], ids=["finished", "failed"])
def test_a_chat_turn_leaves_every_one_of_them_as_it_was(fails, monkeypatch):
    """The turn sets most of these itself. Two workspaces, one thread."""
    def inner(*a):
        MC.FOR_CLIENT.set(7); offer_scope.CURRENT.set({"product": MARK})
        if fails: raise RuntimeError("stopped")
    monkeypatch.setattr(agent, "_run_turn", inner)
    left = lambda: {n: c[0].get() for n, c in CASES.items()} | {"evidence": turn_evidence.CURRENT.get()}

    def chat():
        with tenancy.use(tenant()):
            from operator_ai import schema, threads
            schema.init_bound(); threads.init()
            u = {"username": "ah64", "role": "student"}; tid = threads.create(u, "x"); mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
            try: agent.run_turn(tid, mid, u, "write an ad")
            except RuntimeError: pass
    with ThreadPoolExecutor(1) as one:
        idle = one.submit(left).result()
        one.submit(chat).result()
        assert one.submit(left).result() == idle
