"""'Live (owner)' workspace (operator_ai/live_data.py): real data, owner only, never in the pitch, screenshots, student views or MCP.
Uses FICTIONAL rows written to tmp files (the real files name real people and are never read by tests)."""
import json, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
ROOT = Path(__file__).resolve().parents[1]
HDR = ["Business name", "IG handle", "Why qualified", "Date found", "DM sent (Y/N)", "DM sent at", "Reply (Y/N)", "Reply at", "Call booked (Y/N)", "Call at",
       "Next step", "Source", "Sender", "Accepted/Seen (Y/N)", "Follow-up 1 at", "Follow-up 2 at", "Outcome (positive/neutral/negative/none)",
       "Quality conversation (Y/N)", "Booking link sent (Y/N)", "Showed (Y/N)", "Closed at"]

@pytest.fixture
def live_files(tmp_path, monkeypatch):
    import csv
    rows = [dict(zip(HDR, r)) for r in [
        ["Fictional Coach A (DEMO)", "@fict_coach_a", "", "2026-10-10", "Y", "2026-10-12", "N", "", "N", "", "value touch", "test", "Billy (box browser)", "", "", "", "none", "", "", "", ""],
        ["Fictional Coach B (DEMO)", "@fict_coach_b", "", "2026-10-10", "Y", "2026-10-12", "Y", "2026-10-13 10:00", "N", "", "", "test", "Junior (phone)", "Y", "", "", "", "Y", "", "", ""],
        ["Fictional Coach C (DEMO)", "@fict_coach_c", "", "2026-10-10", "N", "", "N", "", "N", "", "", "test", "", "", "", "", "", "", "", "", ""],
        ["Fictional Coach D (DEMO)", "@fict_coach_d", "", "2026-10-10", "Hey D, a free-text opener in the wrong column", "", "N", "", "N", "", "", "test", "", "", "", "", "", "", "", "", ""]]]
    t = tmp_path / "tracker.csv"
    with open(t, "w", newline="") as f: w = csv.DictWriter(f, HDR); w.writeheader(); w.writerows(rows)
    s = tmp_path / "send_log.csv"; s.write_text("date,time_uk,handle,route,device,text,warning\n2026-10-21,13:22,fict_coach_c,DM,phone,hello,\n")
    d = tmp_path / "dossiers"; d.mkdir(); (d / "fict_coach_a.md").write_text("# A\nScore: 81\n")
    k = tmp_path / "skool.csv"; k.write_text("timestamp,members,visitors_30d,signups_30d,conversion_pct,mrr,engagement_pct,src_direct,src_skool,src_facebook,src_instagram,level,level2_status,notes\n"
                                             "2026-10-21 09:08 BST,27,92,3,3.3,$194,30,51,17,12,11,1,locked,private note about @someone\n")
    for env, p in (("OPERATOR_LIVE_TRACKER", t), ("OPERATOR_LIVE_SEND_LOG", s), ("OPERATOR_LIVE_DOSSIERS", d), ("OPERATOR_LIVE_SKOOL", k), ("OPERATOR_LIVE_PAUSE", tmp_path / "none.flag")):
        monkeypatch.setenv(env, str(p))
    return tmp_path

def _clients():
    from operator_ai.app import app
    from operator_ai import auth, db
    c = TestClient(app); c.__enter__()
    auth.create_user("live-owner-test", "owner", "Owner (live test)", pw="test-only-pw", demo=False)
    real = TestClient(app); real.__enter__()
    assert real.post("/api/auth/login", json={"username": "live-owner-test", "password": "test-only-pw"}).status_code == 200
    return c, real

def test_live_needs_the_real_owner(live_files):
    c, real = _clients()
    for role in ("owner", "coach", "setter", "closer", "student"):          # every DEMO login, including the demo owner used in the pitch
        assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
        assert "live" not in c.get("/api/me").json()["features"]
        for ep in ("summary", "prospects", "diagnostic", "lead-rescue", "setter-audit", "skool"):
            assert c.get(f"/api/live/{ep}").status_code == 403, (role, ep)
    assert "live" in real.get("/api/me").json()["features"]
    assert TestClient(c.app).get("/api/live/summary").status_code == 401

def test_live_reads_real_shapes_and_writes_nothing(live_files):
    from operator_ai import db
    _, real = _clients()
    q0 = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]
    s = real.get("/api/live/summary").json()
    assert s["prospects"] == 4 and s["unclear_rows"] == 1 and s["funnel"]["sent"] == 3 and s["funnel"]["replied"] == 1
    assert s["skool"]["members"] == 27 and "notes" not in s["skool"] and "@someone" not in json.dumps(s)
    assert {x["key"] for x in s["sources"]} == {"lead_tracker", "send_log", "dossiers", "skool_log"}
    assert {x["feature"].split(" (")[0] for x in s["logins"]} >= {"Meta Ads", "GoHighLevel", "Telegram bot", "Slack bot", "Payments and member webhooks",
                                                                 "SMS and phone voice", "Google Drive source sync", "Mailbox", "Hosting"}
    p = real.get("/api/live/prospects").json()["prospects"]
    assert next(x for x in p if x["handle"] == "@fict_coach_a")["score"] == 81
    assert next(x for x in p if x["handle"] == "@fict_coach_c")["stage"] == "sent"         # from the send log
    d = real.get("/api/live/diagnostic").json(); assert d["funnel"]["sent"] == 3 and d["stages"]
    assert any(isinstance(st["benchmark"], dict) or st["benchmark"] in ("no programme benchmark", "no MBang benchmark") for st in d["stages"])
    lr = real.get("/api/live/lead-rescue").json(); assert lr["leads"] and all(l["id"] and "fict_coach" not in l["id"] for l in lr["leads"])
    sa = real.get("/api/live/setter-audit").json(); assert {c["name"] for c in sa["counts"]} >= {"Billy", "Junior"}
    assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == q0                      # nothing queued, nothing sent
    logs = json.dumps([dict(r) for r in db.q("SELECT * FROM audit WHERE action='live_read'")])
    assert "live_read" in logs and not re.search(r"fict_coach|Fictional Coach", logs)      # counts only in the audit log

def test_live_never_reaches_pitch_screens_or_mcp():
    from operator_ai import mcp_server
    assert not any("live" in t["name"] for t in mcp_server.TOOLS)
    assert "live_data" not in (ROOT / "operator_ai" / "mcp_server.py").read_text()
    for f in ("scripts/web_shots.py", "scripts/web_flows.py", "scripts/screens.py", "operator_ai/screens.py"):
        p = ROOT / f
        if p.exists(): assert not re.search(r"#/live\b|/api/live|auth/login", p.read_text()), f      # screenshot tools sign in as DEMO roles only
    for p in list((ROOT / "pitch").glob("*.md")) + list((ROOT / "pitch").glob("*.html")) + [ROOT / "docs" / "PITCH.md"]:
        if p.exists(): assert "/api/live" not in p.read_text() and "lead_tracker" not in p.read_text(), p
    src = (ROOT / "operator_ai" / "live_data.py").read_text()
    assert not re.search(r"open\([^)]*['\"][wa]", src) and ".write_text(" not in src          # the live sources are only ever read
    assert "live_data" not in (ROOT / "operator_ai" / "corpus.py").read_text() + (ROOT / "operator_ai" / "kb_sources.py").read_text()   # never in the KB
