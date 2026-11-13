"""scripts/ai_why.py reports a member workspace's programme status the way the coach decides it: the owner's mark first."""
from operator_ai import tenancy, member_method
from scripts import ai_why
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

def test_report_follows_the_owner_mark(app, net, capsys):
    c, tid = owner(app)
    tenancy.set_programme(tid, True, by="test")
    with tenancy.use(tid): assert tenancy.is_programme() and member_method.cites_on()   # what the coach reads
    ai_why.main(["--runs", "0"]); out = capsys.readouterr().out
    block = out.split(f"== tenant {tid}")[1].split("\n== ")[0]
    assert "owner mark: on -> programme member: True" in block and "never cited" not in block
    tenancy.set_programme(tid, None, by="test")
    ai_why.main(["--runs", "0"]); block = capsys.readouterr().out.split(f"== tenant {tid}")[1].split("\n== ")[0]
    assert "owner mark: none -> programme member: False" in block
