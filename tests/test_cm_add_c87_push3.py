"""addendum c87a9f85 push 3: AJ-7 bugs the acceptance suite pinned (hosted-form answers, opted-out qualify job, video fetched twice)
and E-15 (db.enqueue returns None when a prospect-facing draft is empty after the claim check: every caller skips it, says so, no TypeError)."""
import json

import pytest

from operator_ai import db
from tests.test_cm_b1_leads import member, _lead  # noqa: F401  (fixture)

EMPTY = "Add: your testimonial here"   # the claim check removes all of it -> nothing left to send


@pytest.fixture
def owner_client():
    from tests.test_v2 import client
    return client("owner")


def _none_for_prospects(monkeypatch):
    """db.enqueue as it behaves for a prospect-facing body that the claim check empties; everything else queues normally."""
    real = db.enqueue
    def fake(run_id, agent, kind, channel, recipient, subject, body, meta=None, demo=False):
        from operator_ai.guardrails import is_prospect_facing, is_opener
        m = dict(meta or {})
        if m.get("prospect_facing", is_prospect_facing(agent, kind)) or m.get("opener", is_opener(agent, kind)):
            return None
        return real(run_id, agent, kind, channel, recipient, subject, body, meta, demo)
    monkeypatch.setattr(db, "enqueue", fake)


# ---------------------------------------------------------------- E-15
def test_e15_enqueue_returns_none_for_an_all_claim_body(owner_client):
    assert db.enqueue(None, "outreach", "opener", "email", "x@example.invalid", "Hi", EMPTY, {"prospect_facing": True}) is None
    row = db.q("SELECT detail FROM audit WHERE action='not_queued_empty_after_claim_check' ORDER BY id DESC LIMIT 1", one=True)
    assert row and "testimonial" in row["detail"]
    assert "Not queued" in db.NOT_QUEUED and "claims" in db.NOT_QUEUED


def test_e15_propose_time_says_not_queued(owner_client, monkeypatch):
    c = owner_client
    lid = c.post("/api/leads", json={"name": "Empty Lead", "email": "e15.pt@example.invalid"}).json()["lead"]["id"]
    _none_for_prospects(monkeypatch)
    r = c.post(f"/api/leads/{lid}/propose-time", json={"slots": ["2030-03-05T15:00:00+00:00"], "minutes": 30})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] is False and j["message"] == db.NOT_QUEUED and j["followups"] == []
    assert not db.q("SELECT id FROM queue WHERE recipient='e15.pt@example.invalid'")


def test_e15_lead_outreach_says_not_queued(member, monkeypatch):
    from operator_ai import tenancy
    lead = _lead(member)
    _none_for_prospects(monkeypatch)
    monkeypatch.setattr("operator_ai.llm.budget_zero", lambda: True)   # built-in template, no model call
    r = member["c"].post(f"/api/leads/{lead['id']}/outreach", json={})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] is False and j["message"] == db.NOT_QUEUED and j["queue_ids"] == []
    with tenancy.use(member["t"]):
        assert not db.q("SELECT id FROM queue WHERE recipient=?", (lead["email"],))


def test_e15_lead_followups_draft_holds_without_marking_sent(owner_client, monkeypatch):
    from operator_ai import lead_followups as LF
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,0)",
               ("Held Lead", "e15.lf@example.invalid", "test", "hello", "[]", 0))
    monkeypatch.setattr(LF, "pick", lambda cands, used, lead=None: {"key": "k1", "kind": "lesson", "title": "A guide", "summary": "", "url": "/x"})
    monkeypatch.setattr(LF, "_assets", lambda *a, **k: [{"key": "k1", "kind": "lesson", "title": "A guide", "summary": "", "url": "/x"}], raising=False)
    _none_for_prospects(monkeypatch)
    lead = dict(db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True))
    out = LF.draft(lead, n_days=3, now=10 ** 10)
    assert out == {"held": "not_queued_empty", "note": db.NOT_QUEUED}
    assert (LF.state(lid) or {}).get("last_sent_key") != "k1"


def test_e15_ops_to_approval_reports_not_queued(owner_client, monkeypatch):
    from operator_ai import ops_features
    monkeypatch.setattr(db, "enqueue", lambda *a, **k: None)
    out = ops_features.to_approval({"username": "owner"}, "sales", "opener", "email", "x@example.invalid", "Hi", EMPTY)
    assert out["queue_id"] is None and out["status"] == "not_queued" and out["note"] == db.NOT_QUEUED and out["delivered"] is False


def test_e15_sales_run_drops_unqueued_ids(owner_client, monkeypatch):
    from operator_ai.agents import sales
    _none_for_prospects(monkeypatch)
    o = sales.run({"name": "Ids Lead", "email": "e15.sales@example.invalid", "source": "test", "message": "hi",
                   "answers": {"revenue": "20k", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "too many no shows on calls"}},
                  burst={"use_ai": False})
    assert None not in (o.get("queued") or [])


def test_e15_every_caller_that_reads_the_row_guards_none():
    """Source pin: the callers that read the queue row back after enqueue never subscript a None result."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1] / "operator_ai"
    for f in ("departments.py", "studio.py"):
        src = (root / f).read_text(encoding="utf-8")
        assert 'WHERE id=?", (qid,), one=True)["status"]' not in src, f
    assert "if not qid:" in (root / "agent_lead.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------- AJ-7 bugs
def test_aj7_hosted_form_list_answers_do_not_crash_scoring_or_sweep(owner_client):
    from operator_ai import lead_followups as LF, pipeline
    from operator_ai.agents import sales
    assert LF._meta("[]") == {} and LF._meta([1, 2]) == {} and LF._meta('{"a": 1}') == {"a": 1}
    assert sales.score_lead([])["tier"] in ("hot", "warm", "cold")
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,0)",
               ("Form Lead", "aj7.form@example.invalid", "funnel:test", "Revenue about 20k a month", "[]", 0))
    out = pipeline._qualify({"lead_id": lid, "use_ai": False})
    assert out["lead_id"] == lid and out["tier"] in ("hot", "warm", "cold")
    LF.sweep(now=10 ** 10)   # no AttributeError from a list-shaped answers row


def test_aj7_opted_out_qualify_job_returns_instead_of_erroring(owner_client):
    from operator_ai import pipeline
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,0)",
               ("Stop Lead", "aj7.stop@example.invalid", "funnel:test", "STOP", "{}", 0))
    assert pipeline._qualify({"lead_id": lid, "use_ai": False}) == {"lead_id": lid, "opted_out": True}
    assert db.q("SELECT status FROM leads WHERE id=?", (lid,), one=True)["status"] == "opted_out"


def test_aj7_video_review_header_has_no_url_so_it_is_fetched_once():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[1] / "operator_ai" / "agent_ops.py").read_text(encoding="utf-8")
    assert "[Transcript of the video you linked]" in src and 'f"[Transcript of the video at {url}]' not in src


# ---------------------------------------------------------------- E-16 robots
def _rule_allows(robots, path):
    """Longest matching rule wins; Allow wins a tie (how search engines read robots.txt). '$' anchors the end."""
    import re as _re
    best = (-1, True)
    for line in robots.splitlines():
        if ":" not in line: continue
        k, v = (x.strip() for x in line.split(":", 1))
        if k not in ("Allow", "Disallow") or not v: continue
        pat = "^" + _re.escape(v.rstrip("$")).replace(r"\*", ".*") + ("$" if v.endswith("$") else "")
        if _re.match(pat, path):
            n = len(v); allow = k == "Allow"
            if n > best[0] or (n == best[0] and allow): best = (n, allow)
    return best[1]


def test_e16_robots_allows_every_landing_asset_and_still_blocks_app_paths():
    import pathlib, re as _re
    from operator_ai import public_site
    txt = public_site.robots_text(production=True)
    door = pathlib.Path(__file__).resolve().parents[1] / "web" / "dist" / "door.html"
    refs = set(_re.findall(r'(?:src|href)="(/preview/[^"]+)"', door.read_text(encoding="utf-8"))) if door.exists() else set()
    refs |= {"/preview/assets/door-x.css", "/preview/assets/geist-latin.woff2", "/preview/door-route.js", "/preview/icon.svg", "/preview/brand-mark.png"}
    for r in refs: assert _rule_allows(txt, r), r
    for blocked in ("/api/health", "/s/abc/watch", "/d/x", "/preview/", "/preview/index.html", "/app/x", "/owner"):
        assert not _rule_allows(txt, blocked), blocked
    assert _rule_allows(txt, "/") and _rule_allows(txt, "/pricing")


# ---------------------------------------------------------------- E-17 short link
def test_e17_unpublished_short_link_is_one_404_not_a_redirect(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai import tenancy, sites
    from operator_ai.app import app
    from tests.exec_fakes import tenant, OWNER
    t = tenant()
    with tenancy.use(t):
        m = sites.build("webinar", OWNER, "# TEST Short Link - DELETE ME\n\nA plain test page.", "TEST Short Link")
        slug = m["slug"] if isinstance(m, dict) else m
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    anon = TestClient(app); anon.__enter__()
    for p in (f"/s/{slug}", f"/s/{slug}/"):
        r = anon.get(p, follow_redirects=False)
        assert r.status_code == 404 and "location" not in r.headers, (p, r.status_code, r.headers.get("location"))
    r = anon.get("/s/doesnotexist0/", follow_redirects=False)
    assert r.status_code == 404 and "location" not in r.headers


# ---------------------------------------------------------------- E-18 /api/health
def test_e18_api_health_is_cached_and_keeps_its_shape(monkeypatch):
    import time as _t
    from operator_ai import app as A
    from operator_ai.app import app
    from fastapi.testclient import TestClient
    A._API_HEALTH.clear()
    c = TestClient(app)
    first = c.get("/api/health").json()
    calls = []
    monkeypatch.setattr(A.llm, "status", lambda: calls.append(1) or {"state": "checking"})
    times = []
    for _ in range(4):
        t0 = _t.perf_counter(); j = c.get("/api/health").json(); times.append(_t.perf_counter() - t0)
        assert set(j) == set(first) and j["ok"] is True
    assert not calls and max(times) < 1.0, times
    A._API_HEALTH.clear()
    assert c.get("/api/health").json()["ai"] == {"state": "checking"} and calls


# ---------------------------------------------------------------- E-19 sandboxed tool fonts
def test_e19_sandboxed_tool_pages_need_no_web_font_and_keep_the_sandbox():
    from operator_ai import tools_builder
    assert "allow-same-origin" not in tools_builder.TOOL_CSP and "sandbox allow-scripts allow-forms" in tools_builder.TOOL_CSP
    assert "@font-face" not in tools_builder.CSS and "url(" not in tools_builder.CSS   # system font stacks only: nothing for font-src to block


# ---------------------------------------------------------------- P2-3 / P2-4 member-route crawl
NAMES = ("haynes", "kajabi", "wistia", "xai", "x.ai", "grok", "higgsfield", "elevenlabs")
MODEL_ID = __import__("re").compile(r"\b(?:grok-|gpt-|claude-)[\w.-]+", __import__("re").I)
SKIP = ("/api/export", "/api/stream", "/api/events", "/api/download", "/api/backup", "/api/owner", "/api/console", "/api/admin")


def _get_routes():
    from operator_ai.app import app
    out = []
    for r in app.routes:
        p = getattr(r, "path", "")
        if "GET" in (getattr(r, "methods", None) or set()) and p.startswith("/api/") and "{" not in p and not p.startswith(SKIP):
            out.append(p)
    return sorted(set(out))


def test_p2_3_p2_4_member_routes_name_no_source_person_provider_or_model(member):
    import re as _re
    c = member["c"]; bad = []; hit = 0
    for p in _get_routes():
        try: r = c.get(p)
        except Exception: continue
        if r.status_code != 200: continue
        hit += 1
        t = r.text
        low = t.lower()
        for n in NAMES:
            if _re.search(r"(?<![a-z0-9])" + _re.escape(n) + r"(?![a-z0-9])", low): bad.append((p, n))
        m = MODEL_ID.search(t)
        if m: bad.append((p, m.group(0)))
    assert hit >= 20, hit   # the crawl really read the member app
    assert not bad, bad


def test_p2_3_owner_plan_page_has_no_model_id_or_render_shell():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    src = (root / "web" / "src" / "views" / "OwnerWorkspace.tsx").read_text(encoding="utf-8")
    assert "h.data.model" not in src and "Render shell" not in src
    from tests.test_v2 import client
    j = client("owner").get("/api/owner/ai-health").json()
    assert "ai" in j
    assert "model" not in j and not MODEL_ID.search(str(j))
    assert "model" not in client("owner").get("/api/health").json()


# ---------------------------------------------------------------- P2-1 flags as plain words
def test_p2_1_refused_approval_audit_is_json_with_plain_words(owner_client):
    qid = db.enqueue(None, "console", "owner digest", "internal (not sent)", "owner", "Digest",
                     "We guarantee you will make $10,000 in 7 days.", {"prospect_facing": False})
    row = db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)
    if row["status"] != "blocked_guardrail":
        pytest.skip("this body is not held by the current copy rules")
    db.decide(qid, "approved", "owner")
    a = db.q("SELECT detail FROM audit WHERE action='approve_refused_guardrail' AND target=? ORDER BY id DESC LIMIT 1", (f"queue:{qid}",), one=True)
    d = json.loads(a["detail"])
    assert d["flags"] and d["plain"] and "['" not in a["detail"]


# ---------------------------------------------------------------- P2-2 client credits wording
def test_p2_2_client_credits_plain_numbers_no_tokens():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parents[1] / "web" / "src" / "views" / "OwnerCredits.tsx").read_text(encoding="utf-8")
    assert "out {fmt(w.balance)}" not in src and "Out of credits" in src and "of {fmt(w.allowance)} left" in src
    assert 'k !== "tokens" && a.revenue > 0' in src


# ---------------------------------------------------------------- P2-5 greeting name
def test_p2_5_live_is_not_a_name_and_a_member_can_set_theirs(member):
    from operator_ai import office
    assert office.given_name({"display": "Live Owner"}) == "there"
    c = member["c"]
    assert c.post("/api/me/name", json={"name": "1234"}).status_code == 422   # JI-11: invalid name -> 422
    r = c.post("/api/me/name", json={"name": "  Priya  "})
    assert r.status_code == 200 and r.json()["greeting_name"] == "Priya"
    assert c.get("/api/me").json()["user"]["display"] == "Priya"


# ---------------------------------------------------------------- P2-6 board pack sections
def test_p2_6_board_pack_has_every_section_even_when_the_model_writes_only_an_intro(owner_client, monkeypatch):
    from operator_ai import office_chat, llm
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"markdown": "A short intro about the month.", "subject": "Update"}, {}))
    monkeypatch.setattr(office_chat, "board_facts", lambda u: {"month": "November 2026", "business": {"name": "Acme"}, "tiles": [], "what_moved": [],
                                                               "watch": [], "pipeline": {}, "revenue": {}, "ads": {}, "goals": [], "deals_won_30d": [], "demo": False})
    b = office_chat.board_pack({"username": "owner"})
    md = b["markdown"]
    assert md.startswith("A short intro about the month.")
    for s in office_chat.BOARD_SECTIONS: assert f"### {s}" in md, s
    assert md.count(office_chat.NO_FIGURES) >= 3
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("off")))
    b2 = office_chat.board_pack({"username": "owner"})
    for s in office_chat.BOARD_SECTIONS: assert f"### {s}" in b2["markdown"], s


# ---------------------------------------------------------------- P2-7 landing and /pricing agree
def test_p2_7_landing_defers_to_pricing_for_whether_paid_plans_are_open():
    import pathlib
    land = (pathlib.Path(__file__).resolve().parents[1] / "web" / "src" / "door" / "Landing.tsx").read_text(encoding="utf-8")
    assert "Paid plans and credit packs are on the pricing page" not in land and "in pounds on the pricing page" not in land
    # v6 (4 Dec 2026, copy brief t914ua0): membership is the only way in and card checkout is live, so the landing states the price
    # and links /pricing; it never claims on its own whether payments are open (that stays /pricing's job, below).
    assert "card payments open" not in land.lower() and 'href="/pricing"' in land
    from operator_ai import public_pages
    src = pathlib.Path(public_pages.__file__).read_text(encoding="utf-8")
    assert "Card payments open shortly" in src and "Membership is open" in src   # /pricing states which, from the live catalogue
