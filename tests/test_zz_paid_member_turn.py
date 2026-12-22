"""Offline signed membership to metered chat. No real provider or card."""

import contextlib
from json import dumps
import httpx
import pytest
from operator_ai import ai_ledger as ledger, llm, config, tenancy, price_book, usage
from tests.test_commas_billing import owner, buy, deliver, event, CHECK, wallet
from tests.test_commas_billing import app, merchant  # noqa: F401
from tests.test_onboarding_whop_1214 import THIN, _save, _onb
from tests.test_standing_member_approval import _on
from tests import _spend_fixture as spend
from tests.audit596_kit import turn

ANSWER = (
    "Start with the booking delay. Compare confirmed bookings with missed calls for the same week. "
    "Shorten the time between booking and the appointment, then check attendance again."
)
COUNTS = dict(prompt_tokens=80, completion_tokens=36, total_tokens=116)


@pytest.mark.parametrize("sku", ["monthly", "yearly"])
@pytest.mark.parametrize("writer_ok", [True, False])
def test_new_paying_member_can_reach_metered_chat(app, merchant, sku, writer_ok, monkeypatch, tmp_path):
    c, tid = owner(app)
    try:
        order = buy(c, merchant, sku)
        ref = order[1]["metadata"]["mbang_order"]
        payload = event(order)
        assert deliver(app, payload) == "paid"
        assert deliver(app, payload) == "duplicate"
        assert c.post(CHECK, json={"order": ref}).json() == {"confirmed": True, "next_url": "/#/agent"}
        assert _onb(c)["needed"]
        for step, data in THIN.items():
            _save(c, step, data)
        assert _save(c, "done")["done"] and not _onb(c)["needed"]
        before = wallet(tid)
        assert before["interval"] == ("m" if sku == "monthly" else "y") and before["allowance_left"] == 50000
        monkeypatch.setattr(ledger, "_dir", lambda: tmp_path / "ai_ledger")
        monkeypatch.setenv("OPERATOR_AI_STANDING_FILE", str(tmp_path / "ai_activation" / "standing.json"))
        monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
        monkeypatch.delenv("OPERATOR_LLM_STUB", raising=False)
        monkeypatch.delenv("OPERATOR_LLM_CACHE", raising=False)
        monkeypatch.delenv("OPERATOR_LLM_CACHE_ONLY", raising=False)
        monkeypatch.setenv("OPERATOR_ENV", "production")
        ledger.init_ledger()
        monkeypatch.setattr(config, "DISABLE_LLM", False)
        spend.verified_supplier(monkeypatch)
        assert _on() == 0
        network = []

        def response(url, json, **kwargs):
            assert url == llm.BASE + "/chat/completions"
            assert ledger.current_binding()["tenant"] == tid
            network.append(json["model"])
            value = (
                '{"action":"tools","calls":[{"tool":"coach","question":"How can I improve attendance?"}]}'
                if "response_format" in json
                else ANSWER
            )
            if writer_ok and "response_format" in json and "QUESTION:" in json["messages"][-1]["content"]:
                value = dumps({"answer": ANSWER})
            return httpx.Response(200, json={"choices": [{"message": {"content": value}}], "usage": COUNTS})

        @contextlib.contextmanager
        def stream(method, url, json=None, **kwargs):
            assert method == "POST" and url == llm.BASE + "/chat/completions"
            assert ledger.current_binding()["tenant"] == tid
            network.append(json["model"])
            yield httpx.Response(
                200,
                text="data: "
                + dumps({"usage": COUNTS, "choices": [{"delta": {"content": ANSWER}}]})
                + "\n\ndata: [DONE]\n",
            )

        monkeypatch.setattr(llm.httpx, "post", response)
        monkeypatch.setattr(llm.httpx, "stream", stream)
        with tenancy.use(tid):
            assert not llm._proxied() and not llm._cache_dir() and not llm._stub_on()
            assert llm.ai_state("chat")["on"] and llm.ai_state("stream")["on"]
        _, m = turn(c, "How can I improve attendance at my sales calls this week?", t=40)
        assert m["meta"]["status"] == "done"
        if not writer_ok:
            assert network and "nothing was charged" in m["text"]
            assert wallet(tid)["allowance_left"] == before["allowance_left"]
            return
        assert network and "booking delay" in m["text"]
        rows = list(ledger._state().values())
        assert len(rows) == len(network) and all(r["state"] == "committed" and r["tenant"] == tid for r in rows)
        after = wallet(tid)
        assert 0 < before["allowance_left"] - after["allowance_left"] <= 30
        assert after["interval"] == before["interval"] and before["term_end"] == after["term_end"]
    finally:
        c.__exit__(None, None, None)


@pytest.mark.parametrize(
    "rate, free, expected", [(12, False, 12), (9, False, 9), (18, False, 12), (12, True, 0)]
)
def test_short_reply_uses_published_action_without_raising_prior_cap(monkeypatch, rate, free, expected):
    from operator_ai.agents import coach

    monkeypatch.setattr(
        price_book,
        "current",
        lambda: {
            "actions": {"chat_quick": {"credits": rate}},
            "free_actions": ["chat_quick"] if free else [],
        },
    )
    assert usage.chat_quick_price() == expected
    monkeypatch.setattr(coach, "_ads_from_chat", lambda *a: None)
    monkeypatch.setattr(coach, "_file_build", lambda *a: None)
    monkeypatch.setattr(
        coach, "_run_gated", lambda *a: {"answer": ANSWER, "not_covered_honest": True, "ai": True}
    )
    with usage.one_charge("AI chat", cap=30) as box:
        assert coach._run_student("How do I confirm attendance?")["answer"] == ANSWER
        if free:
            assert box["void"] and box["credits"] == 0
        else:
            assert box["cap"] == expected and not box.get("void")
