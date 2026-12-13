"""Hardening pass (25 Oct): no request shape may produce a 5xx. Every route in the OpenAPI schema is called for every DEMO role with
wrong-typed / junk bodies and unknown path ids; the answer must be a 4xx (or a normal 2xx), never a 500. Side-effect routes
(demo reset/run, burst, worker tick, payments, invites, Drive sync, voice, uploads) are never called with junk."""
import re
from fastapi.testclient import TestClient

NEVER = re.compile(r"/demo/(reset|run)|/burst$|/workers/tick|/payments/|/members/invite|/drive/sync|/voice/start|/uploads$|/auth/(demo|login)$")
KEYS = ['account', 'activate', 'adset_id', 'answer', 'approve', 'archived', 'assignee', 'at', 'attendee', 'audio_name', 'avatar', 'batch', 'blockers', 'body', 'bottleneck', 'brand', 'brief', 'budgets', 'buying', 'call_ref', 'campaign_id', 'challenge', 'channel', 'channel_type', 'chat_id', 'chat_title', 'chat_type', 'community', 'consent', 'consent_id', 'consented', 'corpora', 'corpus', 'creative', 'creative_id', 'cta', 'daily_budget', 'data', 'day', 'days_quiet', 'deal_value', 'decision', 'deliverables', 'demo', 'doc', 'due', 'email', 'event', 'exclusions', 'fact', 'fields', 'first_name', 'fit', 'freeform', 'from', 'from_connector', 'from_id', 'grade', 'guard', 'handle', 'heat', 'history', 'id', 'input', 'instruction', 'instructions', 'intro', 'kind', 'label', 'last_touch', 'lead_id', 'leads', 'lever', 'limit', 'max_questions', 'mechanism', 'mention', 'method', 'minutes', 'mode', 'monthly_goal', 'mood', 'n', 'name', 'next_step', 'niche', 'note', 'objective', 'observation', 'offer', 'outcome', 'outline', 'owner', 'parties', 'password', 'priority', 'project', 'prospect_id', 'qualified', 'queries', 'question', 'queue_dms', 'queue_followups', 'rep', 'result', 'role', 'rows', 'score', 'sender', 'showed', 'signal', 'skill', 'slots', 'stage', 'stages', 'start', 'status', 'student', 'student_id', 'sub', 'subject', 'targeting', 'text', 'thread_id', 'title', 'topics', 'touches', 'transcript', 'trigger', 'type', 'unclear', 'upload_ids', 'use_ai', 'user', 'username', 'utterances', 'values', 'visitor', 'working_days']
import json as _json
JUNK = [*(_json.dumps({k: v for k in KEYS}).encode() for v in ({}, [1], 5, -1, "", "x" * 25000, None, True)), b"[]", b'"x"', b"{not json", b'{"__junk": 1}', b'{"text": 5, "question": [], "role": {}, "id": null, "name": [], "kind": {}, "lead_id": {}, "decision": 7}']

def _client(role):
    from operator_ai.app import app
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    if role: assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def _routes():
    from operator_ai.app import app
    spec = app.openapi()
    gets = sorted(p for p, v in spec["paths"].items() if "get" in v and p != "/mcp")
    writes = sorted((p, m) for p, v in spec["paths"].items() for m, d in v.items() if m in ("post", "put", "patch") and "requestBody" in d and not NEVER.search(p))
    return gets, writes

def _fill(p): return re.sub(r"\{[^}]+\}", "nope-0", p)

def test_no_5xx_on_any_get_for_any_role():
    gets, _ = _routes(); bad = []
    for role in (None, "owner", "coach", "setter", "closer", "student"):
        c = _client(role)
        for p in gets:
            r = c.get(_fill(p))
            # /ready and /readyz answer 503 on purpose when the box is not ready (an unhydrated knowledge store, low disk).
            # That is a structured not-ready, not an unhandled 500.
            if r.status_code == 503 and p in ("/ready", "/readyz") and "traceback" not in r.text.lower(): continue
            if r.status_code >= 500: bad.append((role, p, r.status_code, r.text[:120]))
    assert not bad, "\n".join(map(str, bad))

BODY_ROLES = (None, "owner", "student", "setter")

def no_5xx_on_wrong_shaped_bodies(role):
    """Every write route with every junk body for ONE role. The app has about 280 write routes now, so the four roles together take
    longer than the suite's 300 s per-file cap on their own; each role runs from its own file (tests/test_robustness_bodies_*.py,
    one per entry of BODY_ROLES; tests/test_robustness_bodies_anon.py checks the list is complete). Same routes, bodies and assertion."""
    _, writes = _routes(); bad = []
    c = _client(role)
    for p, m in writes:
        for body in JUNK:
            r = c.request(m.upper(), _fill(p), content=body, headers={"content-type": "application/json"})
            if r.status_code >= 500: bad.append((role, m, p, body[:30], r.status_code, r.text[:120]))
    assert not bad, "\n".join(map(str, bad))

def test_auth_endpoints_reject_wrong_types_without_logging_in():
    c = _client(None)
    for body in ({"role": {}}, {"role": ["owner"]}, {"role": 5}, {"role": "nobody"}):
        r = c.post("/api/auth/demo", json=body); assert 400 <= r.status_code < 500, (body, r.status_code)
    assert c.get("/api/me").json()["user"] is None          # none of those signed the client in
    for body in ({"username": {}, "password": "x"}, {"username": "owner_demo", "password": ["x"]}, {}):
        r = c.post("/api/auth/login", json=body); assert 400 <= r.status_code < 500, (body, r.status_code)

def test_failed_logins_are_throttled_then_429():
    from operator_ai import auth
    c = _client(None); auth._FAILS.clear()
    codes = [c.post("/api/auth/login", json={"username": "nobody_throttle", "password": "wrong"}).status_code for _ in range(auth.FAIL_LIMIT + 1)]
    assert codes[:auth.FAIL_LIMIT] == [401] * auth.FAIL_LIMIT and codes[-1] == 429
    r = c.post("/api/auth/login", json={"username": "nobody_throttle", "password": "wrong"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    auth._FAILS.clear()

def test_logout_kills_the_session_server_side_and_old_sessions_expire():
    from operator_ai import db
    c = _client("owner"); tok = c.cookies.get("opai_session"); assert c.get("/api/me").json()["user"]
    c.post("/api/auth/logout")
    c2 = TestClient(c.app); c2.cookies.set("opai_session", tok)
    assert c2.get("/api/me").json()["user"] is None                     # the token is gone, not just the cookie
    c3 = _client("owner"); tok3 = c3.cookies.get("opai_session")
    with db.use(db.DEMO_DB): db.x("UPDATE sessions SET created=? WHERE token=?", (0, db.tok_hash(tok3)))   # F-013: the table holds the hash
    assert c3.get("/api/me").json()["user"] is None                     # older than OPERATOR_SESSION_DAYS: signed out

def test_runs_that_fail_before_starting_are_a_4xx_not_a_null_run_id():
    c = _client("owner")
    r = c.post("/api/ads/run", json={"mode": "explode"}); assert r.status_code == 422
    r = c.post("/api/fulfilment", json={"name": ["x"]}); assert r.status_code == 422
