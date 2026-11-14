"""Launch v2 CP-03 (AU-01/11/13/17/18/20): standing approval from the autonomy setup runs gated ops automatically in PRACTICE
only; live accounts still wait for the tap; the kill switch stops automatic action; caps and channels bound it; per tenant."""
import pytest
from operator_ai import tenancy, exec_hub as hub, autonomy
from tests.exec_fakes import net, tenant, OWNER, COACH  # noqa: F401

@pytest.fixture(autouse=True)
def _no_wait(monkeypatch): monkeypatch.setattr(autonomy, "COOLDOWN_S", 0)   # the 24 h wait has its own tests (test_launch_final_security.py)


MAIL = {"to": ["test-contact@example.com"], "subject": "TEST — DELETE ME", "body": "Sandbox only."}
SG = {"from_email": "hello@acme.example", "from_name": "Acme", "postal_address": "1 High St, Leeds LS1 1AA", "provider": "sendgrid", "sendgrid_api_key": "SG.secret"}


def test_default_still_waits_for_the_tap(net):
    with tenancy.use(tenant()):
        assert hub.propose("email_send", "send", MAIL, OWNER)["status"] == "awaiting"


def test_standing_runs_in_practice_without_a_tap(net):
    with tenancy.use(tenant()):
        autonomy.save({"standing": True, "channels": ["email_send"], "ad_cap_month": 0, "credits_cap": 100}, OWNER, verified=True)
        a = hub.propose("email_send", "send", MAIL, OWNER)
        assert a["status"] == "done" and a["mode"] == "practice"
    assert net.calls == []   # practice: nothing left the box


def test_unticked_channel_still_waits(net):
    with tenancy.use(tenant()):
        autonomy.save({"standing": True, "channels": ["calendar"]}, OWNER, verified=True)
        assert hub.propose("email_send", "send", MAIL, OWNER)["status"] == "awaiting"


def test_live_account_never_auto_runs(net):
    with tenancy.use(tenant("email_send", SG, live=True)):
        autonomy.save({"standing": True, "channels": ["email_send"]}, OWNER, verified=True)
        assert hub.propose("email_send", "send", MAIL, OWNER)["status"] == "awaiting"
    assert net.calls == []


def test_kill_switch_stops_then_owner_resumes(net):
    with tenancy.use(tenant()):
        autonomy.save({"standing": True, "channels": ["email_send"]}, OWNER, verified=True)
        autonomy.kill(COACH)
        assert hub.propose("email_send", "send", MAIL, OWNER)["status"] == "awaiting"
        with pytest.raises(PermissionError): autonomy.resume(COACH)
        autonomy.resume(OWNER)
        assert hub.propose("email_send", "send", {**MAIL, "subject": "TEST 2 — DELETE ME"}, OWNER)["status"] == "done"


def test_only_owner_sets_it_up_and_tenants_are_isolated(net):
    with pytest.raises(PermissionError):
        with tenancy.use(tenant()): autonomy.save({"standing": True}, COACH, verified=True)
    with tenancy.use(tenant()): autonomy.save({"standing": True, "channels": ["email_send"]}, OWNER, verified=True)
    with tenancy.use(tenant()):
        assert autonomy.get()["standing"] is False and hub.propose("email_send", "send", MAIL, OWNER)["status"] == "awaiting"
