"""Error-log scrubbing and the knowledge-store path settings. Temp files and subprocesses only."""
import asyncio, json, os, subprocess, sys
from pathlib import Path
import pytest
from operator_ai import request_log as RL

REPO = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("raw,keeps,gone", [
    (r"could not open C:\Users\someone\mbangai\data\tenants\t1\op.db now", "op.db", "someone"),
    ("[Errno 2] No such file: '/srv/operator-ai/data/tenants/t1/secrets/vault.bin'", "vault.bin", "tenants"),
    ("/home/box/.config/growthops/secrets.env missing", "secrets.env", "growthops"),
    ("401 for Bearer abcdefgh12345678 at provider", "Bearer [REDACTED]", "abcdefgh12345678"),
    ("key xai-AAAABBBBCCCCDDDD rejected", "xai-[REDACTED]", "AAAABBBB"),
    ("no account for pat.owner@clinic.example today", "[email]", "pat.owner"),
    ("/api/signup/verify/Zm9vYmFyYmF6cXV4Zm9vYmFyYmF6cXV4", "/api/signup/verify/[id]", "Zm9vYmFy"),
])
def test_scrub(raw, keeps, gone):
    out = RL.scrub_error_text(raw)
    assert keeps in out and gone not in out, out


def test_scrub_leaves_plain_text_and_api_paths_alone():
    for s in ("/api/ops/errors", "division by zero", "/t/abc123/me", "no such table: goals", "a_rather_long_function_name_without_numbers failed"): assert RL.scrub_error_text(s) == s


def test_the_real_handler_writes_a_scrubbed_line_and_the_page_scrubs_old_lines(tmp_path, monkeypatch):
    from operator_ai import app as A
    log = tmp_path / "errors.jsonl"; monkeypatch.setattr(A, "ERR_LOG", log)
    class Req:
        method = "POST"; headers = {}; cookies = {}
        class url: path = "/api/signup/verify/Zm9vYmFyYmF6cXV4Zm9vYmFyYmF6cXV4"
    try: raise RuntimeError(r"failed reading C:\Users\someone\data\op.db for pat.owner@clinic.example")
    except RuntimeError as e: r = asyncio.run(A._unhandled(Req, e))
    assert r.status_code == 500
    line = log.read_text()
    for gone in ("someone", "pat.owner", "Zm9vYmFy"): assert gone not in line, line
    rec = json.loads(line); assert rec["msg"].startswith("failed reading [path]/op.db") and rec["at"].startswith("test_error_log_and_paths.py:")
    log.write_text(json.dumps({"ref": "old", "msg": "/srv/operator-ai/data/x/y.db gone", "path": "/x", "at": "a.py:1"}) + "\n")   # written before scrubbing existed
    assert A.ops_errors(u={"role": "owner"})["errors"][0]["msg"] == "[path]/y.db gone"


def _paths(**env):
    code = "from operator_ai import config, knowledge_store as K; import json; print(json.dumps([str(config.KNOWLEDGE_STORE), str(K.ROOT), str(K.sources()[0]['root']), str(config.KB_STORE_SOURCE), str(K.LEGACY_SRC)]))"
    e = {k: v for k, v in os.environ.items() if not k.startswith(("OPERATOR_KNOWLEDGE", "OPERATOR_KS_"))}
    e.update(PYTHONPATH=os.pathsep.join(p for p in sys.path if p), OPERATOR_KS_NO_FLAGS="1", **env)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=e, cwd=str(REPO / "docs"), timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_store_defaults_follow_the_checkout_not_the_old_box():
    cfg, ks, _, kb, legacy = _paths()
    want = REPO / "data" / "knowledge_store"
    assert Path(cfg) == want and Path(ks) == want and Path(kb) == REPO / "data" / "kb" and Path(legacy).is_relative_to(REPO)


@pytest.mark.parametrize("blank", ["", "   "], ids=["empty", "spaces"])
def test_blank_setting_means_unset_everywhere_not_the_current_directory(blank):
    cfg, ks, course, _, _ = _paths(OPERATOR_KNOWLEDGE_STORE=blank, OPERATOR_KS_COURSE_SRC=blank)
    assert Path(cfg) == Path(ks) == REPO / "data" / "knowledge_store"
    assert course not in (".", "") and "course" in course


def test_an_explicit_setting_still_wins(tmp_path):
    cfg, ks, *_ = _paths(OPERATOR_KNOWLEDGE_STORE=str(tmp_path))
    assert Path(cfg) == tmp_path and Path(ks) == tmp_path
