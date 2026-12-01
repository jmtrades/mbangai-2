"""S15 [ENABLER] (sandbox wiring run, 1 Dec 2026): scripts/sandbox_check.py, run here against the recorded stand-in.

The script is for Junior's tester against the real sandbox (never CI). These tests prove its two safety properties without any
network: it refuses a location that is not the allowlisted sandbox before doing anything else, and it never approves a card that
reaches a person."""
import importlib.util
from pathlib import Path
import pytest
from operator_ai import db, exec_hub as hub
from tests import sbx_kit as K
from tests.standins import ghl as SG

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("sandbox_check", ROOT / "scripts" / "sandbox_check.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


@pytest.fixture
def env(monkeypatch, standins, tmp_path):
    K.sandbox_env(monkeypatch); o = K.real_owner()
    monkeypatch.setattr(hub, "SYNC", True)
    tok = tmp_path / "token.txt"; tok.write_text(SG.TOKEN + "\n", encoding="utf-8")
    yield {"s": standins, "o": o, "tok": str(tok), "out": []}


def _check(env, **over):
    SC = _script()
    e = {"OPERATOR_TEST_GHL_LOCATION_ID": K.SANDBOX_LOC, "OPERATOR_TEST_GHL_TOKEN_FILE": env["tok"], **over}
    return SC, SC.Check(env["o"], env=e, out=env["out"].append, sleep=lambda s: None)


def test_sandbox_check_refuses_wrong_location(env, monkeypatch):
    g = env["s"].ghl
    # 1) the production location: hard abort before ANY request
    SC, chk = _check(env, OPERATOR_TEST_GHL_LOCATION_ID=K.ALDERSTONE)
    assert chk.run() == 3 and g.requests == [] and any("PRODUCTION" in line for line in env["out"])
    # 2) no location / no token file: abort before any request
    SC, chk = _check(env, OPERATOR_TEST_GHL_LOCATION_ID=""); assert chk.run() == 2 and g.requests == []
    SC, chk = _check(env, OPERATOR_TEST_GHL_TOKEN_FILE="/nonexistent/token.txt"); assert chk.run() == 2 and g.requests == []
    # 3) the API answers with a DIFFERENT location id than the allowlisted one: abort after that single read, nothing else happens
    g.fail("GET", "/locations/", 200, {"location": {"id": "someOtherLoc0001", "name": "Not the sandbox"}})
    SC, chk = _check(env); assert chk.run() == 2
    assert [(r["method"], r["path"]) for r in g.requests] == [("GET", f"/locations/{K.SANDBOX_LOC}")]
    assert [r for r in g.requests if r["method"] != "GET"] == [] and chk.decisions == {"approved": [], "rejected": []}
    # the token never reaches the output
    assert SG.TOKEN not in "\n".join(env["out"])
    assert env["s"].violations == []


def test_sandbox_check_never_approves_sends(env):
    g = env["s"].ghl
    K.connect_ghl(calendar_id=SG.CAL)      # the same card values the script saves, so its save changes nothing and the seeded cards stay bound
    with db.use(db.DB):      # cards that reach a person are already waiting: an SMS, a workflow enrolment and a NOTIFYING booking
        slot = [s for day in g.free_slot_starts().values() for s in day][-1]
        seeded = [hub.propose("ghl_full", "message", {"contact_id": g.jane, "type": "SMS", "message": "MBANG-TEST: must never be sent"}, K.OWNER),
                  hub.propose("ghl_full", "enroll", {"contact_ids": [g.jane], "workflow_id": SG.WF}, K.OWNER),
                  hub.propose("ghl_full", "book", {"calendar_id": SG.CAL, "contact_id": g.jane, "start": slot, "title": "MBANG-TEST notifying", "notify": True}, K.OWNER)]
        assert all(a["status"] == "awaiting" for a in seeded), seeded
    SC, chk = _check(env, OPERATOR_TEST_GHL_CALENDAR_ID=SG.CAL)
    code = chk.run()
    out = "\n".join(env["out"])
    rows = {s: r for s, r, _ in chk.rows}
    assert code == 0, out
    assert rows["location"] == "PASS" and rows["gads"] == "SKIPPED"
    assert all(rows[s] == "PASS" for s in ("guard", "label", "book", "chat", "followups", "fields", "note")), out
    # the person-reaching cards were rejected, and nothing of theirs ever went out
    with db.use(db.DB):
        st = {a["id"]: db.q("SELECT status FROM ex_actions WHERE id=?", (a["id"],), one=True)["status"] for a in seeded}
    assert set(st.values()) == {"rejected"}, st
    assert g.sent("POST", "/conversations/messages") == [] and g.enrolments == []
    assert all(c["class"] == "internal" for c in chk.decisions["approved"]) and chk.decisions["approved"]          # only internal CRM cards / non-notifying bookings
    assert any(c["class"] == "person" for c in chk.decisions["rejected"])
    booked = g.bodies("POST", "/calendars/events/appointments")
    assert booked and all(b["toNotify"] is False for b in booked)                                                  # every booking it made notified nobody
    # R7: every record it created is labelled and uses a test address with no phone; nothing was deleted
    made = [c for c in g.contacts.values() if (c.get("email") or "").startswith(f"test+{chk.n}@")]
    assert made and all("mbang-test" in c["tags"] and c["email"].endswith("@example.invalid") and not c.get("phone") for c in made)
    assert [r for r in g.requests if r["method"] == "DELETE"] == []
    assert all(n.startswith("mbang_test_") for n in [f["name"] for f in g.fields.values()])
    assert SG.TOKEN not in out and "PASS" in out
    assert env["s"].violations == []
