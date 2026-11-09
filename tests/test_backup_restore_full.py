"""Section 17 (Package 43): full-store + application-state backup, isolated restore rehearsal, refusal while the app holds the
data dir, and no replay of ambiguous external actions after a restore. Offline: temp data dirs, a FIXTURE knowledge store with
content-addressed blobs, a FIXTURE mirror; no provider, no network, never the real data dir or the real store."""
import hashlib, json, os, sqlite3, subprocess, sys, tarfile, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import state_backup as sb  # noqa: E402


def _h(b): return hashlib.sha256(b).hexdigest()


def _fixture_store(root: Path, n=3):
    """A tiny knowledge store: ledger entries pointing at blobs/<aa>/<sha256>, STATE.json, a view dir and a mirror pack log."""
    (root / "ledger").mkdir(parents=True); (root / "views" / f"c000000{n}").mkdir(parents=True)
    (root / "STATE.json").write_text(json.dumps({"format": "mbang-knowledge-store/1"}))
    lines, prev = [], "0" * 64
    for i in range(1, n + 1):
        body = f"FIXTURE teaching note {i}".encode(); b = _h(body)
        (root / "blobs" / b[:2]).mkdir(parents=True, exist_ok=True); (root / "blobs" / b[:2] / b).write_bytes(body)
        h = _h(f"{prev}{i}".encode()); lines.append(json.dumps({"seq": i, "h": h, "prev": prev, "ts": "2026-01-01T00:00:00Z", "op": "put", "blob": b, "rid": f"fx:{i}", "ver": 1, "bytes": len(body), "source": "fixture", "view": f"fx/{i}.txt"})); prev = h
    lines.append(json.dumps({"seq": n + 1, "h": _h(f"{prev}c".encode()), "prev": prev, "ts": "2026-01-01T00:00:00Z", "op": "commit", "id": f"c000000{n}", "root": "0" * 64, "n_put": n, "records_total": n}))
    (root / "ledger" / "ledger.jsonl").write_text("\n".join(lines) + "\n")
    (root / "views" / f"c000000{n}" / ".view.json").write_text(json.dumps({"commit": f"c000000{n}"}))
    pack = b"FIXTURE pack bytes"
    (root / "mirror_log.jsonl").write_text(json.dumps({"pack": "p000001-000000001-000000004.tar", "sha256": _h(pack), "size": len(pack), "from": 1, "to": n + 1}) + "\n"
                                           + json.dumps({"head": n + 1, "packs": 1}) + "\n")
    return root, pack


def _app_db(p: Path):
    """An operator.db holding the external-action rows that matter after a restore (FIXTURE rows, no real recipients)."""
    p.parent.mkdir(parents=True, exist_ok=True); c = sqlite3.connect(p)
    c.executescript("""
      CREATE TABLE audit(id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, target TEXT, detail TEXT);
      CREATE TABLE ex_actions(id TEXT PRIMARY KEY, area TEXT, op TEXT, status TEXT, mode TEXT, payload TEXT, summary TEXT, idem TEXT, created REAL,
        by TEXT, thread_id INTEGER, qid INTEGER, decided REAL, decided_by TEXT, result TEXT, error TEXT, calls TEXT, auto INTEGER DEFAULT 0, binding TEXT, session TEXT);
      CREATE TABLE ex_email_seq(id INTEGER PRIMARY KEY AUTOINCREMENT, xid TEXT, mode TEXT, recipient TEXT, step INTEGER, due REAL, subject TEXT, body TEXT,
        status TEXT, payload TEXT, sent_at REAL, error TEXT, claimed_by TEXT, claimed_at REAL, cancelled INTEGER DEFAULT 0, message_id TEXT, receipt TEXT,
        conn_gen INTEGER, conn_account TEXT);
      CREATE TABLE spend_requests(id TEXT PRIMARY KEY, status TEXT, error TEXT);
    """)
    now = time.time()
    for xid, st in (("x_inflight", "running"), ("x_unknown", "unknown"), ("x_done", "done"), ("x_wait", "awaiting")):
        c.execute("INSERT INTO ex_actions(id,area,op,status,mode,payload,summary,idem,created,by) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (xid, "email_send", "send", st, "practice", json.dumps({"to": "fixture@example.invalid"}), "{}", xid, now, "owner"))
    for rid, st in ((1, "sending"), (2, "unknown"), (3, "sent")):
        c.execute("INSERT INTO ex_email_seq(id,xid,mode,recipient,step,due,subject,body,status,payload) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (rid, "x_done", "practice", "fixture@example.invalid", rid, now - 60, "FIXTURE", "FIXTURE body", st, "{}"))
    c.execute("INSERT INTO spend_requests VALUES('s1','executing',NULL)"); c.commit(); c.close()


@pytest.fixture()
def env(tmp_path, monkeypatch):
    store, pack = _fixture_store(tmp_path / "ks")
    mirror = tmp_path / "mirror"; (mirror / "packs").mkdir(parents=True)
    (mirror / "packs" / "p000001-000000001-000000004.tar").write_bytes(pack)
    (mirror / "packs" / "p000001-000000001-000000004.tar.sha256").write_text(_h(pack) + "  p000001\n")
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(store)); monkeypatch.setenv("OPERATOR_KNOWLEDGE_MIRROR", str(mirror))
    monkeypatch.setenv("OPERATOR_ENV_FIXTURE_FLAG", "x")
    monkeypatch.setenv("OPERATOR_FIXTURE_API_KEY", "DEMO-not-a-real-key")
    for k in ("OPERATOR_BACKUP_INCLUDE_VAULT_KEYS", "OPERATOR_BACKUP_ALLOW_NO_KS", "OPERATOR_BACKUP_KS"): monkeypatch.delenv(k, raising=False)
    data = tmp_path / "data"; _app_db(data / "operator.db")
    t = data / "tenants" / "acme" / "tenant.db"; t.parent.mkdir(parents=True); sqlite3.connect(t).execute("CREATE TABLE x(v)").connection.commit()
    (data / "settings").mkdir(); (data / "settings" / "app.json").write_text('{"brand_from": "config.BRAND"}')
    (data / "ai_ledger").mkdir(); (data / "ai_ledger" / "ledger.jsonl").write_text('{"op": "identity", "fixture": true}\n')
    return {"data": data, "store": store, "mirror": mirror, "tmp": tmp_path, "bk": tmp_path / "bk"}


def test_full_backup_carries_store_content_config_names_and_mirror_reconciliation(env):
    arc, man = sb.backup(env["data"], env["bk"], ks_mode="full")
    names = set(tarfile.open(arc).getnames())
    blobs = {n for n in names if n.startswith("./_knowledge_store/blobs/")}
    assert len(blobs) == 3 and "./_knowledge_store/ledger/ledger.jsonl" in names and "./_knowledge_store/mirror_log.jsonl" in names
    assert "./ai_ledger/ledger.jsonl" in names and "./settings/app.json" in names   # application state, not only teaching + index
    full = man["knowledge_store_full"]
    assert full["mode"] == "full" and full["blobs"] == 3 and full["ledger_blobs_missing_at_backup"] == []
    assert full["views"] == ["c0000003"] and "derived" in full["views_note"]
    assert full["mirror"]["checked"] is True and full["mirror"]["problems"] == [] and full["mirror"]["pack_log_entries"] == 1
    cfg = man["config"]
    assert "OPERATOR_FIXTURE_API_KEY" in cfg["names"] and "OPERATOR_FIXTURE_API_KEY" not in cfg["values"]
    assert "DEMO-not-a-real-key" not in json.dumps(man)                      # a secret value never travels
    with __import__("tempfile").TemporaryDirectory() as d:
        m2, probs = sb.unpack_and_verify(arc, d)
    assert probs == []


def test_reference_mode_records_unreachable_mirror_honestly(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_MIRROR", str(env["tmp"] / "no_mirror_here"))
    _, man = sb.backup(env["data"], env["bk"])
    mir = man["knowledge_store"]["mirror"]
    assert mir["checked"] is False and "NOT reconciled" in mir["note"] and "knowledge_store_full" not in man


def test_mirror_reconciliation_detects_a_rewritten_pack(env):
    (env["mirror"] / "packs" / "p000001-000000001-000000004.tar").write_bytes(b"FIXTURE pack bytes, rewritten")
    rec = sb.mirror_reconcile(env["store"], env["mirror"])
    assert rec["checked"] and any("size differs" in p for p in rec["problems"])


def test_tampered_store_blob_in_archive_is_refused(env, tmp_path):
    arc, man = sb.backup(env["data"], env["bk"], ks_mode="full")
    out = tmp_path / "bad.tgz"
    import io
    with tarfile.open(arc) as src, tarfile.open(out, "w:gz") as dst:
        for m in src.getmembers():
            f = src.extractfile(m) if m.isfile() else None
            if m.name.startswith("./_knowledge_store/blobs/") and f is not None:
                b = f.read() + b"x"; m.size = len(b); dst.addfile(m, io.BytesIO(b)); continue
            dst.addfile(m, f)
    with __import__("tempfile").TemporaryDirectory() as d:
        _, probs = sb.unpack_and_verify(out, d)
    assert any("hash mismatch: _knowledge_store/blobs/" in p for p in probs)


def test_rehearsal_into_isolated_destination_restores_and_verifies_everything(env, tmp_path):
    arc, man = sb.backup(env["data"], env["bk"], ks_mode="full")
    before = {p: p.stat().st_mtime_ns for p in env["store"].rglob("*") if p.is_file()}
    ok, rep = sb.rehearse(arc, tmp_path / "rehearsal", log=lambda *a: None)
    assert ok and rep["full_disaster_recovery"] is True, rep["checks"]
    dest = tmp_path / "rehearsal"
    n, seq, h, *_ = sb.ks.ledger_head(dest / "knowledge_store")
    assert seq == man["knowledge_store"]["head_seq"] and h == man["knowledge_store"]["head_hash"]
    assert json.loads((dest / "rehearsal.json").read_text())["ok"] is True
    assert {p: p.stat().st_mtime_ns for p in env["store"].rglob("*") if p.is_file()} == before   # source store untouched
    with pytest.raises(SystemExit):
        sb.rehearse(arc, dest)                                                # never into a non-empty destination


def test_restore_ks_never_overwrites_an_existing_store(env, tmp_path):
    arc, man = sb.backup(env["data"], env["bk"], ks_mode="full")
    with __import__("tempfile").TemporaryDirectory() as d:
        m, probs = sb.unpack_and_verify(arc, d); assert not probs
        probs = sb.restore_ks(d, env["store"], m, log=lambda *a: None)
    assert probs and "not empty" in probs[0]


def test_restore_holds_in_flight_actions_as_unknown(env, tmp_path):
    arc, _ = sb.backup(env["data"], env["bk"])
    dest = tmp_path / "restored"
    assert sb.restore(arc, dest, log=lambda *a: None) == 0
    c = sqlite3.connect(dest / "operator.db")
    st = dict(c.execute("SELECT id, status FROM ex_actions").fetchall())
    seq = dict(c.execute("SELECT id, status FROM ex_email_seq").fetchall())
    sp = c.execute("SELECT status FROM spend_requests").fetchone()[0]
    aud = c.execute("SELECT detail FROM audit WHERE action='restore_held_in_flight'").fetchone()
    c.close()
    assert st == {"x_inflight": "unknown", "x_unknown": "unknown", "x_done": "done", "x_wait": "awaiting"}
    assert seq == {1: "unknown", 2: "unknown", 3: "sent"} and sp == "interrupted"
    assert aud and json.loads(aud[0]) == {"ex_actions": 1, "ex_email_seq": 1, "spend_requests": 1}
    assert json.loads((dest / "RESTORED_FROM.json").read_text())["held_in_flight"] == {"operator.db": {"ex_actions": 1, "ex_email_seq": 1, "spend_requests": 1}}


def test_resumed_workers_do_not_replay_after_restore(env, tmp_path, monkeypatch):
    """Restore, then run the real workers (exec_hub tick/_run/decide, the email sequence tick) against the restored database
    with every outbound path replaced by a recorder: nothing is sent, the unknown rows stay held."""
    arc, _ = sb.backup(env["data"], env["bk"])
    dest = tmp_path / "restored"; assert sb.restore(arc, dest, log=lambda *a: None) == 0
    from operator_ai import db, exec_hub as hub
    from operator_ai.areas import email_send
    sent = []
    monkeypatch.setattr(email_send, "send_one", lambda *a, **k: sent.append(("send_one", a)) or "mid-1")
    class NoHttp:
        def __init__(self, *a, **k): sent.append(("http", a))
    monkeypatch.setattr(hub, "Http", NoHttp)
    with db.use(dest / "operator.db"):
        hub._init(); email_send._seq_init()
        hub.tick(time.time())
        hub._run("x_inflight")                                    # a worker restarted on the formerly-running row
        email_send.tick(time.time())
        out = hub.decide("x_unknown", "approve", {"username": "owner", "role": "owner"})
        rows = {r["id"]: r["status"] for r in db.q("SELECT id, status FROM ex_actions")}
        seqs = {r["id"]: r["status"] for r in db.q("SELECT id, status FROM ex_email_seq")}
    assert sent == []
    assert rows["x_inflight"] == "unknown" and rows["x_unknown"] == "unknown" and out["status"] == "unknown"
    assert seqs[1] == "unknown" and seqs[2] == "unknown"


_HOLDER = r'''
import os, sqlite3, sys, time
data = sys.argv[1]
os.makedirs(os.path.join(data, "run"), exist_ok=True)
import fcntl
fd = os.open(os.path.join(data, "run", "leader.lock"), os.O_RDWR | os.O_CREAT)
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
c = sqlite3.connect(os.path.join(data, "operator.db")); c.execute("SELECT 1").fetchone()
print("HELD", flush=True)
time.sleep(60)
'''


def test_restore_refuses_while_the_app_holds_the_data_dir(env, tmp_path):
    arc, _ = sb.backup(env["data"], env["bk"])
    target = tmp_path / "live"; assert sb.restore(arc, target, log=lambda *a: None) == 0
    before = (target / "operator.db").read_bytes()
    p = subprocess.Popen([sys.executable, "-c", _HOLDER, str(target)], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "HELD"
        msgs = []
        rc = sb.restore(arc, target, keep_extra=True, log=msgs.append)
        assert rc == 2
        text = "\n".join(msgs)
        assert "leader lock" in text and "stop the app" in text
        if sys.platform == "win32": assert "operator.db is open in another process" in text
        assert (target / "operator.db").read_bytes() == before            # nothing touched
        assert sb.restore(arc, target, check=True, keep_extra=True, log=lambda *a: None) == 0   # a check-only verify still works
    finally:
        p.kill(); p.wait()
    msgs = []
    for _ in range(50):                                                    # the OS releases a killed process's handles shortly after
        msgs.clear()
        if not sb.app_holders(target): break
        time.sleep(0.1)
    rc = sb.restore(arc, target, keep_extra=True, log=msgs.append)
    assert rc == 0, msgs                                                    # app stopped: the restore goes ahead


def test_cli_rehearse_end_to_end(env, tmp_path):
    arc, _ = sb.backup(env["data"], env["bk"], ks_mode="full")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "state_backup.py"), "rehearse", str(arc), "--dest", str(tmp_path / "cli_rh")],
                       capture_output=True, text=True, env={**os.environ}, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "rehearsal PASSED; full disaster recovery proven: True" in r.stdout
