"""CLAUDE_ADDENDUM_GAPS section 2: G16 (the Reviewer page reviews what is AT a link, never the link string), G17 (a criterion passes only
on evidence quoted from the work; no evidence = "not shown", left out of the score), G18 (no credits for non-work, with a "No charge"
history row), G31 (no member-reachable 500 on wrong-shaped JSON), G32 (Self-critique counts from one list, AI state from the one gate,
free) and G33 (results clear when a new run starts; pages paint their title while loading). No network, no model calls: every fetch
and every model answer is faked."""
import json, re, time, uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, db, llm, tenancy, usage, workers

PW = "correct-horse-battery-1"
ROOT = Path(__file__).resolve().parents[1]
PAGE_TEXT = ("Busy dads over 40: get strong in 20 minutes, three times a week. My 12-week coaching plan fits around work and family. "
             "You get a weekly call, a simple training plan and a food guide. Book a free call to see if it suits you.")
PAGE = {"final_url": "https://dadfit.example/", "status": 200, "title": "Dad Fit 12", "wall": None, "text": PAGE_TEXT}


# ------------------------------------------------------------------------------------------------------------------- fixtures
@pytest.fixture
def member(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"gr{uuid.uuid4().hex[:8]}"
    email = f"{t}@example.invalid"
    tenancy.provision(t, f"G reviews {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    tenancy.add_login(email, t)
    from operator_ai.app import app
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    assert c.post("/api/auth/login", json={"username": email, "password": PW}).status_code == 200
    with tenancy.use(t):
        db.init(); workers.init()
        credits.set_plan("growth"); credits._wallet()
    _offline(monkeypatch)
    return {"t": t, "email": email, "c": c}


def _offline(monkeypatch):
    """No network and no course library: every page/video fetch fails unless a test fakes it; retrieval returns nothing."""
    from operator_ai import browser_service as BS, agent_ops, tools
    from operator_ai.agents import reviewer
    def no_fetch(url, **k): raise BS.BrowseError("That page didn't answer.", "network")
    monkeypatch.setattr(BS, "fetch", no_fetch); monkeypatch.setattr(BS, "read_page", no_fetch)
    monkeypatch.setattr(agent_ops, "fetch_transcript", lambda url, max_secs=600: (_ for _ in ()).throw(FileNotFoundError("no downloader")))
    monkeypatch.setattr(tools, "search", lambda *a, **k: [])
    monkeypatch.setattr(reviewer, "programme_evidence", lambda *a, **k: [])
    from operator_ai import deep_review
    monkeypatch.setattr(deep_review, "work", lambda *a, **k: None)


def _model(monkeypatch, criteria, tokens=4000):
    """The scoring model answers with these criteria (and meters tokens through the real path); any other model call fails."""
    def chat(system, user, **kw):
        if "Work Reviewer" not in system: raise llm.LLMError("not this call")
        usage.record_llm({"total_tokens": tokens})
        return {"criteria": criteria, "summary": "Clear offer.", "top_fixes": ["Lead with the 20 minutes."], "rewrite": ""}, 1.0
    monkeypatch.setattr(llm, "chat", chat)


def _bal(m):
    with tenancy.use(m["t"]): return credits.balance()["balance"]


def _rows(m):
    with tenancy.use(m["t"]): return credits.history(50)


def _wait(c, rid, secs=60):
    end = time.time() + secs
    while time.time() < end:
        r = c.get(f"/api/runs/{rid}").json()
        if r.get("status") in ("done", "error"): return r
        time.sleep(0.2)
    raise AssertionError(f"run {rid} did not finish")


GOOD = [{"key": "hook", "score": 8, "issue": "Strong opening.", "quote": "Busy dads over 40: get strong in 20 minutes", "fix": "Keep it.", "refs": []},
        {"key": "headline", "score": 8, "issue": "Says who and what.", "quote": "Busy dads over 40", "fix": "Keep it.", "refs": []},
        {"key": "proof", "score": 3, "issue": "No proof on the page.", "quote": "", "fix": "Add a real client story if you have one.", "refs": []},
        {"key": "friction", "score": 7, "issue": "One action.", "quote": "Book a free call to see if it suits you", "fix": "Keep it.", "refs": []},
        {"key": "form", "score": 9, "issue": "Great form.", "quote": "", "fix": "", "refs": []},                               # no evidence
        {"key": "duediligence", "score": 7, "issue": "Says what you get.", "quote": "You get a weekly call, a simple training plan", "fix": "", "refs": []},
        {"key": "cta", "score": 9, "issue": "One ask.", "quote": "Book a free call", "fix": "", "refs": []}]


# ------------------------------------------------------------------------------------------------------------------------ G16
def test_reviewer_page_fetches_the_link_and_the_review_quotes_the_page(member, monkeypatch):
    from operator_ai import browser_service as BS
    seen = []
    monkeypatch.setattr(BS, "fetch", lambda url, **k: seen.append(url) or dict(PAGE))
    _model(monkeypatch, GOOD)
    c = member["c"]; before = _bal(member)
    r = c.post("/api/review", json={"text": "https://dadfit.example", "kind": "funnel_page"})
    assert r.status_code == 200, r.text
    assert r.json()["fetched"]["url"] == "https://dadfit.example/" and seen == ["https://dadfit.example"]
    o = _wait(c, r.json()["run_id"])["output"]
    assert o["score"] is not None and o["type"] == "funnel_page"
    quotes = [x["quote"] for x in o["criteria"] if x["quote"]]
    assert quotes and all(q in PAGE_TEXT for q in quotes)                     # every finding quotes the fetched page, never the URL
    assert not any("dadfit.example" in q for q in quotes)
    assert _bal(member) < before                                             # a real review was delivered: it is charged


def test_unfetchable_link_is_422_free_and_says_no_charge_in_the_history(member):
    c = member["c"]; before = _bal(member)
    r = c.post("/api/review", json={"text": "https://dadfit.example/vsl", "kind": "auto"})
    assert r.status_code == 422 and r.json()["detail"].startswith("I couldn't open this")
    assert _bal(member) == before
    assert any(x["kind"] == "no_charge" and "Work review" in x["detail"] and x["label"] == "No charge" for x in _rows(member))


@pytest.mark.parametrize("text", ["https://dadfit.example", "Review my page https://dadfit.example please", "Short ad. Book now.", "x" * 40])
def test_url_only_or_too_short_input_never_produces_a_score(member, text):
    c = member["c"]; before = _bal(member)
    r = c.post("/api/review", json={"text": text, "kind": "auto"})
    assert r.status_code in (400, 422), (text, r.status_code)
    assert "Nothing was" in r.json()["detail"] or "no credits" in r.json()["detail"]
    assert _bal(member) == before


def test_reviewer_run_refuses_under_15_words_and_voids():
    from tests.test_v2 import client
    from operator_ai.agents import reviewer
    client("owner")
    out = reviewer.run("Get fit fast. Book a call today.", "ad", None)
    assert out["score"] is None and out["not_reviewed"] and out["criteria"] == [] and out["cost_credits"] == 0 and "15 words" in out["answer"]


# ------------------------------------------------------------------------------------------------------------------------ G17
def test_a_pass_needs_a_quote_from_the_work():
    from operator_ai.agents import reviewer as RV
    h = {"words": 40, "guardrail_flags": [], "ai_words": []}
    crit = [{"key": "hook", "score": 10, "quote": "https://dadfit.example", "issue": "", "weight": 20},     # the URL is not in the work
            {"key": "open", "score": 10, "quote": "", "issue": "", "weight": 20},                          # no evidence at all
            {"key": "honesty", "score": 10, "quote": "", "issue": "", "weight": 15},                       # "nothing bad" rule, clean text
            {"key": "cta", "score": 8, "quote": "Book a free call", "issue": "", "weight": 15},
            {"key": "strategy", "score": 3, "quote": "My 12-week coaching plan fits around work and family", "issue": "Too vague.", "weight": 20}]   # P1-1: a fail quotes its line
    RV.assess(crit, PAGE_TEXT, h)
    st = {c["key"]: c["status"] for c in crit}
    assert st == {"hook": "not_assessable", "open": "not_assessable", "honesty": "pass", "cta": "pass", "strategy": "fail"}
    assert crit[0]["quote"] == "" and crit[0]["issue"] == RV.NOT_SHOWN
    assert RV.counts(crit) == {"pass": 2, "fail": 1, "not_assessable": 2, "total": 5, "assessed": 3}
    assert RV.weighted(crit) == round((10 * 15 + 8 * 15 + 3 * 20) / 50 * 10)       # not-shown rows are left out of the score
    flagged = [{"key": "honesty", "score": 10, "quote": "", "issue": "", "weight": 15}]
    RV.assess(flagged, PAGE_TEXT, {**h, "guardrail_flags": ["guarantee: guaranteed"]})
    assert flagged[0]["status"] == "not_assessable"                                 # a flagged text can't pass a "nothing bad" rule unseen


def test_score_is_withheld_under_half_assessable():
    from operator_ai.agents import reviewer as RV
    crit = [{"key": k, "score": s, "weight": 10, "status": st} for k, s, st in
            (("a", 9, "pass"), ("b", 9, "not_assessable"), ("c", 9, "not_assessable"), ("d", 2, "fail"), ("e", 9, "not_assessable"))]
    assert RV.weighted(crit) is None
    crit[1]["status"] = "pass"
    assert RV.weighted(crit) == round((9 + 9 + 2) / 3 * 10)


@pytest.mark.parametrize("crit", [
    [("pass", 9), ("fail", 3), ("not_assessable", 8)],
    [("pass", 7)] * 6,
    [("fail", 2)] * 3 + [("not_assessable", 9)] * 3,
    [("pass", 8), ("pass", 10), ("fail", 6), ("fail", 1), ("not_assessable", 7), ("pass", 7)],
    [("not_assessable", 9)] * 2 + [("pass", 9)],
])
def test_pass_and_issue_counts_come_from_one_list(crit):
    from operator_ai.agents import reviewer as RV
    rows = [{"key": f"k{i}", "score": s, "weight": 10, "status": st} for i, (st, s) in enumerate(crit)]
    n = RV.counts(rows)
    assert n["pass"] == sum(st == "pass" for st, _ in crit) and n["fail"] == sum(st == "fail" for st, _ in crit)
    assert n["pass"] + n["fail"] + n["not_assessable"] == n["total"] == len(rows) and n["assessed"] == n["pass"] + n["fail"]


def test_model_tens_with_no_quotes_give_no_score_and_no_charge(member, monkeypatch):
    """16:33 #1-#3: "Opens on prospect's page" 10/10 quoting the URL; "No unearned result claims" 10/10 on nothing."""
    from operator_ai.agents import reviewer
    crit = [{"key": k, "score": 10, "issue": "Great.", "quote": "https://www.loom.com/share/abc", "fix": "", "refs": []}
            for k in ("open", "strategy", "visual", "length", "cta")]
    _model(monkeypatch, crit, tokens=6000)
    text = ("Hey, I had a look at a few things and I think there is a lot we could do together over the next few weeks if you are open to it, "
            "so let me know what you think. Book a call with me this week.")
    before = _bal(member)
    with tenancy.use(member["t"]), usage.one_charge("agent reviewer", cap=1e12):
        out = reviewer.run(text, "loom_transcript", member["email"])
    assert out["score"] is None and out.get("not_reviewed"), [(c["key"], c["score"], c.get("status"), c["quote"]) for c in out.get("criteria", [])]
    assert out["no_charge"] == "nothing in it could be checked"
    assert _bal(member) == before                                                     # 6,000 tokens used, nothing delivered: 0 charged
    assert any(x["kind"] == "no_charge" and "nothing in it could be checked" in x["detail"] for x in _rows(member))


def test_partly_shown_work_lists_not_shown_rows_and_scores_the_rest(member, monkeypatch):
    from operator_ai.agents import reviewer
    _model(monkeypatch, GOOD)
    with tenancy.use(member["t"]):
        out = reviewer.run(PAGE_TEXT, "funnel_page", member["email"])
    st = {c["key"]: c["status"] for c in out["criteria"]}
    assert st["form"] == "not_assessable" and st["proof"] == "fail" and st["cta"] == "pass"
    assert out["counts"]["not_assessable"] == 1 and out["counts"]["total"] == 6 and out["score"] is not None
    assert "/100" in out["answer"]


def test_reviewer_ui_shows_not_shown_and_counts_from_one_list():
    src = (ROOT / "web/src/views/Reviewer.tsx").read_text(encoding="utf-8")
    assert "Not shown" in src and "of ${n.total} pass" in src and "to fix" in src and "No overall score" in src
    assert "latest.setRun(null)" in src                                              # G33: the old result clears when a review starts
    assert 'key: "work_review"' in src                                               # G18: the estimate shows before it runs


# ------------------------------------------------------------------------------------------------------------------------ G18
def test_review_estimate_is_published_before_running(member):
    j = member["c"].get("/api/credits").json()
    assert j["estimates"]["work_review"]["credits"] > 0


def test_ai_paused_review_is_free(member, monkeypatch):
    from operator_ai.agents import reviewer
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(llm.LLMError("paused")))
    before = _bal(member)
    with tenancy.use(member["t"]), usage.one_charge("agent reviewer", cap=1e12):
        out = reviewer.run(PAGE_TEXT, "funnel_page", member["email"])
    assert out["mode"] == "heuristic" and out.get("fallback") and out["cost_credits"] == 0
    assert _bal(member) == before


def test_self_critique_is_free_and_counts_agree(member, monkeypatch):
    c = member["c"]; before = _bal(member)
    draft = "Hi Sam, just following up on my last message. Are you still interested? I have 15 min free tomorrow if you want to jump on a quick call."
    r = c.post("/api/critique", json={"text": draft, "kind": "follow_up"})
    assert r.status_code == 200, r.text
    o = r.json()
    n = o["counts"]
    assert n["pass"] == sum(x["pass"] for x in o["rules"]) and n["fail"] == len(o["rules"]) - n["pass"] and n["total"] == len(o["rules"])
    assert n["line_notes"] == len(o.get("line_fixes") or [])
    assert o["cost_credits"] == 0 and _bal(member) == before
    assert o["rewrites"]["stopped"] in (None, "not part of this check: it is rules only") and "no AI budget" not in json.dumps(o)
    assert o["ai"]["used"] is False and isinstance(o["ai"]["on"], bool)


@pytest.mark.parametrize("on", [True, False])
def test_self_critique_ai_state_comes_from_the_one_gate(member, monkeypatch, on):
    monkeypatch.setattr(llm, "budget_zero", lambda: not on)
    monkeypatch.setattr(llm, "spend_block_reason", lambda purpose="chat": None)
    o = member["c"].post("/api/critique", json={"text": "Hi Sam, I made you a short video breakdown of your ad. Want the link?"}).json()
    assert o["ai"]["on"] is on and o["cost_credits"] == 0


def test_critique_ui_labels_line_notes_apart_from_rule_counts():
    src = (ROOT / "web/src/views/Critique.tsx").read_text(encoding="utf-8")
    assert "ruleCount(res)" in src and 'unit="note"' in src and "setRes(null)" in src and "AI budget is approved" not in src


# ------------------------------------------------------------------------------------------------------------------------ G31
NEVER = re.compile(r"/demo/(reset|run)|/burst$|/workers/tick|/payments/|/members/invite|/drive/sync|/voice/start|/uploads$|/auth/|/signup|/logout"
                   r"|/checkout|/delete|/erase|/account/close|/export")
KEYS = ["text", "question", "name", "email", "kind", "id", "lead_id", "deal_id", "message", "body", "csv", "rows", "items", "data", "url", "title",
        "history", "stage", "value", "pack", "answers", "offer", "price", "note", "status", "decision", "limit", "account", "activate", "role"]
JUNK = {"missing_fields": b"{}", "list_values": json.dumps({k: [1] for k in KEYS}).encode(), "dict_values": json.dumps({k: {"a": 1} for k in KEYS}).encode(),
        "numbers": json.dumps({k: -1 for k in KEYS}).encode(), "nulls": json.dumps({k: None for k in KEYS}).encode(),
        "bools": json.dumps({k: True for k in KEYS}).encode(), "huge_strings": json.dumps({k: "x" * 120000 for k in KEYS[:8]}).encode(),
        "array_body": b"[]", "string_body": b'"x"', "not_json": b"{not json"}


def _member_writes():
    from operator_ai.app import app, client_path_ok
    spec = app.openapi()
    return sorted((p, m) for p, v in spec["paths"].items() for m, d in v.items()
                  if m in ("post", "put", "patch") and "requestBody" in d and client_path_ok(p) and not NEVER.search(p))


# 8 Dec 2026: the ten junk cases (each posts to every member write route, about 220 of them) are run from their own file,
# tests/test_addendum_g_junk_routes.py, so this file and that one each finish well inside the gate's 300 s a file. This file timed
# out there (on b03ed11a too): the huge_strings case took 132 s alone because one route was slow on a 120,000-character string
# (fixed: chat_quote.no_emails, tests/test_chat_quote_long_input.py). Same ten cases, same routes, nothing skipped.
def member_post_routes_never_500_on_wrong_shaped_json(member, junk):
    c = member["c"]; bad = []
    writes = _member_writes()
    assert len(writes) > 20
    for p, m in writes:
        r = c.request(m.upper(), re.sub(r"\{[^}]+\}", "nope-0", p), content=JUNK[junk], headers={"content-type": "application/json"})
        if r.status_code >= 500: bad.append((m, p, r.status_code, r.text[:160]))
    assert not bad, "\n".join(map(str, bad))


def test_practice_rehearsal_wrong_shape_is_400(member):
    r = member["c"].post("/api/practice/rehearsal", json={"account": [1], "activate": [{"a": 1}]})
    assert 400 <= r.status_code < 500, r.text


# ------------------------------------------------------------------------------------------------------------------------ G33
@pytest.mark.parametrize("view,title", [("Billing", "Plan and billing"), ("Credits", "Credits"), ("Setup", "Get started")])
def test_slow_pages_paint_their_title_while_loading(view, title):
    src = (ROOT / f"web/src/views/{view}.tsx").read_text(encoding="utf-8")
    assert f'<PageLoading' in src and f'title="{title}"' in src


def test_webinars_list_shows_a_labelled_skeleton():
    src = (ROOT / "web/src/components/WebinarRunCard.tsx").read_text(encoding="utf-8")
    assert "Loading your webinars" in src
