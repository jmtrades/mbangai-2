"""Scale: startup skips client workspaces whose schema was built by the same code (5,000 workspaces blocked startup for minutes)."""
import uuid
from fastapi.testclient import TestClient
from operator_ai import schema, tenancy, db
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, PW  # noqa: F401

def test_stamped_workspaces_are_skipped_and_new_code_reinits(app, monkeypatch):
    from operator_ai import buyer; buyer._RL.clear(); k = uuid.uuid4().hex[:6]
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": f"Stamp Co {k}", "display": "B", "username": f"stamp-{k}", "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    tid = r.json()["tenant"]["id"]
    first = schema.init_clients()
    assert tid in first or schema._stamped(tenancy.db_path(tenancy.get(tid)))
    assert tid not in schema.init_clients()                 # stamped: skipped
    assert tid in schema.init_clients(force=True)            # force still runs
    monkeypatch.setattr(schema, "_STAMP", "changed-code")    # schema code changed: re-init once, then skipped again
    assert tid in schema.init_clients()
    assert tid not in schema.init_clients()
    with tenancy.use(tid): assert db.q("SELECT name FROM sqlite_master WHERE name='threads'")
