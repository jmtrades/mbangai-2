"""B-03 (MASTER_LAUNCH_PROMPT_20261202): the CI workflow must report every test file, and must not need the network inside the tests.

Run 46940549988 (2 Dec 2026): every pytest shard failed in ~2 minutes having run only a handful of files. Two causes:
  1. GitHub runs `run:` scripts with `bash -e`; `timeout ... pytest ...; rc=$?` ended the shard at its first failing file.
  2. the app's warm thread downloaded the local search model from huggingface.co during the tests (not cached on a fresh runner),
     and the net-block hook in tests/conftest.py failed the file at teardown.
"""
import re

import pytest
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml"


def _step(text, name):
    i = text.index(f"- name: {name}")
    j = text.find("\n      - ", i + 1)
    return text[i:j if j > 0 else len(text)]


def test_b03_shard_loop_survives_a_failing_file_under_bash_e():
    step = _step(WF.read_text(encoding="utf-8"), "pytest (one file per process, 300 s cap per file)")
    run = step[step.index("run: |"):]
    assert "|| rc=$?" in run, "the pytest call must be `... || rc=$?` so bash -e does not end the shard"
    assert not re.search(r'"\$f" > one\.txt 2>&1; rc=\$\?', run), "a plain `; rc=$?` after the pytest call ends the shard under bash -e"
    assert re.search(r"rc=0\s*\n\s*timeout 300 python -m pytest", run), "rc must be reset for every file"


def test_b03_search_model_is_fetched_and_cached_before_the_tests():
    text = WF.read_text(encoding="utf-8")
    pytest_job = text[text.index("  pytest:"):text.index("\n  web:")]
    cache = _step(pytest_job, "Cache the local search model")
    assert "actions/cache@" in cache and "path: data/models" in cache and "bge-small-en-v1.5" in cache
    fetch = _step(pytest_job, "Fetch the local search model (no-op when cached)")
    assert "embeddings" in fetch and "e.model()" in fetch
    assert pytest_job.index("Fetch the local search model") < pytest_job.index("pytest (one file per process")
    from operator_ai import embeddings
    assert embeddings.MODEL == "BAAI/bge-small-en-v1.5", "cache key names the model: change both together"


ROOT = WF.parents[2]


def test_b03_gitleaks_allowlists_are_narrow_data_paths_only():
    """Run 46940549988 had 147 gitleaks findings, all false positives (reviewed from the redacted report, values never printed).
    The path allowlists cover only data that holds no secret of this project; code and tests are never
    allowlisted by path (their reviewed false positives are single fingerprints in .gitleaksignore)."""
    import tomllib
    cfg = tomllib.loads((ROOT / ".gitleaks.toml").read_text(encoding="utf-8"))
    assert cfg["extend"]["useDefault"] is True
    pats = []
    for al in cfg["allowlists"]:
        assert "targetRules" not in al and al["description"]   # ignored with [extend] defaults (run 46967150821)
        pats += [re.compile(p) for p in al["paths"]]
    allowed = lambda path: any(p.search(path) for p in pats)
    for ok in ("data/knowledge_store/views/c0032482/.view.json", "prospects/audit/rod.html", "research/sources/x/a_2026-10-17.json.txt"):
        assert allowed(ok), ok
    for no in ("operator_ai/app.py", "tests/test_v2.py", ".env", "secrets.env", "data/knowledge_store/views/c1/course/x.txt",
               "deploy/scale.env", "research/sources/x/notes.md", "operator_ai/prospects/audit/x.py"):
        assert not allowed(no), no


def test_b03_gitleaksignore_has_a_reason_for_every_fingerprint():
    lines = (ROOT / ".gitleaksignore").read_text(encoding="utf-8").splitlines()
    fps = [(i, l) for i, l in enumerate(lines) if l.strip() and not l.startswith("#")]
    assert fps
    for i, fp in fps:
        commit, path, rule, line = fp.rsplit(":", 3)
        assert re.fullmatch(r"[0-9a-f]{40}", commit) and rule in ("generic-api-key", "stripe-access-token") and line.isdigit(), fp
        assert path.startswith(("tests/", "operator_ai/")), fp
        assert lines[i - 1].startswith(f"# {rule}: ") and len(lines[i - 1]) > len(rule) + 15, f"no reason above {fp}"


def test_b03_gitleaks_scans_new_commits_on_push_and_everything_nightly():
    text = WF.read_text(encoding="utf-8")
    job = text[text.index("  gitleaks:"):]
    assert "--config /repo/.gitleaks.toml" in job and "--gitleaks-ignore-path /repo/.gitleaksignore" in job and "--redact" in job
    assert '--log-opts="$BEFORE..$AFTER"' in job and "scanning the whole history" in job
    assert r"grep -qE '^\.gitleaks(\.toml|ignore)$'" in job   # a config change rescans everything
    assert re.search(r"schedule:\s*\n\s*- cron:", text)
    for name in ("pytest", "web", "lint"):   # a scheduled run is the secret scan only
        j = text[text.index(f"  {name}:"):]
        assert j.splitlines()[1].strip() == "if: github.event_name != 'schedule'", name


def test_b03_pytest_step_env_and_system_tools():
    text = WF.read_text(encoding="utf-8")
    job = text[text.index("  pytest:"):text.index("\n  web:")]
    step = _step(job, "pytest (one file per process, 300 s cap per file)")
    assert "OPERATOR_KS_LFS_LIST: /dev/null" in step and 'GIT_LFS_SKIP_SMUDGE: "1"' in step
    tools = _step(job, "System tools the app uses (same as the Docker image)")
    docker = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    for pkg in ("ffmpeg", "poppler-utils", "tesseract-ocr"):
        assert pkg in tools and pkg in docker, pkg


def test_b03_pin_proxy_shares_the_test_allowlist_and_is_offline_while_a_fixture_is_registered(monkeypatch):
    """N-3 put Chrome behind the pin proxy; the proxy refused the loopback fixture the browser guard had allowed (every Chrome test
    read an empty page), and Chrome's own background calls to Google went out through it (the CI "real network call" errors)."""
    from operator_ai import browser_service, pin_proxy, workspace
    assert browser_service.ALLOW_TEST_HOSTS is pin_proxy.ALLOW_TEST_HOSTS
    assert not pin_proxy.ALLOW_TEST_HOSTS                                   # empty unless a test registers a fixture
    monkeypatch.setattr(workspace, "check_pinned", lambda url: (url, "93.184.216.34"))
    assert pin_proxy.resolve_pinned("www.example.com", 443) == "93.184.216.34"   # normal: a public name is let through
    pin_proxy.ALLOW_TEST_HOSTS.add("127.0.0.1:5555")
    try:
        assert pin_proxy._test_host("127.0.0.1", 5555) and not pin_proxy._test_host("127.0.0.1", 5556)
        assert not pin_proxy._test_host("localhost", 5555)
        with pytest.raises(ValueError, match="offline in tests"): pin_proxy.resolve_pinned("www.example.com", 443)
        monkeypatch.setattr(workspace, "check_pinned", lambda url: (_ for _ in ()).throw(ValueError("non-public address")))
        with pytest.raises(ValueError, match="non-public"): pin_proxy.resolve_pinned("metadata.example", 80)   # the real reason first
    finally:
        pin_proxy.ALLOW_TEST_HOSTS.discard("127.0.0.1:5555")


def test_b03_chrome_background_traffic_flags_keep_one_disable_features():
    from operator_ai import pin_proxy
    args = pin_proxy.chrome_args()
    for a in ("--disable-background-networking", "--disable-component-update", "--disable-domain-reliability", "--no-pings"):
        assert a in args, a
    feats = [a for a in pin_proxy.hardening_args() if a.startswith("--disable-features=")]
    assert len(feats) == 1 and "PasswordManagerOnboarding" in feats[0] and "AutofillServerCommunication" in feats[0]


def test_b03_pin_proxy_dials_loopback_only_in_tests(monkeypatch, net_guard):
    """CI run 46976291881: in test_browser_watchdog (no fixture site registered) Chrome's own plain-http background call went out
    through the pin proxy to a Google address, and the net guard failed the file from the proxy's thread. In tests the proxy now
    refuses it like an unreachable site, without opening a socket."""
    import socket
    from operator_ai import pin_proxy
    assert pin_proxy.OFFLINE_EXCEPT_LOOPBACK is True                              # set by tests/conftest.py for the whole suite
    monkeypatch.setattr(pin_proxy, "resolve_pinned", lambda h, p: "142.251.45.14")
    before = len(net_guard.violations)
    host, port = pin_proxy.address().split(":")
    with socket.create_connection((host, int(port)), 10) as c:
        c.sendall(b"GET http://connectivity.example/generate_204 HTTP/1.1\r\nHost: connectivity.example\r\n\r\n")
        out = b""
        while chunk := c.recv(4096): out += chunk
    assert out.startswith(b"HTTP/1.1 403") and b"could not be reached" in out, out[:200]
    assert len(net_guard.violations) == before, net_guard.violations[before:]
    assert pin_proxy.LOG[-1][0] == "connectivity.example" and pin_proxy.LOG[-1][2] is None
