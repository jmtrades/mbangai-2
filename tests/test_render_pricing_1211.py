"""t1089u (Junior, live 11 Dec, mid-pitch): "Create a static ad for my trading bizop offer" wrote copy only, then "wheres the creatives" ran 3 Ad studio rows that all
said "Render not started: it needs its own price first". The follow-up was quoted at the plain chat cap, so the render was refused. Now: static-ad / creatives
asks and their follow-ups are quoted with the render price, a render the quote didn't name is booked on the turn when the balance covers it, and when it
can't there is ONE plain message (nothing rendered or charged)."""
import sys, os, re, contextlib
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from operator_ai import agent, usage, chat_quote, credits, creative_jobs

OWNER = {"username": "u1", "role": "owner"}
BLOCKED = "it needs its own price first"
RENDER, CAP, CHAT = 60.0, 16.0, 30.0
ASKS = ["Create a static ad for my trading bizop offer", "wheres the creatives", "where are the creatives", "show me the creatives",
        "make the creatives", "make me 5 static ads", "generate ad creatives for my offer", "Where's the creatives?"]

class Turn:
    def __init__(self, text=""):
        self.said, self.cards, self.steps = [], [], []
        self.tid, self.mid, self.user_text = "t1", None, text
    def say(self, x, **k): self.said.append(x)
    def emit(self, x, **k): self.cards.append(x); return {"at": 0}
    def step(self, sid, **k): self.steps.append(k)
    def question(self, *a, **k): pass
    def labels(self): return [s.get("label", "") for s in self.steps]

@pytest.fixture
def ws(monkeypatch):
    st = {"available": 5000.0, "started": 0, "holds": []}
    monkeypatch.setattr(agent, "_render_credits", lambda: RENDER)
    monkeypatch.setattr(usage, "answer_cap", lambda: CAP)
    monkeypatch.setattr(usage, "chat_cap", lambda: CHAT)
    monkeypatch.setattr(usage, "_settle_one", lambda box, what: 0)
    monkeypatch.setattr(credits, "balance", lambda: {"charged": True, "available": st["available"], "balance": st["available"]})
    monkeypatch.setattr(credits, "_charged", lambda: True, raising=False)
    monkeypatch.setattr(credits, "_v2", lambda: True, raising=False)
    monkeypatch.setattr(credits, "cost", lambda kind, qty=1: RENDER if kind == "media_render" else 1.0, raising=False)
    monkeypatch.setattr(agent, "client", lambda: False)
    monkeypatch.setattr(agent, "_creative_brief", lambda kind, req, user: ({"prompt": "ad", "angle": "a", "headline": "h"}, True))
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    job = {"id": "j1", "status": "done", "source": "inhouse", "stage": "done", "message": "ok", "aspect": "1:1", "variants": [1]}
    def start(*a, **k):
        st["started"] += 1; return dict(job, id=f"j{st['started']}")
    monkeypatch.setattr(creative_jobs, "start", start)
    monkeypatch.setattr(creative_jobs, "get", lambda i: dict(job, id=i))
    return st

@contextlib.contextmanager
def turn_with_quote(text):
    """The way _run_gated_inner opens a chat turn: one charge box whose budget is the quote for the message."""
    with usage.one_charge("AI chat", cap=CHAT) as box:
        q = chat_quote.quote(text)
        if not q.get("asks_first") and float(q.get("credits_max") or 0) > 0: usage.turn_budget(q["credits_max"])
        yield box, q

# ---- quoting: every static-ad / creatives ask names the render price up front
@pytest.mark.parametrize("text", ASKS)
def test_creative_asks_quote_the_render_price(ws, text):
    assert chat_quote.asks_render(text) and agent.creative_intent(text) == "image"
    q = chat_quote.quote(text)
    assert q["render"] == RENDER and q["credits_max"] == round(CHAT + CAP + RENDER, 2) and not q["asks_first"]

def test_script_and_copy_asks_still_do_not_quote_a_render(ws):
    for t in ["write me 5 static ad scripts", "write the copy for my static ads", "hooks for the creatives"]:
        assert not chat_quote.asks_render(t)

# ---- t_creative inside a quoted turn starts the render
def test_static_ad_ask_quotes_and_renders(ws):
    text = "Create a static ad for my trading bizop offer"
    with turn_with_quote(text) as (box, q):
        tr = Turn(text); r = agent.t_creative(tr, "s1", {"tool": "creative", "kind": "image", "prompt": text}, OWNER)
    assert q["render"] == RENDER and ws["started"] == 1
    assert r["status"] == "done" and not any(BLOCKED in l for l in tr.labels())
    assert box["side"] == RENDER + CAP

def test_wheres_the_creatives_follow_up_renders_with_zero_blocked_rows(ws):
    for text in ["wheres the creatives", "where are the creatives", "show me the creatives", "make the creatives"]:
        ws["started"] = 0
        with turn_with_quote(text):
            tr = Turn(text); r = agent.t_creative(tr, "s1", {"tool": "creative", "kind": "image", "prompt": text}, OWNER)
        assert ws["started"] == 1 and r["status"] == "done", text
        assert not any(BLOCKED in l or s.get("status") == "blocked" for l, s in zip(tr.labels(), tr.steps)), text

# ---- a render the quote did NOT name (plain chat cap only) is booked on the turn when the balance covers it
def test_unquoted_render_is_reserved_cleanly_three_in_a_row(ws):
    with usage.one_charge("AI chat", cap=CHAT) as box:
        usage.turn_budget(CHAT)   # the old live quote: the chat cap, no render in it
        tr = Turn("wheres the creatives"); trs = [tr] * 3   # one turn, three creative steps (the live screenshot)
        rs = [agent.t_creative(tr, f"s{i}", {"tool": "creative", "kind": "image", "prompt": "x"}, OWNER) for i in range(3)]
    assert ws["started"] == 3 and all(r["status"] == "done" for r in rs)
    assert not any(BLOCKED in l for t in trs for l in t.labels()) and not any(s.get("status") == "blocked" for t in trs for s in t.steps)
    assert box["budget"] == CHAT + 3 * (RENDER + CAP) and box["side"] == 3 * (RENDER + CAP)

# ---- "run my whole launch": the ad pack never hits the old message
def test_whole_launch_never_hits_the_old_block(ws):
    p = agent.plan_rules("run my whole launch", None, False)
    assert p["calls"] and all(c["tool"] != "creative" for c in p["calls"])
    src = open(agent.__file__).read() + open(usage.__file__).read()
    assert BLOCKED not in src and "Render not started" not in src
    # even if a launch step does start a creative on a launch turn quoted without a render, it books it instead of blocking
    with usage.one_charge("AI chat", cap=CHAT):
        usage.turn_budget(CHAT)
        tr = Turn("run my whole launch")
        r = agent.t_creative(tr, "s1", {"tool": "creative", "kind": "image", "prompt": "launch ad", "launch": True}, OWNER)
    assert r["status"] == "done" and ws["started"] == 1 and not any(BLOCKED in l for l in tr.labels())

# ---- not enough credits: one honest message, nothing rendered, nothing charged
def test_insufficient_balance_one_plain_message_nothing_rendered(ws):
    ws["available"] = 40.0
    with usage.one_charge("AI chat", cap=CHAT) as box:
        usage.turn_budget(CHAT)
        tr = Turn("wheres the creatives"); trs = [tr] * 3   # one turn, three creative steps (the live screenshot)
        rs = [agent.t_creative(tr, f"s{i}", {"tool": "creative", "kind": "image", "prompt": "x"}, OWNER) for i in range(3)]
    assert ws["started"] == 0 and box.get("side", 0) == 0 and box["budget"] == CHAT
    assert all(r["status"] == "no_credits" and r["credits"] == 0 for r in rs)
    assert "76" in rs[0]["message"] and "40" in rs[0]["message"] and "nothing was rendered or charged" in rs[0]["message"].lower()
    rows = tr.labels()
    assert len(rows) == 1 and BLOCKED not in rows[0] and "76" in rows[0]   # ONE row for the whole turn, not three
    bad = re.compile(r"higgsfield|kling|gpt|openai|anthropic|claude|grok|xai|lesson|module", re.I)
    assert not bad.search(rs[0]["message"] + rs[0]["note"] + rows[0])

def test_exact_balance_boundary(ws):
    ws["available"] = CHAT + RENDER + CAP   # exactly the extended budget
    with usage.one_charge("AI chat", cap=CHAT):
        usage.turn_budget(CHAT)
        assert agent.t_creative(Turn("x"), "s", {"tool": "creative", "kind": "image", "prompt": "x"}, OWNER)["status"] == "done"
    ws["available"] = CHAT + RENDER + CAP - 0.01
    with usage.one_charge("AI chat", cap=CHAT):
        usage.turn_budget(CHAT)
        assert agent.t_creative(Turn("x"), "s", {"tool": "creative", "kind": "image", "prompt": "x"}, OWNER)["status"] == "no_credits"

def test_usage_helper_contract(ws):
    assert usage.turn_reserve_or_extend(60, "render") == (True, "")   # no open turn: nothing to extend
    with usage.one_charge("AI chat", cap=CHAT) as box:
        assert usage.turn_reserve_or_extend(10, "render", available=0) == (True, "")   # no budget set yet
        usage.turn_budget(30)
        assert usage.turn_reserve_or_extend(20, "render", available=0) == (True, "")   # inside the quote: no balance needed
        assert usage.turn_reserve_or_extend(20, "render", available=40) == (False, "insufficient") and box["budget"] == 30
        assert usage.turn_reserve_or_extend(20, "render", available=100) == (True, "") and box["budget"] == 50
