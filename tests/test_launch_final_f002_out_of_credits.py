"""F-002 (CLAUDE_LAUNCH_FINAL, Section M-1): out of credits is one honest 402 everywhere, never a template answer or build.
A member workspace is drained to 0; coach, AI chat, webinar build and studio all answer 402 with the M-1 message and the one button,
the member's inputs are kept under a resume token, and the coach's no-AI fallback says the same thing instead of a method card.
CONTROLLED: DEMO test workspaces, the test client, no network, no AI calls."""
import pytest
from operator_ai import credits, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

M1 = "You've used this month's credits. You can buy more on the Credits page, or wait for your monthly allowance to refresh. Nothing you've made is lost."
TEMPLATE = ("Built-in method guidance", "Free workshop", "Fill this part in", "AI writer isn't on")


@pytest.fixture(autouse=True)
def _closed(monkeypatch):
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(credits, "_STATE_TTL", 0)   # the 'out' header/state is read fresh in these tests


def _drained(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
        assert credits.empty()
    return c, tid


def _is_m1(r):
    assert r.status_code == 402, r.text
    b = r.json()
    assert b["code"] == "out_of_credits" and b["message"] == M1 and b["detail"] == M1
    assert b["button"] == {"label": "Join the paid-plan list", "sub": "Paid plans open soon", "page": "/credits"}
    assert not any(t in r.text for t in TEMPLATE)
    return b


def test_coach_at_zero_is_402_with_the_m1_message(app, boss):
    c, _ = _drained(app)
    _is_m1(c.post("/api/coach", json={"question": "TEST DELETE ME how do I get more calls booked?"}))


def test_webinar_build_at_zero_is_402_and_keeps_the_members_words(app, boss):
    c, tid = _drained(app)
    b = _is_m1(c.post("/api/webinar/create", json={"request": "TEST DELETE ME webinar for dentists on Invisalign"}))
    tok = b["resume_token"]; assert tok
    r = c.get(f"/api/credits/resume/{tok}").json()
    assert r["path"] == "/api/webinar/create" and r["inputs"]["request"].endswith("Invisalign") and r["out"] is True
    assert c.post(f"/api/credits/resume/{tok}/done").json()["ok"]
    other, _ = owner(app)   # another workspace can't read it
    assert other.get(f"/api/credits/resume/{tok}").status_code == 404


def test_ai_chat_and_studio_at_zero_are_402(app, boss):
    c, _ = _drained(app)
    tid = c.post("/api/mbang/agent/threads", json={}).json()["id"]
    _is_m1(c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": "TEST DELETE ME write me 3 hooks"}))
    _is_m1(c.post("/api/mbang/ask", json={"text": "TEST DELETE ME build my offer"}))


def test_credits_page_says_it_plainly_with_the_answers_left(app, boss):
    c, tid = _drained(app)
    b = c.get("/api/credits").json()
    assert b["out"] and b["message"].startswith(M1) and b["answers_left"] == 0 and b["answer_cost"] >= 1
    assert b["button"]["label"] == "Join the paid-plan list"
    assert c.get("/api/credits").headers.get("X-Credits") == "out"


def test_low_balance_line_counts_answers_left(app, boss):
    c, tid = owner(app)
    with tenancy.use(tid):
        b0 = credits.balance()
        credits.grant(-(b0["balance"] - 26), why="TEST DELETE ME low")   # 26 credits left at the default ~13 per answer
        b = credits.balance()
    assert b["low"] and not b["out"] and b["answers_left"] == 26 // b["answer_cost"]
    assert b["message"] == f"You've used most of this month's credits: about {b['answers_left']} answer{'' if b['answers_left'] == 1 else 's'} left."


def test_button_says_top_up_once_paid_plans_open(monkeypatch):
    monkeypatch.setenv("OPERATOR_PAID_PLANS_OPEN", "1")
    assert credits.out_button() == {"label": "Top up", "sub": "", "page": "/credits"}


def test_coach_no_ai_fallback_says_out_of_credits_not_a_template(monkeypatch):
    from operator_ai.agents import coach
    monkeypatch.setattr(credits, "empty", lambda: True)
    out = coach._client_no_cover("how do I run ads without wasting money?")
    assert out == M1 and not any(t in out for t in TEMPLATE)


def test_require_is_silent_with_credits_left(monkeypatch):
    monkeypatch.setattr(credits, "empty", lambda: False)
    credits.require("coach_answer")   # no exception


def test_first_message_of_a_new_chat_at_zero_is_402_and_leaves_no_empty_chat(app, boss):
    c, _ = _drained(app)
    before = len(c.get("/api/mbang/agent/threads").json().get("threads", []) if isinstance(c.get("/api/mbang/agent/threads").json(), dict) else c.get("/api/mbang/agent/threads").json())
    _is_m1(c.post("/api/mbang/agent/threads", json={"text": "TEST DELETE ME plan my week"}))
    after = c.get("/api/mbang/agent/threads").json()
    assert len(after.get("threads", []) if isinstance(after, dict) else after) == before
