"""Launch v2 (12 Nov): owner-only switch to mark a member workspace as a programme member (so programme lessons can be tested on a
workspace that joined by email or invite). The mark wins either way; clearing it hands the decision back to the sign-up path."""
from operator_ai import tenancy, member_method
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401
from scripts import tenant_programme


def _prog(tid):
    with tenancy.use(tid): return tenancy.is_programme(), member_method.cites_on(), tenancy.is_neutral()

def test_owner_switch_marks_a_member_workspace_and_clears(app, net, boss):
    c, tid = owner(app)
    assert _prog(tid) == (False, True, True)                                         # joined without a community code: neutral voice, but grounded in the training (live-fixes-4)
    r = boss.post(f"/api/owner/workspaces/{tid}/programme", json={"on": True})
    assert r.status_code == 200 and r.json()["effective"] is True
    assert _prog(tid) == (True, True, False)                                         # programme member: speaks as MBang AI (lessons are applied, never named, for everyone)
    w = next(x for x in boss.get("/api/owner/workspaces").json()["workspaces"] if x["id"] == tid)
    assert w["programme"] is True and w["programme_mark"] is True
    assert boss.post(f"/api/owner/workspaces/{tid}/programme", json={"on": False}).json()["effective"] is False
    assert _prog(tid)[0] is False
    assert boss.post(f"/api/owner/workspaces/{tid}/programme", json={"on": None}).json()["effective"] is False   # back to the sign-up path
    assert tenancy.programme_mark(tid) is None

def test_mark_off_overrides_a_community_signup(app, net, boss):
    c, tid = owner(app)
    tenancy.reg_exec("INSERT OR REPLACE INTO signups(username, tid, via, code_hint, created) VALUES(?,?,?,?,0)", (f"u-{tid}", tid, "community", "x"), write=True)
    tenancy._PROG.discard(tid)
    assert _prog(tid)[0] is True
    tenancy.set_programme(tid, False, by="test"); assert _prog(tid)[0] is False
    tenancy.set_programme(tid, None, by="test"); assert _prog(tid)[0] is True

def test_only_the_owner_can_switch_it(app, net, boss):
    c, tid = owner(app)
    assert c.post(f"/api/owner/workspaces/{tid}/programme", json={"on": True}).status_code in (401, 403)   # a member can't mark itself
    assert tenancy.programme_mark(tid) is None
    assert boss.post("/api/owner/workspaces/nope/programme", json={"on": True}).status_code == 404
    assert boss.post(f"/api/owner/workspaces/{tid}/programme", json={"on": "yes"}).status_code == 400

def test_shell_script(app, net, capsys):
    c, tid = owner(app)
    assert tenant_programme.main([tid, "on"]) == 0 and "programme member now: True" in capsys.readouterr().out
    assert tenant_programme.main(["--list"]) == 0 and tid in capsys.readouterr().out
    assert tenant_programme.main([tid, "clear"]) == 0 and tenancy.programme_mark(tid) is None
    assert tenant_programme.main(["nope", "on"]) == 1
