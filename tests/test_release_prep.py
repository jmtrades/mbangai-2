"""Package 43 release preparation (offline; no provider, no outgoing call, no real data):
  * load probe: only 2xx counts, status 0 / 3xx / 4xx / 5xx / {"ok": false} are failures, achieved concurrency is reported,
    and a hidden worker cap FAILS the run (local fake HTTP server on 127.0.0.1, ephemeral port; FIXTURE);
  * backup/restore round trip of a temp data dir with a fake knowledge store: per-file sha256, schema versions, store pointer,
    vault ciphertext in / keys out, and refusal of tampered, partial, extra-file, legacy, store-mismatch and mixed-target restores;
  * knowledge-store hydration check on a fake store (and, when present, a read-only check of the real one);
  * no hardcoded deployment-store paths in deploy/ and the release scripts; the runbook lists every migration and the budget rule."""
import hashlib, json, os, re, runpy, shutil, sqlite3, subprocess, sys, tarfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import load_probe  # noqa: E402
import ks_hydration_check as ksh  # noqa: E402
import state_backup as sb  # noqa: E402


# ------------------------------------------------------------------------------------------------ fake server (FIXTURE)
class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body=b"{}", ctype="application/json", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/ok": return self._send(200, b'{"ok": true}')
        if u.path == "/created": return self._send(201, b"created", "text/plain")
        if u.path == "/slow":
            time.sleep(int(q.get("ms", ["300"])[0]) / 1000.0); return self._send(200, b'{"ok": true}')
        if u.path == "/notfound": return self._send(404, b'{"detail": "no"}')
        if u.path == "/unauth": return self._send(401, b'{"detail": "sign in"}')
        if u.path == "/boom": return self._send(500, b"boom", "text/plain")
        if u.path == "/redirect": return self._send(302, b"", headers={"Location": "/ok"})
        if u.path == "/okfalse": return self._send(200, b'{"ok": false, "error": "handled failure"}')
        if u.path == "/drop":                       # no HTTP response at all -> status 0
            self.close_connection = True
            try: self.connection.shutdown(2)
            except OSError: pass
            return
        return self._send(404)

    def do_POST(self):
        if urlparse(self.path).path == "/api/auth/demo": return self._send(403, b'{"detail": "demo off"}')
        return self._send(404)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 1024
    allow_reuse_address = True


@pytest.fixture(scope="module")
def fake_server():
    srv = _Server(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown(); srv.server_close()


def test_only_2xx_counts_as_success_mixed_statuses(fake_server):
    paths = ["/ok", "/created", "/notfound", "/unauth", "/boom", "/redirect", "/okfalse", "/drop"]
    r = load_probe.run_probe(fake_server, paths, 4, iterations=2, timeout=5)
    sc = r["status_counts"]
    for code in ("200", "201", "302", "401", "404", "500", "0"):
        assert code in sc, sc
    two_xx = sum(v for k, v in sc.items() if 200 <= int(k) <= 299)
    assert r["requests"]["success_2xx"] == two_xx == 4 * 2 * 3          # /ok, /created, /okfalse are the 2xx answers
    assert r["requests"]["total"] == 4 * 2 * len(paths)
    assert r["requests"]["body_ok_false"] == 8
    # failed = every non-2xx plus the 2xx whose body said ok:false; a transaction with any failed step is failed
    assert r["requests"]["failed"] == r["requests"]["total"] - two_xx + 8
    assert r["transactions"] == {"total": 8, "ok": 0, "failed": 8}
    assert r["pass"] is False and any("failed transactions" in x for x in r["fail_reasons"])
    assert "not 700-member ai capacity" in r["evidence"].lower()


def test_unreachable_target_is_status_zero_and_fails():
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()   # nothing listens here
    r = load_probe.run_probe(f"http://127.0.0.1:{port}", ["/health"], 3, iterations=1, timeout=2)
    assert r["status_counts"] == {"0": 3} and r["requests"]["success_2xx"] == 0
    assert r["pass"] is False


def test_ok_false_body_alone_fails_the_transaction(fake_server):
    r = load_probe.run_probe(fake_server, ["/ok", "/okfalse"], 2, iterations=1)
    assert r["requests"]["success_2xx"] == 4 and r["transactions"]["failed"] == 2 and not r["pass"]


def test_all_2xx_passes_and_reports_achieved_concurrency(fake_server):
    r = load_probe.run_probe(fake_server, ["/slow?ms=400"], 40, iterations=1, timeout=20)
    assert r["workers_started"] == 40 and r["requested_concurrency"] == 40
    assert r["achieved_concurrency"] == 40, r                      # all 40 were in flight at the same moment
    assert r["concurrency_reached"] and not r["hidden_cap_detected"]
    assert r["requests"]["success_2xx"] == 40 and r["pass"] is True, r["fail_reasons"]


def test_hidden_worker_cap_fails_the_run(fake_server):
    # reproduce the old load700 bug (threads = min(n, 200)) at small scale: 40 requested, 10 started
    r = load_probe.run_probe(fake_server, ["/slow?ms=200"], 40, iterations=1, _worker_limit=10)
    assert r["workers_started"] == 10 and r["achieved_concurrency"] <= 10
    assert r["hidden_cap_detected"] and not r["concurrency_reached"]
    assert r["requests"]["success_2xx"] == 10                      # every request succeeded ...
    assert r["pass"] is False                                      # ... and the run still FAILS
    assert any("hidden worker cap" in x for x in r["fail_reasons"])


def test_shared_transaction_budget(fake_server):
    r = load_probe.run_probe(fake_server, ["/ok"], 5, total_transactions=23)
    assert r["transactions"]["total"] == 23 and r["pass"]


def test_load700_has_no_thread_cap_and_fails_on_4xx(fake_server, capsys):
    src = (ROOT / "scripts" / "load700.py").read_text(encoding="utf-8")
    assert "min(a.n, 200)" not in src and "load_probe.run_probe" in src
    mod = runpy.run_path(str(ROOT / "scripts" / "load700.py"), run_name="load700_under_test")
    assert mod["main"](["--base", fake_server, "--n", "30", "--seconds", "1", "--paths", "/slow?ms=300"]) == 0
    out = capsys.readouterr().out
    assert "workers_started=30/30" in out and "achieved_concurrency=30" in out and "PASS" in out
    # the old probe passed this run (it only counted 5xx); now 404/401 answers fail it
    assert mod["main"](["--base", fake_server, "--n", "5", "--seconds", "0.5", "--paths", "/notfound,/unauth"]) == 1
    assert "FAIL" in capsys.readouterr().out


def test_load_test_fails_when_demo_sign_in_fails(fake_server, tmp_path, monkeypatch, capsys):
    out = tmp_path / "load.json"
    monkeypatch.setenv("OPERATOR_URL", fake_server); monkeypatch.setenv("OPERATOR_LOAD_OUT", str(out))
    mod = runpy.run_path(str(ROOT / "scripts" / "load_test.py"), run_name="load_test_under_test")
    assert mod["main"]() == 1
    res = json.loads(capsys.readouterr().out)
    assert res["pass"] is False and "demo sign-in failed" in res["fail_reasons"][0]
    assert not out.exists()                    # a failed run never overwrites the latest-results file


# ------------------------------------------------------------------------------------------------ fake knowledge store
def _sha(b): return hashlib.sha256(b).hexdigest()


def _fake_store(root: Path, n=3, head_salt=""):
    """A tiny knowledge store with the real layout: ledger (seq + h), blobs/<2>/<sha>, a complete view. DEMO content."""
    (root / "ledger").mkdir(parents=True)
    blob = b"DEMO fixture transcript line\n"; bh = _sha(blob)
    (root / "blobs" / bh[:2]).mkdir(parents=True); (root / "blobs" / bh[:2] / bh).write_bytes(blob)
    big = b"\x00DEMO-binary-payload" * 64; lh = _sha(big)
    (root / "blobs" / lh[:2]).mkdir(parents=True, exist_ok=True); (root / "blobs" / lh[:2] / lh).write_bytes(big)
    lines = []
    for i in range(1, n + 1):
        e = {"seq": i, "op": "commit" if i == n else "put", "id": f"c{n:07d}" if i == n else None, "h": _sha(f"{i}{head_salt}".encode())}
        lines.append(json.dumps(e))
    (root / "ledger" / "ledger.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (root / "STATE.json").write_text(json.dumps({"format": "mbang-knowledge-store/1"}), encoding="utf-8")
    view = root / "views" / "current"; (view / "course" / "transcripts").mkdir(parents=True)
    (view / "course" / "transcripts" / "demo.txt").write_bytes(blob)
    (view / ".view.json").write_text(json.dumps({"commit": f"c{n:07d}", "files": {"course/transcripts/demo.txt": bh}}), encoding="utf-8")
    (view / ".complete").write_text(f"c{n:07d}")
    return root, [(f"blobs/{lh[:2]}/{lh}", lh)]


def test_hydration_check_fake_store(tmp_path):
    store, lfs = _fake_store(tmp_path / "ks")
    rep = ksh.check(store, deep=True, lfs_rows=lfs, expect={"lfs": 1, "entries": 3, "view_files": 1, "blobs": 2})
    assert rep["ok"], rep["problems"]
    assert rep["counts"] == {"entries": 3, "view_files": 1, "blobs": 2} and rep["lfs"]["files"][0]["state"] == "ok"
    # wrong expected counts
    assert not ksh.check(store, lfs_rows=lfs, expect={"lfs": 8})["ok"]
    assert any("entries" in p for p in ksh.check(store, lfs_rows=lfs, expect={"lfs": 1, "entries": 4})["problems"])
    # an LFS pointer instead of the payload (checkout without `git lfs pull`)
    p = store / lfs[0][0]; payload = p.read_bytes()
    p.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:" + lfs[0][1].encode() + b"\nsize 1\n")
    rep = ksh.check(store, lfs_rows=lfs, expect={"lfs": 1})
    assert not rep["ok"] and "pointer" in rep["lfs"]["files"][0]["state"]
    p.write_bytes(payload + b"x")
    assert ksh.check(store, lfs_rows=lfs, expect={"lfs": 1})["lfs"]["files"][0]["state"] == "hash mismatch"
    p.write_bytes(payload)
    # the read view gone (a checkout that turned the junction into a text file)
    shutil.rmtree(store / "views" / "current"); (store / "views" / "current").write_text("c0000003")
    rep = ksh.check(store, lfs_rows=lfs, expect={"lfs": 1})
    assert not rep["ok"] and any("views/current" in x for x in rep["problems"])


def test_hydration_check_cli_refuses_missing_store(tmp_path, capsys):
    assert ksh.main(["--store", str(tmp_path / "nope")]) == 1
    assert "NOT READY" in capsys.readouterr().out


@pytest.fixture()
def hydrated_store(tmp_path, monkeypatch):
    """A hydrated store the way the deployed service sees it: mounted outside the checkout (OPERATOR_KNOWLEDGE_STORE), with the
    committed LFS list read from a .gitattributes file (OPERATOR_KS_LFS_LIST). 8 payloads, the number committed today. DEMO content.
    Self-provisioned so the check does not depend on which machine or worktree the suite runs in."""
    store, lfs = _fake_store(tmp_path / "ks")
    rows = list(lfs)
    for i in range(ksh.DEFAULT_EXPECT_LFS - len(rows)):
        big = f"DEMO-binary-payload-{i}".encode() * 64; lh = _sha(big)
        (store / "blobs" / lh[:2]).mkdir(parents=True, exist_ok=True); (store / "blobs" / lh[:2] / lh).write_bytes(big)
        rows.append((f"blobs/{lh[:2]}/{lh}", lh))
    ga = tmp_path / "gitattributes"
    ga.write_text("".join(f"data/knowledge_store/{rel} filter=lfs diff=lfs merge=lfs -text\n" for rel, _ in rows), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(store)); monkeypatch.setenv("OPERATOR_KS_LFS_LIST", str(ga))
    for k in ("OPERATOR_KS_REPO_PATH", "OPERATOR_KS_EXPECT_LFS", "OPERATOR_KS_EXPECT_ENTRIES", "OPERATOR_KS_EXPECT_VIEW_FILES", "OPERATOR_KS_EXPECT_BLOBS"):
        monkeypatch.delenv(k, raising=False)
    return store


def test_fixture_store_passes_the_hydration_check(hydrated_store):
    """Read-only, on a BUILT fixture store (DEMO content, tmp dir): 8 payloads with matching sha256 and a complete view pass.
    This is not evidence about the committed store; test_committed_store_is_hydrated below is."""
    rep = ksh.check(None, lfs_hash=True)
    assert rep["store"] == str(hydrated_store)
    assert rep["lfs"]["found"] == 8, rep["lfs"]
    assert all(f["state"] == "ok" for f in rep["lfs"]["files"]), rep["lfs"]["files"]
    assert rep["ok"], rep["problems"]


def test_committed_store_is_hydrated(monkeypatch):
    """The REAL store committed in this checkout (data/knowledge_store), read-only, sha256 of all 8 LFS payloads included.
    A clone without its LFS payloads (pointer files), or a Windows worktree whose views/current link was checked out as a plain
    file, cannot be judged: the test skips and says which. OPERATOR_KS_REQUIRE_REAL=1 (the container workflow, after
    `git lfs pull`) turns that skip into a failure, so a green run there is evidence."""
    for k in ("OPERATOR_KNOWLEDGE_STORE", "OPERATOR_KS_LFS_LIST", "OPERATOR_KS_REPO_PATH", "OPERATOR_KS_EXPECT_LFS", "OPERATOR_KS_EXPECT_ENTRIES",
              "OPERATOR_KS_EXPECT_VIEW_FILES", "OPERATOR_KS_EXPECT_BLOBS"):
        monkeypatch.delenv(k, raising=False)
    store = ksh.DEFAULT_STORE
    must = os.environ.get("OPERATOR_KS_REQUIRE_REAL") == "1"
    rows, _src = ksh.lfs_payloads(store, ksh.REPO)
    rows, _opt = ksh.split_optional(rows, ksh.optional_oids(ksh.REPO))
    assert len(rows) == ksh.DEFAULT_EXPECT_LFS, len(rows)
    pointers = []
    for rel, _oid in rows:
        fp = store / rel
        if fp.is_file():
            with open(fp, "rb") as f:
                if f.read(len(ksh.LFS_POINTER_PREFIX)) == ksh.LFS_POINTER_PREFIX: pointers.append(rel)
    why = ""
    if pointers: why = f"{len(pointers)} of 8 LFS payloads are pointer files in this clone (git lfs pull not run)"
    elif not (store / "views" / "current").is_dir(): why = "views/current is not a directory link in this checkout"
    if why and not must: pytest.skip("committed knowledge store not judged: " + why)
    assert not why, why
    rep = ksh.check(store, lfs_hash=True)
    assert rep["lfs"]["found"] == 8 and all(f["state"] == "ok" for f in rep["lfs"]["files"]), rep["lfs"]
    assert rep["ok"], rep["problems"]


# ------------------------------------------------------------------------------------------------ backup / restore
def _db(p: Path, v, extra_table=None):
    p.parent.mkdir(parents=True, exist_ok=True); c = sqlite3.connect(p)
    c.execute("CREATE TABLE IF NOT EXISTS t(v TEXT)"); c.execute("DELETE FROM t"); c.execute("INSERT INTO t VALUES(?)", (v,))
    if extra_table: c.execute(f"CREATE TABLE IF NOT EXISTS {extra_table}(id INTEGER PRIMARY KEY, note TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS _schema_version(store TEXT PRIMARY KEY, version INTEGER, applied REAL)")
    c.execute("INSERT OR REPLACE INTO _schema_version VALUES('app', 2, 0)"); c.execute("PRAGMA user_version=7")
    c.commit(); c.close()


def _v(p):
    c = sqlite3.connect(p)
    try: return c.execute("SELECT v FROM t").fetchone()[0]
    finally: c.close()


@pytest.fixture()
def env(tmp_path, monkeypatch):
    store, _ = _fake_store(tmp_path / "ks")
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(store))
    for k in ("OPERATOR_BACKUP_INCLUDE_VAULT_KEYS", "OPERATOR_BACKUP_ALLOW_NO_KS", "OPERATOR_BACKUP_VERIFY_KS", "OPERATOR_KS_LFS_LIST"):
        monkeypatch.delenv(k, raising=False)
    data = tmp_path / "data"
    _db(data / "operator.db", "one", "coach_tasks"); _db(data / "demo.db", "demo1")
    _db(data / "tenants" / "registry.db", "reg1"); _db(data / "tenants" / "acme" / "tenant.db", "acme1")
    (data / "secrets").mkdir(); (data / "secrets" / "vault.bin").write_bytes(b"v2:DEMO-ciphertext-owner")
    (data / "secrets" / "vault.key").write_bytes(b"K" * 32); (data / "secrets" / "secrets.env").write_text("XAI_API_KEY=DEMO-not-real")
    (data / "tenants" / "acme" / "secrets").mkdir(); (data / "tenants" / "acme" / "secrets" / "vault.bin").write_bytes(b"v2:DEMO-ciphertext-acme")
    (data / "tenants" / "acme" / "secrets" / "vault.key").write_bytes(b"A" * 32)
    (data / "tenants" / "acme" / "tls.pem").write_text("DEMO")
    (data / "sites" / "s1").mkdir(parents=True); (data / "sites" / "s1" / "site.json").write_text('{"title": "DEMO site"}')
    (data / "ai_ledger").mkdir(); (data / "ai_ledger" / "ledger.jsonl").write_text('{"op": "identity", "demo": true}\n')
    return {"data": data, "bk": tmp_path / "bk", "store": store, "tmp": tmp_path}


def _archive(e):
    arc, man = sb.backup(e["data"], e["bk"])
    return arc, man


def _rewrite(arc, out, drop=None, change=None, add=None):
    """Copy an archive, optionally dropping a member, changing a member's bytes, or adding a member (manifest untouched)."""
    with tarfile.open(arc) as src, tarfile.open(out, "w:gz") as dst:
        for m in src.getmembers():
            if drop and m.name == "./" + drop: continue
            f = src.extractfile(m) if m.isfile() else None
            if change and m.name == "./" + change:
                import io
                b = f.read() + b"tampered"; m.size = len(b); dst.addfile(m, io.BytesIO(b)); continue
            dst.addfile(m, f)
        if add:
            import io
            ti = tarfile.TarInfo("./" + add); b = b"DEMO extra"; ti.size = len(b); dst.addfile(ti, io.BytesIO(b))
    return out


def test_backup_contents_manifest_and_secret_hygiene(env):
    arc, man = _archive(env)
    names = set(tarfile.open(arc).getnames())
    want = {"./MANIFEST.json", "./operator.db", "./demo.db", "./tenants/registry.db", "./tenants/acme/tenant.db",
            "./secrets/vault.bin", "./tenants/acme/secrets/vault.bin", "./sites/s1/site.json", "./ai_ledger/ledger.jsonl"}
    assert want <= names, want - names
    assert not any(n.endswith(("vault.key", ".pem", "secrets.env")) for n in names), names
    assert man["format"] == sb.FORMAT and man["vault"]["keys_included"] is False
    assert set(man["vault"]["files"]) == {"secrets/vault.bin", "tenants/acme/secrets/vault.bin"}
    with tarfile.open(arc) as tf:
        for rel, meta in man["files"].items():
            blob = tf.extractfile("./" + rel).read()   # the manifest must describe the member actually archived, byte for byte
            assert meta["sha256"] == _sha(blob) and meta["bytes"] == len(blob), rel
    sc = man["schemas"]["operator.db"]
    assert sc["user_version"] == 7 and sc["data_layer_versions"] == {"app": 2} and "coach_tasks" in sc["tables"]
    ks = man["knowledge_store"]
    assert ks["present"] and ks["head_seq"] == 3 and ks["head_hash"] == _sha(b"3") and ks["view_commit"] == "c0000003"
    assert re.fullmatch(r"[0-9a-f]{64}", ks["ledger_sha256"])
    if os.name != "nt":
        assert oct(arc.stat().st_mode & 0o777) == "0o600"


def test_vault_keys_only_on_explicit_opt_in(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_BACKUP_INCLUDE_VAULT_KEYS", "1")
    arc, man = _archive(env)
    names = set(tarfile.open(arc).getnames())
    assert {"./secrets/vault.key", "./tenants/acme/secrets/vault.key"} <= names and man["vault"]["keys_included"] is True
    assert not any(n.endswith((".pem", "secrets.env")) for n in names)


def test_backup_refuses_without_knowledge_store_unless_explicit(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(env["tmp"] / "missing_store"))
    with pytest.raises(SystemExit):
        sb.backup(env["data"], env["bk"])
    monkeypatch.setenv("OPERATOR_BACKUP_ALLOW_NO_KS", "1")
    _, man = sb.backup(env["data"], env["bk"])
    assert man["knowledge_store"]["present"] is False


def test_round_trip_restore_with_hash_verification(env):
    data = env["data"]; arc, man = _archive(env)
    _db(data / "operator.db", "two"); _db(data / "tenants" / "acme" / "tenant.db", "acme2")
    (data / "sites" / "s1" / "site.json").write_text('{"title": "changed"}'); (data / "secrets" / "vault.bin").write_bytes(b"v2:changed")
    logs = []
    assert sb.restore(arc, data, check=True, log=logs.append) == 0
    assert "check only: nothing restored" in logs and _v(data / "operator.db") == "two"
    assert any("user_version=7" in x for x in logs)                          # schema versions are reported
    assert sb.restore(arc, data, log=logs.append) == 0
    assert _v(data / "operator.db") == "one" and _v(data / "tenants" / "acme" / "tenant.db") == "acme1" and _v(data / "tenants" / "registry.db") == "reg1"
    assert json.loads((data / "sites" / "s1" / "site.json").read_text())["title"] == "DEMO site"
    assert (data / "secrets" / "vault.bin").read_bytes() == b"v2:DEMO-ciphertext-owner"
    assert (data / "secrets" / "vault.key").read_bytes() == b"K" * 32          # keys never in the archive: left as they were
    assert [_v(p) for p in data.glob("operator.db.pre_restore_*")] == ["two"]
    rec = json.loads((data / "RESTORED_FROM.json").read_text())
    assert rec["archive"] == arc.name and rec["files"] == len(man["files"])
    for rel, meta in man["files"].items():                                     # every restored file hashes to the manifest
        assert hashlib.sha256((data / rel).read_bytes()).hexdigest() == meta["sha256"], rel
    assert not list(data.rglob("*.restoring_*"))


def test_restore_into_empty_data_dir(env):
    arc, man = _archive(env)
    fresh = env["tmp"] / "fresh"
    assert sb.restore(arc, fresh, log=lambda *_: None) == 0
    assert _v(fresh / "operator.db") == "one" and (fresh / "tenants" / "acme" / "secrets" / "vault.bin").exists()


@pytest.mark.parametrize("how", ["tampered", "partial", "extra", "legacy"])
def test_restore_refuses_bad_or_partial_archives(env, how):
    data = env["data"]; arc, _ = _archive(env)
    _db(data / "operator.db", "current")
    bad = env["tmp"] / f"{how}.tgz"
    if how == "tampered": _rewrite(arc, bad, change="sites/s1/site.json")
    elif how == "partial": _rewrite(arc, bad, drop="tenants/acme/tenant.db")
    elif how == "extra": _rewrite(arc, bad, add="tenants/evil/tenant.db")
    else: _rewrite(arc, bad, drop="MANIFEST.json")
    logs = []
    assert sb.restore(bad, data, log=logs.append) == 1
    text = "\n".join(logs)
    assert "nothing restored" in text
    assert {"tampered": "hash mismatch", "partial": "missing from archive", "extra": "not in manifest", "legacy": "no MANIFEST"}[how] in text
    assert _v(data / "operator.db") == "current" and not list(data.glob("*.pre_restore_*")) and not list(data.rglob("*.restoring_*"))


def test_restore_refuses_corrupt_database_even_with_matching_manifest(env):
    data = env["data"]; arc, _ = _archive(env)
    work = env["tmp"] / "x"; work.mkdir()
    with tarfile.open(arc) as t: t.extractall(work, filter="data")
    db = work / "tenants" / "registry.db"; db.write_bytes(b"SQLite format 3\x00" + b"\xff" * 4096)
    man = json.loads((work / "MANIFEST.json").read_text())
    man["files"]["tenants/registry.db"] = {"sha256": hashlib.sha256(db.read_bytes()).hexdigest(), "bytes": db.stat().st_size, "kind": "db"}
    man["files_sha256"] = hashlib.sha256(json.dumps(man["files"], sort_keys=True).encode()).hexdigest()
    (work / "MANIFEST.json").write_text(json.dumps(man))
    bad = env["tmp"] / "corrupt.tgz"
    with tarfile.open(bad, "w:gz") as t:
        for p in sorted(work.rglob("*")):
            if p.is_file(): t.add(p, arcname="./" + p.relative_to(work).as_posix())
    _db(data / "operator.db", "current"); logs = []
    assert sb.restore(bad, data, log=logs.append) == 1 and any("integrity_check tenants/registry.db" in x for x in logs)
    assert _v(data / "operator.db") == "current"


def test_restore_refuses_when_knowledge_store_does_not_contain_the_pin(env, monkeypatch):
    data = env["data"]; arc, _ = _archive(env)
    other, _ = _fake_store(env["tmp"] / "ks_other", head_salt="diverged")
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(other))
    _db(data / "operator.db", "current"); logs = []
    assert sb.restore(arc, data, log=logs.append) == 1 and any("diverged" in x for x in logs)
    assert _v(data / "operator.db") == "current"
    behind, _ = _fake_store(env["tmp"] / "ks_behind", n=2)
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(behind))
    assert sb.restore(arc, data, log=logs.append) == 1 and any("behind" in x for x in logs)
    assert sb.restore(arc, data, allow_ks_mismatch=True, log=logs.append) == 0 and _v(data / "operator.db") == "one"


def test_restore_refuses_mixed_target_unless_keep_extra(env):
    data = env["data"]; arc, _ = _archive(env)
    _db(data / "tenants" / "newco" / "tenant.db", "made after the backup"); _db(data / "operator.db", "current")
    logs = []
    assert sb.restore(arc, data, log=logs.append) == 1 and any("does not contain" in x for x in logs)
    assert _v(data / "operator.db") == "current"
    assert sb.restore(arc, data, keep_extra=True, log=logs.append) == 0 and _v(data / "operator.db") == "one"


def test_ks_ahead_of_pin_is_accepted(env, monkeypatch):
    data = env["data"]; arc, _ = _archive(env)
    ahead, _ = _fake_store(env["tmp"] / "ks_ahead", n=5)                     # same hashes for seq 1..3, more entries after
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(ahead))
    assert sb.restore(arc, data, check=True, log=lambda *_: None) == 0


@pytest.mark.skipif(os.name == "nt" or not shutil.which("bash"), reason="POSIX bash wrappers (Linux deploy target)")
def test_shell_wrappers_round_trip(env):
    e = {**os.environ, "OPERATOR_DATA_DIR": str(env["data"]), "OPERATOR_BACKUP_DIR": str(env["bk"]), "OPERATOR_PY": sys.executable}
    subprocess.run(["bash", str(ROOT / "scripts" / "backup.sh")], env=e, check=True, capture_output=True)
    (arc,) = list(env["bk"].glob("data_*.tgz"))
    _db(env["data"] / "operator.db", "two")
    r = subprocess.run(["bash", str(ROOT / "scripts" / "restore.sh"), str(arc), "--check"], env=e, capture_output=True, text=True)
    assert r.returncode == 0 and "nothing restored" in r.stdout and _v(env["data"] / "operator.db") == "two"
    subprocess.run(["bash", str(ROOT / "scripts" / "restore.sh"), str(arc)], env=e, check=True, capture_output=True)
    assert _v(env["data"] / "operator.db") == "one"


# ------------------------------------------------------------------------------------------------ paths and runbook
OWNED_SCRIPTS = ["backup.sh", "restore.sh", "ensure_running.sh", "load_probe.py", "load700.py", "load_test.py",
                 "ks_hydration_check.py", "state_backup.py"]
STORE_PATH = re.compile(r"/workspace\b|/cursor/")
VAR_LIB = re.compile(r"/var/lib/")


def _code_lines(path: Path):
    """Lines that are not comments (a comment that documents an old path is allowed)."""
    for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"): continue
        yield i, line


def _deploy_files():
    return [p for p in (ROOT / "deploy").rglob("*") if p.is_file() and p.name not in (".env", "scale.env")]


def test_no_hardcoded_store_paths_in_deploy_and_release_scripts():
    hits = []
    for p in _deploy_files() + [ROOT / "scripts" / n for n in OWNED_SCRIPTS]:
        for i, line in _code_lines(p):
            if STORE_PATH.search(line): hits.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
            for m in VAR_LIB.finditer(line):
                ok = "/var/lib/apt/lists" in line or re.search(r"\$\{[A-Z_]+:-/var/lib/", line) or (p.suffix == ".md" and "`/var/lib/" in line)
                if not ok: hits.append(f"{p.relative_to(ROOT)}:{i}: {line.strip()[:120]}")
    assert not hits, "hardcoded deployment-store paths:\n" + "\n".join(hits)


# Scripts outside Package 43's ownership that still carry a /workspace or /cursor default (owner-only corpus tooling and
# one-off box scripts). This list may only SHRINK: a new file with such a path fails the test. See docs/RELEASE_RUNBOOK.md.
LEGACY_SCRIPT_PATHS = {"build_method.py", "buyer_click.py", "cycle_e2e.py", "export_clean.sh", "health_until_0930.sh",
                       "kb_altcopy_job.sh", "kb_guest_job.sh", "kb_ingest_hormozi_feed.py", "kb_ingest_kajabi.py",
                       "kb_ingest_mbang_all.py", "kb_podcast_job.sh", "kb_rebuild_now.sh", "kb_topnames_queue.py",
                       "knowledge_dataset.py", "load_1k.py", "load_launch.py", "mbang_shots.py", "method_eval.py",
                       "method_src.py", "public_prod.sh", "voice_mine.py", "webinar_e2e.py", "capmap_seed.py"}


def test_scripts_store_path_ratchet():
    found = set()
    for p in sorted((ROOT / "scripts").glob("*")):
        if not p.is_file() or p.suffix not in (".py", ".sh"): continue
        if any(STORE_PATH.search(line) for _, line in _code_lines(p)): found.add(p.name)
    new = found - LEGACY_SCRIPT_PATHS
    assert not new, f"new hardcoded /workspace or /cursor paths in scripts/: {sorted(new)} (use an env var with a documented default)"
    assert not (found & set(OWNED_SCRIPTS))
    stale = LEGACY_SCRIPT_PATHS - found
    assert not stale, f"these scripts no longer hardcode a store path; remove them from LEGACY_SCRIPT_PATHS: {sorted(stale)}"


def test_compose_and_unit_use_env_store_and_hydration_gate():
    compose = (ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "OPERATOR_KNOWLEDGE_STORE: /knowledge_store" in compose and "${OPERATOR_KS_HOST_DIR:-" in compose and ":/knowledge_store:ro" in compose
    docker = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    # Only liveness can precede hydration. The service and its schedulers must still wait.
    boot = (ROOT / "operator_ai/container_app.py").read_text(encoding="utf-8")
    assert 'CMD ["--serve"' in docker and "operator_ai.container_app:app" in docker
    assert '"ks_hydration_check.py"' in boot and 'if not await hydrate()' in boot
    assert boot.index("if not await hydrate()") < boot.index("self.inner.router.lifespan_context") < boot.index('self.state = "ready"')
    assert "COPY .gitattributes" in docker
    unit = (ROOT / "deploy" / "systemd" / "operator-ai.service").read_text(encoding="utf-8")
    assert "scripts/ks_hydration_check.py" in unit.split("ExecStart=")[0]
    tmpl = (ROOT / "deploy" / ".env.template").read_text(encoding="utf-8")
    assert "OPERATOR_KNOWLEDGE_STORE=" in tmpl and "OPERATOR_TRANSCRIPTS=" not in tmpl


RUNBOOK = ROOT / "docs" / "RELEASE_RUNBOOK.md"


def test_runbook_lists_every_migration_since_base():
    from tests._tools import git_exe   # the suite runs with a minimal PATH: find the installed git itself
    r = subprocess.run([git_exe(), "diff", "0bda87a0", "--", "operator_ai"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0: pytest.skip("git history with base 0bda87a0 not available")
    tables = set()
    for line in r.stdout.splitlines():
        if line.startswith("+") and "ALTER TABLE" in line:
            m = re.search(r"[\"']ALTER TABLE ([A-Za-z_][A-Za-z0-9_]*)", line)   # a quoted SQL string, not a comment or docstring
            if m: tables.add(m.group(1))
    text = RUNBOOK.read_text(encoding="utf-8")
    assert tables, "expected ALTER TABLE migrations since 0bda87a0"
    missing = sorted(t for t in tables if f"`{t}`" not in text)
    assert not missing, f"migrations missing from docs/RELEASE_RUNBOOK.md: {missing}"


def test_runbook_load_plan_is_not_executed_and_bound_to_the_ledger():
    text = RUNBOOK.read_text(encoding="utf-8")
    for must in ("NOT executed", "Builder", "Junior", "operator_ai/ai_ledger.py", "USD 40", "USD 15", "700",
                 "restore rehearsal", "Rollback", "git revert", "DNS", "TLS", "sender", "retention"):
        assert must.lower() in text.lower(), must
    assert re.search(r"cost_usd\s*=", text), "cost estimate formula"
