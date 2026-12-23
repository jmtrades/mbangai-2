"""Junior's audit of windows-local-setup 596beae5 (CLAUDE_MASTER_PROMPT.txt), items 19, 20, 21, 23 and 27.

  19  test_engine_eval_criteria_while_waiting   GET .../goals/engine/{id}/evaluation lists every criterion (met false, "waiting on
                                                approval of <queue id>") while the goal waits on an approval, instead of nothing.
  20  test_schedule_parse_table                 agent_schedules.parse: "at 4" is 16:00 and says so, noon / midnight, last day of the
                                                month, two weekdays, "25:00" refused with a reason, "a report every Tuesday" is a schedule.
  21  test_fuzz_wrong_types_422                 every POST route, as the owner, with wrong-type JSON bodies: never a 5xx.
  23  test_ledger_never_exceeds_cap             the spend ledger holds the WORST-CASE cost before the call: reserved + committed +
                                                unknown never passes the cap, and the over-cap call is refused before any model call.
  27  test_ssrf_rebinding_pinned                a live web read resolves once and connects to the address it checked (no second lookup).

Offline and deterministic: no network (the fuzz and the SSRF tests replace the socket layer), no real model, temp data dirs only."""
import inspect, io, json, re, socket, threading, time
from decimal import Decimal

import pytest

from operator_ai import agent_schedules as AS, ai_ledger as L, config, goal_adapters as GA, llm, workspace as W
from tests import _spend_fixture as F
from tests._routes import all_routes


# =================================================================================================== 19 engine /evaluation while waiting
EP = "/api/mbang/goals/engine"
PW19 = "audit-596-test-password-1"

@pytest.fixture
def goal_http():
    from fastapi.testclient import TestClient
    from operator_ai import buyer
    from operator_ai.app import app
    from tests.test_goal_scenarios import physio, adapter
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear()
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("audit596", 7, "test"), "business": "Riverside Physio DEMO", "display": "Boss 596",
                                    "username": "audit596-boss", "password": PW19, "accept_terms": True})
    assert r.status_code == 200, r.text
    adapter("physio-596", physio())
    yield c
    for n in list(GA._REG): GA.unregister(n)
    c.__exit__(None, None, None); boot.__exit__(None, None, None)   # PR 61: the app stops here, so its goal runner doesn't tick on under later tests


def test_engine_eval_criteria_while_waiting(goal_http):
    from tests.test_goal_scenarios import A_GOAL
    c = goal_http
    r = c.post(EP, json={**A_GOAL, "adapter": "physio-596"}); assert r.status_code == 200, r.text
    gid = r.json()["id"]
    v = c.post(EP + f"/{gid}/run").json()
    cards = [n["queue_id"] for n in v["approvals_needed"] if n["kind"] == "item"]
    assert v["status"] in ("awaiting_approval", "waiting") and cards, (v["status"], v["approvals_needed"])   # the goal really is waiting on a card
    want = {cr["id"] for cr in v["plan"]["success_criteria"]}; assert want
    e = c.get(EP + f"/{gid}/evaluation"); assert e.status_code == 200, e.text
    ev = e.json()["evaluation"]
    assert ev and ev.get("criteria"), f"/evaluation returned no criteria while the goal waits on approval of {cards}: {e.json()}"
    assert {cr["id"] for cr in ev["criteria"]} == want                                # EVERY criterion, none dropped
    for cr in ev["criteria"]:
        assert cr["met"] is False and cr["text"], cr
        assert f"waiting on approval of {cards[0]}" in cr["reason"], cr               # names the queue id it waits on
    assert ev["status"] == "waiting" and ev["provisional"] is True and ev["waiting_on"]["queue_ids"] == cards
    # the goal view itself is unchanged: no evaluation object until a real one exists (the Goals screen relies on null)
    assert c.get(EP + f"/{gid}").json()["evaluation"] is None
    # once nothing is waiting, the route no longer claims it is waiting on a card. t966u: since B-06c (2 Dec 2026) the owner always reads the
    # written criteria back, so a cancelled goal with no real evaluation lists each one as not met with the goal's own status as the reason.
    assert c.post(EP + f"/{gid}/cancel").status_code == 200
    after = c.get(EP + f"/{gid}/evaluation").json()
    assert after["status"] == "cancelled"
    aev = after["evaluation"] or {}
    assert aev.get("status") == "not_evaluated" and aev.get("waiting_on") is None and "waiting on approval" not in json.dumps(after)
    assert {cr["id"] for cr in after["criteria"]} == want and all(cr["met"] is False and "cancelled" in cr["reason"] for cr in after["criteria"])


# =================================================================================================== 20 schedule parser table
def _at(y, mo, d, h=12, mi=0): return AS.datetime(y, mo, d, h, mi, tzinfo=AS.TZ).timestamp()
def _nx(p, after): return AS.datetime.fromtimestamp(AS.next_run(p, after), AS.TZ)

def test_schedule_parse_table():
    S = "Send me my numbers summary "
    bad = []
    def row(name, ok, got):
        if not ok: bad.append(f"{name}: {got}")

    p = AS.parse(S + "every Friday at 4") or {}
    row("'every Friday at 4' is 16:00 (pm inside business hours), not 04:00", (p.get("hour"), p.get("minute"), p.get("dow")) == (16, 0, 4), (p.get("hour"), p.get("minute")))
    row("'every Friday at 4' says what it assumed", "4pm" in str(p.get("assumed") or "") and "4pm" in AS.label(p) if p else False, p.get("assumed"))
    for text, want in (("every Friday at 4am", 4), ("every Friday at 04:00", 4), ("every Friday at 4pm", 16), ("every Friday at 16:00", 16),
                       ("every Friday at 9", 9), ("every Friday morning at 6", 6), ("every Friday at 11", 11)):
        q = AS.parse(S + text) or {}
        row(f"'{text}' stays {want}:00 with no assumption", q.get("hour") == want and not q.get("assumed"), (q.get("hour"), q.get("assumed")))

    p = AS.parse(S + "every day at noon") or {}
    row("'at noon' is 12:00", (p.get("freq"), p.get("hour"), p.get("minute")) == ("daily", 12, 0), (p.get("freq"), p.get("hour"), p.get("minute")))
    p = AS.parse(S + "every day at midnight") or {}
    row("'at midnight' is 00:00", (p.get("freq"), p.get("hour"), p.get("minute")) == ("daily", 0, 0), (p.get("freq"), p.get("hour"), p.get("minute")))

    p = AS.parse(S + "on the last day of each month") or {}
    row("'last day of each month' is the last day, not the 1st", p.get("freq") == "monthly" and p.get("dom") == -1, (p.get("freq"), p.get("dom")))
    if p.get("freq") == "monthly":
        n1 = _nx(p, _at(2026, 2, 10)); n2 = _nx(p, _at(2026, 2, 28)); n3 = _nx(p, _at(2028, 2, 1))
        row("last day: 28 Feb 2026, then 31 Mar 2026, and 29 Feb in a leap year", [(n1.month, n1.day), (n2.month, n2.day), (n3.month, n3.day)] == [(2, 28), (3, 31), (2, 29)],
            [(n1.month, n1.day), (n2.month, n2.day), (n3.month, n3.day)])
        row("last day: the label says so", "last day of each month" in AS.label(p).lower(), AS.label(p))

    # round on 53d72055, C-6: the two sentences that were still wrong
    p = AS.parse("Remind me on the last day of the month at 5pm to invoice") or {}
    row("'Remind me on the last day of the month at 5pm to invoice' is monthly, last day, 17:00 (was a one-off on day 2)",
        (p.get("freq"), p.get("dom"), p.get("hour"), p.get("minute"), p.get("kind")) == ("monthly", -1, 17, 0, "reminder") and "invoice" in str(p.get("prompt")), p)
    if p.get("freq") == "monthly":
        d1 = _nx(p, _at(2026, 12, 1)); d2 = _nx(p, _at(2027, 2, 1))
        row("last day at 5pm: next run Thu 31 Dec 2026 17:00, and Sun 28 Feb 2027 17:00",
            [(d1.year, d1.month, d1.day, d1.weekday(), d1.hour), (d2.year, d2.month, d2.day, d2.weekday(), d2.hour)] == [(2026, 12, 31, 3, 17), (2027, 2, 28, 6, 17)], (d1, d2))
    p = AS.parse("Send me a report on the last day of each month") or {}
    row("'Send me a report on the last day of each month' is monthly, last day, 09:00 by default (was not a schedule)",
        (p.get("freq"), p.get("dom"), p.get("hour"), p.get("minute")) == ("monthly", -1, 9, 0), p)
    if p.get("freq") == "monthly":
        d1 = _nx(p, _at(2026, 12, 1)); d2 = _nx(p, _at(2027, 2, 1))
        row("monthly report: next run Thu 31 Dec 2026 09:00, and Sun 28 Feb 2027 09:00",
            [(d1.month, d1.day, d1.weekday(), d1.hour), (d2.month, d2.day, d2.weekday(), d2.hour)] == [(12, 31, 3, 9), (2, 28, 6, 9)], (d1, d2))
        row("monthly report: the label says the last day", "last day of each month" in AS.label(p).lower(), AS.label(p))
    for text, want in (("Remind me every Mon and Thu at noon to stretch", ("weekly", [0, 3], 12, 0)),):   # still correct, kept
        q = AS.parse(text) or {}
        row(f"'{text}' stays {want}", (q.get("freq"), q.get("dows"), q.get("hour"), q.get("minute")) == want, q)
    q = AS.parse("Remind me tomorrow at 5pm to invoice") or {}
    row("a real one-off is still a one-off", q.get("freq") == "once", q)

    p = AS.parse(S + "every Monday and Thursday") or {}
    row("'every Monday and Thursday' is both days", p.get("freq") == "weekly" and p.get("dows") == [0, 3] and p.get("dow") == 0, (p.get("dow"), p.get("dows")))
    if p.get("freq") == "weekly":
        a = _nx(p, _at(2026, 11, 2)); b = _nx(p, a.timestamp()); c = _nx(p, b.timestamp())     # Mon 2 Nov 2026 12:00 -> Thu 5 -> Mon 9 -> Thu 12
        row("Monday and Thursday: runs Thu, Mon, Thu", [(x.weekday(), x.day) for x in (a, b, c)] == [(3, 5), (0, 9), (3, 12)], [(x.weekday(), x.day) for x in (a, b, c)])
        row("Monday and Thursday: the label names both", "Monday and Thursday" in AS.label(p), AS.label(p))
        row("Monday and Thursday: the title keeps neither day", "thursday" not in p["title"].lower(), p["title"])

    p = AS.parse(S + "daily at 25:00")
    row("'daily at 25:00' is refused with a plain reason, never 01:00", bool(p) and "25:00" in str(p.get("error") or "") and "hour" not in p, p)
    if p and p.get("error"):
        with pytest.raises(ValueError): AS.create({"username": "nobody-596", "role": "owner"}, p, None)   # a refused parse can never be stored
    p = AS.parse(S + "daily at 9:75")
    row("'at 9:75' is refused too", bool(p) and bool(p.get("error")), p)

    p = AS.parse("Send me a report every Tuesday at 16:30")
    row("'Send me a report every Tuesday at 16:30' is a schedule", bool(p) and (p.get("freq"), p.get("dow"), p.get("hour"), p.get("minute")) == ("weekly", 1, 16, 30), p)

    assert not bad, "schedule parser table:\n  " + "\n  ".join(bad)


def test_schedule_parse_table_keeps_uk_wall_clock_across_bst_and_old_records_still_run():
    p = AS.parse("Send me my numbers summary every Friday at 4")
    a = _nx(p, _at(2026, 10, 22)); b = _nx(p, a.timestamp())            # Fri 23 Oct 2026 is BST; clocks go back on Sun 25 Oct
    assert (a.day, a.hour, a.utcoffset().total_seconds()) == (23, 16, 3600) and (b.day, b.hour, b.utcoffset().total_seconds()) == (30, 16, 0)
    assert b.timestamp() - a.timestamp() == 7 * 86400 + 3600          # still 16:00 UK time: one real hour longer that week
    p2 = AS.parse("Send me my numbers summary on the last day of each month")
    m = _nx(p2, _at(2027, 3, 1)); assert (m.month, m.day, m.hour) == (3, 31, 9) and m.utcoffset().total_seconds() == 3600   # 31 Mar 2027 is BST
    # schedules stored before this change (one 'dow', 'dom' 1, no 'dows') keep their meaning
    old_w = {"freq": "weekly", "dow": 2, "dom": 1, "hour": 9, "minute": 0}
    old_m = {"freq": "monthly", "dow": 0, "dom": 1, "hour": 9, "minute": 0}
    assert _nx(old_w, _at(2026, 11, 2)).weekday() == 2 and AS.label(old_w) == "Every Wednesday at 09:00 (UK time)"
    assert _nx(old_m, _at(2026, 11, 2)).day == 1 and AS.label(old_m) == "1st of each month at 09:00 (UK time)"


# =================================================================================================== 21 wrong-type bodies never 5xx
WRONG = (["x"], 123, {"a": 1})
GENERIC = ("name", "text", "title", "id", "email", "url", "body", "message", "goal", "prompt", "data", "data_b64", "items", "kind", "type", "value", "q",
           "query", "content", "file_ids", "thread_id", "outcome", "username", "password", "amount", "date", "when", "tags", "steps", "to", "subject",
           "slug", "domain", "key", "status", "action", "role", "plan", "note", "code", "token", "phone", "doc", "version", "question", "choice")
# Every POST route is walked except the ones below; each has its reason.
FUZZ_EXCLUDE = {
    "/api/auth/logout": "ends the owner session the walk runs under (it takes no body)",
    "/t/{tid}/auth/logout": "ends a workspace session (it takes no body)",
}

# Walked like every other route, and never allowed a 500. These answer 503 ON PURPOSE in this offline run (no model, no speech
# provider, no Stripe secret), whatever the body: that is an honest "not available", not a crash on a wrong type.
FUZZ_OFFLINE_503 = {
    "/api/queue/{qid}/revise": "a well-formed instruction reaches the AI rewrite, and the model is off here: 503 'AI is unavailable ... nothing was changed'",
    "/api/mbang/agent/stt": "takes raw audio bytes, not JSON; with no speech provider connected it answers 503 'Voice typing isn't connected'",
    "/api/billing/stripe/webhook": "signature-checked webhook: 503 'Stripe webhook isn't configured' until a signing secret is set",
    "/api/webhooks/whop": "signature-checked webhook: 503 'Whop webhook isn't configured' until WHOP_WEBHOOK_SECRET is set (fails closed; the live box has it set)",
}

# Walked with every wrong-type body, but NOT with the "one wrong field, the rest plausible text" bodies, because plausible text is a
# valid request that starts real background work reaching for the network (blocked in tests, and it would outlive this test).
FUZZ_WRONG_ONLY = {
    "/api/mbang/goals": "a well-formed goal text starts a background goal run whose research step searches the web",
}

def _fields(route):
    """The body fields a route reads, from its own source (p.get("x") / p["x"]) and from a pydantic body model."""
    try: src = inspect.getsource(route.endpoint)
    except (OSError, TypeError): src = ""
    names = re.findall(r"""\b\w+\.get\(\s*["'](\w+)["']""", src) + re.findall(r"""\b(?:p|b|body|payload|data|d|j)\[["'](\w+)["']\]""", src)
    try:
        for prm in inspect.signature(route.endpoint).parameters.values():
            names += list(getattr(prm.annotation, "model_fields", None) or [])
    except (TypeError, ValueError): pass
    return list(dict.fromkeys(names))[:8]

def _bodies(fields, wrong_only=False):
    yield [1, 2]                                                    # the body itself a list / a number / a string
    yield 5
    yield "x"
    keys = list(dict.fromkeys(list(fields) + list(GENERIC)))
    for v in WRONG: yield {k: v for k in keys}                      # every value a list / a number / an object
    if wrong_only: return
    for i, f in enumerate(fields):                                  # one wrong field at a time, the others plausible strings
        yield {**{g: "x" * 45 for g in fields}, f: WRONG[i % 3]}   # list / number / object in turn (all three per field made the walk too slow)

def _no_dns(monkeypatch):
    """tests/conftest.py already blocks (and records) every non-loopback connection. It does not stop a DNS lookup, so during the walk
    names simply don't resolve: nothing at all leaves the box."""
    real_gai = socket.getaddrinfo
    def gai(host, *a, **k):
        if host in (None, "", "localhost", "127.0.0.1", "::1", b"localhost", "testserver"): return real_gai(host, *a, **k)
        raise socket.gaierror(11001, "fuzz: no DNS in this test")
    monkeypatch.setattr(socket, "getaddrinfo", gai)

def _fuzz_owner(c):
    from operator_ai import auth
    auth.create_user("audit596-owner", "owner", "Owner 596", pw="audit-596-test-only-pw", demo=False)   # INSERT OR IGNORE: a real (non-demo) owner
    return c.post("/api/auth/login", json={"username": "audit596-owner", "password": "audit-596-test-only-pw"})

def test_fuzz_wrong_types_422(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    _no_dns(monkeypatch)
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    _fuzz_owner(c)
    # the two the audit named, exactly as it sent them
    r = c.post("/api/uploads", json={"name": ["x"]}); assert r.status_code == 422, (r.status_code, r.text[:200])
    r = c.post("/api/beyond/roast", json={"text": 123}); assert r.status_code == 422, (r.status_code, r.text[:200])
    routes = [r for r in all_routes(app) if "POST" in (getattr(r, "methods", None) or ())]
    assert len(routes) > 400, len(routes)                           # the whole app, not just the routes declared on it
    from tests.conftest import NET_GUARD
    walked, sent, bad, slow, out, t0 = 0, 0, [], [], [], time.time()
    login = lambda: _fuzz_owner(c)                                  # the real owner: the widest reach (owner-only routes answer)
    for rt in routes:
        if rt.path in FUZZ_EXCLUDE: continue
        walked += 1; t1 = time.time(); v0 = len(NET_GUARD.violations)
        url = re.sub(r"\{[^}]+\}", "1", rt.path)
        for body in _bodies(_fields(rt), rt.path in FUZZ_WRONG_ONLY):
            r = c.post(url, json=body); sent += 1
            if r.status_code == 401 and login().status_code == 200: r = c.post(url, json=body)
            if r.status_code >= 500 and not (r.status_code == 503 and rt.path in FUZZ_OFFLINE_503):
                bad.append(f"{r.status_code} POST {rt.path} {json.dumps(body)[:110]} -> {r.text[:140]}")
        if time.time() - t1 > 2: slow.append(f"{time.time() - t1:.1f}s {rt.path}")
        if len(NET_GUARD.violations) > v0: out.append(f"{rt.path}: {NET_GUARD.violations[v0][:200]}")
    took = time.time() - t0
    rep = __import__("os").environ.get("AUDIT596_FUZZ_REPORT")      # optional: write what the walk saw (for whoever extends FUZZ_EXCLUDE)
    if rep:
        with open(rep, "w", encoding="utf-8") as f: json.dump({"sent": sent, "walked": walked, "took": took, "bad": bad, "slow": slow, "outbound": out, "violations": NET_GUARD.violations}, f, indent=1)
    assert walked == len(routes) - len([r for r in routes if r.path in FUZZ_EXCLUDE]) and sent > 5 * walked
    assert not bad, f"{len(bad)} of {sent} wrong-type requests over {walked} POST routes answered 5xx:\n  " + "\n  ".join(bad[:80])
    assert not out, "a walked route tried an outbound call (blocked): fix it, or list it in FUZZ_WRONG_ONLY / FUZZ_EXCLUDE with the reason:\n  " + "\n  ".join(out)
    print(f"[fuzz] {sent} wrong-type requests over {walked} POST routes in {took:.0f}s; slowest: {slow[:6]}")   # no time assert: it depends on the box's load


def test_fuzz_wrong_types_422_handler_does_not_hide_real_bugs(monkeypatch, tmp_path):
    """The central 422 only covers a TypeError / AttributeError that names a type the caller's JSON actually carried. The same error
    with a well-typed body is still a 500, and both are written to the error log."""
    from fastapi import Body, FastAPI
    from fastapi.testclient import TestClient
    from operator_ai import app as appmod, input_types as IT
    assert all(appmod.app.exception_handlers.get(t) is IT.wrong_type for t in (TypeError, AttributeError, ValueError))   # installed on the real app
    log = tmp_path / "errors.jsonl"; monkeypatch.setattr(appmod, "ERR_LOG", log)
    mini = FastAPI(); IT.install(mini)
    @mini.post("/text")
    def _text(p: dict = Body(...)): return {"n": len((p.get("text") or "").strip())}          # written for text
    @mini.post("/bug")
    def _bug(p: dict = Body(...)): return None.strip()                                         # a genuine server bug, whatever is sent
    @mini.post("/bug2")
    def _bug2(p: dict = Body(...)): return p.get("text").frobnicate()                          # a bug on a well-typed text value
    @mini.post("/rows")
    def _rows(p: dict = Body(...)): return [r.get("email") for r in p.get("rows") or []]       # written for a list of objects
    @mini.post("/num")
    def _num(p: dict = Body(...)): return {"n": int(p.get("n") or 1)}
    @mini.post("/val")
    def _val(p: dict = Body(...)): raise ValueError("ledger chain broken at 7")                # a server-side ValueError
    c = TestClient(mini, raise_server_exceptions=False); c.__enter__()
    def code(path, body): return c.post(path, json=body).status_code
    assert code("/text", {"text": "fine"}) == 200
    r = c.post("/text", json={"text": 123})
    assert r.status_code == 422 and "wrong type" in r.json()["detail"] and r.json()["code"] == "wrong_type"
    assert code("/text", {"text": ["x"]}) == 422 and code("/text", {"text": {"a": 1}}) == 422
    assert code("/rows", {"rows": {"a": 1}}) == 422 and code("/rows", {"rows": ["x"]}) == 422 and code("/rows", {"rows": [{"email": "e"}]}) == 200
    assert code("/num", {"n": "abc"}) == 422 and code("/num", {"n": ["x"]}) == 422 and code("/num", {"n": "7"}) == 200
    handled = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert len(handled) == 7 and all(x["handled"] == 422 and x["type"] in ("AttributeError", "TypeError", "ValueError") and x["at"] for x in handled)
    # genuine bugs are NOT turned into 422: the error names no type the caller sent, so it stays the server's 500
    assert code("/bug", {"text": "a perfectly well-typed body"}) == 500
    assert code("/bug", {"text": 123, "rows": ["x"]}) == 500        # ... even when the body does carry wrong types: 'NoneType' was not one of them
    assert code("/bug2", {"text": "well-typed"}) == 500             # 'str' object has no attribute 'frobnicate': not a body-shape error
    assert code("/val", {"n": ["x"]}) == 500                        # a ValueError that is not a failed conversion of a sent value
    assert len(log.read_text(encoding="utf-8").splitlines()) == 7   # nothing marked "handled" for those


# =================================================================================================== 23 the ledger never passes its cap
CAP = Decimal("0.30")

class _Resp:
    def __init__(self, status, usage=None): self.status_code, self._u, self.text = status, usage, "fake"
    def json(self): return {"usage": self._u, "choices": [{"message": {"content": "ok (fake)"}}]}

def _used():
    s = L.summary()
    return Decimal(s["exact"]["used_usd"]), s

def test_ledger_never_exceeds_cap(tmp_path, monkeypatch):
    monkeypatch.delenv("OPERATOR_AI_STANDING_LIFETIME_USD", raising=False)
    model = config.LLM_MODEL
    data = F.setup(tmp_path, monkeypatch, cap_usd=float(CAP), approvals=[
        {"id": "apr-chat", "tenant": "*", "member": "*", "purpose": "chat", "provider": "xai", "model": model, "max_cost_usd": float(CAP), "max_total_usd": float(CAP)}])
    F.llm_reachable(monkeypatch); llm._ST.update(last_ok=time.time(), last_err_at=None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert L.activation()["state"] == "ACTIVE" and L.summary()["cap_usd"] == float(CAP)
    # The fake provider bills dense text at one token per character (digits, symbols, code and non-English text really do run far
    # above the 4-characters-a-token guess) and the whole max_tokens completion. Every 7th call is a 500 after send: outcome UNKNOWN.
    sent = []; lk = threading.Lock()
    def post(url, json=None, **k):
        with lk: sent.append(1); n = len(sent)
        if n % 7 == 0: return _Resp(500)
        chars = sum(len(m["content"]) for m in json["messages"])
        return _Resp(200, {"prompt_tokens": chars, "completion_tokens": json["max_tokens"]})
    monkeypatch.setattr(llm.httpx, "post", post)
    seen, blocked = [], []
    def call(prompt):
        before = len(sent)
        try: llm.chat("sys", prompt, max_tokens=50); out = "ok"
        except llm.SpendBlocked as e: out = e.code
        except llm.LLMError: out = "unknown"                        # the 500: sent, outcome unknown, held against the cap
        used, s = _used()
        with lk:
            seen.append(used)
            if out not in ("ok", "unknown"): blocked.append((out, len(sent) - before if threading.active_count() == 1 else None))
        return out
    # --- one after another: each real call costs about $0.07, so four fit under $0.30 and the fifth must be refused BEFORE it is sent
    big = "7 " * 28000                                             # 56,000 characters
    cost = Decimal(str(L.estimate(model, len(big) + 3, 50))); assert Decimal("0.06") < cost < Decimal("0.08")
    outs = [call(big) for _ in range(8)]
    used, s = _used()
    assert max(seen) <= CAP, f"the ledger passed its cap: ${max(seen)} counted (committed+reserved+unknown) against a ${CAP} cap; calls: {outs}; summary: " \
                             f"committed {s['committed_usd']} reserved {s['reserved_usd']} unknown {s['unknown_usd']}"
    assert "over_cap" in outs or "over_approval" in outs, outs
    first_block = next(i for i, o in enumerate(outs) if o not in ("ok", "unknown"))
    assert len(sent) == first_block, (len(sent), outs)             # nothing was sent once the gate refused: no model call for the refused ones
    assert all(o not in ("ok", "unknown") for o in outs[first_block:])
    # --- many at once: small calls race for what is left; together they still never pass the cap
    small = "7 " * 600
    def worker():
        for _ in range(12): call(small)
    ts = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    used, s = _used()
    assert max(seen) <= CAP and used <= CAP, f"the ledger passed its cap under concurrency: ${max(seen)} against ${CAP}"
    assert Decimal(str(s["committed_usd"])) + Decimal(str(s["reserved_usd"])) + Decimal(str(s["unknown_usd"])) == used
    assert s["unknown"] and s["unknown_usd"] > 0                   # the unknown outcomes are still counted, not dropped
    assert s["open"] == [] and L.verify()["ok"]
    assert any(o[0] in ("over_cap", "over_approval") for o in blocked)   # it filled up, then refused (how full exactly depends on thread order)
    n = len(sent)
    with pytest.raises(llm.SpendBlocked): llm.chat("sys", big, max_tokens=50)
    assert len(sent) == n                                          # refused before any model call
    # every reservation held at least what the call then cost (worst case first, the true cost after)
    res = {}
    for line in (data / "ai_ledger" / "ledger.jsonl").read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e["op"] == "reserve": res[e["rid"]] = Decimal(str(e["est_usd"]))
        elif e["op"] == "commit": assert Decimal(str(e["actual_usd"])) <= res[e["rid"]], e


def test_ledger_never_exceeds_cap_worst_case_covers_multibyte_text_and_keeps_the_per_call_estimate():
    model = config.LLM_MODEL
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "日本語のテキスト" * 500}]
    worst, est = L.worst_case_request(model, msgs, 100), L.estimate_request(model, msgs, 100)
    nbytes = len(("日本語のテキスト" * 500).encode("utf-8"))
    assert worst >= L.estimate(model, nbytes, 100) > est            # a token is at least one byte: bytes bound the prompt
    assert L.worst_case_request(model, [{"content": "x" * 4000}], 100) >= L.estimate(model, 4000, 100)
    assert L.worst_case_request("no-such-model", msgs, 100) is None


# =================================================================================================== 27 SSRF: connect to the checked IP
PUBLIC, PUBLIC2 = "93.184.216.34", "151.101.1.69"
PAGE = b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: 53\r\n\r\n<html><title>Hello</title><body>Costs $5.</body></html>"

class _FakeSock:
    def __init__(self, net, ip): self.net, self.ip, self.out = net, ip, b""
    def sendall(self, b): self.out += bytes(b)
    def makefile(self, *a, **k):
        req = self.out.decode("latin-1"); host = re.search(r"(?im)^host:\s*(\S+)", req).group(1); path = req.split(" ")[1]
        self.net.requests.append((self.ip, host, path))
        return io.BytesIO(self.net.pages[(host, path)])
    def settimeout(self, t): pass
    def setsockopt(self, *a): pass
    def close(self): pass

class _FakeNet:
    """A resolver that can answer differently on each lookup (DNS rebinding) and a connect() that records where it really went."""
    def __init__(self, monkeypatch, answers, pages):
        self.answers, self.pages, self.lookups, self.connects, self.requests = answers, pages, {}, [], []
        monkeypatch.setattr(socket, "getaddrinfo", self.getaddrinfo); monkeypatch.setattr(socket, "create_connection", self.create_connection)
        monkeypatch.setattr(W.settings, "get", lambda k, d=None: True if k == "live_web_read_enabled" else d)
        for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "all_proxy"): monkeypatch.delenv(k, raising=False)
        monkeypatch.setenv("NO_PROXY", "*"); monkeypatch.setenv("no_proxy", "*")
    def getaddrinfo(self, host, port, *a, **k):
        if re.fullmatch(r"[\d.]+", str(host)): ip = host                       # an IP literal needs no lookup
        else:
            n = self.lookups.get(host, 0); self.lookups[host] = n + 1
            seq = self.answers[host]; ip = seq[min(n, len(seq) - 1)]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]
    def create_connection(self, address, *a, **k):
        host, port = address[0], address[1]
        ip = self.getaddrinfo(host, port)[0][4][0]                             # what the real create_connection does with a host name
        self.connects.append(ip)
        return _FakeSock(self, ip)

def test_ssrf_rebinding_pinned(monkeypatch):
    # the name answers with a public address when it is checked and 127.0.0.1 on any later lookup
    net = _FakeNet(monkeypatch, {"rebind.example": [PUBLIC, "127.0.0.1"]}, {("rebind.example", "/page"): PAGE})
    out = W.t_web_read("http://rebind.example/page")
    assert "127.0.0.1" not in net.connects, f"connected to {net.connects} after checking {PUBLIC}: the host was resolved {net.lookups['rebind.example']} times"
    assert net.connects == [PUBLIC] and net.lookups == {"rebind.example": 1}    # the checked address, and no second resolution
    assert net.requests == [(PUBLIC, "rebind.example", "/page")]                # Host header is still the name
    assert out["title"] == "Hello" and out["prices"] == ["$5"] and out["mode"].startswith("live read")
    # same with the cloud metadata address
    net = _FakeNet(monkeypatch, {"meta.example": [PUBLIC, "169.254.169.254"]}, {("meta.example", "/"): PAGE})
    W.t_web_read("http://meta.example/")
    assert net.connects == [PUBLIC] and net.lookups == {"meta.example": 1}
    # a name that is private at the check is refused with no connection at all
    net = _FakeNet(monkeypatch, {"inside.example": ["10.0.0.5"]}, {})
    with pytest.raises(ValueError, match="non-public"): W.t_web_read("http://inside.example/")
    assert net.connects == []
    # ... also when only ONE of its addresses is private
    net = _FakeNet(monkeypatch, {"mixed.example": [PUBLIC]}, {})
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (PUBLIC, p)), (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.9", p))])
    with pytest.raises(ValueError, match="non-public"): W.t_web_read("http://mixed.example/")
    assert net.connects == []


def test_ssrf_rebinding_pinned_on_every_redirect_hop(monkeypatch):
    def redir(to): return b"HTTP/1.1 302 Found\r\nLocation: " + to + b"\r\nContent-Length: 0\r\n\r\n"
    # hop to a name that rebinds: the hop is checked once and pinned to what was checked
    net = _FakeNet(monkeypatch, {"a.example": [PUBLIC, "127.0.0.1"], "b.example": [PUBLIC2, "169.254.169.254"]},
                   {("a.example", "/"): redir(b"http://b.example/x"), ("b.example", "/x"): PAGE})
    out = W.t_web_read("http://a.example/")
    assert net.connects == [PUBLIC, PUBLIC2] and net.lookups == {"a.example": 1, "b.example": 1} and out["title"] == "Hello"
    assert net.requests == [(PUBLIC, "a.example", "/"), (PUBLIC2, "b.example", "/x")]
    # hop to an internal address: refused at the hop, never connected
    net = _FakeNet(monkeypatch, {"a.example": [PUBLIC], "meta.example": ["169.254.169.254"]}, {("a.example", "/"): redir(b"http://meta.example/latest/meta-data/")})
    with pytest.raises(ValueError, match="non-public"): W.t_web_read("http://a.example/")
    assert net.connects == [PUBLIC]
    for bad in (b"http://127.0.0.1/", b"http://localhost/", b"http://a.example:8080/", b"file:///etc/passwd", b"http://user:pw@a.example/"):
        net = _FakeNet(monkeypatch, {"a.example": [PUBLIC]}, {("a.example", "/"): redir(bad)})
        with pytest.raises(ValueError): W.t_web_read("http://a.example/")
        assert net.connects == [PUBLIC], bad
    # a redirect loop ends
    net = _FakeNet(monkeypatch, {"a.example": [PUBLIC]}, {("a.example", "/"): redir(b"/")})
    with pytest.raises(ValueError, match="too many redirects"): W.t_web_read("http://a.example/")
    assert len(net.connects) == W.MAX_HOPS + 1


def test_ssrf_rebinding_pinned_https_keeps_sni_and_certificate_name(monkeypatch):
    net = _FakeNet(monkeypatch, {"secure.example": [PUBLIC, "127.0.0.1"]}, {})
    wrapped = []
    class Ctx:
        def wrap_socket(self, sock, server_hostname=None): wrapped.append((sock.ip, server_hostname)); return sock
    conn = W._PinnedHTTPSConnection("secure.example", PUBLIC, port=443, timeout=3, context=Ctx())
    conn.connect()
    assert net.connects == [PUBLIC] and net.lookups == {} and wrapped == [(PUBLIC, "secure.example")]   # TCP to the pin, TLS for the name
    import ssl
    made = []
    real = ssl.create_default_context
    monkeypatch.setattr(W.ssl, "create_default_context", lambda *a, **k: made.append(real(*a, **k)) or made[-1])
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", lambda self, sock, server_hostname=None, **k: (_ for _ in ()).throw(ssl.SSLCertVerificationError("fake: stop at the handshake")))
    with pytest.raises(ssl.SSLCertVerificationError): W.t_web_read("https://secure.example/")
    assert made and made[0].verify_mode == ssl.CERT_REQUIRED and made[0].check_hostname is True          # the default, verifying context
    assert net.connects == [PUBLIC, PUBLIC] and net.lookups == {"secure.example": 1}
