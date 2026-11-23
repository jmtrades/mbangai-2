"""CLAUDE_MASTER_ALL_e2faa77a Step 0 JI-BATCH: the gaps left in the Junior-items batch.
- JI-04: the scheduled worker refreshes Suggested leads (expired ones purged, newly do-not-contact ones moved out), 0 credits, no sends.
- JI-05: the owner's Autopilot rule values are read where the brain has the code path (spike, scaling step, pause standing, budget
  read-back tolerance); an edit changes the decision.
- JI-06: the analytics clean-up (24 h hashes, 13-month aggregates) runs on the schedule, not only when the card is opened.
- JI-07: the video-link consent is a tick-box on Settings, stored with time and wording.
- JI-09: CONNECT_SETUP lists the Meta callback and the data-deletion URL.
- JI-10: the owner readiness list carries the platform mail item."""
import json
import time
import uuid
from pathlib import Path

import pytest

from operator_ai import db, judgement, lead_search, operator_brain as B, tenancy

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def ws():
    with db.use(db.DB): db.init()
    t = f"jig{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "JI gaps Co (TEST DELETE ME)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        yield t


def _lead(url, created):
    a = {"prospect": {"url": url, "handle": url.rsplit("/", 1)[-1], "platform": "instagram", "source_url": url, "found_at": created}}
    return db.x("INSERT INTO leads(name, status, answers, created) VALUES(?,?,?,?)", ("Coach", "suggested", json.dumps(a), created))


def test_ji04_scheduled_refresh(ws, monkeypatch):
    from operator_ai import credits, erasure, ops_worker
    from operator_ai.live import net
    now = time.time()
    old = _lead("https://instagram.com/oldcoach", now - 100 * 86400)
    gone = _lead("https://instagram.com/stopcoach", now - 86400)
    keep = _lead("https://instagram.com/keepcoach", now - 86400)
    erasure.suppress_profile("https://instagram.com/stopcoach", "test: asked to stop")
    bal = credits.balance()["balance"]
    monkeypatch.setattr(net, "request", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network in a refresh")), raising=False)
    out = ops_worker.tick_here(now)
    assert out["suggested_leads_refreshed"] == {"purged": 1, "do_not_contact": 1, "kept": 1}, out
    st = {r["id"]: r["status"] for r in db.q("SELECT id, status FROM leads")}
    assert old not in st and st[gone] == "do_not_contact" and st[keep] == "suggested"
    assert credits.balance()["balance"] == bal                                   # 0 credits
    assert not db.q("SELECT 1 FROM queue WHERE COALESCE(json_extract(meta,'$.lead_search'),0)=1")   # nothing queued to send


def test_ji04_refresh_fails_closed_when_the_check_errors(ws, monkeypatch):
    from operator_ai import erasure
    lid = _lead("https://instagram.com/unknowncoach", time.time() - 86400)
    monkeypatch.setattr(erasure, "is_profile_erased", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down")))
    r = lead_search.refresh_suggested()
    assert r["do_not_contact"] == 0 and r["unchecked"] == 1
    assert db.q("SELECT status FROM leads WHERE id=?", (lid,), one=True)["status"] == "suggested"   # never moved to Leads


@pytest.fixture
def reset_rules():
    judgement.reset_all("test"); yield; judgement.reset_all("test")


def test_ji05_all_rules_read(reset_rules):
    """Rules with a code path today are read live; editing them changes the decision."""
    assert B.scale_step() == 20
    judgement.set_value("ap.j.max_step_default", {"pct": 10}, "test")
    assert B.scale_step() == 10
    assert B.pause_standing_on() is True
    judgement.set_value("ap.j.pause_standing", {"on": False}, "test")
    assert B.pause_standing_on() is False
    # read-back tolerance: within the owner's % of the target counts; an unchanged budget never does
    assert B._confirmed("set_budget", {"budget": 120}, {"budget": 119.5}, before=100) is True
    assert B._confirmed("set_budget", {"budget": 120}, {"budget": 100}, before=100) is False
    judgement.set_value("ap.j.budget_readback_tolerance", {"pct": 5}, "test")
    assert B._confirmed("set_budget", {"budget": 120}, {"budget": 110}, before=100) is False
    judgement.set_value("ap.j.budget_readback_tolerance", {"pct": 20}, "test")
    assert B._confirmed("set_budget", {"budget": 120}, {"budget": 110}, before=100) is True
    src = (ROOT / "operator_ai" / "operator_brain.py").read_text(encoding="utf-8")
    for rid in ("ap.j.spike", "ap.j.max_step_default", "ap.j.pause_standing", "ap.j.budget_readback_tolerance"):
        assert f'judgement.value("{rid}"' in src, rid


def test_ji05_pause_standing_off_means_a_tap(reset_rules, monkeypatch):
    judgement.set_value("ap.j.pause_standing", {"on": False}, "test")
    monkeypatch.setattr(B, "_standing", lambda j: True)
    assert B._no_tap("pause", type("C", (), {"mode": "practice"})(), {"domain": "ads"}) is False
    judgement.set_value("ap.j.pause_standing", {"on": True}, "test")
    assert B._no_tap("pause", type("C", (), {"mode": "practice"})(), {"domain": "ads"}) is True


def test_ji06_cleanup_scheduled(monkeypatch):
    from operator_ai import analytics, ops_worker
    monkeypatch.setenv("OPERATOR_ANALYTICS", "self")
    now = time.time()
    with db.use(db.DB):
        analytics.init()
        old = time.strftime("%Y-%m-%d", time.gmtime(now - 3 * 86400))
        db.x("INSERT OR IGNORE INTO page_view_uniques(day,path,h) VALUES(?,?,?)", (old, "/", "x" * 32))
    monkeypatch.setattr("operator_ai.agent_schedules._contexts", lambda: [])
    res = ops_worker.tick(now)
    assert "_analytics_pruned" in res
    with db.use(db.DB):
        assert not db.q("SELECT 1 FROM page_view_uniques WHERE day=?", (old,))


def test_ji07_tickbox_consent():
    from tests.test_v2 import client
    from operator_ai import settings, video_links
    c = client("owner")
    with db.use(db.DB): settings.put(video_links.CONSENT_KEY, None, "test")
    r = c.get("/api/video-links/consent").json()
    assert r["given"] is False and r["text"] == video_links.CONSENT_TEXT
    assert c.post("/api/video-links/consent", json={"agree": False}).status_code == 422
    r = c.post("/api/video-links/consent", json={"agree": True}).json()
    assert r["given"] is True and r["text"] == video_links.CONSENT_TEXT and r["at"]
    ui = (ROOT / "web" / "src" / "components" / "VideoLinkConsent.tsx").read_text(encoding="utf-8")
    assert 'type="checkbox"' in ui and "/api/video-links/consent" in ui
    assert "VideoLinkConsent" in (ROOT / "web" / "src" / "views" / "Settings.tsx").read_text(encoding="utf-8")


def test_ji09_doc_check():
    from operator_ai import api_meta
    doc = (ROOT / "docs" / "CONNECT_SETUP.md").read_text(encoding="utf-8")
    assert "/api/assistant/meta/oauth/callback" in doc and api_meta.CALLBACK.endswith("/api/assistant/meta/oauth/callback")
    assert "https://mbangai.com/meta/data-deletion" in doc


def test_ji10_owner_mail_readiness():
    from operator_ai import launch_readiness
    src = (ROOT / "operator_ai" / "launch_readiness.py").read_text(encoding="utf-8")
    assert '"platform_mail_domain"' in src and "platform_mail_domain()" in src
