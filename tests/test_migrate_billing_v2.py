"""Billing v2 B14: scripts/migrate_billing_v2.py. The dry run changes nothing, apply preserves balances exactly and is idempotent,
legacy holds keep working, the lazy conversion in credits._wallet gives the same result, and rollback from the copies works.
DEMO client workspaces only; no network, no Stripe."""
import importlib.util, json, pathlib, sqlite3, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L

PW = "correct-horse-battery-1"
ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("migrate_billing_v2", ROOT / "scripts" / "migrate_billing_v2.py")
MB = importlib.util.module_from_spec(spec); spec.loader.exec_module(MB)


@pytest.fixture
def v1_ws(monkeypatch):
    """A client workspace whose wallet was built and used under billing v1 (allowance spent, a top-up, an open hold)."""
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")
    with db.use(db.DB): db.init()
    t = f"mg{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Migrate Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert not credits._v2() and credits._charged()
        credits.set_plan("starter"); credits.grant(250, "owner", "test top-up"); credits.debit("tokens", 20000)
        hid = credits.reserve("tokens", 10000)
        w = dict(db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True))
    monkeypatch.delenv("OPERATOR_BILLING_V2")
    return {"tid": t, "hold": hid, "before": w}


def _row(r, tid): return next(x for x in r["tenants"] if x["tenant"] == tid)


def _tables(tid):
    p = tenancy.db_path(tenancy.get(tid)); c = sqlite3.connect(str(p))
    try: return {x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}, \
        c.execute("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1").fetchone()
    finally: c.close()


def test_dry_run_changes_nothing(v1_ws, tmp_path):
    tabs0, w0 = _tables(v1_ws["tid"])
    r = MB.run(apply=False, out=tmp_path / "m", backup=lambda out: pytest.fail("no backup on a dry run"), log=lambda *a: None)
    p = _row(r, v1_ws["tid"])["plan"]
    assert p["allowance"] == v1_ws["before"]["allowance_left"] and p["topup"] == v1_ws["before"]["topup_left"] and len(p["legacy_holds"]) == 1
    tabs1, w1 = _tables(v1_ws["tid"])
    assert tabs1 == tabs0 and "credit_lots" not in tabs1 and tuple(w1) == tuple(w0)


def test_apply_preserves_balances_and_is_idempotent(v1_ws, tmp_path):
    calls = []
    r = MB.run(apply=True, out=tmp_path / "m", backup=lambda out: calls.append(out) or "backup.tgz", log=lambda *a: None)
    row = _row(r, v1_ws["tid"])
    assert calls and r["backup"] == "backup.tgz" and (tmp_path / "m" / "tenant_dbs" / f"{v1_ws['tid']}.db").is_file()
    assert row["ok"] and row["balance_preserved"] and row["verify"]["ok"]
    with tenancy.use(v1_ws["tid"]):
        w = credits._wallet()
        assert abs(w["allowance_left"] - v1_ws["before"]["allowance_left"]) < 1e-6 and abs(w["topup_left"] - v1_ws["before"]["topup_left"]) < 1e-6
        assert w["price_book_version"] and L.verify_ledger()["ok"]
        n = db.q("SELECT COUNT(*) n FROM credit_ledger WHERE kind IN ('migrate','migrate_lot')", one=True)["n"]
    r2 = MB.run(apply=True, out=tmp_path / "m2", backup=lambda out: pytest.fail("nothing to back up"), log=lambda *a: None)
    assert _row(r2, v1_ws["tid"])["skip"] == "already migrated"
    with tenancy.use(v1_ws["tid"]):
        assert db.q("SELECT COUNT(*) n FROM credit_ledger WHERE kind IN ('migrate','migrate_lot')", one=True)["n"] == n


def test_legacy_hold_release_gives_its_credits_back(v1_ws, tmp_path):
    MB.run(apply=True, out=tmp_path / "m", backup=lambda out: "b", log=lambda *a: None)
    with tenancy.use(v1_ws["tid"]):
        before = credits._wallet(); h = db.q("SELECT * FROM credit_holds WHERE id=?", (v1_ws["hold"],), one=True)
        back = credits.release(v1_ws["hold"], "test")
        after = credits._wallet()
        assert back == h["amount"] > 0
        assert abs((after["allowance_left"] + after["topup_left"]) - (before["allowance_left"] + before["topup_left"]) - back) < 1e-6
        assert L.verify_ledger()["ok"]


def test_lazy_conversion_matches_the_script(v1_ws):
    with tenancy.use(v1_ws["tid"]):
        w = credits._wallet()                       # first v2 read converts the wallet
        assert abs(w["allowance_left"] - v1_ws["before"]["allowance_left"]) < 1e-6 and abs(w["topup_left"] - v1_ws["before"]["topup_left"]) < 1e-6
        assert db.q("SELECT 1 FROM credit_ledger WHERE kind='migrate'", one=True) and L.verify_ledger()["ok"]
        credits._wallet()
        assert db.q("SELECT COUNT(*) n FROM credit_ledger WHERE kind='migrate'", one=True)["n"] == 1


def test_rollback_from_the_copies(v1_ws, tmp_path):
    MB.run(apply=True, out=tmp_path / "m", backup=lambda out: "b", log=lambda *a: None)
    assert "credit_lots" in _tables(v1_ws["tid"])[0]
    assert MB.rollback(tmp_path / "m", log=lambda *a: None) == [v1_ws["tid"]]
    tabs, w = _tables(v1_ws["tid"])
    assert "credit_lots" not in tabs and abs(w[0] - v1_ws["before"]["allowance_left"]) < 1e-6 and abs(w[1] - v1_ws["before"]["topup_left"]) < 1e-6


def test_report_is_written(v1_ws, tmp_path):
    MB.run(apply=False, out=tmp_path / "m", log=lambda *a: None)
    rep = json.loads((tmp_path / "m" / "report_dry_run.json").read_text())
    assert rep["mode"] == "dry-run" and any(x["tenant"] == v1_ws["tid"] for x in rep["tenants"])


def test_video_4k_needs_the_flag_and_the_plan(v1_ws, monkeypatch):
    from operator_ai import creatives as C, price_book
    with tenancy.use(v1_ws["tid"]):
        assert C.pick_video_profile("4k") == "1080p"                    # starter plan: no video_4k feature
        credits.set_plan("growth"); assert C.pick_video_profile("4k") == "4k" and C.pick_video_profile(None) == "1080p"
        monkeypatch.setattr(price_book, "flag", lambda n: False if n == "video_4k_enabled" else True)
        assert C.pick_video_profile("4k") == "1080p"
