"""scripts/ks_lfs_fetch.py and deploy/entrypoint.sh: first-boot seeding of the knowledge store on a one-disk host."""
import hashlib, io, json, os, shutil, subprocess, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ks_lfs_fetch as f  # noqa: E402

PAYLOAD = b"real payload bytes " * 1000
OID = hashlib.sha256(PAYLOAD).hexdigest()


def pointer(oid=OID, size=len(PAYLOAD)):
    return f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {size}\n".encode()


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


def opener_for(payload=PAYLOAD, seen=None, offer=True):
    def op(req, timeout=None):
        if seen is not None: seen.append(req)
        if req.full_url.endswith("/info/lfs/objects/batch"):
            objs = json.loads(req.data)["objects"]
            return Resp(json.dumps({"objects": [dict(o, actions={"download": {"href": "https://lfs.example/" + o["oid"], "header": {"X-Sig": "1"}}}) if offer else o for o in objs]}).encode())
        return Resp(payload)
    return op


def store_with(tmp_path, content):
    rel = f"blobs/{OID[:2]}/{OID}"
    p = tmp_path / rel; p.parent.mkdir(parents=True); p.write_bytes(content)
    return tmp_path, [(rel, OID)], p


def test_a_pointer_is_replaced_by_the_verified_payload_and_the_token_goes_only_in_the_auth_header(tmp_path, capsys):
    root, rows, p = store_with(tmp_path, pointer())
    seen = []
    assert f.run(str(root), repo="https://github.com/o/r.git", token="tok-123", rows=rows, opener=opener_for(seen=seen)) == 0
    assert p.read_bytes() == PAYLOAD
    assert seen[0].full_url == "https://github.com/o/r.git/info/lfs/objects/batch"
    assert seen[0].get_header("Authorization").startswith("Basic ")
    assert seen[1].get_header("X-sig") == "1" and seen[1].get_header("Authorization") is None
    assert "tok-123" not in capsys.readouterr().out


def test_a_hydrated_store_needs_no_token_and_no_network(tmp_path):
    root, rows, p = store_with(tmp_path, PAYLOAD)
    def boom(*a, **k): raise AssertionError("no request expected")
    assert f.run(str(root), token="", rows=rows, opener=boom) == 0
    assert p.read_bytes() == PAYLOAD


def test_without_a_token_a_pointer_is_reported_and_left_in_place(tmp_path, capsys):
    root, rows, p = store_with(tmp_path, pointer())
    assert f.run(str(root), token="", rows=rows, opener=opener_for()) == 1
    assert p.read_bytes() == pointer()
    assert "OPERATOR_KS_LFS_TOKEN is not set" in capsys.readouterr().out


def test_a_payload_with_the_wrong_hash_never_replaces_the_pointer(tmp_path):
    root, rows, p = store_with(tmp_path, pointer())
    assert f.run(str(root), token="t", rows=rows, opener=opener_for(payload=b"x" * len(PAYLOAD))) == 1
    assert p.read_bytes() == pointer()
    assert [x.name for x in p.parent.iterdir()] == [p.name]   # no temp file left behind


def test_an_object_the_server_does_not_offer_is_a_failure(tmp_path):
    root, rows, p = store_with(tmp_path, pointer())
    assert f.run(str(root), token="t", rows=rows, opener=opener_for(offer=False)) == 1


def test_dry_run_reports_pointers_without_fetching(tmp_path):
    root, rows, _ = store_with(tmp_path, pointer())
    assert f.run(str(root), rows=rows, dry_run=True, opener=None) == 1


SH = shutil.which("sh")


@pytest.mark.skipif(not SH, reason="needs a POSIX sh")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="t966u: the entrypoint only drops privileges (setpriv to the 'operator' user) when it is root; "
                    "root in a sandbox or user namespace has no such user and cannot setgroups, so this runs as an ordinary user (see REPORT.md)")
def test_entrypoint_seeds_an_empty_disk_once_and_then_runs_the_command(tmp_path):
    seed = tmp_path / "seed"; (seed / "ledger").mkdir(parents=True); (seed / "ledger" / "ledger.jsonl").write_text("{}\n")
    data = tmp_path / "disk"
    env = dict(os.environ, OPERATOR_DATA_DIR=str(data), OPERATOR_KNOWLEDGE_STORE=str(data / "knowledge_store"),
               OPERATOR_KS_SEED=str(seed), OPERATOR_PY=sys.executable, OPERATOR_APP_DIR=str(ROOT),
               OPERATOR_KS_LFS_LIST=str(tmp_path / "none.gitattributes"))
    run = lambda: subprocess.run([SH, str(ROOT / "deploy" / "entrypoint.sh"), "sh", "-c", "echo STARTED"], env=env,
                                 capture_output=True, text=True, timeout=60)
    r = run()
    assert r.returncode == 0, r.stderr
    assert "seeding the knowledge store" in r.stdout and r.stdout.strip().endswith("STARTED")
    assert (data / "knowledge_store" / "ledger" / "ledger.jsonl").read_text() == "{}\n"
    assert not (data / "knowledge_store.partial").exists()
    (data / "knowledge_store" / "ledger" / "ledger.jsonl").write_text("changed by the app\n")
    r = run()
    assert r.returncode == 0 and "seeding" not in r.stdout          # a later boot never overwrites the disk's store
    assert (data / "knowledge_store" / "ledger" / "ledger.jsonl").read_text() == "changed by the app\n"
