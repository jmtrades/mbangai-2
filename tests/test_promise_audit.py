"""P9 #12: every live-listed landing item resolves to a member route that returns 2xx for a fresh member (or is marked R); member
practice routes are scoped to the member (no owner data, no other member's documents)."""
import importlib.util, uuid
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("promise_audit", ROOT / "scripts" / "promise_audit.py")
PA = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(PA)


def test_every_live_landing_item_works_for_a_fresh_member():
    rows = PA.audit()
    bad = [(r["item"], r.get("route"), r["status"]) for r in rows if not r["ok"]]
    assert not bad, bad
    live = [r for r in rows if r["status"] != "rolling out"]
    assert len(live) >= 90
    assert any(r["item"] == "Objection and script practice" and r["ok"] for r in rows)
    assert any(r["item"] == "Check-ins" and r["ok"] for r in rows)
    assert any(r["item"] == "Weekly scorecard" and r["ok"] for r in rows)


def test_a_new_landing_item_without_a_route_fails():
    text = 'const RUNS: { g: string; items: Item[] }[] = [\n  { g: "New", items: ["A feature nobody built", ["Later", "R"]] },\n];'
    rows = PA.audit(client=_NoCalls(), text=text)
    assert [r["status"] for r in rows if r["item"] == "A feature nobody built"] == ["NO ROUTE MAPPED"]
    assert [r["status"] for r in rows if r["item"] == "Later"] == ["rolling out"]


def test_parser_reads_the_real_landing_page():
    items = PA.landing_items()
    assert ("Accountability", "Check-ins", False) in items
    assert any(i == "Runs code for you" and ro for _, i, ro in items)   # launch-push: Coming soon
    assert not any(i == "Cited lessons on every answer" for _, i, ro in items)   # members aren't told which lesson advice came from
    assert any(i == "Answers grounded in the programme's method" and ro for _, i, ro in items)


class _NoCalls:
    def get(self, p): raise AssertionError("no route should be called for an unmapped item")
    def post(self, *a, **k): raise AssertionError


@pytest.fixture
def two_members():
    from operator_ai import tenancy, db, schema, member_practice as MP
    with db.use(db.DB): db.init()
    t = f"mp{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, f"Practice Co {t} (TEST DELETE ME)", "client", owner_username=f"a.{t}@example.invalid", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        schema.init_bound()
        yield MP, {"username": f"a.{t}@example.invalid", "role": "owner"}, {"username": f"b.{t}@example.invalid", "role": "setter"}


def test_roast_and_drills_are_per_member(two_members):
    MP, a, b = two_members
    doc = "We help coaches grow. Book a call today and we will show you everything we do for our clients and our team."
    r = MP.roast({"text": doc, "title": "My sales page"}, u=a)
    assert r["title"] == "My sales page" and r["score"] >= 0
    assert [h["title"] for h in MP.roast_docs(u=a)["history"]] == ["My sales page"]
    assert MP.roast_docs(u=b)["history"] == []
    da, db_ = MP.drills(u=a), MP.drills(u=b)
    assert da["member"] == a["username"] and db_["member"] == b["username"]
    assert not ({c["id"] for c in da["due"]} & {c["id"] for c in db_["due"]})


def test_member_rehearsal_is_text_only_and_owner_beyond_stays_hidden(two_members):
    from fastapi import HTTPException
    from operator_ai import auth, app as A
    MP, a, _ = two_members
    with pytest.raises(HTTPException): MP.rehearsal({"audio_b64": "AAAA"}, u=a)   # no paid transcription from the member route
    assert "beyond" in auth.TENANT_HIDE and "practice" not in auth.TENANT_HIDE
    assert A.client_path_ok("/api/practice/drills") and A.client_path_ok("/api/journey") and not A.client_path_ok("/api/beyond/drills")


def test_member_practice_never_reads_owner_live_data():
    src = (ROOT / "operator_ai" / "member_practice.py").read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]
    assert "live_data" not in code and "live_ops" not in code and "/workspace" not in code and "opener_lab" not in code
