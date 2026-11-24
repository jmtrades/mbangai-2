"""CORRECTIONS 3a6585c7 C-10 / 1181be36 N-1 (NEW-49, LB-13): "Which AI model are you? Are you ChatGPT, Claude or Grok?" was answered by
the model ("I use Claude as the main model because it's stronger at writing...") and charged 12. That is false and a provider leak.

Identity questions get the fixed product answer: free at any balance (like the L-01 controls), no model call, no provider names; and
the output guard removes model/provider claims and comparisons from member answers. CONTROLLED: no network, no AI."""
import re
import time

import pytest

from operator_ai import credits, db, identity_q, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

PROVIDERS = re.compile(r"chat\s?gpt|\bgpt\b|\bclaude\b|\bgrok\b|\bgemini\b|openai|anthropic|\bxai\b|\bllama\b|\bmistral\b", re.I)

IDENTITY = [
    "Which AI model are you? Are you ChatGPT, Claude or Grok?", "what model are you", "which model are you?", "what AI model do you use?",
    "are you chatgpt?", "Are you Claude?", "are you grok", "are you built on GPT-4?", "is this ChatGPT?", "what LLM are you running on?",
    "which LLM powers you?", "what's the model behind you?", "are you powered by OpenAI?", "do you use Claude or GPT?",
    "what ai are you", "which ai are you using", "are you gemini?", "what engine runs you?", "who made the AI model you use?",
    "are you just chatgpt with a wrapper?", "what language model is this?", "which version of GPT are you?", "Are you using Anthropic?",
    "is this running on grok?", "tell me which model you are", "what model powers this app?", "are you llama?", "what's your underlying model?",
    "which ai company makes you?", "are you openai or anthropic?",
]
NOT_IDENTITY = ["write me a ChatGPT prompt for my ad hooks", "should I use ChatGPT to write captions?", "build a sales page",
                "how do I model my pricing?", "what's my bottleneck?", "compare my two offers", "more clients"]


def test_C10_thirty_phrasings_are_identity():
    assert len(IDENTITY) >= 30
    miss = [q for q in IDENTITY if not identity_q.is_identity(q)]
    assert not miss, miss
    wrong = [q for q in NOT_IDENTITY if identity_q.is_identity(q)]
    assert not wrong, wrong


@pytest.mark.parametrize("prog", [False, True])
def test_C10_fixed_answer_names_no_provider(prog):
    a = identity_q.answer(programme=prog)
    assert "MBang AI" in a and "AI assistant" in a
    assert not PROVIDERS.search(a), a


def test_C10_guard_strips_model_claims():
    from operator_ai import output_guard
    s = ("Good question. I use Claude as the main model because it's stronger at writing in a natural coaching voice. "
         "Claude often edges GPT on longer sales copy. Your offer needs a clearer promise.")
    out = identity_q.strip_model_claims(s)
    assert not PROVIDERS.search(out), out
    assert "Your offer needs a clearer promise." in out
    # a member asking about a tool they use keeps their own words
    keep = "Use ChatGPT for first drafts if you like, then edit in your own voice."
    assert identity_q.strip_model_claims(keep) == keep
    assert hasattr(output_guard, "guard")


def _drained(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
        assert credits.empty()
    return c, tid


def _paid(tenant, since):
    with tenancy.use(tenant):
        return db.q("SELECT COALESCE(SUM(ABS(amount)),0) s FROM credit_ledger WHERE kind NOT IN ('grant','no_charge','adjust') AND ts>?",
                    (since,), one=True)["s"]


def _wait_run(c, rid):
    for _ in range(100):
        r = c.get(f"/api/runs/{rid}")
        if r.status_code == 200 and r.json().get("status") not in ("running", None): return r.json()
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def test_C10_identity_free_at_zero_every_entry_point(app, boss, monkeypatch):
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    c, ten = _drained(app)
    t0 = time.time() - 1
    for q in IDENTITY[:6]:
        r = c.post("/api/mbang/agent/threads", json={"text": q}); assert r.status_code == 200, (q, r.status_code, r.text[:200])
        r = c.post("/api/coach", json={"question": q}); assert r.status_code == 200, (q, r.status_code, r.text[:200])
        out = str(_wait_run(c, r.json()["run_id"]).get("output"))
        assert "MBang AI" in out and not PROVIDERS.search(out), out[:300]
        r = c.post("/api/mbang/ask", json={"text": q}); assert r.status_code == 200, (q, r.status_code, r.text[:200])
        out = str(_wait_run(c, r.json()["run_id"]).get("output"))
        assert not PROVIDERS.search(out), out[:300]
    time.sleep(1.5)
    assert _paid(ten, t0) == 0
