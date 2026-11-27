"""The live-proof script refuses while any switch is off; when every gate is open (against the doubles) it stops at the approval queue.
The box-only admin and provisioning scripts: switches need Junior's recorded yes, passwords are never printed."""
import os, stat, sys, uuid, importlib.util, pytest
from pathlib import Path
from operator_ai import tenancy, settings, db
from tests.fakes import Wire
from tests.test_chain_e2e import setup_tenant

def _load(name):
    p = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    s = importlib.util.spec_from_file_location(f"_s_{name}", p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
LP, ADM, MK = _load("live_proof"), _load("tenant_admin"), _load("tenant_create")
@pytest.fixture
def wire():
    w = Wire().install(); yield w; Wire.uninstall()

def test_refuses_while_switches_off_and_makes_no_call(wire, capsys):
    T = setup_tenant(wire, live=False)
    rc = LP.main(["--tenant", T["id"], "--ad-account", f"act_{T['id']}", "--leadgen-id", "123", "--attendee", T["email"], "--confirm", LP.CONFIRM])
    out = capsys.readouterr().out
    assert rc == 3 and "REFUSED" in out and "live_meta_enabled is OFF" in out and "live_calendar_enabled is OFF" in out
    assert wire.meta.requests == [] and wire.google.requests == [] and T["token"] not in out

@pytest.mark.parametrize("bad", ["confirm", "attendee", "attendee2", "leadgen", "account"])
def test_refuses_each_missing_condition(wire, bad, capsys):
    T = setup_tenant(wire, live=True)
    args = {"--tenant": T["id"], "--ad-account": f"act_{T['id']}", "--leadgen-id": "123", "--attendee": T["email"], "--confirm": LP.CONFIRM}
    args.update({"confirm": {"--confirm": "yes"}, "attendee": {"--attendee": "jmtrades1990@gmail.com"}, "attendee2": {"--attendee": "J.M.Trades1990+x@googlemail.com"},
                 "leadgen": {"--leadgen-id": ""}, "account": {"--ad-account": "act_999"}}[bad])
    assert LP.main([x for kv in args.items() for x in kv]) == 3 and "REFUSED" in capsys.readouterr().out
    assert wire.meta.requests == [] and wire.google.requests == []

def test_unknown_or_suspended_tenant_refused(wire, capsys):
    assert LP.main(["--tenant", "nobody-here"]) == 3
    T = setup_tenant(wire); tenancy.suspend(T["id"]); assert LP.main(["--tenant", T["id"]]) == 3

def test_gates_open_stops_at_the_approval_queue(wire):
    T = setup_tenant(wire, live=True)
    lid = "424242"; wire.meta.tokens[T["token"]]["leads"][lid] = {**wire.meta.tokens[T["token"]]["leads"][T["leadgen"]], "id": lid}
    out = LP.run(T["id"], f"act_{T['id']}", lid, T["email"])
    assert "approval queue" in out["stopped"] and "Nothing was sent" in out["stopped"]
    assert not wire.google.accounts[T["rt"]]["events"] and not [r for r in wire.meta.requests if r["method"] == "POST"]
    with tenancy.use(T["id"]):
        q = db.q("SELECT status FROM queue WHERE kind='calendar-invite'", one=True); assert q["status"] == "pending"
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='approved'", one=True)["n"] == 0

def test_admin_switch_needs_juniors_yes_and_is_audited(wire, capsys):
    T = setup_tenant(wire, live=False)
    assert ADM.main(["switch", T["id"], "meta", "on"]) == 2
    with tenancy.use(T["id"]): assert settings.get("live_meta_enabled") is False
    assert ADM.main(["switch", T["id"], "meta", "on", "--juniors-yes", "voice note 2026-10-30 10:02 UK"]) == 0
    with tenancy.use(T["id"]):
        assert settings.get("live_meta_enabled") is True
        assert db.q("SELECT detail FROM audit WHERE action='live_switch_on'", one=True)["detail"].count("voice note")
    assert ADM.main(["switch", T["id"], "meta", "off"]) == 0                                     # off never needs anything
    with tenancy.use(T["id"]): assert settings.get("live_meta_enabled") is False
    assert ADM.main(["allow", T["id"], "act_123"]) == 2 and ADM.main(["allow", T["id"], "not-an-id", "--juniors-yes", "x" * 10]) == 2
    assert ADM.main(["allow", T["id"], "act_123", "--juniors-yes", "voice note 2026-10-30"]) == 0
    assert ADM.main(["status", T["id"]]) == 0
    out = capsys.readouterr().out; assert T["token"] not in out and T["rt"] not in out and T["secret"] not in out

@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes: a file cannot be made owner-only (0o600) with chmod on Windows (stat reports 0o666)")
def test_tenant_create_writes_password_file_never_prints_it(capsys):
    tid = f"c{uuid.uuid4().hex[:8]}"
    assert MK.main([tid, "Fictional Client Ltd"]) == 0
    f = tenancy.tenant_dir(tid) / "owner_password.txt"; pw = f.read_text().strip()
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600 and pw not in capsys.readouterr().out
    with tenancy.use(tid):
        assert settings.get("live_meta_enabled") is False and settings.get("live_calendar_enabled") is False
    assert MK.main([f"c{uuid.uuid4().hex[:8]}", "Reseller", "--kb-scope", "course"]) == 2        # course KB: not for resale
