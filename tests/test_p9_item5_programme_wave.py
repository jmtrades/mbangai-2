"""P9 #5: PROGRAMME_DEFAULT_FOR_NEW_MEMBERS defaults off; the owner can turn programme access on for one invite wave from an email list
(dry run first, then apply); members can't call it."""
import time, uuid
import pytest
from fastapi import HTTPException
from operator_ai import tenancy, db, api_usage

PW = "correct-horse-battery-1"


def _member(email):
    t = f"pw{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, f"Wave Co {t} (TEST DELETE ME)", "client", owner_username=email, owner_password=PW)
    tenancy.reg_exec("INSERT OR REPLACE INTO signups VALUES(?,?,?,?,?)", (email, t, "email", "", time.time()), write=True)
    return t


@pytest.fixture(autouse=True)
def _db():
    with db.use(db.DB): db.init()


def test_default_is_off(monkeypatch):
    monkeypatch.delenv("PROGRAMME_DEFAULT_FOR_NEW_MEMBERS", raising=False)
    assert tenancy.programme_default_for_new() is False
    t = _member(f"a{uuid.uuid4().hex[:6]}@example.invalid")
    assert tenancy._effective_programme(tenancy.get(t)) is False
    monkeypatch.setenv("PROGRAMME_DEFAULT_FOR_NEW_MEMBERS", "true")
    assert tenancy.programme_default_for_new() is True


def test_signup_follows_the_setting_when_on():
    src = open("operator_ai/buyer.py", encoding="utf-8").read()
    assert 'via != "community" and tenancy.programme_default_for_new()' in src


def test_wave_dry_run_then_apply():
    e1, e2 = f"w1{uuid.uuid4().hex[:6]}@example.invalid", f"w2{uuid.uuid4().hex[:6]}@example.invalid"
    t1, t2 = _member(e1), _member(e2)
    dry = tenancy.programme_wave([e1, e2.upper(), "nobody@example.invalid"])
    assert dry["dry_run"] and dry["changed"] == 2
    assert {r["action"] for r in dry["rows"]} == {"would turn on", "not found"}
    assert tenancy._effective_programme(tenancy.get(t1)) is False   # dry run changed nothing
    done = tenancy.programme_wave([e1, e2], apply=True, by="test")
    assert done["changed"] == 2 and tenancy._effective_programme(tenancy.get(t1)) and tenancy._effective_programme(tenancy.get(t2))
    again = tenancy.programme_wave([e1], apply=True)
    assert again["changed"] == 0 and again["rows"][0]["action"] == "already on"


def test_members_get_403():
    t = _member(f"m{uuid.uuid4().hex[:6]}@example.invalid")
    with tenancy.use(t):
        with pytest.raises(HTTPException) as e:
            api_usage.programme_wave({"emails": ["x@example.invalid"]}, u={"username": "m", "role": "owner"})
        assert e.value.status_code == 403


def test_script_needs_junior_ok_to_apply(tmp_path, capsys):
    import sys
    sys.path.insert(0, "scripts")
    import programme_wave as pw
    f = tmp_path / "wave.txt"; f.write_text("x@example.invalid\n")
    assert pw.main(["--emails", str(f), "--apply"]) == 2
    assert pw.main(["--emails", str(f)]) == 0 and "DRY RUN" in capsys.readouterr().out
