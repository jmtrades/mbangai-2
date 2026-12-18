"""Master prompt 14 Dec 2026, bug 11: each deploy takes the site down for about two minutes. The disk is not moved this round; the
start is made as short as it can be. Temp stores only (never data/knowledge_store). Offline.

1  scripts/ks_promote_seed.py --fast: a finished run leaves a stamp beside the store; the next boot skips the full pass only while
   both ledgers and the current view are exactly as stamped. A newer seed, a changed live ledger or a missing stamp: full pass.
2  scripts/ks_hydration_check.py --trust-stamp: an LFS payload whose sha256 matched is not hashed again while its oid, size and
   mtime are unchanged. A changed file is hashed (and a wrong one still fails). Without the flag every payload is hashed, as before.
3  The container uses both and ships compiled bytecode; the start command keeps the hydration gate in front of the server."""
import gc, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ks_hydration_check as ksh  # noqa: E402
import ks_promote_seed as P  # noqa: E402
from tests.test_ks_promote_seed import _put, pair  # noqa: E402,F401
from tests.test_release_prep import _fake_store  # noqa: E402


def _run(live, seed, *flags):
    gc.collect()   # one process stands in for several boots here: drop the previous "boot"'s handle on index.sqlite (Windows locks it)
    return P.main(["--store", str(live.root), "--seed", str(seed.root), "--floor-gb", "0", *flags])


# ---- 1

def test_fast_promote_skips_only_when_nothing_changed(pair, monkeypatch, capsys):  # noqa: F811
    live, seed, c1, c2 = pair
    assert not P.stamp_path(live.root).exists()
    assert _run(live, seed, "--fast") == 0                                   # no stamp yet: the full pass runs and promotes
    out = capsys.readouterr().out
    assert '"action": "promoted"' in out and (live.views / "current").resolve().name == c2
    stamp = P.stamp_path(live.root)
    assert stamp.exists() and stamp.parent == live.root.parent and live.root not in stamp.parents   # beside the store, not in it
    assert json.loads(stamp.read_text())["head_commit"] == c2

    real = P.promote
    calls = {"n": 0}
    def counted(*a, **kw): calls["n"] += 1; return real(*a, **kw)
    monkeypatch.setattr(P, "promote", counted)
    assert _run(live, seed, "--fast") == 0                                   # nothing changed: stamped answer, no full pass
    out = capsys.readouterr().out
    assert calls["n"] == 0 and '"action": "up_to_date"' in out and '"fast": true' in out and "HYDRATED entries=" in out
    assert _run(live, seed) == 0 and calls["n"] == 1                          # without --fast the full pass always runs
    capsys.readouterr()

    c3 = _put(seed, [("d", "delta")], "a newer image"); seed.build_view(c3)    # a deploy whose image carries a newer store
    assert _run(live, seed, "--fast") == 0
    out = capsys.readouterr().out
    assert calls["n"] == 2 and '"action": "promoted"' in out
    assert (live.views / "current" / "kb/d.txt").read_text() == "delta" and json.loads(stamp.read_text())["head_commit"] == c3
    assert [e["h"] for e in live.read_ledger()] == [e["h"] for e in seed.read_ledger()]


def test_fast_promote_never_hides_a_changed_live_store(pair, monkeypatch, capsys):  # noqa: F811
    live, seed, c1, c2 = pair
    assert _run(live, seed, "--fast") == 0 and P.stamp_path(live.root).exists()
    capsys.readouterr()
    _put(live, [("z", "written on the live disk")], "live-only")             # the live ledger is no longer what was stamped
    before = live.ledger.read_bytes()
    assert _run(live, seed, "--fast") == 0
    out = capsys.readouterr().out
    assert '"action": "refused"' in out and "diverged" in out and live.ledger.read_bytes() == before
    assert P.fast_up_to_date(live.root, seed.root) is None


def test_fast_promote_falls_back_on_a_missing_or_broken_stamp_and_a_moved_view(pair, capsys):  # noqa: F811
    live, seed, c1, c2 = pair
    assert _run(live, seed, "--fast") == 0
    assert P.fast_up_to_date(live.root, seed.root)["action"] == "up_to_date"
    stamp = P.stamp_path(live.root); good = stamp.read_text()
    stamp.write_text("{not json"); assert P.fast_up_to_date(live.root, seed.root) is None
    stamp.unlink(); assert P.fast_up_to_date(live.root, seed.root) is None
    stamp.write_text(good); assert P.fast_up_to_date(live.root, seed.root) is not None
    live._point_current(c1)                                                   # someone rolled the view back by hand
    assert P.fast_up_to_date(live.root, seed.root) is None
    capsys.readouterr()
    assert _run(live, seed, "--fast") == 0                                   # the full pass puts the current view back
    assert (live.views / "current").resolve().name == c2
    assert _run(live, seed, "--fast", "--dry-run") == 0 and '"fast": true' not in capsys.readouterr().out.splitlines()[-2]


# ---- 2

def test_trusted_stamp_skips_the_hash_only_for_an_unchanged_payload(tmp_path, monkeypatch):
    store, lfs = _fake_store(tmp_path / "ks")
    hashed = []
    real = ksh.sha_file
    monkeypatch.setattr(ksh, "sha_file", lambda p, *a, **kw: (hashed.append(Path(p).name), real(p, *a, **kw))[1])
    exp = {"lfs": 1}
    rep = ksh.check(store, lfs_rows=lfs, expect=exp, trust_stamp=True)        # first start: hashed, then stamped
    assert rep["ok"] and rep["lfs"]["files"][0]["state"] == "ok" and len(hashed) == 1
    stamp = ksh.lfs_stamp_path(store)
    assert stamp.exists() and stamp.parent == Path(store).parent and Path(store) not in stamp.parents   # never written into the store
    rep = ksh.check(store, lfs_rows=lfs, expect=exp, trust_stamp=True)        # next start: unchanged, not hashed again
    assert rep["ok"] and rep["lfs"]["files"][0]["state"] == "ok (verified earlier, unchanged)" and len(hashed) == 1
    rep = ksh.check(store, lfs_rows=lfs, expect=exp)                          # without the flag: hashed every time, as before
    assert rep["ok"] and rep["lfs"]["files"][0]["state"] == "ok" and len(hashed) == 2

    p = store / lfs[0][0]; payload = p.read_bytes()
    p.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))                    # same size, different bytes (new mtime)
    os.utime(p, ns=(p.stat().st_atime_ns, p.stat().st_mtime_ns + 5_000_000_000))
    rep = ksh.check(store, lfs_rows=lfs, expect=exp, trust_stamp=True)
    assert not rep["ok"] and rep["lfs"]["files"][0]["state"] == "hash mismatch" and len(hashed) == 3
    rep = ksh.check(store, lfs_rows=lfs, expect=exp, trust_stamp=True)        # a failed payload is never stamped as good
    assert not rep["ok"] and len(hashed) == 4
    p.write_bytes(payload)
    rep = ksh.check(store, lfs_rows=lfs, expect=exp, trust_stamp=True)
    assert rep["ok"] and rep["lfs"]["files"][0]["state"] == "ok" and len(hashed) == 5
    # a pointer file (a clone without LFS) is refused whatever the stamp says
    p.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:" + lfs[0][1].encode() + b"\nsize 1\n")
    rep = ksh.check(store, lfs_rows=lfs, expect=exp, trust_stamp=True)
    assert not rep["ok"] and "pointer" in rep["lfs"]["files"][0]["state"]
    p.write_bytes(payload)
    # --deep always reads every byte
    n = len(hashed); ksh.check(store, deep=True, lfs_rows=lfs, expect=exp, trust_stamp=True); assert len(hashed) > n


def test_trusted_stamp_cli_flag_and_env(tmp_path, monkeypatch, capsys):
    from tests.test_release_prep import _sha
    store, _ = _fake_store(tmp_path / "ks")
    rows = []
    for i in range(8):
        big = f"DEMO-binary-payload-{i}".encode() * 64; lh = _sha(big)
        (store / "blobs" / lh[:2]).mkdir(parents=True, exist_ok=True); (store / "blobs" / lh[:2] / lh).write_bytes(big)
        rows.append((f"blobs/{lh[:2]}/{lh}", lh))
    ga = tmp_path / "gitattributes"
    ga.write_text("".join(f"data/knowledge_store/{rel} filter=lfs diff=lfs merge=lfs -text\n" for rel, _ in rows), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_KS_LFS_LIST", str(ga))
    for k in ("OPERATOR_KS_REPO_PATH", "OPERATOR_KS_EXPECT_LFS", "OPERATOR_KS_EXPECT_ENTRIES", "OPERATOR_KS_EXPECT_VIEW_FILES",
              "OPERATOR_KS_EXPECT_BLOBS", "OPERATOR_KS_TRUST_STAMP"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(ksh, "_git", lambda *a, **kw: None)                   # outside a checkout, as in the container
    hashed = []
    real = ksh.sha_file
    monkeypatch.setattr(ksh, "sha_file", lambda p, *a, **kw: (hashed.append(1), real(p, *a, **kw))[1])
    assert ksh.main(["--store", str(store)]) == 0 and len(hashed) == 8 and not ksh.lfs_stamp_path(store).exists()   # default: unchanged
    assert ksh.main(["--store", str(store), "--trust-stamp"]) == 0 and len(hashed) == 16 and ksh.lfs_stamp_path(store).exists()
    assert ksh.main(["--store", str(store), "--trust-stamp"]) == 0 and len(hashed) == 16                            # second start: none
    monkeypatch.setenv("OPERATOR_KS_TRUST_STAMP", "1")
    assert ksh.main(["--store", str(store)]) == 0 and len(hashed) == 16                                             # what the entrypoint sets
    monkeypatch.setenv("OPERATOR_KS_TRUST_STAMP", "0")
    assert ksh.main(["--store", str(store)]) == 0 and len(hashed) == 24
    assert "HYDRATED" in capsys.readouterr().out


# ---- 3

def test_the_container_uses_the_fast_start_and_keeps_the_gate():
    docker = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    entry = (ROOT / "deploy" / "entrypoint.sh").read_text(encoding="utf-8")
    # Only liveness can precede hydration. The service and its schedulers must still wait.
    boot = (ROOT / "operator_ai/container_app.py").read_text(encoding="utf-8")
    assert 'CMD ["--serve"' in docker and "operator_ai.container_app:app" in docker
    assert '"ks_hydration_check.py"' in boot and 'if not await hydrate()' in boot
    assert boot.index("if not await hydrate()") < boot.index("self.inner.router.lifespan_context") < boot.index('self.state = "ready"')
    i, j = docker.index("COPY scripts/ scripts/"), docker.index("-m compileall -q operator_ai scripts")
    assert 0 < i < j < docker.index("ENTRYPOINT")                             # compiled after the code is copied in
    assert 'ks_promote_seed.py" --fast --store "$KS" --seed "$SEED"' in entry
    assert 'export OPERATOR_KS_TRUST_STAMP="${OPERATOR_KS_TRUST_STAMP:-1}"' in entry
    assert entry.index("ks_lfs_fetch.py") < entry.index("OPERATOR_KS_TRUST_STAMP=")   # payloads are fetched before anything is trusted
    assert "healthCheckPath: /ready" in (ROOT / "render.yaml").read_text(encoding="utf-8")
