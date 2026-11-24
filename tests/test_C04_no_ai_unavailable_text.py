"""CORRECTIONS 3a6585c7 C-04 / 1181be36 B-4 (E-07 / L-02): "AI unavailable" template text still reached members on live.
(a) #/webinar showed "Template (AI unavailable)." under Close sequence, next to "CRM hand-off needs GHL agency or sub-account admin login".
(b) GET /api/queue item 10 (status rejected) still read "I put together Offer builder. the copy built from your profile (AI unavailable).
    The AI couldn't write this one just now, so it was assembled from the template material with your busine." (garbled, truncated).
L-02's clean_existing only matched "Template fallback (AI unavailable)" in pending queue rows.

Acceptance: rows already stored with any fallback wording (any status) and stored webinar run plans are cleaned; the webinar fallback
never writes the note again; the CRM line is plain words; every member GET returns 0 hits. CONTROLLED: TestClient, no network, no AI."""
import json
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests._routes import all_routes

PW = "c04-test-password-1"
BAD = re.compile(r"AI unavailable|Template fallback|Template \(|GHL agency or sub-account admin", re.I)
LIVE_Q10 = ("I put together Offer builder. the copy built from your profile (AI unavailable). The AI couldn't write this one just now, "
            "so it was assembled from the template material with your busine")
SKIP_PREFIX = ("/s/", "/api/auth/", "/api/signup", "/api/join", "/preview", "/docs", "/redoc", "/openapi.json", "/api/live/export", "/api/owner/", "/mcp")


@pytest.fixture(scope="module")
def member():
    from operator_ai import buyer, db, tenancy, outbound_filter
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear(); code = buyer.new_invite("c04", 7, "test")
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": "QA TEST C04 Gym", "display": "QA TEST", "username": "qa-c04",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    tid = r.json()["tenant"]["id"]
    with tenancy.use(tid):
        now = time.time()
        db.x("INSERT INTO queue(run_id, agent, kind, channel, recipient, subject, body, meta, status, created, decided, decided_by) "
             "VALUES(NULL,'mbang','offer','email','QA TEST lead','Offer',?, '{}','rejected',?,?, 'qa-c04')", (LIVE_Q10, now, now))
        pack = {"pack": {"close_sequence": [{"when": "+24h", "body": "Questions about whether this fits? Reply here."}], "notes": "Template (AI unavailable)."},
                "crm_note": "CRM hand-off needs GHL agency or sub-account admin login", "ai": False}
        db.x("INSERT INTO runs(agent, title, status, input, trace, output, llm, started, finished, subject) VALUES('webinar_ops','Webinar ops','done','{}','{}',?, '[]', ?, ?, '')",
             (json.dumps(pack), now, now))
        out = outbound_filter.clean_existing()
        assert out["queue"] >= 1 and out.get("runs", 0) >= 1, out
    return {"app": app, "c": c, "tid": tid}


def _fill(path, tid):
    def rep(m):
        name = m.group(1).split(":")[0].lower()
        if name in ("tid", "tenant"): return tid
        if name in ("path", "page", "name", "f", "file", "fname", "slug"): return "x"
        return "1"
    return re.sub(r"\{([^}]+)\}", rep, path)


def test_C04_every_member_get_has_no_fallback_text(member):
    c = member["c"]; bad = []
    paths = sorted({r.path for r in all_routes(member["app"]) if "GET" in (getattr(r, "methods", None) or ())
                    and r.path.startswith("/api/") and not r.path.startswith(SKIP_PREFIX)})
    for p in paths:
        try: r = c.get(_fill(p, member["tid"]), follow_redirects=False)
        except Exception: continue
        m = BAD.search(r.text or "")
        if m: bad.append((p, m.group(0)))
    assert not bad, bad


def test_C04_queue_row_cleaned_any_status(member):
    from operator_ai import db, tenancy, outbound_filter
    with tenancy.use(member["tid"]):
        rows = db.q("SELECT body, status FROM queue WHERE body LIKE '%unavailable%' OR body LIKE '%template material%'")
        assert not rows, rows
        assert outbound_filter.clean_existing()["queue"] == 0   # idempotent


def test_C04_webinar_fallback_source_never_writes_the_note():
    src = Path("operator_ai/agents/webinar_ops.py").read_text(encoding="utf-8")
    assert "Template (AI unavailable)" not in src
    assert "connections.needs('ghl')" not in src


def test_C04_backstop_strips_note_for_members():
    from operator_ai import member_surface as ms
    s = json.dumps(ms.clean({"notes": "Template (AI unavailable).", "crm_note": "CRM hand-off needs GHL agency or sub-account admin login"}))
    assert not BAD.search(s), s
